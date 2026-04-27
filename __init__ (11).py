"""
Scenario runner — Build 3 Package 10.

Given a TaxInput and the Package 9 PlanningEligibilityResult for that
input, run the existing Section 4 engine (via run_engine) once per
AVAILABLE route and build a PlanningComparison populated with KPIs
for each executed scenario.

Scope (Build 3):
  - Executes AVAILABLE routes only. CONDITIONAL routes are surfaced via
    eligibility.gating_facts_needed but NOT executed — that behavior
    belongs to Build 4's assumption engine (decision log §11.12).
  - Runs Layer 1 + Layer 3 consistency validation on the input. ERROR
    issues cause relevant scenarios to be skipped; WARN issues are
    attached to every executed scenario.
  - Computes KPIs from the engine's result objects using a single
    extraction function — no new tax logic, no new rates.
  - Handles per-scenario exceptions: one failure does not abort the
    comparison; the failed scenario is marked executed=False with
    skip_reason, other scenarios continue.
  - Computes rankings (by buyer_npv, by seller_proceeds) over executed
    scenarios only.

Anti-drift guarantees:
  - No tax arithmetic in this module. All numbers flow from EngineResult.
  - No new rate constants.
  - Input TaxInput is NEVER mutated; each scenario uses dataclasses.replace
    to build a fresh copy with the election field set.

Forward-looking placeholders (all empty in Build 3):
  - ScenarioComparison.assumptions_applied — populated by Build 4's
    assumption engine once it exists.
"""
from dataclasses import replace
from decimal import Decimal
from typing import Optional

from app.shared.decimal_utils import ZERO
from app.shared.enums import RuleID, ElectionType, SellerType, EntityType, TransactionForm
from app.shared.models import TaxInput
from app.engine.orchestrator import run_engine, EngineResult
from app.planning.models import (
    RouteAvailability, PlanningEligibilityResult,
    ScenarioComparison, PlanningComparison,
    AvailabilityStatus,
)
from app.planning.consistency import (
    validate_consistency, has_errors, issues_as_warnings,
    ConsistencyIssue, ConsistencyIssueSeverity,
)


STEP_UP_MISSING_WARNING = "Step-up amount unavailable from current engine result; defaulted to zero."
SELLER_KPI_MISSING_WARNING = (
    "Seller-side KPIs unavailable from current engine result; "
    "excluded from seller-proceeds ranking."
)


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def run_scenarios(
    ti: TaxInput,
    eligibility: PlanningEligibilityResult,
    deal_id: Optional[str] = None,
    run_id: Optional[str] = None,
) -> PlanningComparison:
    """
    Execute all AVAILABLE routes from eligibility and return a populated
    PlanningComparison.

    The caller is expected to have already run classify_eligibility(ti)
    and be passing the result in here. Not re-running eligibility allows
    the caller to inspect/modify the eligibility result (e.g., for
    testing) before execution.

    If eligibility.in_scope is False (e.g., asset sale, partnership
    interest sale), returns an empty PlanningComparison with the
    eligibility block preserved — callers can inspect scope_note.
    """
    comparison = PlanningComparison(
        eligibility=eligibility,
        deal_id=deal_id,
        run_id=run_id,
    )

    # Short-circuit for out-of-scope forms — no scenarios to run
    if not eligibility.in_scope:
        return comparison

    # Layer 1 + Layer 3 validation runs ONCE, up front — same TaxInput
    # drives every scenario, so consistency findings are shared.
    #
    # IMPORTANT (planning-mode design, decision log §11.12):
    # We normalize election_made to NONE before validating because this
    # runner replaces election_made per-scenario via dataclasses.replace.
    # Validating the caller's incoming election_made would incorrectly
    # treat it as authoritative and could block all scenarios when the
    # user arrives in planning mode with a stale or arbitrary election
    # field set (e.g., SEC_754 on a stock deal carried over from a prior
    # run). Planning mode iterates across eligible routes regardless of
    # the input's current election selection.
    validation_input = replace(ti, election_made=ElectionType.NONE)
    consistency = validate_consistency(validation_input)
    comparison.consistency_issues = consistency

    warnings_to_attach = issues_as_warnings(consistency)
    blocking = has_errors(consistency)

    # Package 14 additive branch: partnership-interest-sale planning routes.
    # Keep stock-deal / other existing Build 3 behavior untouched.
    if ti.transaction_form == TransactionForm.PARTNERSHIP_INTEREST_SALE:
        for route in eligibility.available:
            scenario = _run_single_partnership_scenario(
                ti, route,
                consistency_blocks_run=blocking,
                consistency_warnings=warnings_to_attach,
                consistency_issues=consistency,
            )
            comparison.scenarios.append(scenario)
        _populate_rankings(comparison)
        return comparison

    # Execute each AVAILABLE route
    for route in eligibility.available:
        scenario = _run_single_scenario(
            ti, route,
            consistency_blocks_run=blocking,
            consistency_warnings=warnings_to_attach,
            consistency_issues=consistency,
        )
        comparison.scenarios.append(scenario)

    # Compute rankings over executed scenarios
    _populate_rankings(comparison)

    return comparison


