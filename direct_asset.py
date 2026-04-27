"""
Computation Orchestrator — End-to-end pipeline.

Takes a TaxInput, runs the full chain:
  1. Route (Section 1)
  2. Compute (Section 4 — regime-specific)
  3. Buyer D&A projection (Section 6)
  4. Seller tax cost (Section 7)
  5. Package results

This is the single entry point that downstream output generators call.

Build 2 additions: §331 liquidation, partnership no §754, CTB conversion,
§751 hot assets, mandatory §743(d). Partnership subsections 4.5C-4.5E
are helper modules (called from within other computations, not dispatched directly).
"""
from dataclasses import dataclass, field
from decimal import Decimal

from app.shared.decimal_utils import ZERO
from app.shared.enums import RuleID, StepUpResult
from app.shared.models import TaxInput, RoutingResult
from app.routing.engine import route
from app.engine.section4.direct_asset import compute_direct_asset, DirectAssetResult
from app.engine.section4.sec338g import compute_338g, Sec338gResult
from app.engine.section4.sec338h10 import compute_338h10, Sec338h10Result
from app.engine.section4.sec336e import compute_336e, Sec336eResult
from app.engine.section4.disregarded_entity import compute_disregarded_entity, DisregardedEntityResult
from app.engine.section4.stock_no_election import compute_stock_no_election, StockNoElectionResult
from app.engine.section4.section331_liq import compute_331_liquidation, Sec331Result
from app.engine.section4.partnership_no754 import compute_partnership_no_election, PartnershipNoElectResult
from app.engine.section4.ctb_conversion import compute_ctb_conversion, CTBResult
from app.engine.section4.sec751_hot_assets import compute_751_hot_assets, Sec751Result
from app.engine.section4.mandatory_743d import compute_mandatory_743d, MandatoryAdjResult
from app.engine.section4.sec743b_adjustment import compute_sec743b_adjustment, Sec743bResult
from app.engine.buyer_recovery.depreciation import compute_buyer_da, BuyerDAResult
from app.engine.seller_tax.seller_cost import compute_seller_tax, SellerTaxResult


@dataclass
class EngineResult:
    """Complete computation output — all layers."""
    # Layer 1: Routing
    routing: RoutingResult | None = None

    # Layer 2: Section 4 computation (one of these will be populated)
    # Build 1 paths
    direct_asset: DirectAssetResult | None = None
    sec338g: Sec338gResult | None = None
    sec338h10: Sec338h10Result | None = None
    sec336e: Sec336eResult | None = None
    disregarded_entity: DisregardedEntityResult | None = None
    stock_no_election: StockNoElectionResult | None = None
    # Build 2 paths
    sec331_liq: Sec331Result | None = None
    partnership_no_elect: PartnershipNoElectResult | None = None
    ctb: CTBResult | None = None
    sec751: Sec751Result | None = None
    mandatory_743d: MandatoryAdjResult | None = None
    # Package 14 path
    sec743b: Sec743bResult | None = None

    # Layer 3: Buyer D&A (Section 6)
    buyer_da: BuyerDAResult | None = None

    # Layer 4: Seller tax cost (Section 7)
    seller_tax: SellerTaxResult | None = None

    # Metadata
    computed: bool = False
    computation_skipped_reason: str = ""
    warnings: list[str] = field(default_factory=list)

    # Package 15 — pre-run sufficiency manifest (additive, not populated by
    # run_engine itself). Callers that ran check_sufficiency() may attach the
    # manifest's ManifestDefault list here so downstream outputs (Package 16)
    # can render an "Assumptions Used" section without re-running sufficiency.
    # Typed as list[object] to keep orchestrator.py free of planning-layer
    # imports; the concrete type is app.planning.sufficiency_report.ManifestDefault.
    named_defaults_used: list = field(default_factory=list)


# Map rule IDs to computation functions
COMPUTATION_DISPATCH = {
    # Build 1
    RuleID.R_1060_1: "direct_asset",
    RuleID.R_338G_1: "sec338g",
    RuleID.R_338H10_1: "sec338h10",
    RuleID.R_336E_1: "sec336e",
    RuleID.R_DE_1: "disregarded_entity",
    RuleID.R_STOCK_NOELECT: "stock_no_election",
    # Build 2
    RuleID.R_331_LIQ: "sec331_liq",
    RuleID.R_PSHIP_NOELECT: "partnership_no_elect",
    RuleID.R_CTB_1: "ctb",
    RuleID.R_751_HOT_ASSETS: "sec751",
    RuleID.R_743B_MANDATORY: "mandatory_743d",
    # Package 14
    RuleID.R_743B_ADJUSTMENT: "sec743b",
}

# Rule IDs that remain route-and-flag only (no computation module)
ROUTE_ONLY = {
    RuleID.R_TIERED_743B,
    RuleID.R_PSHIP_MERGER_708,
    RuleID.R_332_1,
    RuleID.R_NONSTEPUP_1,
}


