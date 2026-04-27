"""
Section 4.4 — §336(e) Election (R-336E-1).

Spec v10.7 Section 4.4 — FULL BUILD 1 CHAIN:
  Steps 1-2: GUR/GUR_net + ADADP with three-branch circularity
  Step 3: AGUB with per-holder GRE (Reg. §1.336-4(c)(1)-(3))
  Steps 4-8: Same as §338(h)(10) — allocation, §1374, §1366(f)(2), deemed liquidation

Authority: IRC §336(e); Reg. §1.336-3 (ADADP); Reg. §1.336-4 (AGUB)
"""
from dataclasses import dataclass, field
from decimal import Decimal

from app.shared.decimal_utils import ZERO, ONE, HUNDRED, pct_to_decimal
from app.shared.models import TaxInput, RDSHolder, NRDSHolder
from app.shared.enums import EntityType, SellerType
from app.engine.section4.sec338g import compute_adsp, ADSPResult
from app.engine.section4.big_tax_1374 import BIGTaxResult
from app.engine.section4.passthrough_1366f2 import (
    ShareholderPassThrough, CharacterBucket,
)
from app.engine.allocations.residual_1060 import allocate_residual, AllocationResult


@dataclass
class NRDSHolderResult:
    """Per-holder GRE determination and NRDS basis result."""
    holder_id: str = ""
    pct_nrds: Decimal = ZERO
    historic_basis: Decimal = ZERO
    gre_effective: bool = False
    gre_reason: str = ""
    bnd: Decimal = ZERO
    raw_grossed_up_rds: Decimal = ZERO


@dataclass
class Sec336eResult:
    """Complete §336(e) computation output — full Build 1 chain."""
    # Step 1
    gur: Decimal = ZERO
    gur_net: Decimal = ZERO

    # Step 2: ADADP
    adadp: Decimal = ZERO
    adadp_branch: str = ""

    # Step 3A: GRD
    grd_all: Decimal = ZERO
    aggregate_rds_basis: Decimal = ZERO
    total_rds_acq_costs: Decimal = ZERO
    total_pct_rds: Decimal = ZERO
    total_pct_nrds: Decimal = ZERO

    # Step 3B: Per-holder NRDS
    holder_results: list[NRDSHolderResult] = field(default_factory=list)
    bnd_total: Decimal = ZERO

    # Step 3C: AGUB
    agub: Decimal = ZERO

    # Steps 4-8: Allocations + deemed sale chain
    adadp_allocation: AllocationResult = field(default_factory=AllocationResult)
    agub_allocation: AllocationResult = field(default_factory=AllocationResult)

    # §1374 + §1366(f)(2)
    big_tax_result: BIGTaxResult = field(default_factory=BIGTaxResult)
    big_tax_amount: Decimal = ZERO
    gross_deemed_sale_items: CharacterBucket = field(default_factory=CharacterBucket)
    shareholder_passthroughs: list[ShareholderPassThrough] = field(default_factory=list)

    # Hard block
    hard_block: bool = False
    hard_block_reasons: list[str] = field(default_factory=list)

    warnings: list[str] = field(default_factory=list)
    intermediates: dict = field(default_factory=dict)