# ---------------------------------------------------------------------------
# Per-scenario execution
# ---------------------------------------------------------------------------

def _run_single_scenario(
    ti: TaxInput,
    route: RouteAvailability,
    consistency_blocks_run: bool,
    consistency_warnings: list[str],
    consistency_issues: list[ConsistencyIssue],
) -> ScenarioComparison:
    """
    Build a ScenarioComparison for a single AVAILABLE route.

    If any ERROR-severity consistency issue applies to this route, the
    scenario is marked executed=False and KPIs stay at zero. Otherwise the
    engine runs; WARN-severity issues are copied to the scenario's
    warnings list.

    Per-scenario engine exceptions are caught: the scenario is marked
    executed=False with the exception message as skip_reason. This
    prevents one bad route from aborting the whole comparison.
    """
    scenario = ScenarioComparison(
        rule_id=route.rule_id,
        election_type=route.election_type,
        display_name=route.display_name,
    )

    # ERROR-severity consistency issues block execution for scenarios
    # whose fields are affected by the error. For Build 3 we take the
    # simple approach: ANY ERROR blocks ALL scenarios. Rationale: the
    # errors are mostly cross-field incompatibilities (wrong election on
    # wrong entity, bad percentages) that break the entire run, not
    # just one route. Per-route error-scoping could be added later but
    # adds complexity for little gain at this stage.
    if consistency_blocks_run:
        error_rules = [
            f"[{i.rule_name}] {i.message}"
            for i in consistency_issues
            if i.severity == ConsistencyIssueSeverity.ERROR
        ]
        scenario.executed = False
        scenario.skip_reason = (
            "Input consistency errors prevented execution: "
            + "; ".join(error_rules)
        )
        return scenario

    # Attach consistency warnings to every scenario. These are deal-level
    # warnings (gain ratio, deal-size sanity, etc.), not route-specific.
    scenario.warnings.extend(consistency_warnings)

    # Build a fresh TaxInput with this scenario's election. Use replace()
    # to guarantee the caller's original input is untouched.
    scenario_input = replace(ti, election_made=route.election_type)

    # Run the engine. Catch any exception so one bad scenario doesn't
    # tank the whole comparison.
    try:
        engine_result = run_engine(scenario_input)
    except Exception as e:
        scenario.executed = False
        scenario.skip_reason = f"Engine exception: {type(e).__name__}: {e}"
        return scenario

    scenario.engine_result_ref = engine_result

    # Extract KPIs from the populated EngineResult
    _extract_kpis(scenario, engine_result, scenario_input)

    # Post-execution sanity: detect known engine-signaled data-insufficiency
    # cases where the engine ran but the result is structurally unreliable.
    # Right now the only such case is §336(e) with unpopulated RDS holder
    # data (see Build 1 close-out: RDS holder warning was added to sec336e.py
    # exactly because computing AGUB without it produces a degenerate
    # low-AGUB / negative-gain result that would mislead if displayed).
    # Rather than clamping, we surface the gap honestly: skip with a clear
    # reason so the planning comparison doesn't show a nonsensical number.
    if _engine_result_is_structurally_unreliable(scenario, engine_result):
        scenario.executed = False
        scenario.skip_reason = (
            "Engine produced a structurally unreliable result for this route "
            "(likely missing required per-holder data). See warnings for details. "
            "Supply the flagged fields and re-run to include this route in the "
            "comparison."
        )
        # Zero the KPIs — the numbers we extracted are not trustworthy
        scenario.buyer_npv_tax_shield = ZERO
        scenario.step_up_amount = ZERO
        scenario.total_tax_leakage = ZERO
        scenario.seller_after_tax_proceeds = ZERO
        return scenario

    # Propagate review_required + warnings from the engine
    if engine_result.routing:
        scenario.review_required_reasons.extend(
            engine_result.routing.review_required_reasons
        )
        if engine_result.routing.review_required:
            scenario.review_required_count += 1
    scenario.review_required_count += sum(
        1 for _ in scenario.review_required_reasons
    )
    # Deduplicate
    scenario.review_required_reasons = list(dict.fromkeys(
        scenario.review_required_reasons
    ))
    scenario.review_required_count = len(scenario.review_required_reasons)

    # Propagate engine-level warnings
    scenario.warnings.extend(engine_result.warnings or [])
    # Deduplicate warnings while preserving order
    seen: set[str] = set()
    deduped_warnings: list[str] = []
    for w in scenario.warnings:
        if w not in seen:
            deduped_warnings.append(w)
            seen.add(w)
    scenario.warnings = deduped_warnings

    return scenario