def run_engine(tax_input: TaxInput) -> EngineResult:
    """
    Main entry point. Runs the full computation pipeline.

    Returns EngineResult with routing, computation, D&A, and seller tax.
    """
    result = EngineResult()

    # Layer 1: Route
    result.routing = route(tax_input)
    rule_id = result.routing.rule_id

    # Layer 2: Compute (Section 4)
    if rule_id in ROUTE_ONLY:
        result.computed = False
        result.computation_skipped_reason = (
            f"Route-and-flag only. Rule: {rule_id.value}. "
            f"Reason: {'; '.join(result.routing.review_required_reasons)}"
        )
        result.warnings.append(result.computation_skipped_reason)
        return result

    dispatch = COMPUTATION_DISPATCH.get(rule_id)
    if not dispatch:
        result.computed = False
        result.computation_skipped_reason = f"No computation module for rule {rule_id.value}"
        result.warnings.append(result.computation_skipped_reason)
        return result

    # Run the appropriate Section 4 computation
    allocation_result = None

    # --- Build 1 paths ---
    if dispatch == "direct_asset":
        comp = compute_direct_asset(tax_input)
        result.direct_asset = comp
        allocation_result = comp.allocation
        result.warnings.extend(comp.warnings)

    elif dispatch == "sec338g":
        comp = compute_338g(tax_input)
        result.sec338g = comp
        allocation_result = comp.agub_allocation
        result.warnings.extend(comp.warnings)

    elif dispatch == "sec338h10":
        comp = compute_338h10(tax_input)
        result.sec338h10 = comp
        allocation_result = comp.agub_allocation
        result.warnings.extend(comp.warnings)

    elif dispatch == "sec336e":
        comp = compute_336e(tax_input)
        result.sec336e = comp
        allocation_result = comp.agub_allocation
        result.warnings.extend(comp.warnings)

    elif dispatch == "disregarded_entity":
        comp = compute_disregarded_entity(tax_input)
        result.disregarded_entity = comp
        if comp.branch == "branch_a_full":
            allocation_result = comp.full_sale_allocation
        elif comp.branch == "branch_b_partial":
            allocation_result = comp.sold_fraction_allocation
        result.warnings.extend(comp.warnings)

    elif dispatch == "stock_no_election":
        comp = compute_stock_no_election(tax_input)
        result.stock_no_election = comp
        result.warnings.extend(comp.warnings)

    # --- Build 2 paths ---
    elif dispatch == "sec331_liq":
        comp = compute_331_liquidation(tax_input)
        result.sec331_liq = comp
        allocation_result = comp.allocation  # §334(a) FMV basis, allocated per §1060
        result.warnings.extend(comp.warnings)

    elif dispatch == "partnership_no_elect":
        comp = compute_partnership_no_election(tax_input)
        result.partnership_no_elect = comp
        # No allocation — no inside step-up
        result.warnings.extend(comp.warnings)
        # If mandatory §743(d) triggered, run that computation too
        if comp.mandatory_adjustment_triggered:
            mandatory = compute_mandatory_743d(tax_input)
            result.mandatory_743d = mandatory
            result.warnings.extend(mandatory.warnings)

    elif dispatch == "ctb":
        comp = compute_ctb_conversion(tax_input)
        result.ctb = comp
        # CTB corp→DRE (non-corp) delegates to §331 and has an allocation
        if comp.sec331_result and comp.sec331_result.allocation:
            allocation_result = comp.sec331_result.allocation
        result.warnings.extend(comp.warnings)

    elif dispatch == "sec751":
        # §751 is typically called within a partnership context;
        # when dispatched directly, compute with total gain from inputs
        seller_gain = tax_input.purchase_price - (tax_input.partnership_inside_basis_share or ZERO)
        comp = compute_751_hot_assets(tax_input, seller_total_gain=seller_gain)
        result.sec751 = comp
        result.warnings.extend(comp.warnings)

    elif dispatch == "mandatory_743d":
        comp = compute_mandatory_743d(tax_input)
        result.mandatory_743d = comp
        result.warnings.extend(comp.warnings)

    # --- Package 14 path ---
    elif dispatch == "sec743b":
        comp = compute_sec743b_adjustment(tax_input)
        result.sec743b = comp
        if not comp.review_required:
            allocation_result = comp.buyer_specific_allocation
        else:
            allocation_result = None
            # Planning scenario runner gates on result.computed; forcing it
            # False here ensures review_required returns are skipped honestly
            # rather than extracted as if they produced valid KPIs.
            result.computed = False
            result.computation_skipped_reason = (
                "Section 4.5 review_required: exact §743(b) computation "
                "not available from current facts."
            )
        result.warnings.extend(comp.warnings)

    # result.computed defaults to False on EngineResult; each dispatch branch
    # that successfully produces tax math promotes it to True here. Branches
    # that set it False explicitly (e.g., sec743b review_required) keep that
    # signal — we only flip to True if the dispatch did not already decide.
    if not result.computation_skipped_reason:
        result.computed = True

    # Layer 3: Buyer D&A projection (Section 6)
    # Only compute if we have an allocation (step-up that creates depreciable basis)
    if allocation_result and result.routing.step_up_result in (
        StepUpResult.FULL_INSIDE, StepUpResult.BUYER_SPECIFIC,
        StepUpResult.DEPENDS, StepUpResult.SPLIT_BASIS,
    ):
        try:
            result.buyer_da = compute_buyer_da(tax_input, allocation_result)
        except Exception as e:
            result.warnings.append(f"Buyer D&A computation error: {e}")

    # Layer 4: Seller tax cost (Section 7)
    try:
        result.seller_tax = compute_seller_tax(tax_input, result)
    except Exception as e:
        result.warnings.append(f"Seller tax computation error: {e}")

    return result