def compute_336e(tax_input: TaxInput) -> Sec336eResult:
    """Run the FULL §336(e) computation per spec Section 4.4."""
    ti = tax_input
    warnings = []
    intermediates = {}
    result = Sec336eResult()

    rds_holders = ti.recently_disposed_stock_holders or []
    nrds_holders = ti.nonrecently_disposed_stock_holders or []

    if not rds_holders:
        warnings.append(
            "§336(e) AGUB requires recently_disposed_stock_holders data (per-holder RDS cost). "
            "Without RDS holder data, GRD = $0 and AGUB will reflect liabilities only. "
            "AGUB is likely materially understated. Provide RDSHolder entries with "
            "pct_rds and rds_cost_excl_acq_costs for accurate computation."
        )

    # --- Step 1: GUR ---
    total_rds_amount = sum(h.rds_cost_excl_acq_costs for h in rds_holders)
    total_pct_rds = sum(h.pct_rds for h in rds_holders)
    total_pct_nrds = sum(h.pct_nrds for h in nrds_holders)

    pct_rds_dec = pct_to_decimal(total_pct_rds) if total_pct_rds > ONE else total_pct_rds

    if pct_rds_dec > ZERO:
        gur = total_rds_amount / pct_rds_dec
    else:
        gur = total_rds_amount

    gur_net = gur - ti.transaction_costs_seller
    result.gur = gur
    result.gur_net = gur_net
    result.total_pct_rds = total_pct_rds
    result.total_pct_nrds = total_pct_nrds

    # --- Step 2: ADADP ---
    asset_basis = ti.target_aggregate_tax_basis
    non_tax_liabilities = ti.liabilities_assumed
    tax_rate = ti.federal_corporate_rate

    is_s_corp = ti.target_entity_type == EntityType.S_CORP
    is_consolidated = ti.seller_type == SellerType.CONSOLIDATED_GROUP

    if is_s_corp:
        remaining_nubig = ti.s_corp_built_in_gain or ZERO
        if not ti.s_corp_recognition_period_remaining or remaining_nubig <= ZERO:
            result.adadp = gur_net + non_tax_liabilities
            result.adadp_branch = "s_corp_no_big"
        else:
            preliminary_gain = gur_net + non_tax_liabilities - asset_basis
            threshold = (ONE - tax_rate) * remaining_nubig if tax_rate > ZERO else remaining_nubig
            if preliminary_gain >= threshold:
                fixed_big = remaining_nubig * tax_rate
                result.adadp = gur_net + non_tax_liabilities + fixed_big
                result.adadp_branch = "s_corp_nubig_binds"
            else:
                adsp_result = compute_adsp(gur_net, non_tax_liabilities, asset_basis, tax_rate)
                result.adadp = adsp_result.adsp
                result.adadp_branch = "s_corp_circular"
    elif is_consolidated:
        result.adadp = gur_net + non_tax_liabilities
        result.adadp_branch = "consolidated_no_circularity"
    else:
        adsp_result = compute_adsp(gur_net, non_tax_liabilities, asset_basis, tax_rate)
        result.adadp = adsp_result.adsp
        result.adadp_branch = "c_corp_circular"

    intermediates["adadp"] = str(result.adadp)
    intermediates["adadp_branch"] = result.adadp_branch

    # --- Step 3A: GRD_all ---
    aggregate_rds_basis = sum(h.rds_cost_excl_acq_costs for h in rds_holders)
    total_rds_acq_costs = sum(h.rds_acq_costs for h in rds_holders)
    pct_nrds_dec = pct_to_decimal(total_pct_nrds) if total_pct_nrds > ONE else total_pct_nrds

    if pct_rds_dec > ZERO:
        grd_all = aggregate_rds_basis * (ONE - pct_nrds_dec) / pct_rds_dec + total_rds_acq_costs
    else:
        grd_all = aggregate_rds_basis + total_rds_acq_costs

    result.grd_all = grd_all
    result.aggregate_rds_basis = aggregate_rds_basis
    result.total_rds_acq_costs = total_rds_acq_costs

    # --- Step 3B: Per-holder NRDS with GRE ---
    rds_by_holder: dict[str, list[RDSHolder]] = {}
    for r in rds_holders:
        rds_by_holder.setdefault(r.holder_id, []).append(r)

    holder_results = []
    bnd_total = ZERO

    for h in nrds_holders:
        hr = NRDSHolderResult(
            holder_id=h.holder_id, pct_nrds=h.pct_nrds, historic_basis=h.historic_basis_nrds,
        )

        # GRE effectiveness determination
        if h.is_80_pct_purchaser or h.is_related_to_80_pct_purchaser:
            hr.gre_effective = True
            hr.gre_reason = "automatic_GRE_under_Reg_1.336-4(c)(1)-(2)"
        elif h.gre_made:
            related_group = [
                n for n in nrds_holders
                if n.related_person_group_id == h.related_person_group_id
                and h.related_person_group_id is not None
            ]
            if all(n.gre_made for n in related_group):
                hr.gre_effective = True
                hr.gre_reason = "affirmative_GRE_under_Reg_1.336-4(c)(3)"
            else:
                hr.gre_effective = False
                hr.gre_reason = "ineffective_GRE_not_all_related_persons_elected"
                warnings.append(
                    f"GRE ineffective for holder {h.holder_id}: not all related persons "
                    f"in group '{h.related_person_group_id}' made GRE. Reg. §1.336-4(c)(3)."
                )
        else:
            hr.gre_effective = False
            hr.gre_reason = "no_GRE"

        # Basis computation
        if not hr.gre_effective:
            hr.bnd = h.historic_basis_nrds
        else:
            holder_rds_list = rds_by_holder.get(h.holder_id, [])
            holder_pct_rds = sum(r.pct_rds for r in holder_rds_list)
            holder_rds_basis = sum(r.rds_cost_excl_acq_costs for r in holder_rds_list)

            pct_nrds_h = pct_to_decimal(h.pct_nrds) if h.pct_nrds > ONE else h.pct_nrds
            pct_rds_h = pct_to_decimal(holder_pct_rds) if holder_pct_rds > ONE else holder_pct_rds

            if pct_rds_h > ZERO:
                raw_grossed = holder_rds_basis * (ONE - pct_nrds_h) / pct_rds_h
                hr.raw_grossed_up_rds = raw_grossed
                hr.bnd = raw_grossed * pct_nrds_h / (ONE - pct_nrds_h)
            elif h.basis_amount_nrds_override is not None:
                hr.bnd = h.basis_amount_nrds_override
                warnings.append(
                    f"Holder {h.holder_id}: effective GRE but no holder-level RDS. "
                    f"Using basis_amount_nrds_override. Requires practitioner review."
                )
            else:
                # CI-4: HARD BLOCK — do NOT silently substitute historic basis
                hr.bnd = ZERO
                msg = (
                    f"HARD BLOCK: Holder {h.holder_id} has effective GRE but no "
                    f"holder-level RDS and no basis_amount_nrds_override. "
                    f"Practitioner review required. Reg. §1.336-4(c)."
                )
                result.hard_block = True
                result.hard_block_reasons.append(msg)
                warnings.append(msg)

        holder_results.append(hr)
        bnd_total += hr.bnd

    result.holder_results = holder_results
    result.bnd_total = bnd_total

    # --- Step 3C: AGUB ---
    result.agub = grd_all + bnd_total + ti.liabilities_assumed

    # --- Step 4: Allocate ADADP and AGUB ---
    if ti.asset_classes:
        result.adadp_allocation = allocate_residual(result.adadp, ti.asset_classes)
        result.agub_allocation = allocate_residual(result.agub, ti.asset_classes)
        warnings.extend(result.adadp_allocation.warnings)
        warnings.extend(result.agub_allocation.warnings)

    # --- Steps 5-8: §1374 + §1366(f)(2) via shared helper ---
    # Uses GROSS RBIG/RBIL by character (not netted totals) per spec §1374 pseudocode.
    from app.engine.section4.shared_1374_chain import (
        run_1374_chain, run_1366f2_passthroughs, extract_character_items,
    )

    if ti.asset_classes and result.adadp_allocation.asset_details:
        char_items = extract_character_items(result.adadp_allocation)
        result.gross_deemed_sale_items = CharacterBucket(
            ordinary=char_items.net_ordinary,
            section_1231=char_items.net_capital,
            capital=ZERO,
        )

        # §1374 BIG tax if S corp with exposure
        if is_s_corp and ti.s_corp_recognition_period_remaining and (ti.s_corp_built_in_gain or ZERO) > ZERO:
            big_result, gross_items, loss_alloc_base = run_1374_chain(
                ti=ti,
                allocation=result.adadp_allocation,
                deemed_sale_gain=result.adadp - asset_basis,
                tax_rate=tax_rate,
            )
            result.big_tax_result = big_result
            result.big_tax_amount = big_result.big_tax
            result.gross_deemed_sale_items = gross_items

            # §1366(f)(2) pass-through — use RDS consideration as liquidation proceeds
            liq_proceeds = sum(
                h.rds_cost_excl_acq_costs for h in (ti.recently_disposed_stock_holders or [])
            )
            result.shareholder_passthroughs = run_1366f2_passthroughs(
                ti=ti,
                gross_items=gross_items,
                big_tax=big_result.big_tax,
                liquidation_proceeds_total=liq_proceeds,
                loss_alloc_base=loss_alloc_base,
            )
        elif is_s_corp and ti.shareholder_list:
            # S corp no-BIG: still run pass-through
            liq_proceeds = sum(
                h.rds_cost_excl_acq_costs for h in (ti.recently_disposed_stock_holders or [])
            )
            result.shareholder_passthroughs = run_1366f2_passthroughs(
                ti=ti,
                gross_items=result.gross_deemed_sale_items,
                big_tax=ZERO,
                liquidation_proceeds_total=liq_proceeds,
            )

    result.warnings = warnings
    result.intermediates = intermediates
    return result
