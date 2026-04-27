"""
Section 4.3 — §338(h)(10) Election (R-338H10-1).

Spec v10.7 Section 4.3 — FULL BUILD 1 CHAIN:
  Steps 1-4: ADSP/AGUB with three-branch circularity + automatic GRE
  Step 5: Stock sale DISREGARDED
  Step 6: Deemed liquidation — §1366(f)(2) character-bucket pass-through
  Step 7: §1374 BIG tax (S corp, if applicable)

Authority: IRC §338(h)(10); Reg. §1.338(h)(10)-1; Reg. §1.338-4; Reg. §1.338-5
"""
from dataclasses import dataclass, field
from decimal import Decimal

from app.shared.decimal_utils import ZERO, ONE, HUNDRED, to_decimal, pct_to_decimal
from app.shared.models import TaxInput
from app.shared.enums import EntityType, SellerType
from app.engine.section4.sec338g import compute_adsp, compute_agub, ADSPResult, AGUBResult
from app.engine.section4.big_tax_1374 import BIGTaxResult
from app.engine.section4.passthrough_1366f2 import (
    ShareholderPassThrough, CharacterBucket,
)
from app.engine.allocations.residual_1060 import allocate_residual, AllocationResult


@dataclass
class Sec338h10Result:
    """Complete §338(h)(10) computation output — full Build 1 chain."""
    # Branch
    adsp_branch: str = ""

    # ADSP
    gur: Decimal = ZERO
    gur_net: Decimal = ZERO
    adsp: Decimal = ZERO
    deemed_sale_gain: Decimal = ZERO

    # BIG tax (S corp only)
    big_tax_result: BIGTaxResult = field(default_factory=BIGTaxResult)
    big_tax_amount: Decimal = ZERO
    nubig_cap_binds: bool = False

    # AGUB (with automatic GRE)
    agub_result: AGUBResult = field(default_factory=AGUBResult)

    # Allocations
    adsp_allocation: AllocationResult = field(default_factory=AllocationResult)
    agub_allocation: AllocationResult = field(default_factory=AllocationResult)

    # Step 5: Stock sale disregarded
    stock_sale_disregarded: bool = True

    # Step 6: Deemed sale items by character + shareholder pass-through
    gross_deemed_sale_items: CharacterBucket = field(default_factory=CharacterBucket)
    shareholder_passthroughs: list[ShareholderPassThrough] = field(default_factory=list)
    shareholder_liquidation_total_gain: Decimal = ZERO

    warnings: list[str] = field(default_factory=list)
    intermediates: dict = field(default_factory=dict)


