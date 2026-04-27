"""
Planning-mode eligibility classifier.

Given TaxInput, classify each in-scope route as AVAILABLE /
CONDITIONALLY_AVAILABLE / UNAVAILABLE per the Section 3 rule catalog.

This module mirrors the statutory tests in app/routing/engine.py but
inverts the output shape:
  routing engine: "given elected route, does it qualify?" (short-circuit to
                   R_STOCK_NOELECT on first fail)
  eligibility  : "given facts, which routes could qualify?" (walk every
                   condition; build complete reasons list)

BUILD 3 SCOPE: Corporate stock deals only (transaction_form = STOCK_SALE).
  Routes classified: R-338G-1, R-338H10-1, R-336E-1, R-STOCK-NOELECT

Partnership planning (§754 in/out, mandatory §743(d)) is deferred to
Build 3.5 per decision log v4.0. Asset sales have no comparison set
(only R-1060-1 exists within the form). SMLLC sales similarly have
one route (R-DE-1).

Anti-drift: this module performs NO tax computation. It only reads
TaxInput fields and classifies eligibility against the Section 3
positive_conditions / negative_conditions structure.
"""
from decimal import Decimal

from app.shared.enums import (
    TransactionForm, EntityType, SellerType, ElectionType, RuleID,
    PartnershipAllocationMethod,
)
from app.shared.models import TaxInput
from app.planning.models import (
    AvailabilityStatus, RouteAvailability, PlanningEligibilityResult,
)


# Spec Section 1: minimum 80% for QSP/QSD (same constant as routing engine)
QSP_THRESHOLD = Decimal("80")

# Package 14: §743(d) mandatory built-in-loss threshold. Mirrors
# SUBSTANTIAL_LOSS_THRESHOLD in app.engine.section4.mandatory_743d — defined
# separately here to avoid an engine-layer import from the planning layer.
MANDATORY_BIL_THRESHOLD = Decimal("250000")


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def classify_eligibility(ti: TaxInput) -> PlanningEligibilityResult:
    """
    Top-level dispatch on transaction_form. Build 3 supports STOCK_SALE only.

    Returns PlanningEligibilityResult with in_scope=False for unsupported
    forms, carrying a scope_note so the caller can display a useful message.
    """
    form = ti.transaction_form

    if form == TransactionForm.STOCK_SALE:
        return _classify_stock_deal(ti)

    # Out of Build 3 scope — return in_scope=False
    if form == TransactionForm.ASSET_SALE:
        return PlanningEligibilityResult(
            transaction_form=form,
            in_scope=False,
            scope_note=(
                "Direct asset acquisition has a single route (R-1060-1). "
                "Planning-mode comparison is not applicable."
            ),
        )

    if form == TransactionForm.SMLLC_INTEREST_SALE:
        return PlanningEligibilityResult(
            transaction_form=form,
            in_scope=False,
            scope_note=(
                "SMLLC interest sale has a single route (R-DE-1, with internal "
                "Branch A/B split based on percent_acquired). Planning-mode "
                "comparison is not applicable."
            ),
        )

    if form == TransactionForm.PARTNERSHIP_INTEREST_SALE:
        return _classify_partnership_deal(ti)

    # Mergers, other
    return PlanningEligibilityResult(
        transaction_form=form,
        in_scope=False,
        scope_note=f"Planning mode not supported for transaction_form={form.value}.",
    )


# ---------------------------------------------------------------------------
# Stock-deal classification
# ---------------------------------------------------------------------------

def _classify_stock_deal(ti: TaxInput) -> PlanningEligibilityResult:
    """
    Build 3 stock-deal scope: classify each of the four stock-deal routes.

    Evaluates §338(g), §338(h)(10), §336(e), and plain stock sale. Assigns
    each to exactly one bucket. Also aggregates the union of missing facts
    across routes into gating_facts_needed — these are the follow-up
    questions that would move conditional routes to a determinate bucket.
    """
    classifications = [
        _classify_338g(ti),
        _classify_338h10(ti),
        _classify_336e(ti),
        _classify_stock_noelect(ti),
    ]

    result = PlanningEligibilityResult(
        transaction_form=TransactionForm.STOCK_SALE,
        in_scope=True,
    )

    for ra in classifications:
        if ra.status == AvailabilityStatus.AVAILABLE:
            result.available.append(ra)
        elif ra.status == AvailabilityStatus.CONDITIONALLY_AVAILABLE:
            result.conditionally_available.append(ra)
        else:
            result.unavailable.append(ra)

    # Deduplicated union of missing_facts, preserving first-seen order.
    # IMPORTANT: only aggregate from routes that ended CONDITIONALLY_AVAILABLE.
    # A route that accumulated missing_facts before hitting a hard blocker
    # (e.g., below-80% threshold) and became UNAVAILABLE should NOT contribute
    # its stale missing_facts here — supplying those facts would not change
    # the outcome. Per PlanningEligibilityResult.gating_facts_needed docstring:
    # "populating these would move one or more conditionally-available routes
    # to a determinate bucket."
    seen: set[str] = set()
    for ra in result.conditionally_available:
        for fact in ra.missing_facts:
            if fact not in seen:
                result.gating_facts_needed.append(fact)
                seen.add(fact)

    return result


