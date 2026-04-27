"""
Section 4.6 — Disregarded Entity Interest Sale (R-DE-1).

Spec v10.7 Section 4.6:
  Branch A (100% sale): Full asset sale — delegates to compute_direct_asset()
    for character-level detail (§1245 recapture, §1231, per-asset gain).
  Branch B (partial sale): Rev. Rul. 99-5 split basis with character preservation
    on the sold slice.

Authority: Rev. Rul. 99-5, Situation 1; IRC §721; Reg. §301.7701-3
"""
from dataclasses import dataclass, field
from decimal import Decimal

from app.shared.decimal_utils import ZERO, ONE, HUNDRED, to_decimal, pct_to_decimal
from app.shared.models import TaxInput, AssetDetail
from app.engine.allocations.residual_1060 import allocate_residual, AllocationResult
from app.engine.section4.direct_asset import compute_direct_asset, DirectAssetResult


@dataclass
class PartialSaleAssetResult:
    """Per-asset result for a partial SMLLC sale under Rev. Rul. 99-5."""
    description: str = ""
    asset_class: str = ""
    total_fmv: Decimal = ZERO
    total_basis: Decimal = ZERO
    # Sold slice
    sold_slice_basis: Decimal = ZERO
    buyer_cost_basis: Decimal = ZERO
    seller_gain_on_slice: Decimal = ZERO
    # Character buckets on sold slice
    ordinary_component: Decimal = ZERO
    section_1231_component: Decimal = ZERO
    capital_component: Decimal = ZERO
    # Retained slice
    seller_retained_basis: Decimal = ZERO
    # New partnership inside basis
    partnership_inside_basis: Decimal = ZERO


@dataclass
class DisregardedEntityResult:
    """Complete Section 4.6 computation output."""
    branch: str = ""
    sale_fraction: Decimal = ZERO
    retained_fraction: Decimal = ZERO

    # Branch A: full delegation to direct asset
    full_sale_allocation: AllocationResult = field(default_factory=AllocationResult)
    full_sale_direct_asset: DirectAssetResult | None = None

    # Branch B: split basis
    asset_results: list[PartialSaleAssetResult] = field(default_factory=list)
    total_buyer_cost_basis: Decimal = ZERO
    total_seller_carryover_basis: Decimal = ZERO
    partnership_total_inside_basis: Decimal = ZERO
    seller_total_gain: Decimal = ZERO
    seller_ordinary_total: Decimal = ZERO
    seller_1231_total: Decimal = ZERO
    seller_capital_total: Decimal = ZERO

    # Sold-fraction allocation (Branch B)
    sold_fraction_allocation: AllocationResult = field(default_factory=AllocationResult)

    warnings: list[str] = field(default_factory=list)
    intermediates: dict = field(default_factory=dict)


def compute_disregarded_entity(tax_input: TaxInput) -> DisregardedEntityResult:
    """Run Section 4.6 computation for disregarded entity interest sale."""
    ti = tax_input
    warnings = []
    intermediates = {}

    pct = ti.percent_acquired
    sale_fraction = pct_to_decimal(pct) if pct > ONE else pct
    retained_fraction = ONE - sale_fraction

    intermediates["sale_fraction"] = str(sale_fraction)
    intermediates["retained_fraction"] = str(retained_fraction)

    if sale_fraction >= ONE:
        return _branch_a_full_sale(ti, sale_fraction, retained_fraction, warnings, intermediates)
    else:
        return _branch_b_partial_sale(ti, sale_fraction, retained_fraction, warnings, intermediates)


def _branch_a_full_sale(ti, sale_fraction, retained_fraction, warnings, intermediates):
    """Branch A: 100% sale — true delegation to compute_direct_asset()."""
    direct_result = compute_direct_asset(ti)
    warnings.extend(direct_result.warnings)

    return DisregardedEntityResult(
        branch="branch_a_full",
        sale_fraction=sale_fraction,
        retained_fraction=retained_fraction,
        full_sale_allocation=direct_result.allocation,
        full_sale_direct_asset=direct_result,
        seller_total_gain=direct_result.seller_total_gain,
        seller_ordinary_total=sum(ar.ordinary_component for ar in direct_result.seller_asset_results),
        seller_1231_total=sum(ar.section_1231_component for ar in direct_result.seller_asset_results),
        seller_capital_total=sum(ar.capital_component for ar in direct_result.seller_asset_results),
        warnings=warnings,
        intermediates=intermediates,
    )


