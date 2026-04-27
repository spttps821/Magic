"""
Planning mode data models.

Concretizes the CLAUDE.md §5.4 ScenarioOutput contract as typed dataclasses
consistent with the rest of app/shared/models.py.

Three layers:
  1. RouteAvailability     — eligibility classification for ONE route
  2. PlanningEligibilityResult — full classification across all routes for
                                 a given transaction form (Package 9 output)
  3. ScenarioComparison / PlanningComparison — output of Package 10 (scenario
                                 runner) and Package 11 (comparison renderer);
                                 defined here so the contract is visible in
                                 one place, but populated in later packages.

Package 9 implements layers 1 and 2. Layer 3 is defined but unused until
Package 10. This keeps the model surface stable across packages.

Anti-drift note: these models carry no tax formulas. All numeric fields are
populated from EngineResult objects built by the Section 4 engine modules.
"""
from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Optional

from app.shared.enums import RuleID, ElectionType, TransactionForm
from app.shared.decimal_utils import ZERO


# ---------------------------------------------------------------------------
# Eligibility classification (Package 9)
# ---------------------------------------------------------------------------

class AvailabilityStatus(str, Enum):
    """
    Three-way classification per CLAUDE.md §4 (Planning mode — eligibility-first).

    AVAILABLE: Every positive_condition in the Section 3 rule catalog is
      satisfied and no negative_condition fires.
    CONDITIONALLY_AVAILABLE: One or more gating facts are missing / null
      but if populated could make the route available (or unavailable).
      The route "could" qualify depending on facts not yet supplied.
    UNAVAILABLE: At least one negative_condition hard-fires, OR a required
      fact is present but fails the positive condition (e.g., buyer is a
      partnership for §338(g), seller refused consent for §338(h)(10)).
    """
    AVAILABLE = "available"
    CONDITIONALLY_AVAILABLE = "conditionally_available"
    UNAVAILABLE = "unavailable"


@dataclass
class RouteAvailability:
    """
    Eligibility classification for one Section 3 rule catalog entry.

    Drives the 'available' / 'conditionally_available' / 'unavailable' bucket
    display in planning-mode outputs.
    """
    rule_id: RuleID                            # canonical rule (e.g., R_338H10_1)
    election_type: ElectionType                # election required (NONE for plain stock)
    display_name: str                          # human-readable (e.g., "§338(h)(10)")
    status: AvailabilityStatus

    # Audit detail — these lists mirror the Section 3 rule catalog structure:
    #   positive_conditions_met: positive_conditions that evaluate True
    #   negative_conditions_fired: negative_conditions that evaluate True (blockers)
    #   missing_facts: required facts that are None / ambiguous
    positive_conditions_met: list[str] = field(default_factory=list)
    negative_conditions_fired: list[str] = field(default_factory=list)
    missing_facts: list[str] = field(default_factory=list)

    # Human-readable narrative, one line per reason. Used in memo/summary output.
    reasons: list[str] = field(default_factory=list)

    # Extraction / inference confidence for Build 4 (Yolo) integration.
    # Always 1.0 in Build 3 (interactive mode — facts are user-supplied).
    confidence: Decimal = Decimal("1.0")

    # When AvailabilityStatus.AVAILABLE but another rule_id strictly dominates
    # this one on KPI axes, set dominated_by. Populated by Package 11 (output
    # layer). Left None in Package 9 — eligibility does not imply dominance.
    dominated_by: Optional[RuleID] = None