# ---------------------------------------------------------------------------
# Per-route classifiers
# ---------------------------------------------------------------------------

def _buyer_is_corporation(buyer: EntityType) -> bool:
    """
    Return True if buyer is a corporation per the locked routing engine.

    Mirrors app/routing/engine.py line 206:
        buyer_is_corp = ti.buyer_entity_type in (EntityType.C_CORP, EntityType.S_CORP)

    ANTI-DRIFT NOTE: FOREIGN is treated as non-corporate here because that
    is how the locked routing engine treats it today. A foreign entity
    classified as a corporation under U.S. tax rules CAN in principle make
    §338 — and a future cross-package change may introduce that nuance to
    BOTH layers simultaneously. Package 9's job is to mirror the current
    baseline, not silently improve it. Tracked as a follow-up improvement
    in the decision log.
    """
    return buyer in (EntityType.C_CORP, EntityType.S_CORP)


def _classify_338g(ti: TaxInput) -> RouteAvailability:
    """
    R-338G-1 eligibility per spec Section 1 / Section 3 rule catalog.

    Positive conditions (from rule catalog):
      - Qualified stock purchase (80%+ by purchase within 12 months)
      - Buyer is a corporation
      - Target is a corporation (C or S — though S corp + §338(g) triggers
        double tax; it is eligible but dominated)
      - Election timely filed

    Negative conditions:
      - Buyer is not a corporation (hard block)
      - percent_acquired < 80% (hard block)

    Election timely filing is a post-closing action and cannot be verified
    pre-closing; this is listed as an informational reason, not a gate.
    """
    ra = RouteAvailability(
        rule_id=RuleID.R_338G_1,
        election_type=ElectionType.SEC_338G,
        display_name="§338(g)",
        status=AvailabilityStatus.UNAVAILABLE,  # default; overridden below
    )

    # Target must be a corporation
    if ti.target_entity_type not in (EntityType.C_CORP, EntityType.S_CORP):
        ra.status = AvailabilityStatus.UNAVAILABLE
        ra.negative_conditions_fired.append("target_entity_type is not a corporation")
        ra.reasons.append(
            f"§338(g) requires a corporate target. Target is {ti.target_entity_type.value}."
        )
        return ra
    ra.positive_conditions_met.append("target is a corporation")

    # Buyer must be a corporation
    if not _buyer_is_corporation(ti.buyer_entity_type):
        ra.status = AvailabilityStatus.UNAVAILABLE
        ra.negative_conditions_fired.append("buyer_entity_type is not a corporation")
        ra.reasons.append(
            f"§338(g) requires a corporate buyer. Buyer is {ti.buyer_entity_type.value}."
        )
        return ra
    ra.positive_conditions_met.append("buyer is a corporation")

    # 80% threshold
    if ti.percent_acquired < QSP_THRESHOLD:
        ra.status = AvailabilityStatus.UNAVAILABLE
        ra.negative_conditions_fired.append(
            f"percent_acquired = {ti.percent_acquired}% < 80% QSP threshold"
        )
        ra.reasons.append(
            f"§338(g) requires 80%+ QSP. Only {ti.percent_acquired}% acquired."
        )
        return ra
    ra.positive_conditions_met.append(f"percent_acquired {ti.percent_acquired}% ≥ 80%")

    # ANTI-DRIFT NOTE: The locked routing engine (_route_338g) does not test
    # section_351_stock_issued for §338(g). Spec Section 1 lines 205-224
    # indicate §351 affects "purchase" determination generally, but this is
    # only implemented for §336(e) in the current routing engine. If we
    # want §351 precision for §338(g), it must be added to BOTH the routing
    # engine and this classifier as a coordinated cross-package change.
    # Tracked as a follow-up improvement in the decision log.

    # S corp target + §338(g) is economically disastrous (double tax via
    # pass-through + stock sale gain) but is not legally UNAVAILABLE.
    # Flag as AVAILABLE with a warning reason — the output layer can mark
    # it as dominated when compared against §338(h)(10).
    if ti.target_entity_type == EntityType.S_CORP:
        # Only promote to AVAILABLE if no earlier CONDITIONAL was set
        if ra.status == AvailabilityStatus.UNAVAILABLE:
            ra.status = AvailabilityStatus.AVAILABLE
            ra.positive_conditions_met.append("all statutory conditions for §338(g) satisfied")
        ra.reasons.append(
            "§338(g) on S corp target is legally available but economically "
            "disadvantaged vs §338(h)(10) (single-level tax) — typically dominated."
        )
        return ra

    # C corp target — final promote-to-AVAILABLE if nothing pushed us to
    # UNAVAILABLE or CONDITIONALLY_AVAILABLE earlier
    if ra.status == AvailabilityStatus.UNAVAILABLE:
        ra.status = AvailabilityStatus.AVAILABLE
        ra.positive_conditions_met.append("all statutory conditions for §338(g) satisfied")
    ra.reasons.append(
        "§338(g) produces double tax on domestic C corp targets (target-level "
        "deemed sale gain + seller stock gain). Typically used only when buyer "
        "values stepped-up basis more than the incremental entity-level tax."
    )
    return ra


