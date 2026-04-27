"""
Section 4.5 — §743(b) Purchased-Transfer Adjustment (R-743b-Adjustment).

Implements the Stage 1 current-schema, fail-closed computation path for a
purchased partnership interest where a valid §754 election is in effect.

Scope of this tranche:
  - Purchased transfers only (NOT substituted-basis transfers)
  - Exact path for simple pro rata economics
  - Exact path for simple nonrecourse liabilities when the §1.752-3 tiers collapse
    to excess liabilities by profits
  - Direct §1.755-1(b)(2) / (b)(3) purchased-transfer allocation formulas
  - Mixed-character splitting only for §751(c)-type ordinary components
    (e.g., §1245 recapture, actual §1250 ordinary recapture, flush-language §197)
  - Fail-closed / review_required for reverse §704(c), securities-partnership
    aggregation, special allocations, waterfalls, complex §752 recourse,
    unsupported contingent consideration, and other unresolved complexity

Anti-drift:
  - Tax arithmetic lives here, in app/engine/section4/
  - Planning / output layers must only read the result object
  - Section 4.5 mechanics are governed by the locked Package 14 technical reference

This tranche intentionally does NOT attempt to compute every fact pattern.
Where the current schema cannot support an exact, audit-defensible result,
this module returns review_required=True with explicit reasons.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from app.shared.decimal_utils import ZERO, ONE
from app.shared.enums import (
    TransactionForm,
    EntityType,
    PartnershipAllocationMethod,
)
from app.shared.models import TaxInput, AssetDetail
from app.engine.allocations.residual_1060 import (
    AllocationResult,
    AssetAllocationDetail,
    ClassAllocation,
)


ORDINARY_BUCKET = "ordinary_income_property"
CAPITAL_BUCKET = "capital_gain_property"


@dataclass
class Sec743bClassAllocation:
    """Bucket-level allocation under §1.755-1(b)(2)."""
    bucket: str = ""
    hypothetical_gain_loss: Decimal = ZERO
    allocated_adjustment: Decimal = ZERO
    total_fmv: Decimal = ZERO
    total_basis_limit: Decimal = ZERO


@dataclass
class Sec743bItemResult:
    """One actual item or split component under §1.755-1(b)(3)."""
    source_description: str = ""
    component_label: str = ""  # e.g., ordinary_recapture / residual_capital / full_item
    asset_class: str = ""
    bucket: str = ""
    fmv_component: Decimal = ZERO
    basis_component: Decimal = ZERO
    hypothetical_gain_loss: Decimal = ZERO
    allocated_adjustment: Decimal = ZERO


@dataclass
class Sec743bResult:
    """Complete Section 4.5 tranche-1 output."""
    # Stage-1 status
    review_required: bool = False
    review_required_reasons: list[str] = field(default_factory=list)

    # Step 3.1 / 3.2 anchors
    share_pct: Decimal = ZERO
    liability_share: Decimal = ZERO
    outside_basis: Decimal = ZERO
    previously_taxed_capital: Decimal = ZERO
    inside_basis_share: Decimal = ZERO

    # Step 3.3
    inside_basis_adjustment: Decimal = ZERO  # signed
    step_up_amount: Decimal = ZERO          # positive-only display/KPI
    step_down_amount: Decimal = ZERO        # positive amount for negative adjustments
    buyer_specific: bool = True

    # Step 3.4 / 3.5 / 3.6
    class_allocations: list[Sec743bClassAllocation] = field(default_factory=list)
    item_results: list[Sec743bItemResult] = field(default_factory=list)

    # Bridge to Section 6
    buyer_specific_allocation: AllocationResult = field(default_factory=AllocationResult)

    warnings: list[str] = field(default_factory=list)
    intermediates: dict = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def compute_sec743b_adjustment(tax_input: TaxInput) -> Sec743bResult:
    """
    Stage 1 current-schema, fail-closed §743(b) computation.

    Exact path is intentionally narrow. If the facts indicate an unsupported
    complexity branch, the module returns review_required=True.
    """
    ti = tax_input
    warnings: list[str] = []
    reasons: list[str] = []
    intermediates: dict[str, str] = {}

    share_pct = _determine_share_pct(ti)
    intermediates["share_pct"] = str(share_pct)

    # -------------------------------------------------------------------
    # Stage 1 gating — exact simple path only
    # -------------------------------------------------------------------
    if ti.transaction_form != TransactionForm.PARTNERSHIP_INTEREST_SALE:
        reasons.append("Section 4.5 applies only to partnership-interest sales.")

    if ti.target_entity_type not in (EntityType.PARTNERSHIP, EntityType.LLC_PARTNERSHIP):
        reasons.append("Target entity is not a partnership for Section 4.5 purposes.")

    if ti.target_holds_partnership_interest:
        reasons.append("Tiered partnership facts present — cascading §743(b) not modeled in tranche 1.")

    if ti.partnership_merger_flag:
        reasons.append("Partnership merger facts present — merger mechanics not modeled in tranche 1.")

    if ti.lower_tier_704c_layers:
        reasons.append("Lower-tier §704(c) layers present — tiered partnership review required.")

    if ti.partnership_has_704c_property:
        reasons.append("Forward or reverse §704(c) property flagged — tranche 1 does not model layer-level hypothetical allocations.")

    if ti.partnership_allocation_method in (
        PartnershipAllocationMethod.SPECIAL_ALLOCATIONS,
        PartnershipAllocationMethod.WATERFALL,
    ):
        reasons.append("Special allocations / waterfall economics require modeled liquidation rights.")

    if any(a.asset_class in {"VI", "VII"} and a.fmv == ZERO for a in ti.asset_classes):
        reasons.append("Section 197 residual valuation not performed in tranche 1 when FMV is missing.")

    if _has_unsupported_contingent_consideration(ti):
        reasons.append(
            "Contingent consideration present without supportable included amount — fixed-leg-only policy requires review."
        )

    if _has_complex_recourse_liabilities(ti):
        reasons.append(
            "Recourse liability allocation requires exact post-transfer economic-risk-of-loss analysis."
        )

    if ti.liabilities_assumed > ZERO and ti.liabilities_nonrecourse is None and ti.liabilities_recourse is None:
        reasons.append(
            "Liabilities are present but not classified as recourse vs nonrecourse, so exact §752 share cannot be computed."
        )

    # If we already know exactness fails, return fail-closed after computing
    # the simple scalar anchors where still meaningful.
    liability_share, liability_notes = _determine_liability_share_stage1(ti, share_pct)
    warnings.extend(liability_notes)
    intermediates["liability_share"] = str(liability_share)

    includable_contingent = _included_contingent_amount_stage1(ti)
    intermediates["included_contingent_amount"] = str(includable_contingent)

    outside_basis = ti.purchase_price + ti.transaction_costs_buyer + includable_contingent + liability_share
    intermediates["outside_basis"] = str(outside_basis)

    inside_basis_share = share_pct * (ti.target_aggregate_tax_basis or ZERO)
    previously_taxed_capital = inside_basis_share - liability_share
    intermediates["inside_basis_share"] = str(inside_basis_share)
    intermediates["previously_taxed_capital"] = str(previously_taxed_capital)

    adjustment = outside_basis - inside_basis_share
    intermediates["inside_basis_adjustment"] = str(adjustment)

    if reasons:
        warnings.append("Derived §743(b) numeric fields suppressed because exact inside-basis computation is not available from current facts.")
        return Sec743bResult(
            review_required=True,
            review_required_reasons=reasons,
            share_pct=share_pct,
            liability_share=liability_share,
            outside_basis=outside_basis,
            previously_taxed_capital=ZERO,
            inside_basis_share=ZERO,
            inside_basis_adjustment=ZERO,
            step_up_amount=ZERO,
            step_down_amount=ZERO,
            warnings=warnings,
            intermediates=intermediates,
        )

    # Narrow tranche-1 mixed-character support: only simple §1245-like personal
    # property and flush-language style §197 ordinary components are modeled.
    # Broader mixed-character situations fail closed.
    if _has_unsupported_mixed_character_case(ti.asset_classes):
        warnings.append("Mixed-character asset outside simple §1245 / actual §1250 ordinary / flush-language §197 scope — review required.")
        return Sec743bResult(
            review_required=True,
            review_required_reasons=[
                "Mixed-character fact pattern falls outside the narrow Stage 1 split scope."
            ],
            share_pct=share_pct,
            liability_share=liability_share,
            outside_basis=outside_basis,
            warnings=warnings,
            intermediates=intermediates,
        )

    # Negative adjustment + mixed-character split + capital-floor logic is
    # intentionally fail-closed in tranche 1. Simple step-downs without split
    # assets are supported.
    split_items = _build_item_results(ti.asset_classes, share_pct)
    mixed_items_present = any(i.component_label != "full_item" for i in split_items)
    if adjustment < ZERO and mixed_items_present:
        warnings.append("Mixed-character negative adjustment requires component-level basis-floor handling; derived numeric fields suppressed.")
        return Sec743bResult(
            review_required=True,
            review_required_reasons=[
                "Negative §743(b) adjustment with mixed-character split assets requires component-level basis-floor handling."
            ],
            share_pct=share_pct,
            liability_share=liability_share,
            outside_basis=outside_basis,
            previously_taxed_capital=ZERO,
            inside_basis_share=ZERO,
            inside_basis_adjustment=ZERO,
            step_up_amount=ZERO,
            step_down_amount=ZERO,
            warnings=warnings,
            intermediates=intermediates,
        )

    class_allocs, item_results = _allocate_755_purchased_transfer(adjustment, split_items)
    allocation_bridge = _build_buyer_specific_allocation(item_results, ti.asset_classes)

    warnings.extend(allocation_bridge.warnings)

    return Sec743bResult(
        review_required=False,
        share_pct=share_pct,
        liability_share=liability_share,
        outside_basis=outside_basis,
        previously_taxed_capital=previously_taxed_capital,
        inside_basis_share=inside_basis_share,
        inside_basis_adjustment=adjustment,
        step_up_amount=max(adjustment, ZERO),
        step_down_amount=max(-adjustment, ZERO),
        class_allocations=class_allocs,
        item_results=item_results,
        buyer_specific_allocation=allocation_bridge,
        warnings=warnings,
        intermediates=intermediates,
    )


# ---------------------------------------------------------------------------
# Gating helpers
# ---------------------------------------------------------------------------


def _determine_share_pct(ti: TaxInput) -> Decimal:
    pct = ti.partnership_profits_interest_pct
    if pct is None:
        pct = ti.percent_acquired
    return _pct_to_decimal(pct)



def _pct_to_decimal(value: Decimal | int | float | None) -> Decimal:
    if value is None:
        return ZERO
    d = Decimal(str(value))
    if d > ONE:
        return d / Decimal("100")
    return d



def _has_unsupported_contingent_consideration(ti: TaxInput) -> bool:
    cc = ti.contingent_consideration
    if not cc:
        return False
    if cc.fmv_ascertainable:
        return False
    if getattr(ti, "contingent_consideration_type", None) and str(ti.contingent_consideration_type.value) == "fixed_period":
        return False
    return True



def _included_contingent_amount_stage1(ti: TaxInput) -> Decimal:
    cc = ti.contingent_consideration
    if not cc:
        return ZERO
    if cc.fmv_ascertainable:
        return cc.estimated_fmv or ZERO
    # Stage 1 policy: fixed deferred amount may be included at stated amount.
    ctype = getattr(ti, "contingent_consideration_type", None)
    if ctype is not None and getattr(ctype, "value", "") == "fixed_period":
        return cc.max_amount or ZERO
    return ZERO



def _has_complex_recourse_liabilities(ti: TaxInput) -> bool:
    return (ti.liabilities_recourse or ZERO) > ZERO



def _determine_liability_share_stage1(ti: TaxInput, share_pct: Decimal) -> tuple[Decimal, list[str]]:
    warnings: list[str] = []
    recourse = ti.liabilities_recourse or ZERO
    nonrecourse = ti.liabilities_nonrecourse or ZERO

    if recourse > ZERO:
        return ZERO, warnings

    if nonrecourse > ZERO:
        # Exact simple path only when the §1.752-3 tiers collapse to profits share.
        if ti.partnership_has_704c_property:
            return ZERO, warnings
        if ti.partnership_allocation_method not in (None, PartnershipAllocationMethod.PRO_RATA):
            return ZERO, warnings
        warnings.append(
            "Stage 1 exact path assumes nonrecourse liabilities are excess nonrecourse liabilities allocated by profits."
        )
        return share_pct * nonrecourse, warnings

    return ZERO, warnings


# ---------------------------------------------------------------------------
# Hypothetical item construction / mixed-character splitting
# ---------------------------------------------------------------------------




def _has_unsupported_mixed_character_case(assets: list[AssetDetail]) -> bool:
    for asset in assets:
        if asset.depreciation_taken <= ZERO:
            continue
        if asset.asset_class == "V" and asset.macrs_class in ("3_year", "5_year", "7_year", "10_year", "15_year", "20_year"):
            continue
        if asset.asset_class in ("VI", "VII"):
            continue
        if asset.asset_class == "V" and asset.macrs_class in ("27.5_year", "39_year") and getattr(asset, "depreciation_method", None) in (None, "SL"):
            continue
        return True
    return False
def _build_item_results(assets: list[AssetDetail], share_pct: Decimal) -> list[Sec743bItemResult]:
    items: list[Sec743bItemResult] = []

    for asset in assets:
        items.extend(_split_asset_if_required(asset, share_pct))

    return items



def _split_asset_if_required(asset: AssetDetail, share_pct: Decimal) -> list[Sec743bItemResult]:
    gain_total = share_pct * (asset.fmv - asset.tax_basis)
    basis_share = share_pct * asset.tax_basis
    fmv_share = share_pct * asset.fmv

    # Cash-like asset: include as capital bucket only if there is a real gain/loss;
    # otherwise the component carries zero hypothetical item and will not matter.
    if asset.asset_class == "III":
        return [Sec743bItemResult(
            source_description=asset.description,
            component_label="full_item",
            asset_class=asset.asset_class,
            bucket=ORDINARY_BUCKET,
            fmv_component=fmv_share,
            basis_component=basis_share,
            hypothetical_gain_loss=gain_total,
        )]

    if asset.asset_class == "IV":
        return [Sec743bItemResult(
            source_description=asset.description,
            component_label="full_item",
            asset_class=asset.asset_class,
            bucket=ORDINARY_BUCKET,
            fmv_component=fmv_share,
            basis_component=basis_share,
            hypothetical_gain_loss=gain_total,
        )]

    if asset.asset_class == "II":
        return [Sec743bItemResult(
            source_description=asset.description,
            component_label="full_item",
            asset_class=asset.asset_class,
            bucket=CAPITAL_BUCKET,
            fmv_component=fmv_share,
            basis_component=basis_share,
            hypothetical_gain_loss=gain_total,
        )]

    if asset.asset_class == "I":
        # Cash generally produces no gain/loss. Keep in ordinary bucket if a gain/loss
        # somehow exists from supplied facts.
        return [Sec743bItemResult(
            source_description=asset.description,
            component_label="full_item",
            asset_class=asset.asset_class,
            bucket=ORDINARY_BUCKET,
            fmv_component=fmv_share,
            basis_component=basis_share,
            hypothetical_gain_loss=gain_total,
        )]

    # Mixed-character handling for §751(c)-type ordinary components only.
    ordinary_component = _ordinary_component_for_asset(asset, gain_total)
    capital_component = gain_total - ordinary_component

    if ordinary_component > ZERO:
        # Allocate FMV proportionally to positive character components. This is an
        # intentionally narrow tranche-1 simplification used only after gating out
        # broader unsupported fact patterns.
        total_positive = ordinary_component + max(capital_component, ZERO)
        if total_positive > ZERO:
            ordinary_fmv = fmv_share * (ordinary_component / total_positive)
        else:
            ordinary_fmv = ZERO
        ordinary_basis = min(basis_share, ordinary_fmv)

        items = [Sec743bItemResult(
            source_description=asset.description,
            component_label="ordinary_component",
            asset_class=asset.asset_class,
            bucket=ORDINARY_BUCKET,
            fmv_component=ordinary_fmv,
            basis_component=ordinary_basis,
            hypothetical_gain_loss=ordinary_component,
        )]

        items.append(Sec743bItemResult(
            source_description=asset.description,
            component_label="residual_capital_or_1231",
            asset_class=asset.asset_class,
            bucket=CAPITAL_BUCKET,
            fmv_component=max(fmv_share - ordinary_fmv, ZERO),
            basis_component=max(basis_share - ordinary_basis, ZERO),
            hypothetical_gain_loss=capital_component,
        ))
        return items

    return [Sec743bItemResult(
        source_description=asset.description,
        component_label="full_item",
        asset_class=asset.asset_class,
        bucket=CAPITAL_BUCKET,
        fmv_component=fmv_share,
        basis_component=basis_share,
        hypothetical_gain_loss=gain_total,
    )]



def _ordinary_component_for_asset(asset: AssetDetail, gain_total: Decimal) -> Decimal:
    if gain_total <= ZERO:
        return ZERO

    dep_taken_share = _pct_to_decimal(Decimal("100")) * ZERO  # sentinel to keep Decimal typing quiet
    dep_taken_share = gain_total * ZERO + (asset.depreciation_taken or ZERO)  # full-history amount
    # Scale historic depreciation to the sold/acquired share for hypothetical sale allocations.
    # In tranche 1 we assume proportionality by interest percentage because only simple
    # pro rata purchased transfers are in scope.
    # We infer the share factor from gain_total / total gain only when FMV-basis spread exists.
    total_gain = asset.fmv - asset.tax_basis
    share_factor = ZERO
    if total_gain != ZERO:
        share_factor = gain_total / total_gain
    dep_taken_share = dep_taken_share * share_factor

    # Equipment / depreciable personal property: §1245-like ordinary component.
    if asset.asset_class == "V":
        # Straight-line real property with only unrecaptured §1250 gain does NOT split.
        if asset.macrs_class in ("27.5_year", "39_year") and (asset.depreciation_method in (None, "SL", "sl_macrs", "STRAIGHT_LINE")):
            return ZERO
        return min(dep_taken_share, gain_total)

    # Section 197 / flush-language §751(c) ordinary component where prior amortization exists.
    if asset.asset_class in ("VI", "VII"):
        if (asset.depreciation_method == "sec197") or (asset.depreciation_taken or ZERO) > ZERO:
            return min(dep_taken_share, gain_total)

    return ZERO


# ---------------------------------------------------------------------------
# §755 purchased-transfer allocation
# ---------------------------------------------------------------------------


def _allocate_755_purchased_transfer(
    total_adjustment: Decimal,
    items: list[Sec743bItemResult],
) -> tuple[list[Sec743bClassAllocation], list[Sec743bItemResult]]:
    ordinary_items = [i for i in items if i.bucket == ORDINARY_BUCKET]
    capital_items = [i for i in items if i.bucket == CAPITAL_BUCKET]

    ordinary_total = _sum(i.hypothetical_gain_loss for i in ordinary_items)
    capital_total = _sum(i.hypothetical_gain_loss for i in capital_items)

    ordinary_class_alloc = ordinary_total
    capital_class_alloc = total_adjustment - ordinary_class_alloc

    total_capital_basis_limit = _sum(max(i.basis_component, ZERO) for i in capital_items)
    ordinary_overflow = ZERO

    if capital_class_alloc < ZERO and abs(capital_class_alloc) > total_capital_basis_limit:
        ordinary_overflow = abs(capital_class_alloc) - total_capital_basis_limit
        capital_class_alloc = -total_capital_basis_limit
        ordinary_class_alloc = total_adjustment - capital_class_alloc

    ordinary_fmv_total = _sum(max(i.fmv_component, ZERO) for i in ordinary_items)
    capital_fmv_total = _sum(max(i.fmv_component, ZERO) for i in capital_items)

    # Ordinary-income property item formula: item hypothetical amount reduced by
    # any overflow decrease rerouted from capital property, allocated by FMV.
    for item in ordinary_items:
        if ordinary_overflow > ZERO and ordinary_fmv_total > ZERO:
            reduction = ordinary_overflow * (item.fmv_component / ordinary_fmv_total)
        else:
            reduction = ZERO
        item.allocated_adjustment = item.hypothetical_gain_loss - reduction

    # Capital-gain property item formula: item hypothetical amount minus
    # (total hypothetical capital - actual capital class allocation) × FMV share.
    cap_difference = capital_total - capital_class_alloc
    for item in capital_items:
        if capital_fmv_total > ZERO:
            reduction = cap_difference * (item.fmv_component / capital_fmv_total)
        else:
            reduction = ZERO
        item.allocated_adjustment = item.hypothetical_gain_loss - reduction

    # Capital-item negative basis floor / overflow reallocation by basis.
    _apply_capital_basis_floor(capital_items)

    class_allocs = [
        Sec743bClassAllocation(
            bucket=ORDINARY_BUCKET,
            hypothetical_gain_loss=ordinary_total,
            allocated_adjustment=_sum(i.allocated_adjustment for i in ordinary_items),
            total_fmv=ordinary_fmv_total,
            total_basis_limit=_sum(max(i.basis_component, ZERO) for i in ordinary_items),
        ),
        Sec743bClassAllocation(
            bucket=CAPITAL_BUCKET,
            hypothetical_gain_loss=capital_total,
            allocated_adjustment=_sum(i.allocated_adjustment for i in capital_items),
            total_fmv=capital_fmv_total,
            total_basis_limit=total_capital_basis_limit,
        ),
    ]

    return class_allocs, items



def _apply_capital_basis_floor(capital_items: list[Sec743bItemResult]) -> None:
    """Apply §1.755-1(b)(3)(iii)(B) style floor / overflow within capital items."""
    overflow = ZERO
    for item in capital_items:
        if item.allocated_adjustment < ZERO and abs(item.allocated_adjustment) > item.basis_component:
            overflow += abs(item.allocated_adjustment) - item.basis_component
            item.allocated_adjustment = -item.basis_component

    while overflow > ZERO:
        remaining_basis = _sum(
            item.basis_component + item.allocated_adjustment
            for item in capital_items
            if (item.basis_component + item.allocated_adjustment) > ZERO
        )
        if remaining_basis <= ZERO:
            break

        moved = ZERO
        for item in capital_items:
            available = item.basis_component + item.allocated_adjustment
            if available <= ZERO:
                continue
            piece = overflow * (available / remaining_basis)
            piece = min(piece, available)
            item.allocated_adjustment -= piece
            moved += piece
        if moved <= ZERO:
            break
        overflow -= moved


# ---------------------------------------------------------------------------
# Bridge to Section 6 buyer D&A
# ---------------------------------------------------------------------------


def _build_buyer_specific_allocation(
    item_results: list[Sec743bItemResult],
    original_assets: list[AssetDetail],
) -> AllocationResult:
    """
    Build an AllocationResult bridge where allocated_basis is the buyer-specific
    §743(b) adjustment amount for each actual asset.

    Downstream Section 6 can reuse compute_buyer_da() on this incremental basis.
    """
    by_description: dict[str, AssetDetail] = {a.description: a for a in original_assets}
    detail_map: dict[str, AssetAllocationDetail] = {}

    warnings: list[str] = []

    for item in item_results:
        base_asset = by_description.get(item.source_description)
        if base_asset is None:
            warnings.append(f"No source asset found for item '{item.source_description}'.")
            continue

        key = item.source_description
        if key not in detail_map:
            detail_map[key] = AssetAllocationDetail(
                description=base_asset.description,
                asset_class=base_asset.asset_class,
                fmv=base_asset.fmv,
                prior_basis=base_asset.tax_basis,
                allocated_basis=ZERO,
                step_up=ZERO,
                depreciation_taken=base_asset.depreciation_taken,
                macrs_class=base_asset.macrs_class,
                depreciation_method=base_asset.depreciation_method,
            )

        detail_map[key].allocated_basis += item.allocated_adjustment
        detail_map[key].step_up = detail_map[key].allocated_basis

    asset_details = list(detail_map.values())

    class_groups: dict[str, list[AssetAllocationDetail]] = {}
    for detail in asset_details:
        class_groups.setdefault(detail.asset_class, []).append(detail)

    class_allocations: list[ClassAllocation] = []
    for cls, details in sorted(class_groups.items()):
        allocated = _sum(d.allocated_basis for d in details)
        class_allocations.append(
            ClassAllocation(
                asset_class=cls,
                total_fmv=_sum(d.fmv for d in details),
                allocated_amount=allocated,
                step_up=allocated,
                total_basis=_sum(d.prior_basis for d in details),
                is_pro_rata=False,
                assets=details,
            )
        )

    return AllocationResult(
        total_consideration=_sum(d.allocated_basis for d in asset_details),
        class_allocations=class_allocations,
        asset_details=asset_details,
        is_bargain_purchase=False,
        residual_to_goodwill=ZERO,
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# Local utilities
# ---------------------------------------------------------------------------


def _sum(values) -> Decimal:
    total = ZERO
    for v in values:
        total += v
    return total