# ---------------------------------------------------------------------------
# KPI extraction — the four KPIs from decision log design + step-up amount
# ---------------------------------------------------------------------------

def _extract_kpis(
    scenario: ScenarioComparison,
    engine_result: EngineResult,
    scenario_input: TaxInput,
) -> None:
    """
    Populate the four primary KPIs from the engine result. All values
    flow from the engine — no computation here beyond additions of
    already-computed amounts from the result objects.

    KPIs:
      buyer_npv_tax_shield  = engine_result.buyer_da.npv_tax_shield
                              (zero if buyer_da is None — e.g., plain stock)
      step_up_amount        = rule-specific extraction from the computation
                              result (AGUB - target basis for §338/§336(e);
                              TC - basis for direct asset; zero for plain stock)
      seller_after_tax_proceeds = purchase_price - total_seller_tax
                                  - transaction_costs_seller
      total_tax_leakage     = engine_result.seller_tax.total_seller_tax
                              with a warning attached for §338(g) because
                              that field captures ONLY target-level tax for
                              §338(g) per seller_cost.py line 81; the seller
                              stock-level leg is not included.
    """
    # Buyer NPV tax shield
    if engine_result.buyer_da is not None:
        scenario.buyer_npv_tax_shield = engine_result.buyer_da.npv_tax_shield
    # else: zero (no step-up → no tax shield — e.g., plain stock sale)

    # Step-up amount (rule-specific). Pre-deal basis comes from the
    # scenario's TaxInput — not duplicated on EngineResult objects.
    pre_deal_basis = scenario_input.target_aggregate_tax_basis or ZERO
    scenario.step_up_amount = _extract_step_up_amount(engine_result, pre_deal_basis)

    # Seller tax figures
    seller_tax = engine_result.seller_tax
    if seller_tax is not None:
        scenario.total_tax_leakage = seller_tax.total_seller_tax

        # Known engine behavior: §338(g) total_seller_tax captures only the
        # target-level deemed-sale tax. The seller's stock-level gain tax is
        # not included. Attach a warning AND mark the seller-side KPIs as
        # incomplete so downstream consumers (rankings, output renderers)
        # can exclude or flag this scenario on seller-side comparisons.
        # See seller_cost.py §338(g) branch.
        if scenario.rule_id == RuleID.R_338G_1:
            scenario.seller_side_kpis_complete = False
            scenario.warnings.append(
                "§338(g) total_tax_leakage = target-level deemed-sale tax only. "
                "Seller stock-level gain tax is NOT included in this figure "
                "(requires seller stock basis input — see Section 7). "
                "True leakage exceeds the displayed number. This scenario "
                "is EXCLUDED from seller-side rankings; buyer-side KPIs "
                "(NPV shield, step-up amount) are complete and ranked."
            )
    # else: seller_tax is None — leave total_tax_leakage at zero

    # Seller after-tax proceeds
    scenario.seller_after_tax_proceeds = (
        scenario_input.purchase_price
        - scenario.total_tax_leakage
        - (scenario_input.transaction_costs_seller or ZERO)
    )