def _classify_338h10(ti: TaxInput) -> RouteAvailability:
    """
    R-338H10-1 eligibility per spec Section 1 / Section 3 rule catalog.

    Positive conditions:
      - QSP (80%+ by purchase within 12 months)
      - Buyer is a corporation
      - Target is C corp (as consolidated subsidiary) or S corp
      - Seller is consolidated group, affiliate, or S corp shareholders
      - Joint election made
      - All S corp shareholders consent (S corp targets only)

    Negative conditions:
      - Buyer is not a corporation
      - Seller type does not qualify
      - Any S corp shareholder refuses consent
    """
    ra = RouteAvailability(
        rule_id=RuleID.R_338H10_1,
        election_type=ElectionType.SEC_338H10,
        display_name="§338(h)(10)",
        status=AvailabilityStatus.UNAVAILABLE,  # default
    )

    # Target must be C corp or S corp
    if ti.target_entity_type not in (EntityType.C_CORP, EntityType.S_CORP):
        ra.status = AvailabilityStatus.UNAVAILABLE
        ra.negative_conditions_fired.append("target_entity_type is not a corporation")
        ra.reasons.append(
            f"§338(h)(10) requires a corporate target. Target is {ti.target_entity_type.value}."
        )
        return ra
    ra.positive_conditions_met.append("target is a corporation")

    # Buyer must be a corporation
    if not _buyer_is_corporation(ti.buyer_entity_type):
        ra.status = AvailabilityStatus.UNAVAILABLE
        ra.negative_conditions_fired.append("buyer_entity_type is not a corporation")
        ra.reasons.append(
            f"§338(h)(10) requires a corporate buyer. Buyer is {ti.buyer_entity_type.value}."
        )
        return ra
    ra.positive_conditions_met.append("buyer is a corporation")

    # Seller type must qualify
    qualifying_sellers = {
        SellerType.CONSOLIDATED_GROUP, SellerType.AFFILIATE,
        SellerType.S_CORP_SHAREHOLDERS,
    }
    if ti.seller_type is None:
        ra.status = AvailabilityStatus.CONDITIONALLY_AVAILABLE
        ra.missing_facts.append("seller_type")
        ra.reasons.append(
            "§338(h)(10) requires seller to be a consolidated group, affiliate, "
            "or S corp shareholders — seller_type not provided."
        )
    elif ti.seller_type not in qualifying_sellers:
        ra.status = AvailabilityStatus.UNAVAILABLE
        ra.negative_conditions_fired.append(
            f"seller_type = {ti.seller_type.value} does not qualify for §338(h)(10)"
        )
        ra.reasons.append(
            f"§338(h)(10) requires consolidated group, affiliate, or S corp "
            f"shareholders. Seller is {ti.seller_type.value}."
        )
        return ra
    else:
        ra.positive_conditions_met.append(
            f"seller_type = {ti.seller_type.value} qualifies"
        )

    # 80% threshold
    if ti.percent_acquired < QSP_THRESHOLD:
        ra.status = AvailabilityStatus.UNAVAILABLE
        ra.negative_conditions_fired.append(
            f"percent_acquired = {ti.percent_acquired}% < 80%"
        )
        ra.reasons.append(
            f"§338(h)(10) requires 80%+ QSP. Only {ti.percent_acquired}% acquired."
        )
        return ra
    ra.positive_conditions_met.append(f"percent_acquired {ti.percent_acquired}% ≥ 80%")

    # S corp consent — only relevant if target is S corp
    if ti.target_entity_type == EntityType.S_CORP:
        if ti.s_corp_all_shareholder_consent is None:
            # Don't OVERRIDE a prior CONDITIONALLY_AVAILABLE — accumulate missing fact
            ra.missing_facts.append("s_corp_all_shareholder_consent")
            if ra.status != AvailabilityStatus.CONDITIONALLY_AVAILABLE:
                ra.status = AvailabilityStatus.CONDITIONALLY_AVAILABLE
            ra.reasons.append(
                "§338(h)(10) on S corp requires ALL shareholders (including "
                "non-selling) to consent. Consent status not provided."
            )
        elif ti.s_corp_all_shareholder_consent is False:
            ra.status = AvailabilityStatus.UNAVAILABLE
            ra.negative_conditions_fired.append(
                "s_corp_all_shareholder_consent = False"
            )
            ra.reasons.append(
                "§338(h)(10) invalid — not all S corp shareholders consent."
            )
            return ra
        else:
            ra.positive_conditions_met.append("all S corp shareholders consent")

    # If we got here and status is still UNAVAILABLE default, promote to AVAILABLE
    if ra.status == AvailabilityStatus.UNAVAILABLE and not ra.negative_conditions_fired:
        ra.status = AvailabilityStatus.AVAILABLE
        ra.reasons.append("All statutory conditions for §338(h)(10) satisfied.")

    return ra