def compute_338h10(tax_input: TaxInput) -> Sec338h10Result:
    """Run the FULL §338(h)(10) computation per spec Section 4.3 Steps 1-7."""
    ti = tax_input
    warnings = []
    intermediates = {}
    result = Sec338h10Result()

    # --- Percentages ---
    pct_rps = ti.percent_recently_purchased_stock or ti.percent_acquired
    pct_nrps = ti.percent_nonrecently_purchased_stock or ZERO
    basis_nrps = ti.basis_nonrecently_purchased_stock or ZERO
    pct_rps_dec = pct_to_decimal(pct_rps) if pct_rps > ONE else pct_rps

    # --- Step 1a: GUR ---
    if pct_rps_dec > ZERO:
        gur = ti.purchase_price / pct_rps_dec
    else:
        gur = ti.purchase_price
        warnings.append("Pct_RPS is zero — cannot compute GUR gross-up")

    gur_net = gur - ti.transaction_costs_seller
    result.gur = gur
    result.gur_net = gur_net
    intermediates["gur"] = str(gur)
    intermediates["gur_net"] = str(gur_net)

    # --- Step 1c: ADSP — three-branch routing ---
    is_s_corp = ti.target_entity_type == EntityType.S_CORP
    is_consolidated = (ti.seller_type == SellerType.CONSOLIDATED_GROUP
                       or ti.consolidated_group_status is True)
    non_tax_liabilities = ti.liabilities_assumed
    asset_basis = ti.target_aggregate_tax_basis
    tax_rate = ti.federal_corporate_rate

    if is_s_corp:
        remaining_nubig = ti.s_corp_built_in_gain or ZERO
        if not ti.s_corp_recognition_period_remaining or remaining_nubig <= ZERO:
            # S corp, NO BIG exposure — no entity tax, no circularity
            result.adsp_branch = "branch_b_scorp_no_big"
            result.adsp = gur_net + non_tax_liabilities
            result.big_tax_amount = ZERO
        else:
            # S corp WITH §1374 BIG exposure
            adsp, branch, nubig_binds, big_tax_for_adsp = _compute_adsp_branch_b(
                gur_net=gur_net,
                non_tax_liabilities=non_tax_liabilities,
                asset_basis=asset_basis,
                tax_rate=tax_rate,
                nubig=remaining_nubig,
            )
            result.adsp_branch = branch
            result.nubig_cap_binds = nubig_binds
            result.adsp = adsp
            result.big_tax_amount = big_tax_for_adsp
    elif is_consolidated:
        result.adsp_branch = "branch_c_consolidated"
        result.adsp = gur_net + non_tax_liabilities
    else:
        result.adsp_branch = "branch_a_ccorp"
        adsp_result = compute_adsp(gur_net, non_tax_liabilities, asset_basis, tax_rate)
        result.adsp = adsp_result.adsp

    result.deemed_sale_gain = result.adsp - asset_basis
    intermediates["adsp"] = str(result.adsp)
    intermediates["adsp_branch"] = result.adsp_branch
    intermediates["deemed_sale_gain"] = str(result.deemed_sale_gain)

    # --- Step 2: Allocate ADSP among assets ---
    result.adsp_allocation = allocate_residual(result.adsp, ti.asset_classes)
    warnings.extend(result.adsp_allocation.warnings)

    # --- Step 3: AGUB with AUTOMATIC GRE ---
    result.agub_result = compute_agub(
        purchase_price=ti.purchase_price,
        pct_rps=pct_rps,
        pct_nrps=pct_nrps,
        basis_nrps=basis_nrps,
        acq_costs=ti.transaction_costs_buyer,
        liabilities=ti.liabilities_assumed,
        gre_made=True,
    )
    intermediates["agub"] = str(result.agub_result.agub)

    # --- Step 4: Allocate AGUB among assets ---
    result.agub_allocation = allocate_residual(result.agub_result.agub, ti.asset_classes)
    warnings.extend(result.agub_allocation.warnings)

    # --- Step 5: Stock sale DISREGARDED ---
    result.stock_sale_disregarded = True

    # --- Steps 6-7: §1374 + §1366(f)(2) via shared helper ---
    # Uses GROSS RBIG/RBIL by character (not netted totals) per spec §1374 pseudocode.
    from app.engine.section4.shared_1374_chain import (
        run_1374_chain, run_1366f2_passthroughs, extract_character_items,
    )

    # Extract character items for display
    char_items = extract_character_items(result.adsp_allocation)
    result.gross_deemed_sale_items = CharacterBucket(
        ordinary=char_items.net_ordinary,
        section_1231=char_items.net_capital,
        capital=ZERO,
    )
    intermediates["gross_ordinary_rbig"] = str(char_items.ordinary_rbig)
    intermediates["gross_ordinary_rbil"] = str(char_items.ordinary_rbil)
    intermediates["gross_capital_rbig"] = str(char_items.capital_rbig)
    intermediates["gross_capital_rbil"] = str(char_items.capital_rbil)

    # Step 7: §1374 BIG tax (S corp with exposure only)
    if is_s_corp and ti.s_corp_recognition_period_remaining and (ti.s_corp_built_in_gain or ZERO) > ZERO:
        big_result, gross_items, loss_alloc_base = run_1374_chain(
            ti=ti,
            allocation=result.adsp_allocation,
            deemed_sale_gain=result.deemed_sale_gain,
            tax_rate=tax_rate,
        )
        result.big_tax_result = big_result
        result.big_tax_amount = big_result.big_tax
        result.gross_deemed_sale_items = gross_items
        intermediates["big_tax"] = str(big_result.big_tax)

        # Step 6c-f: §1366(f)(2) pass-through per shareholder
        result.shareholder_passthroughs = run_1366f2_passthroughs(
            ti=ti,
            gross_items=gross_items,
            big_tax=big_result.big_tax,
            liquidation_proceeds_total=ti.purchase_price,
            loss_alloc_base=loss_alloc_base,
        )
        for pt in result.shareholder_passthroughs:
            result.shareholder_liquidation_total_gain += pt.liquidation_gain
    elif is_s_corp and ti.shareholder_list:
        # S corp no-BIG: still run pass-through (no BIG tax loss)
        gross_items = result.gross_deemed_sale_items
        result.shareholder_passthroughs = run_1366f2_passthroughs(
            ti=ti,
            gross_items=gross_items,
            big_tax=ZERO,
            liquidation_proceeds_total=ti.purchase_price,
        )
        for pt in result.shareholder_passthroughs:
            result.shareholder_liquidation_total_gain += pt.liquidation_gain

    result.warnings = warnings
    result.intermediates = intermediates
    return result


def _compute_adsp_branch_b(gur_net, non_tax_liabilities, asset_basis, tax_rate, nubig):
    """Branch B: S corp with §1374. Case 1 (cap binds) or Case 2 (circular)."""
    preliminary_gain = gur_net + non_tax_liabilities - asset_basis
    threshold = (ONE - tax_rate) * nubig

    if preliminary_gain >= threshold:
        fixed_big_tax = nubig * tax_rate
        adsp = gur_net + non_tax_liabilities + fixed_big_tax
        return adsp, "branch_b_scorp_cap_binds", True, fixed_big_tax
    else:
        adsp_result = compute_adsp(gur_net, non_tax_liabilities, asset_basis, tax_rate)
        return adsp_result.adsp, "branch_b_scorp_circular", False, adsp_result.deemed_sale_tax