@dataclass
class PlanningEligibilityResult:
    """
    Output of the Package 9 eligibility classifier.

    Separates routes into three buckets for downstream consumption.
    The union of (available + conditionally_available + unavailable) covers
    every route in-scope for the transaction form. Out-of-scope routes
    (e.g., partnership rules for a stock deal) are excluded entirely.
    """
    transaction_form: TransactionForm
    in_scope: bool                              # False if planning-mode scope
                                                # doesn't cover this form in Build 3

    # Three buckets — mutually exclusive, collectively exhaustive over in-scope routes.
    available: list[RouteAvailability] = field(default_factory=list)
    conditionally_available: list[RouteAvailability] = field(default_factory=list)
    unavailable: list[RouteAvailability] = field(default_factory=list)

    # Deduplicated union of all missing_facts across the three buckets.
    # Populating these would move one or more conditionally-available routes
    # to a determinate bucket. Surfaced in the comparison output so the user
    # knows which follow-up questions matter.
    gating_facts_needed: list[str] = field(default_factory=list)

    # Human-readable note when in_scope is False (e.g.,
    # "Planning mode in Build 3 covers stock deals only. Partnership interest
    #  planning is deferred to Build 3.5.").
    scope_note: Optional[str] = None

    def all_routes(self) -> list[RouteAvailability]:
        """Convenience: iterate all in-scope routes regardless of bucket."""
        return self.available + self.conditionally_available + self.unavailable


# ---------------------------------------------------------------------------
# Scenario comparison (Package 10 / Package 11 — defined here for contract stability)
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Applied assumption — forward-looking contract for Build 4 assumption engine
# (see decision log §11.12). Always empty in Build 3; populated by the
# assumption engine once it exists in Build 4.
# ---------------------------------------------------------------------------

class AssumptionSource(str, Enum):
    """
    Source of an applied assumption per decision log §11.4 (hierarchy resolution).

    Reserved for Build 4. Included now so ScenarioComparison's data shape
    doesn't change when the assumption engine ships.
    """
    USER_CONFIRMED = "user_confirmed"   # Explicitly supplied by user
    EXTRACTED = "extracted"             # Pulled from deal documents via Unicus
    INFERRED = "inferred"               # Engine reasoning from other facts
    DEFAULTED = "defaulted"             # Fallback default applied


@dataclass
class AppliedAssumption:
    """
    A single fact the engine had to assume to run a scenario.

    Reserved for Build 4's assumption engine. Build 3's scenario runner
    populates an empty list — all facts are user-supplied in Build 3.
    """
    field_name: str                     # Section 2 schema field name
    assumed_value: str                  # Stringified value (dataclass-friendly)
    source: AssumptionSource
    rationale: str                      # Why this value, citing evidence
    confidence: Decimal = Decimal("1.0")  # 1.0 for USER_CONFIRMED; lower otherwise
    source_refs: list[str] = field(default_factory=list)  # document refs, field names


# ---------------------------------------------------------------------------
# Consistency issue — Layer 1 + Layer 3 validation output (see §11.5)
# ---------------------------------------------------------------------------

class ConsistencyIssueSeverity(str, Enum):
    """
    Two-level severity for validation findings.

    ERROR blocks scenario execution — the scenario_runner will skip routes
      where an ERROR fires, because the underlying computation would produce
      garbage numbers.
    WARN does not block — scenarios run, but the warning is attached to
      every ScenarioComparison so the output surface can display it.
    """
    ERROR = "error"
    WARN = "warn"


@dataclass
class ConsistencyIssue:
    """
    A single validation finding produced by the consistency validator.

    Layer 1 (intra-source consistency) and Layer 3 (plausibility) issues use
    the same type. Layer 2 (cross-source reconciliation) is Build 4 territory
    and uses separate machinery.
    """
    severity: ConsistencyIssueSeverity
    rule_name: str                      # identifier like "purchase_price_vs_basis_ratio"
    message: str                        # human-readable finding
    fields_involved: list[str] = field(default_factory=list)  # Section 2 field names