def _classify_336e(ti: TaxInput) -> RouteAvailability:
    """
    R-336E-1 eligibility per spec Section 1 / Section 3 rule catalog.

    Positive conditions:
      - Qualified stock disposition (80%+ disposed by domestic corp or
        S corp shareholders within 12 months)
      - Seller is C corp / consolidated group / affiliate / S corp shareholders
      - Target is C corp or S corp
      - All S corp shareholders consent (S corp targets only)
      - Joint election by seller and target

    Negative conditions:
      - QSP overlap rule (Reg. §1.336-1(b)(6)): if transaction also qualifies
        as QSP under §338, §336(e) is unavailable. A QSP requires a corporate
        "purchasing corporation"; if buyer is non-corporate (partnership, PE
        fund, individual), no QSP can exist and §336(e) is NOT blocked.
      - S corp shareholder refuses consent
      - §351 exchange applies (must test before QSP determination)

    Tax note (my disagreement w/ Blue J): Blue J asserted §336(e) is
    unavailable for consolidated group sales categorically. That is too
    broad — it is only unavailable when a QSP also exists. For a
    consolidated sub sold to a NON-corporate buyer (e.g., PE fund vehicle),
    §336(e) IS available. This matches the existing routing engine and
    Reg. §1.336-1(b)(3) / §1.336-1(b)(6). I am implementing per the regs,
    not per Blue J's simplification. See decision log for reasoning.
    """
    ra = RouteAvailability(
        rule_id=RuleID.R_336E_1,
        election_type=ElectionType.SEC_336E,
        display_name="§336(e)",
        status=AvailabilityStatus.UNAVAILABLE,
    )

    # Target must be C corp or S corp
    if ti.target_entity_type not in (EntityType.C_CORP, EntityType.S_CORP):
        ra.status = AvailabilityStatus.UNAVAILABLE
        ra.negative_conditions_fired.append("target_entity_type is not a corporation")
        ra.reasons.append(
            f"§336(e) requires a corporate target. Target is {ti.target_entity_type.value}."
        )
        return ra
    ra.positive_conditions_met.append("target is a corporation")

    # Seller must qualify (domestic corp / S corp shareholders)
    qualifying_sellers_336e = {
        SellerType.C_CORP, SellerType.S_CORP_SHAREHOLDERS,
        SellerType.CONSOLIDATED_GROUP, SellerType.AFFILIATE,
    }
    if ti.seller_type is None:
        ra.status = AvailabilityStatus.CONDITIONALLY_AVAILABLE
        ra.missing_facts.append("seller_type")
        ra.reasons.append(
            "§336(e) requires seller to be a domestic corporation or S corp "
            "shareholders — seller_type not provided."
        )
    elif ti.seller_type not in qualifying_sellers_336e:
        ra.status = AvailabilityStatus.UNAVAILABLE
        ra.negative_conditions_fired.append(
            f"seller_type = {ti.seller_type.value} does not qualify for §336(e)"
        )
        ra.reasons.append(
            f"§336(e) requires domestic corporation or S corp shareholders. "
            f"Seller is {ti.seller_type.value}."
        )
        return ra
    else:
        ra.positive_conditions_met.append(
            f"seller_type = {ti.seller_type.value} qualifies"
        )

    # QSP overlap rule — check BEFORE 80% gate for §336(e) because the
    # overlap rule only applies when the 80% threshold IS met
    buyer_is_corp = _buyer_is_corporation(ti.buyer_entity_type)

    if ti.percent_acquired >= QSP_THRESHOLD and buyer_is_corp:
        # Potential QSP overlap — but check §351 first
        if ti.section_351_stock_issued:
            # §351 may negate the "purchase" — cannot determine from inputs
            ra.status = AvailabilityStatus.CONDITIONALLY_AVAILABLE
            ra.missing_facts.append("section_351_control_determination")
            ra.reasons.append(
                "Buyer stock/equity issued + corporate buyer at 80%+. Outcome "
                "depends on §351 control test: if §351 applies, no QSP exists "
                "and §336(e) is available; if busted §351, QSP overlap blocks "
                "§336(e) per Reg. §1.336-1(b)(6)."
            )
            return ra

        # Definite QSP — overlap blocks §336(e)
        ra.status = AvailabilityStatus.UNAVAILABLE
        ra.negative_conditions_fired.append(
            "QSP overlap (Reg. §1.336-1(b)(6)): transaction qualifies as QSP; "
            "§336(e) is unavailable"
        )
        ra.reasons.append(
            "Transaction qualifies as QSP under §338(d)(3) (corporate buyer + "
            "80%+). Per Reg. §1.336-1(b)(6), §336(e) is unavailable when the "
            "transaction is also a QSP. Use §338(h)(10) instead."
        )
        return ra

    if not buyer_is_corp:
        ra.positive_conditions_met.append(
            "buyer is non-corporate — no purchasing corporation, no QSP can exist, "
            "no overlap block (§336(e)'s key advantage over §338)"
        )

    # 80% threshold (QSD)
    if ti.percent_acquired < QSP_THRESHOLD:
        ra.status = AvailabilityStatus.UNAVAILABLE
        ra.negative_conditions_fired.append(
            f"percent_acquired = {ti.percent_acquired}% < 80% QSD threshold"
        )
        ra.reasons.append(
            f"§336(e) requires 80%+ disposed in 12 months. "
            f"Only {ti.percent_acquired}% disposed."
        )
        return ra
    ra.positive_conditions_met.append(f"percent_acquired {ti.percent_acquired}% ≥ 80%")

    # S corp consent
    if ti.target_entity_type == EntityType.S_CORP:
        if ti.s_corp_all_shareholder_consent is None:
            ra.missing_facts.append("s_corp_all_shareholder_consent")
            if ra.status != AvailabilityStatus.CONDITIONALLY_AVAILABLE:
                ra.status = AvailabilityStatus.CONDITIONALLY_AVAILABLE
            ra.reasons.append(
                "§336(e) on S corp requires ALL shareholders to consent. "
                "Consent status not provided."
            )
        elif ti.s_corp_all_shareholder_consent is False:
            ra.status = AvailabilityStatus.UNAVAILABLE
            ra.negative_conditions_fired.append(
                "s_corp_all_shareholder_consent = False"
            )
            ra.reasons.append(
                "§336(e) invalid — not all S corp shareholders consent."
            )
            return ra
        else:
            ra.positive_conditions_met.append("all S corp shareholders consent")

    # Promote to AVAILABLE if no blockers and no open conditions
    if ra.status == AvailabilityStatus.UNAVAILABLE and not ra.negative_conditions_fired:
        ra.status = AvailabilityStatus.AVAILABLE
        ra.reasons.append("All statutory conditions for §336(e) satisfied.")

    return ra


