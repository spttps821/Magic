"""
Shared §1374 Orchestration Helper.

Extracts GROSS RBIG/RBIL by character from an ADSP/ADADP allocation,
calls the §1374 BIG tax engine with the full parameter set, and
runs §1366(f)(2) pass-through per shareholder.

Used by both sec338h10.py (Section 4.3) and sec336e.py (Section 4.4).

DESIGN DECISIONS:
1. Builds FOUR SEPARATE accumulators — never nets within a character bucket
   before passing to §1374. The engine needs gross values for PLA and §382(h).
2. Uses `is not None` checks (not truthiness) for TI and NUBIG inputs,
   because zero is a valid, meaningful value for both.
3. Passes POSITIVE RBIG buckets as the loss allocation base for §1366(f)(2),
   because the loss should be allocated among the items that generated the tax.
4. Accepts explicit liquidation proceeds from the caller — does not default
   to purchase_price.

Authority: §1374; Reg. §1.1374-2(a)-(c); §1366(f)(2)
"""
from dataclasses import dataclass, field
from decimal import Decimal

from app.shared.decimal_utils import ZERO
from app.shared.models import TaxInput
from app.engine.section4.big_tax_1374 import compute_1374_big_tax, BIGTaxResult
from app.engine.section4.passthrough_1366f2 import (
    compute_1366f2_passthrough, ShareholderPassThrough, CharacterBucket,
)
from app.engine.allocations.residual_1060 import AllocationResult


@dataclass
class DeemedSaleCharacterItems:
    """Gross RBIG/RBIL by character from a deemed asset sale allocation."""
    ordinary_rbig: Decimal = ZERO
    ordinary_rbil: Decimal = ZERO
    capital_rbig: Decimal = ZERO
    capital_rbil: Decimal = ZERO
    # Net totals (for display / §1366 gross pass-through items)
    net_ordinary: Decimal = ZERO
    net_capital: Decimal = ZERO


def extract_character_items(allocation: AllocationResult) -> DeemedSaleCharacterItems:
    """
    Build four GROSS accumulators from asset-level allocation results.

    Does NOT net positive and negative items within a character bucket.
    """
    items = DeemedSaleCharacterItems()

    for detail in allocation.asset_details:
        gain = detail.allocated_basis - detail.prior_basis
        cls = detail.asset_class

        if cls == "IV":
            if gain >= ZERO:
                items.ordinary_rbig += gain
            else:
                items.ordinary_rbil += -gain

        elif cls in ("V", "VI", "VII"):
            recapture = min(detail.depreciation_taken, max(ZERO, gain))
            items.ordinary_rbig += recapture

            remainder = gain - recapture
            if remainder >= ZERO:
                items.capital_rbig += remainder
            else:
                items.capital_rbil += -remainder

        elif cls in ("I", "II", "III"):
            if gain >= ZERO:
                items.ordinary_rbig += gain
            else:
                items.ordinary_rbil += -gain

        else:
            if gain >= ZERO:
                items.capital_rbig += gain
            else:
                items.capital_rbil += -gain

    items.net_ordinary = items.ordinary_rbig - items.ordinary_rbil
    items.net_capital = items.capital_rbig - items.capital_rbil

    return items


def run_1374_chain(
    ti: TaxInput,
    allocation: AllocationResult,
    deemed_sale_gain: Decimal,
    tax_rate: Decimal,
) -> tuple[BIGTaxResult, CharacterBucket, CharacterBucket]:
    """
    Run the full §1374 BIG tax chain from an allocation result.

    Returns (big_tax_result, gross_deemed_sale_items, loss_allocation_base).

    Uses `is not None` checks for taxable_income and NUBIG inputs because
    zero is a valid, meaningful value (zero TI caps NRBIG at zero).
    """
    items = extract_character_items(allocation)

    # CI-1 fix: explicit None checks — zero is a valid value
    taxable_income_limit = (
        ti.s_corp_taxable_income_as_C_corp
        if ti.s_corp_taxable_income_as_C_corp is not None
        else deemed_sale_gain
    )
    nubig_at_election = (
        ti.s_corp_NUBIG_at_election
        if ti.s_corp_NUBIG_at_election is not None
        else (ti.s_corp_built_in_gain if ti.s_corp_built_in_gain is not None else ZERO)
    )

    big_result = compute_1374_big_tax(
        ordinary_rbig=items.ordinary_rbig,
        capital_rbig=items.capital_rbig,
        ordinary_rbil=items.ordinary_rbil,
        capital_rbil=items.capital_rbil,
        prior_year_carryover_ordinary=ti.prior_year_RBIG_carryover_ordinary or ZERO,
        prior_year_carryover_capital=ti.prior_year_RBIG_carryover_capital or ZERO,
        taxable_income_as_c_corp=taxable_income_limit,
        nubig_at_election=nubig_at_election,
        cumulative_prior_nrbig=ti.s_corp_cumulative_prior_NRBIG or ZERO,
        c_corp_nol=ti.C_corp_NOL_carryforward or ZERO,
        c_corp_cl=ti.C_corp_CL_carryforward or ZERO,
        c_corp_credits=ti.C_corp_credit_carryforward or ZERO,
        section_382_applies=ti.section_382_applies or False,
        section_382_limitation=ti.section_382_limitation or ZERO,
        section_382_nubig=ti.section_382_NUBIG or ZERO,
        tax_rate=tax_rate,
    )

    # Net items for §1366 gross pass-through
    gross_items = CharacterBucket(
        ordinary=items.net_ordinary,
        section_1231=items.net_capital,
        capital=ZERO,
    )

    # CI-2 fix: positive RBIG buckets as loss allocation base
    # The BIG tax loss is allocated among the items that GENERATED the tax,
    # not among the net amounts after RBIL offset.
    loss_alloc_base = CharacterBucket(
        ordinary=items.ordinary_rbig,
        section_1231=items.capital_rbig,
        capital=ZERO,
    )

    return big_result, gross_items, loss_alloc_base


def run_1366f2_passthroughs(
    ti: TaxInput,
    gross_items: CharacterBucket,
    big_tax: Decimal,
    liquidation_proceeds_total: Decimal,
    loss_alloc_base: CharacterBucket | None = None,
) -> list[ShareholderPassThrough]:
    """
    Run §1366(f)(2) character-bucket pass-through for each shareholder.

    CI-3 fix: liquidation proceeds must be passed explicitly by the caller.
    """
    passthroughs = []
    if ti.shareholder_list:
        for sh in ti.shareholder_list:
            kwargs = dict(
                gross_ordinary=gross_items.ordinary,
                gross_section_1231=gross_items.section_1231,
                gross_capital=gross_items.capital,
                big_tax=big_tax,
                shareholder_name=sh.name,
                shareholder_pct=sh.pct,
                shareholder_basis=sh.stock_basis,
                liquidation_proceeds=liquidation_proceeds_total,
            )
            if loss_alloc_base is not None:
                kwargs["loss_alloc_base_ordinary"] = loss_alloc_base.ordinary
                kwargs["loss_alloc_base_section_1231"] = loss_alloc_base.section_1231
                kwargs["loss_alloc_base_capital"] = loss_alloc_base.capital

            pt = compute_1366f2_passthrough(**kwargs)
            passthroughs.append(pt)
    return passthroughs