@dataclass
class ScenarioComparison:
    """
    One row of the side-by-side comparison — populated by Package 10 after
    running the engine for a single available route.

    Fields align with the KPIs confirmed in the planning-mode design:
      - Buyer NPV of tax shield from step-up
      - Seller after-tax proceeds (= purchase_price - total_seller_tax
                                     - transaction_costs_seller)
      - Total tax leakage (= total_seller_tax from the engine; NOTE: for
        §338(g) this captures ONLY the target-level deemed-sale tax; the
        seller stock-level tax is not included and a warning is attached)
      - Review-required flag count from the underlying engine result

    The raw EngineResult is retained by reference in engine_result_ref so that
    downstream output builders (Package 11) can pull additional details
    without re-running the engine.
    """
    rule_id: RuleID
    election_type: ElectionType
    display_name: str

    # Primary KPIs (all Decimal — spec rounding policy)
    buyer_npv_tax_shield: Decimal = ZERO
    seller_after_tax_proceeds: Decimal = ZERO
    total_tax_leakage: Decimal = ZERO
    step_up_amount: Decimal = ZERO
    # Partnership-path additive display field (Package 14 review copy).
    # For mandatory §743(d) routes, economic effect may be a step-DOWN rather
    # than a step-up. Kept separate from step_up_amount so the planning/output
    # layers do not mislabel a negative basis adjustment as "0 step-up".
    step_down_amount: Decimal = ZERO

    # Diagnostics
    review_required_count: int = 0
    review_required_reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    # Signals whether the seller-side KPIs (total_tax_leakage and
    # seller_after_tax_proceeds) reflect the full seller tax burden or
    # only part of it. Set to False by the scenario runner for routes
    # where the underlying engine produces a knowingly incomplete seller
    # tax figure. Consumers (Package 10 rankings, Package 11 output
    # renderers) should exclude or visually flag scenarios where this is
    # False.
    #
    # Known case: §338(g). Per seller_cost.py, total_seller_tax for
    # §338(g) captures ONLY the target-level deemed-sale tax. The
    # seller's stock-level gain tax is not computed because it requires
    # seller stock basis input that is not currently in scope. Planning
    # mode must not silently include this incomplete number in
    # seller-side comparative rankings.
    seller_side_kpis_complete: bool = True

    # Forward-looking contract — see decision log §11.12. Always [] in
    # Build 3 (all facts user-supplied, no assumption engine active).
    # Populated by Build 4's assumption engine.
    assumptions_applied: list[AppliedAssumption] = field(default_factory=list)

    # Did the engine actually run? False when skipped due to ERROR-level
    # consistency issues or an exception during computation. When False,
    # the KPIs are zero and skip_reason explains why.
    executed: bool = True
    skip_reason: Optional[str] = None

    # Back-reference to the EngineResult object (opaque here — Package 10
    # populates). Kept as Any-like via Optional[object] so this module does
    # not need to import engine internals.
    engine_result_ref: Optional[object] = None


@dataclass
class PlanningComparison:
    """
    Top-level output consumed by Package 11 renderers.

    Combines eligibility (layer 2) with per-route scenario results (layer 3)
    into a single object the comparison memo / workbook tab / one-pager can
    read from. Output builders MUST NOT re-run the engine — they read from
    here. (Anti-drift rule from decision log §8: output builders consume
    only from completed result objects.)

    Also designed to be the canonical forward-analysis output structure,
    usable by Build 5's vetting diff engine as one side of its two-run
    comparison (see decision log §11.7).
    """
    eligibility: PlanningEligibilityResult
    scenarios: list[ScenarioComparison] = field(default_factory=list)

    # Consistency issues that fired on the input (Layer 1 + Layer 3).
    # ERROR-severity issues cause scenarios to be skipped; WARN-severity
    # issues are attached to every scenario and displayed in output.
    consistency_issues: list[ConsistencyIssue] = field(default_factory=list)

    # Pre-computed ranking (Package 11 populates):
    # ordering by buyer_npv_tax_shield descending, ties broken by
    # seller_after_tax_proceeds descending. Indexes into scenarios list.
    # Only includes executed scenarios (skipped ones omitted from ranking).
    ranking_by_buyer_npv: list[int] = field(default_factory=list)
    ranking_by_seller_proceeds: list[int] = field(default_factory=list)

    # Deal-level metadata
    deal_id: Optional[str] = None
    run_id: Optional[str] = None