def _classify_stock_noelect(ti: TaxInput) -> RouteAvailability:
    """
    R-STOCK-NOELECT — plain stock sale with no election.

    This is the baseline path: always available for stock sales. Produces
    no inside step-up. Buyer gets outside basis in stock only; inside asset
    basis unchanged.

    Only ever UNAVAILABLE if the transaction form is not a stock sale
    (caught upstream by _classify_stock_deal dispatch — this function is
    only called for STOCK_SALE).
    """
    ra = RouteAvailability(
        rule_id=RuleID.R_STOCK_NOELECT,
        election_type=ElectionType.NONE,
        display_name="Plain stock sale (no election)",
        status=AvailabilityStatus.AVAILABLE,
    )
    ra.positive_conditions_met.append("always available as baseline for stock sales")
    ra.reasons.append(
        "Baseline: no deemed asset sale, no step-up. Buyer gets outside "
        "basis in stock; target's inside asset basis unchanged."
    )
    return ra


# ---------------------------------------------------------------------------
# Package 14 — Partnership-interest-sale classification
# ---------------------------------------------------------------------------

def _classify_partnership_deal(ti: TaxInput) -> PlanningEligibilityResult:
    result = PlanningEligibilityResult(
        transaction_form=TransactionForm.PARTNERSHIP_INTEREST_SALE,
        in_scope=True,
    )

    classifications = [
        _classify_743b_adjustment(ti),
        _classify_pship_noelect(ti),
        _classify_743b_mandatory(ti),
        _classify_tiered_743b(ti),
        _classify_pship_merger_708(ti),
    ]

    for ra in classifications:
        if ra.status == AvailabilityStatus.AVAILABLE:
            result.available.append(ra)
        elif ra.status == AvailabilityStatus.CONDITIONALLY_AVAILABLE:
            result.conditionally_available.append(ra)
        else:
            result.unavailable.append(ra)

    seen: set[str] = set()
    for ra in result.conditionally_available:
        for fact in ra.missing_facts:
            if fact not in seen:
                result.gating_facts_needed.append(fact)
                seen.add(fact)

    return result