def _branch_b_partial_sale(ti, sale_fraction, retained_fraction, warnings, intermediates):
    """
    Branch B: Partial sale under Rev. Rul. 99-5, Situation 1.

    1. Seller deemed to sell sale_fraction of each asset to buyer.
    2. §1060 allocation applies to the sold-fraction consideration.
    3. Seller and buyer contribute their interests to new partnership (§721).
    4. Partnership inside basis = buyer cost + seller carryover.
    5. Character preserved on sold slice: §1245 recapture → ordinary, remainder → §1231.
    """
    sold_fraction_tc = ti.purchase_price + (ti.liabilities_assumed * sale_fraction)
    sold_fraction_allocation = allocate_residual(sold_fraction_tc, ti.asset_classes)
    warnings.extend(sold_fraction_allocation.warnings)

    asset_results = []
    total_buyer_cost = ZERO
    total_seller_carryover = ZERO
    total_partnership_basis = ZERO
    seller_total_gain = ZERO
    seller_ordinary_total = ZERO
    seller_1231_total = ZERO
    seller_capital_total = ZERO

    for detail in sold_fraction_allocation.asset_details:
        sold_slice_basis = sale_fraction * detail.prior_basis
        buyer_cost_basis = detail.allocated_basis
        seller_gain = buyer_cost_basis - sold_slice_basis
        seller_retained_basis = retained_fraction * detail.prior_basis
        partnership_basis = buyer_cost_basis + seller_retained_basis

        # Character on sold slice
        dep_taken_on_slice = sale_fraction * detail.depreciation_taken
        ordinary_comp = ZERO
        s1231_comp = ZERO
        capital_comp = ZERO

        if detail.asset_class == "IV":
            ordinary_comp = seller_gain
        elif detail.asset_class in ("V", "VI", "VII"):
            recapture = min(dep_taken_on_slice, max(ZERO, seller_gain))
            ordinary_comp = recapture
            s1231_comp = seller_gain - recapture
        elif detail.asset_class in ("I", "II", "III"):
            ordinary_comp = seller_gain
        else:
            capital_comp = seller_gain

        ar = PartialSaleAssetResult(
            description=detail.description,
            asset_class=detail.asset_class,
            total_fmv=detail.fmv,
            total_basis=detail.prior_basis,
            sold_slice_basis=sold_slice_basis,
            buyer_cost_basis=buyer_cost_basis,
            seller_gain_on_slice=seller_gain,
            ordinary_component=ordinary_comp,
            section_1231_component=s1231_comp,
            capital_component=capital_comp,
            seller_retained_basis=seller_retained_basis,
            partnership_inside_basis=partnership_basis,
        )
        asset_results.append(ar)
        total_buyer_cost += buyer_cost_basis
        total_seller_carryover += seller_retained_basis
        total_partnership_basis += partnership_basis
        seller_total_gain += seller_gain
        seller_ordinary_total += ordinary_comp
        seller_1231_total += s1231_comp
        seller_capital_total += capital_comp

    intermediates["total_buyer_cost_basis"] = str(total_buyer_cost)
    intermediates["total_seller_carryover"] = str(total_seller_carryover)
    intermediates["partnership_total_inside_basis"] = str(total_partnership_basis)
    intermediates["seller_total_gain"] = str(seller_total_gain)

    warnings.append("Partial SMLLC sale produces SPLIT BASIS — not a full step-up.")
    warnings.append("New partnership should consider §754 election for future transfers.")

    return DisregardedEntityResult(
        branch="branch_b_partial",
        sale_fraction=sale_fraction,
        retained_fraction=retained_fraction,
        asset_results=asset_results,
        total_buyer_cost_basis=total_buyer_cost,
        total_seller_carryover_basis=total_seller_carryover,
        partnership_total_inside_basis=total_partnership_basis,
        seller_total_gain=seller_total_gain,
        seller_ordinary_total=seller_ordinary_total,
        seller_1231_total=seller_1231_total,
        seller_capital_total=seller_capital_total,
        sold_fraction_allocation=sold_fraction_allocation,
        warnings=warnings,
        intermediates=intermediates,
    )