def _extract_step_up_amount(
    engine_result: EngineResult,
    pre_deal_basis: Decimal,
) -> Decimal:
    """
    Pull the step-up amount from whichever computation result is populated.

    Step-up = new_basis - old_basis. `pre_deal_basis` is the target's
    aggregate tax basis BEFORE the transaction (from the scenario input's
    target_aggregate_tax_basis). For §338-style routes this is
    AGUB - pre_deal_basis. For direct asset path it's
    total_consideration - pre_deal_basis. For plain stock sale and
    no-step-up paths, step-up is zero by definition.

    NOTE on field paths: the three §338-style result types are asymmetric
    in where AGUB lives.
      - Sec338gResult.agub_result.agub     (nested)
      - Sec338h10Result.agub_result.agub   (nested)
      - Sec336eResult.agub                 (flat — exposed at top level)
    The extraction handles each path explicitly rather than using generic
    getattr, because silent failure here would produce zero step-up on
    paths that genuinely have a step-up — misleading.
    """
    # §338(g)
    if engine_result.sec338g is not None:
        return engine_result.sec338g.agub_result.agub - pre_deal_basis

    # §338(h)(10)
    if engine_result.sec338h10 is not None:
        return engine_result.sec338h10.agub_result.agub - pre_deal_basis

    # §336(e) — agub is top-level on this result
    if engine_result.sec336e is not None:
        return engine_result.sec336e.agub - pre_deal_basis

    # Direct asset — total consideration becomes new basis
    if engine_result.direct_asset is not None:
        return engine_result.direct_asset.total_consideration - pre_deal_basis

    # DE path — branch A full sale behaves like direct asset; branch B is
    # split basis. Either way, step-up is the incremental allocated basis.
    if engine_result.disregarded_entity is not None:
        de = engine_result.disregarded_entity
        if de.branch == "branch_a_full" and de.full_sale_allocation is not None:
            return _allocation_total(de.full_sale_allocation) - pre_deal_basis
        # Branch B — split basis; step-up is only the sold fraction
        if de.branch == "branch_b_partial" and de.sold_fraction_allocation is not None:
            return _allocation_total(de.sold_fraction_allocation)

    # §331 liquidation — target was stepped up at §334(a) FMV
    if engine_result.sec331_liq is not None:
        if engine_result.sec331_liq.allocation is not None:
            return _allocation_total(engine_result.sec331_liq.allocation)

    # Plain stock, partnership no-election, route-only: no step-up
    return ZERO


def _allocation_total(allocation: object) -> Decimal:
    """
    Sum the total consideration from an AllocationResult.

    Handles four possible shapes in order of preference:
      1. `total_consideration` top-level attribute (the actually-populated
         field on AllocationResult produced by allocate_residual)
      2. `total_allocated` attribute (speculative — kept for forward compat)
      3. `allocation_by_class` dict (speculative — kept for forward compat)
      4. `class_allocations` list of ClassAllocation (the actual engine
         shape; sum `allocated_amount` from each)

    FIX HISTORY (April 18, 2026): This function previously had a silent-
    failure bug. It looked for `total_allocated` (never populated in the
    engine) and a dict-shaped `allocation_by_class` (also never populated),
    then fell through to a generator over `class_allocations` that tried
    to sum the ClassAllocation dataclass instances themselves (rather than
    their `allocated_amount` fields), which raised TypeError caught by a
    bare except, silently returning ZERO. The defect affected planning-
    mode step-up extraction for DE branch A/B and §331 liquidation paths.
    Fixed by replacing with the same robust logic that the Package 13
    sensitivity subsystem developed to route around this defect. See
    decision log §13.1 for the full discovery + fix narrative.
    """
    # Try the cleanest answer first: top-level total_consideration
    top = getattr(allocation, "total_consideration", None)
    if isinstance(top, Decimal) and top > ZERO:
        return top

    # Speculative forward-compat paths
    total = getattr(allocation, "total_allocated", None)
    if isinstance(total, Decimal):
        return total

    by_class_dict = getattr(allocation, "allocation_by_class", None)
    if isinstance(by_class_dict, dict):
        try:
            return sum(by_class_dict.values(), start=ZERO)
        except Exception:
            pass

    # The actual engine shape — list of ClassAllocation with allocated_amount
    class_allocations = getattr(allocation, "class_allocations", None)
    if class_allocations:
        try:
            return sum(
                (getattr(ca, "allocated_amount", ZERO) or ZERO for ca in class_allocations),
                start=ZERO,
            )
        except Exception:
            pass

    return ZERO