def _base_route(rule_id: RuleID, election_type: ElectionType, display_name: str) -> RouteAvailability:
    return RouteAvailability(
        rule_id=rule_id,
        election_type=election_type,
        display_name=display_name,
        status=AvailabilityStatus.UNAVAILABLE,
    )


def _complexity_reasons(ti: TaxInput) -> tuple[list[str], list[str]]:
    """
    Return (reasons, missing_facts) for unsupported complexity that should
    fail closed in this tranche.
    """
    reasons: list[str] = []
    missing: list[str] = []

    if ti.partnership_has_704c_property is True:
        reasons.append("§704(c) property present — exact simple path is not supported in this tranche")

    if ti.lower_tier_704c_layers:
        reasons.append("lower-tier or multiple §704(c) layers present — review-required boundary")

    if ti.partnership_allocation_method in (
        PartnershipAllocationMethod.SPECIAL_ALLOCATIONS,
        PartnershipAllocationMethod.WATERFALL,
    ):
        reasons.append(
            f"partnership_allocation_method = {ti.partnership_allocation_method.value} "
            "requires review-required / comparison-deferred treatment"
        )

    if ti.liabilities_recourse not in (None, Decimal("0")):
        reasons.append("recourse liabilities present — exact §752 allocation not modeled in this tranche")

    cc = ti.contingent_consideration
    if cc is not None:
        estimated_fmv = getattr(cc, "estimated_fmv", None)
        fmv_ascertainable = getattr(cc, "fmv_ascertainable", None)
        if not estimated_fmv or fmv_ascertainable is not True:
            reasons.append(
                "contingent consideration present without supportable valuation input — "
                "Stage 1 policy requires review"
            )

    # Missing gating facts
    if ti.section_754_election is None:
        missing.append("section_754_election")

    if ti.partnership_allocation_method is None:
        missing.append("partnership_allocation_method")

    if ti.partnership_profits_interest_pct is None:
        missing.append("partnership_profits_interest_pct")

    return reasons, missing


def _simple_aggregate_bil_test_a(ti: TaxInput) -> bool | None:
    """
    Simple mandatory §743(d) trigger (a):
      aggregate adjusted basis > aggregate FMV by > $250,000

    Returns:
      True  -> trigger affirmatively met
      False -> trigger affirmatively not met
      None  -> insufficient facts
    """
    if not ti.asset_classes:
        return None

    total_basis = Decimal("0")
    total_fmv = Decimal("0")
    for a in ti.asset_classes:
        total_basis += a.tax_basis
        total_fmv += a.fmv

    return (total_basis - total_fmv) > MANDATORY_BIL_THRESHOLD


def _classify_743b_adjustment(ti: TaxInput) -> RouteAvailability:
    ra = _base_route(RuleID.R_743B_ADJUSTMENT, ElectionType.SEC_754, "§743(b) with §754 election")

    if ti.target_entity_type != EntityType.PARTNERSHIP:
        ra.negative_conditions_fired.append("target_entity_type is not partnership")
        ra.reasons.append(f"R-743b-Adjustment requires a partnership target. Target is {ti.target_entity_type.value}.")
        return ra

    if ti.transaction_form != TransactionForm.PARTNERSHIP_INTEREST_SALE:
        ra.negative_conditions_fired.append("transaction_form is not partnership_interest_sale")
        ra.reasons.append("R-743b-Adjustment applies only to partnership-interest transfers.")
        return ra

    if ti.target_holds_partnership_interest is True:
        ra.status = AvailabilityStatus.UNAVAILABLE
        ra.negative_conditions_fired.append("target_holds_partnership_interest routes to R-TIERED-743B")
        ra.reasons.append("Lower-tier partnership interest present — simple §743(b) route displaced by tiered route.")
        return ra

    if ti.partnership_merger_flag is True:
        ra.status = AvailabilityStatus.UNAVAILABLE
        ra.negative_conditions_fired.append("partnership_merger_flag routes to R-PSHIP-MERGER-708")
        ra.reasons.append("Partnership merger facts present — simple §743(b) route displaced by merger route.")
        return ra

    reasons, missing = _complexity_reasons(ti)
    ra.missing_facts.extend(missing)

    if ti.section_754_election is None:
        ra.status = AvailabilityStatus.CONDITIONALLY_AVAILABLE
        ra.reasons.append("§754 election fact is missing; route could be available if election is in effect.")
        return ra

    if ti.section_754_election is False:
        ra.status = AvailabilityStatus.UNAVAILABLE
        ra.negative_conditions_fired.append("section_754_election is false")
        ra.reasons.append("R-743b-Adjustment requires a §754 election in effect.")
        return ra

    # Election is true. Complex facts remain conditional / deferred.
    if reasons:
        ra.status = AvailabilityStatus.CONDITIONALLY_AVAILABLE
        ra.positive_conditions_met.append("section_754_election is true")
        ra.reasons.extend(reasons)
        ra.reasons.append(
            "§754-elected partnership transfer is legally in-scope, but exact simple comparison "
            "is deferred in this tranche because of unsupported complexity."
        )
        return ra

    ra.status = AvailabilityStatus.AVAILABLE
    ra.positive_conditions_met.extend([
        "transaction_form is partnership_interest_sale",
        "target is partnership",
        "section_754_election is true",
        "no tiered / merger displacement",
        "no unsupported complexity detected",
    ])
    ra.reasons.append("Simple §754-elected purchased-transfer path is available for planning comparison.")
    return ra