# ---------------------------------------------------------------------------
# Data-insufficiency detection
# ---------------------------------------------------------------------------

def _engine_result_is_structurally_unreliable(
    scenario: ScenarioComparison,
    engine_result: EngineResult,
) -> bool:
    """
    Detect cases where the engine produced numbers but the result is
    structurally unreliable due to missing required facts.

    This is narrowly scoped to KNOWN engine-signaled conditions — not a
    general sanity filter. The only case currently covered is §336(e)
    with no recently_disposed_stock_holders populated: the engine emits
    a specific warning and computes a degenerate low-AGUB / negative-gain
    result that should not be displayed as a KPI.

    Returns True if the scenario should be marked executed=False.
    """
    # §336(e) + RDS-holder-data missing warning + negative leakage is the
    # signature of the known issue. All three conditions must match before
    # we downgrade — otherwise a legitimate low-leakage §336(e) computation
    # (e.g., when the gain was genuinely small) would be hidden.
    if scenario.rule_id == RuleID.R_336E_1:
        has_rds_warning = any(
            "recently_disposed_stock_holders" in (w or "")
            or "RDS holder" in (w or "")
            for w in (engine_result.warnings or [])
        )
        has_negative_leakage = scenario.total_tax_leakage < ZERO
        if has_rds_warning and has_negative_leakage:
            return True

    return False


# ---------------------------------------------------------------------------
# Rankings
# ---------------------------------------------------------------------------

def _populate_rankings(comparison: PlanningComparison) -> None:
    """
    Populate ranking_by_buyer_npv and ranking_by_seller_proceeds.

    Rankings are lists of indexes into comparison.scenarios, ordered by
    the corresponding KPI descending. Only executed scenarios are
    included — skipped ones are omitted from both rankings (they have
    zero KPIs and would otherwise cluster artificially).

    Seller-side ranking additionally excludes scenarios where
    seller_side_kpis_complete is False (currently §338(g), whose engine
    leakage figure omits the seller stock-level leg). Buyer-side ranking
    is unaffected — buyer NPV / step-up are complete for §338(g).
    """
    executed_indexes = [
        i for i, s in enumerate(comparison.scenarios) if s.executed
    ]

    # Rank by buyer NPV descending; ties broken by seller_after_tax_proceeds.
    # Buyer-side KPIs are always complete for executed scenarios.
    comparison.ranking_by_buyer_npv = sorted(
        executed_indexes,
        key=lambda i: (
            -comparison.scenarios[i].buyer_npv_tax_shield,
            -comparison.scenarios[i].seller_after_tax_proceeds,
        ),
    )

    # Rank by seller proceeds descending; ties broken by buyer NPV.
    # Exclude scenarios with incomplete seller-side KPIs (e.g., §338(g))
    # to prevent misleading high ranks from understated tax leakage.
    seller_rankable = [
        i for i in executed_indexes
        if comparison.scenarios[i].seller_side_kpis_complete
    ]
    comparison.ranking_by_seller_proceeds = sorted(
        seller_rankable,
        key=lambda i: (
            -comparison.scenarios[i].seller_after_tax_proceeds,
            -comparison.scenarios[i].buyer_npv_tax_shield,
        ),
    )


# ---------------------------------------------------------------------------
# Package 14 — partnership per-scenario execution (additive review copy)
# ---------------------------------------------------------------------------