def _classify_pship_noelect(ti: TaxInput) -> RouteAvailability:
    ra = _base_route(RuleID.R_PSHIP_NOELECT, ElectionType.NONE, "Partnership transfer — no §754 election")

    if ti.target_entity_type != EntityType.PARTNERSHIP:
        ra.negative_conditions_fired.append("target_entity_type is not partnership")
        ra.reasons.append("R-PSHIP-NOELECT applies only to partnership targets.")
        return ra

    if ti.transaction_form != TransactionForm.PARTNERSHIP_INTEREST_SALE:
        ra.negative_conditions_fired.append("transaction_form is not partnership_interest_sale")
        ra.reasons.append("R-PSHIP-NOELECT applies only to partnership-interest transfers.")
        return ra

    if ti.target_holds_partnership_interest is True:
        ra.status = AvailabilityStatus.UNAVAILABLE
        ra.negative_conditions_fired.append("target_holds_partnership_interest routes to R-TIERED-743B")
        ra.reasons.append("Tiered facts displace simple no-election route.")
        return ra

    if ti.partnership_merger_flag is True:
        ra.status = AvailabilityStatus.UNAVAILABLE
        ra.negative_conditions_fired.append("partnership_merger_flag routes to R-PSHIP-MERGER-708")
        ra.reasons.append("Merger facts displace simple no-election route.")
        return ra

    reasons, missing = _complexity_reasons(ti)
    ra.missing_facts.extend(missing)

    if ti.section_754_election is None:
        ra.status = AvailabilityStatus.CONDITIONALLY_AVAILABLE
        ra.reasons.append("§754 election fact is missing; no-election route could apply if election is not in effect.")
        return ra

    if ti.section_754_election is True:
        ra.status = AvailabilityStatus.UNAVAILABLE
        ra.negative_conditions_fired.append("section_754_election is true")
        ra.reasons.append("R-PSHIP-NOELECT is unavailable when a §754 election is already in effect.")
        return ra

    trigger_a = _simple_aggregate_bil_test_a(ti)
    if trigger_a is True:
        ra.status = AvailabilityStatus.UNAVAILABLE
        ra.negative_conditions_fired.append("aggregate built-in loss trigger (a) exceeds $250K")
        ra.reasons.append("Mandatory §743(d) route displaces simple no-election path.")
        return ra
    if trigger_a is None:
        ra.status = AvailabilityStatus.CONDITIONALLY_AVAILABLE
        ra.missing_facts.append("asset_classes")
        ra.reasons.append(
            "No §754 election is present, but aggregate-basis-over-FMV test cannot be evaluated "
            "without asset-level basis and FMV facts."
        )
        return ra

    # trigger_a is False
    if reasons:
        ra.status = AvailabilityStatus.CONDITIONALLY_AVAILABLE
        ra.positive_conditions_met.append("section_754_election is false")
        ra.positive_conditions_met.append("aggregate built-in loss test (a) not triggered")
        ra.reasons.extend(reasons)
        ra.reasons.append(
            "No-election route is legally plausible, but exact simple comparison is deferred "
            "because unsupported complexity is present."
        )
        return ra

    ra.status = AvailabilityStatus.AVAILABLE
    ra.positive_conditions_met.extend([
        "transaction_form is partnership_interest_sale",
        "target is partnership",
        "section_754_election is false",
        "aggregate built-in loss test (a) not triggered",
        "no tiered / merger displacement",
        "no unsupported complexity detected",
    ])
    ra.reasons.append("Simple no-election partnership transfer path is available for planning comparison.")
    return ra


def _classify_743b_mandatory(ti: TaxInput) -> RouteAvailability:
    ra = _base_route(RuleID.R_743B_MANDATORY, ElectionType.NONE, "Mandatory §743(d) adjustment")

    if ti.target_entity_type != EntityType.PARTNERSHIP:
        ra.negative_conditions_fired.append("target_entity_type is not partnership")
        ra.reasons.append("Mandatory §743(d) route applies only to partnership targets.")
        return ra

    if ti.transaction_form != TransactionForm.PARTNERSHIP_INTEREST_SALE:
        ra.negative_conditions_fired.append("transaction_form is not partnership_interest_sale")
        ra.reasons.append("Mandatory §743(d) route applies only to partnership-interest transfers.")
        return ra

    if ti.section_754_election is None:
        ra.status = AvailabilityStatus.CONDITIONALLY_AVAILABLE
        ra.missing_facts.append("section_754_election")
        ra.reasons.append("Need §754 election fact to determine whether mandatory route is relevant.")
        return ra

    if ti.section_754_election is True:
        ra.status = AvailabilityStatus.UNAVAILABLE
        ra.negative_conditions_fired.append("section_754_election is true")
        ra.reasons.append("Mandatory route is not the operative planning alternative when a §754 election is already in effect.")
        return ra

    trigger_a = _simple_aggregate_bil_test_a(ti)
    if trigger_a is None:
        ra.status = AvailabilityStatus.CONDITIONALLY_AVAILABLE
        ra.missing_facts.append("asset_classes")
        ra.reasons.append(
            "Mandatory trigger test (a) cannot be evaluated without asset-level basis and FMV. "
            "Current tranche does not independently model complex trigger test (b)."
        )
        return ra

    if trigger_a is True:
        reasons, _missing = _complexity_reasons(ti)
        if reasons:
            ra.status = AvailabilityStatus.CONDITIONALLY_AVAILABLE
            ra.positive_conditions_met.append("aggregate built-in loss trigger (a) exceeds $250K")
            ra.reasons.extend(reasons)
            ra.reasons.append(
                "Mandatory route is implicated, but exact simple comparison is deferred because "
                "unsupported complexity is present."
            )
            return ra

        ra.status = AvailabilityStatus.AVAILABLE
        ra.positive_conditions_met.extend([
            "transaction_form is partnership_interest_sale",
            "target is partnership",
            "section_754_election is false",
            "aggregate built-in loss trigger (a) exceeds $250K",
        ])
        ra.reasons.append("Mandatory §743(d) adjustment route is available based on aggregate basis-over-FMV test.")
        return ra

    # trigger_a false
    ra.status = AvailabilityStatus.UNAVAILABLE
    ra.negative_conditions_fired.append("aggregate built-in loss trigger (a) not met")
    ra.reasons.append(
        "Mandatory route not established on simple trigger test (a). "
        "Current tranche does not elevate complex trigger test (b) into an exact path."
    )
    return ra


def _classify_tiered_743b(ti: TaxInput) -> RouteAvailability:
    ra = _base_route(RuleID.R_TIERED_743B, ElectionType.NONE, "Tiered partnership §743(b)")

    if ti.target_entity_type != EntityType.PARTNERSHIP or ti.transaction_form != TransactionForm.PARTNERSHIP_INTEREST_SALE:
        ra.status = AvailabilityStatus.UNAVAILABLE
        ra.negative_conditions_fired.append("not a partnership-interest-sale target")
        ra.reasons.append("Tiered route only applies to partnership-interest transfers of partnership targets.")
        return ra

    if ti.target_holds_partnership_interest is not True:
        ra.status = AvailabilityStatus.UNAVAILABLE
        ra.negative_conditions_fired.append("target_holds_partnership_interest is not true")
        ra.reasons.append("No lower-tier partnership interest indicated.")
        return ra

    ra.status = AvailabilityStatus.CONDITIONALLY_AVAILABLE
    ra.positive_conditions_met.append("target_holds_partnership_interest is true")
    ra.reasons.append(
        "Tiered partnership facts are present. Current tranche classifies the route but does not "
        "run comparison mechanics for cascading §743(b) adjustments."
    )
    if ti.lower_tier_section_754_election is None:
        ra.missing_facts.append("lower_tier_section_754_election")
    return ra


def _classify_pship_merger_708(ti: TaxInput) -> RouteAvailability:
    ra = _base_route(RuleID.R_PSHIP_MERGER_708, ElectionType.NONE, "Partnership merger (§708)")

    if ti.target_entity_type != EntityType.PARTNERSHIP:
        ra.status = AvailabilityStatus.UNAVAILABLE
        ra.negative_conditions_fired.append("target_entity_type is not partnership")
        ra.reasons.append("Partnership merger route applies only to partnership targets.")
        return ra

    if ti.partnership_merger_flag is not True:
        ra.status = AvailabilityStatus.UNAVAILABLE
        ra.negative_conditions_fired.append("partnership_merger_flag is not true")
        ra.reasons.append("No partnership merger facts indicated.")
        return ra

    ra.status = AvailabilityStatus.CONDITIONALLY_AVAILABLE
    ra.positive_conditions_met.append("partnership_merger_flag is true")
    ra.reasons.append(
        "Partnership merger facts are present. Current tranche classifies the route but does not "
        "run assets-over / assets-up comparison mechanics."
    )
    if ti.partnership_merger_method is None:
        ra.missing_facts.append("partnership_merger_method")
    return ra