def _run_single_partnership_scenario(
    ti: TaxInput,
    route: RouteAvailability,
    consistency_blocks_run: bool,
    consistency_warnings: list[str],
    consistency_issues: list[ConsistencyIssue],
) -> ScenarioComparison:
    """Execute one AVAILABLE partnership route without altering stock-deal behavior."""
    scenario = ScenarioComparison(
        rule_id=route.rule_id,
        election_type=route.election_type,
        display_name=route.display_name,
    )

    if consistency_blocks_run:
        error_rules = [
            f"[{i.rule_name}] {i.message}"
            for i in consistency_issues
            if i.severity == ConsistencyIssueSeverity.ERROR
        ]
        scenario.executed = False
        scenario.skip_reason = (
            "Input consistency errors prevented execution: "
            + "; ".join(error_rules)
        )
        return scenario

    scenario.warnings.extend(consistency_warnings)

    scenario_input = replace(ti, election_made=route.election_type)
    try:
        engine_result = run_engine(scenario_input)
    except Exception as e:
        scenario.executed = False
        scenario.skip_reason = f"Engine exception: {type(e).__name__}: {e}"
        return scenario

    scenario.engine_result_ref = engine_result
    scenario.warnings.extend(getattr(engine_result, "warnings", []) or [])

    actual_rule = engine_result.routing.rule_id if getattr(engine_result, "routing", None) else None
    if actual_rule is not None and actual_rule != route.rule_id:
        scenario.executed = False
        scenario.skip_reason = (
            f"Route mismatch: planning requested {route.rule_id.value}, "
            f"engine returned {actual_rule.value}."
        )
        return scenario

    if not getattr(engine_result, "computed", False):
        scenario.executed = False
        scenario.skip_reason = (
            getattr(engine_result, "computation_skipped_reason", "")
            or "Engine returned computed=False."
        )
        return scenario

    _extract_partnership_kpis(scenario, engine_result, scenario_input)

    routing = getattr(engine_result, "routing", None)
    if routing is not None:
        scenario.review_required_reasons.extend(
            getattr(routing, "review_required_reasons", None) or []
        )

    scenario.review_required_reasons = list(dict.fromkeys(scenario.review_required_reasons))
    scenario.review_required_count = len(scenario.review_required_reasons)

    seen: set[str] = set()
    deduped_warnings: list[str] = []
    for w in scenario.warnings:
        if w not in seen:
            deduped_warnings.append(w)
            seen.add(w)
    scenario.warnings = deduped_warnings

    return scenario


def _extract_partnership_kpis(
    scenario: ScenarioComparison,
    engine_result: EngineResult,
    scenario_input: TaxInput,
) -> None:
    if getattr(engine_result, "buyer_da", None) is not None:
        scenario.buyer_npv_tax_shield = engine_result.buyer_da.npv_tax_shield

    step_up, step_down = _extract_partnership_step_metrics(engine_result, scenario)
    scenario.step_up_amount = step_up
    scenario.step_down_amount = step_down

    seller_tax = getattr(engine_result, "seller_tax", None)
    if seller_tax is not None:
        scenario.total_tax_leakage = seller_tax.total_seller_tax
        scenario.seller_after_tax_proceeds = (
            scenario_input.purchase_price
            - scenario.total_tax_leakage
            - (scenario_input.transaction_costs_seller or ZERO)
        )
    else:
        scenario.total_tax_leakage = ZERO
        scenario.seller_after_tax_proceeds = ZERO
        scenario.seller_side_kpis_complete = False
        scenario.warnings.append(SELLER_KPI_MISSING_WARNING)


def _extract_partnership_step_metrics(
    engine_result: EngineResult,
    scenario: ScenarioComparison,
) -> tuple[Decimal, Decimal]:
    if scenario.rule_id == RuleID.R_PSHIP_NOELECT:
        return ZERO, ZERO

    if scenario.rule_id == RuleID.R_743B_ADJUSTMENT:
        sec743b = getattr(engine_result, "sec743b", None)
        if sec743b is not None and hasattr(sec743b, "step_up_amount"):
            return getattr(sec743b, "step_up_amount", ZERO), getattr(sec743b, "step_down_amount", ZERO)
        scenario.warnings.append(STEP_UP_MISSING_WARNING)
        return ZERO, ZERO

    if scenario.rule_id == RuleID.R_743B_MANDATORY:
        mandatory = getattr(engine_result, "mandatory_743d", None)
        if mandatory is not None and hasattr(mandatory, "step_up_amount"):
            return getattr(mandatory, "step_up_amount", ZERO), getattr(mandatory, "step_down_amount", ZERO)
        scenario.warnings.append(STEP_UP_MISSING_WARNING)
        return ZERO, ZERO

    return ZERO, ZERO
