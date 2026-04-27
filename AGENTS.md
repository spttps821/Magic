"""
Tests for the Package 9 eligibility classifier.

Coverage strategy:
  - The six rows of the validated corporate-target stock-deal matrix
  - §351 rollover ambiguity (CONDITIONALLY_AVAILABLE bucketing)
  - Missing seller_type, missing consent (CONDITIONALLY_AVAILABLE bucketing)
  - Foreign buyer classification ambiguity
  - Consolidated-sub-to-non-corp-buyer (the case I disagreed with Blue J on)
  - Below-80% threshold for both §338 and §336(e)
  - S corp shareholder consent = False (hard UNAVAILABLE)
  - Out-of-scope transaction forms (in_scope = False)

All tests exercise classification only — no computation runs.
"""
import sys
import os
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.shared.enums import (
    TransactionForm, EntityType, SellerType, ElectionType, RuleID,
)
from app.shared.models import TaxInput
from app.planning.models import AvailabilityStatus
from app.planning.eligibility import classify_eligibility


# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------

def _stock_deal_base(**overrides) -> TaxInput:
    """Build a baseline stock-sale TaxInput; override fields per test."""
    defaults = dict(
        transaction_form=TransactionForm.STOCK_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.C_CORP,
        seller_type=SellerType.INDIVIDUAL,
        percent_acquired=Decimal("100"),
        election_made=ElectionType.NONE,
    )
    defaults.update(overrides)
    return TaxInput(**defaults)


def _route(result, rule_id: RuleID):
    """Find one RouteAvailability by rule_id across all buckets."""
    for ra in result.all_routes():
        if ra.rule_id == rule_id:
            return ra
    return None


def _passed(name: str):
    print(f"  PASS: {name}")


def _failed(name: str, msg: str):
    raise AssertionError(f"FAIL: {name}: {msg}")


# ---------------------------------------------------------------------------
# Matrix row 1: C corp, individual sellers, corporate buyer
# Expected: §338(g) available, plain stock available; §338(h)(10) and §336(e) unavailable
# ---------------------------------------------------------------------------

def test_row1_ccorp_individual_seller_corp_buyer():
    ti = _stock_deal_base(
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.C_CORP,
        seller_type=SellerType.INDIVIDUAL,
        percent_acquired=Decimal("100"),
    )
    r = classify_eligibility(ti)

    assert r.in_scope, "stock sale must be in scope"
    assert _route(r, RuleID.R_338G_1).status == AvailabilityStatus.AVAILABLE, \
        "§338(g) should be available"
    assert _route(r, RuleID.R_STOCK_NOELECT).status == AvailabilityStatus.AVAILABLE, \
        "plain stock always available"
    assert _route(r, RuleID.R_338H10_1).status == AvailabilityStatus.UNAVAILABLE, \
        "§338(h)(10) unavailable — individual seller"
    assert _route(r, RuleID.R_336E_1).status == AvailabilityStatus.UNAVAILABLE, \
        "§336(e) unavailable — individual seller"

    # Verify the reason for §338(h)(10) unavailability cites seller type
    h10 = _route(r, RuleID.R_338H10_1)
    assert any("individual" in n for n in h10.negative_conditions_fired), \
        "§338(h)(10) should flag individual seller as blocker"

    _passed("Row 1: C corp + individual seller + corp buyer → §338(g) + plain only")


# ---------------------------------------------------------------------------
# Matrix row 2: C corp, non-consolidated corporate seller (AFFILIATE), corp buyer
# Expected: §338(g) + §338(h)(10) available; §336(e) UNAVAILABLE (QSP overlap);
#           plain stock always available
# ---------------------------------------------------------------------------

def test_row2_ccorp_affiliate_seller_corp_buyer_qsp_blocks_336e():
    ti = _stock_deal_base(
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.C_CORP,
        seller_type=SellerType.AFFILIATE,
        percent_acquired=Decimal("100"),
    )
    r = classify_eligibility(ti)

    assert _route(r, RuleID.R_338G_1).status == AvailabilityStatus.AVAILABLE
    assert _route(r, RuleID.R_338H10_1).status == AvailabilityStatus.AVAILABLE
    assert _route(r, RuleID.R_336E_1).status == AvailabilityStatus.UNAVAILABLE, \
        "§336(e) blocked by QSP overlap rule when buyer is corp + 80%+"
    assert _route(r, RuleID.R_STOCK_NOELECT).status == AvailabilityStatus.AVAILABLE

    # Verify QSP overlap cited
    s336e = _route(r, RuleID.R_336E_1)
    assert any("QSP" in n or "qsp" in n.lower() for n in s336e.negative_conditions_fired), \
        "§336(e) should cite QSP overlap"

    _passed("Row 2: C corp + affiliate seller + corp buyer → QSP overlap blocks §336(e)")


# ---------------------------------------------------------------------------
# Matrix row 3: C corp consolidated sub, corporate buyer
# Expected: §338(h)(10) available; §338(g) available but dominated;
#           §336(e) UNAVAILABLE (QSP overlap)
# ---------------------------------------------------------------------------

def test_row3_ccorp_consolidated_sub_corp_buyer():
    ti = _stock_deal_base(
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.C_CORP,
        seller_type=SellerType.CONSOLIDATED_GROUP,
        consolidated_group_status=True,
        percent_acquired=Decimal("100"),
    )
    r = classify_eligibility(ti)

    assert _route(r, RuleID.R_338H10_1).status == AvailabilityStatus.AVAILABLE
    assert _route(r, RuleID.R_338G_1).status == AvailabilityStatus.AVAILABLE
    assert _route(r, RuleID.R_336E_1).status == AvailabilityStatus.UNAVAILABLE

    _passed("Row 3: C corp consolidated sub + corp buyer → §338(h)(10) available, §336(e) blocked")


# ---------------------------------------------------------------------------
# NEW — my disagreement with Blue J: consolidated sub sold to NON-CORPORATE buyer.
# Blue J claimed §336(e) is categorically unavailable for consolidated group
# sales. I assert per Reg. §1.336-1(b)(3)/(b)(6) it IS available when buyer
# is non-corporate, because no QSP exists.
# ---------------------------------------------------------------------------

def test_consolidated_sub_to_partnership_buyer_336e_available():
    ti = _stock_deal_base(
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.PARTNERSHIP,  # non-corporate — PE fund vehicle
        seller_type=SellerType.CONSOLIDATED_GROUP,
        consolidated_group_status=True,
        percent_acquired=Decimal("100"),
    )
    r = classify_eligibility(ti)

    # §338 elections unavailable (buyer not corp)
    assert _route(r, RuleID.R_338G_1).status == AvailabilityStatus.UNAVAILABLE
    assert _route(r, RuleID.R_338H10_1).status == AvailabilityStatus.UNAVAILABLE

    # §336(e) SHOULD be available — no QSP because no purchasing corporation
    s336e = _route(r, RuleID.R_336E_1)
    assert s336e.status == AvailabilityStatus.AVAILABLE, \
        "§336(e) IS available for consolidated sub sold to non-corp buyer " \
        "(no purchasing corporation → no QSP → no overlap block). " \
        "This is the key case where my engine implementation diverges from " \
        "Blue J's categorical simplification. Authority: §338(d)(1) (QSP " \
        "requires purchasing corporation); Reg. §1.336-1(b)(6)(ii)(A) " \
        "(overlap rule applies only when both QSP and QSD exist)."
    # Verify the reason chain mentions non-corp buyer as POSITIVE condition
    assert any("no purchasing corporation" in rs or "no QSP" in rs
               for rs in s336e.positive_conditions_met), \
        "§336(e) should flag 'no purchasing corporation → no QSP' as its key advantage"

    _passed("Consolidated sub + partnership buyer → §336(e) AVAILABLE (disagrees w/ Blue J)")


# ---------------------------------------------------------------------------
# Matrix row 4: S corp, unanimous consent, corporate buyer
# Expected: §338(h)(10) + §336(e) (QSP overlap blocks!) + §338(g) (dominated)
# Wait — §336(e) here is ALSO blocked by QSP overlap. Let me re-verify.
# S corp target, corp buyer, 100% stock sale: QSP exists → §336(e) blocked.
# So matrix row 4 should be: §338(h)(10) + §338(g) + plain. Not §336(e).
# ---------------------------------------------------------------------------

def test_row4_scorp_consent_corp_buyer():
    ti = _stock_deal_base(
        target_entity_type=EntityType.S_CORP,
        buyer_entity_type=EntityType.C_CORP,
        seller_type=SellerType.S_CORP_SHAREHOLDERS,
        s_corp_all_shareholder_consent=True,
        percent_acquired=Decimal("100"),
    )
    r = classify_eligibility(ti)

    assert _route(r, RuleID.R_338H10_1).status == AvailabilityStatus.AVAILABLE
    assert _route(r, RuleID.R_338G_1).status == AvailabilityStatus.AVAILABLE, \
        "§338(g) on S corp is legally available (though economically dominated)"
    assert _route(r, RuleID.R_336E_1).status == AvailabilityStatus.UNAVAILABLE, \
        "§336(e) blocked by QSP overlap when corp buyer + 80%+"

    # Verify §338(g) reasons mention domination/double-tax warning
    s338g = _route(r, RuleID.R_338G_1)
    assert any("dominated" in rs.lower() or "disadvantaged" in rs.lower()
               for rs in s338g.reasons), \
        "§338(g) on S corp should warn of domination vs §338(h)(10)"

    _passed("Row 4: S corp + consent + corp buyer → §338(h)(10) preferred, §336(e) blocked")


# ---------------------------------------------------------------------------
# Matrix row 5: S corp, unanimous consent, NON-CORPORATE buyer
# Expected: §336(e) + plain stock. §338 paths unavailable (buyer not corp).
# This is the classic PE-fund-buys-S-corp scenario.
# ---------------------------------------------------------------------------

def test_row5_scorp_consent_noncorp_buyer():
    ti = _stock_deal_base(
        target_entity_type=EntityType.S_CORP,
        buyer_entity_type=EntityType.PARTNERSHIP,  # PE fund
        seller_type=SellerType.S_CORP_SHAREHOLDERS,
        s_corp_all_shareholder_consent=True,
        percent_acquired=Decimal("100"),
    )
    r = classify_eligibility(ti)

    assert _route(r, RuleID.R_338G_1).status == AvailabilityStatus.UNAVAILABLE
    assert _route(r, RuleID.R_338H10_1).status == AvailabilityStatus.UNAVAILABLE
    assert _route(r, RuleID.R_336E_1).status == AvailabilityStatus.AVAILABLE, \
        "§336(e) is the key path when buyer is non-corp"
    assert _route(r, RuleID.R_STOCK_NOELECT).status == AvailabilityStatus.AVAILABLE

    _passed("Row 5: S corp + PE buyer → §336(e) available (the marquee §336(e) use case)")


# ---------------------------------------------------------------------------
# Matrix row 6: S corp, PARTIAL consent (at least one holdout)
# Expected: plain stock only. §338(h)(10) and §336(e) both INVALID.
# ---------------------------------------------------------------------------

def test_row6_scorp_partial_consent():
    ti = _stock_deal_base(
        target_entity_type=EntityType.S_CORP,
        buyer_entity_type=EntityType.C_CORP,
        seller_type=SellerType.S_CORP_SHAREHOLDERS,
        s_corp_all_shareholder_consent=False,  # at least one holdout
        percent_acquired=Decimal("100"),
    )
    r = classify_eligibility(ti)

    assert _route(r, RuleID.R_338H10_1).status == AvailabilityStatus.UNAVAILABLE
    assert _route(r, RuleID.R_336E_1).status == AvailabilityStatus.UNAVAILABLE
    assert _route(r, RuleID.R_STOCK_NOELECT).status == AvailabilityStatus.AVAILABLE

    # §338(g) is unilateral (buyer-only), so consent failure does NOT block it.
    # On an S corp target §338(g) is technically available (economically bad).
    assert _route(r, RuleID.R_338G_1).status == AvailabilityStatus.AVAILABLE, \
        "§338(g) is unilateral — shareholder consent irrelevant"

    _passed("Row 6: S corp + partial consent → §338(h)(10) / §336(e) blocked, §338(g) unaffected")


# ---------------------------------------------------------------------------
# Below-80% — QSP/QSD threshold fails, all election paths UNAVAILABLE
# ---------------------------------------------------------------------------

def test_below_80pct_all_elections_unavailable():
    ti = _stock_deal_base(
        target_entity_type=EntityType.S_CORP,
        buyer_entity_type=EntityType.C_CORP,
        seller_type=SellerType.S_CORP_SHAREHOLDERS,
        s_corp_all_shareholder_consent=True,
        percent_acquired=Decimal("60"),  # below 80% threshold
    )
    r = classify_eligibility(ti)

    assert _route(r, RuleID.R_338G_1).status == AvailabilityStatus.UNAVAILABLE
    assert _route(r, RuleID.R_338H10_1).status == AvailabilityStatus.UNAVAILABLE
    assert _route(r, RuleID.R_336E_1).status == AvailabilityStatus.UNAVAILABLE
    assert _route(r, RuleID.R_STOCK_NOELECT).status == AvailabilityStatus.AVAILABLE

    _passed("Below 80%: all election paths UNAVAILABLE; plain stock only")


# ---------------------------------------------------------------------------
# Missing seller_type — §338(h)(10) and §336(e) should be CONDITIONALLY_AVAILABLE
# with 'seller_type' in missing_facts. §338(g) still AVAILABLE (seller_type
# irrelevant for §338(g)).
# ---------------------------------------------------------------------------

def test_missing_seller_type_produces_conditional_availability():
    """
    When seller_type is unknown, routes that depend on seller type
    (§338(h)(10), §336(e)) become CONDITIONALLY_AVAILABLE.
    §338(g) is unaffected (seller_type doesn't gate §338(g)).

    We use a NON-CORPORATE buyer here so §336(e) isn't blocked by the QSP
    overlap rule. With a corporate buyer + 80%+, QSP overlap definitively
    blocks §336(e) regardless of whether seller_type is known — so we
    wouldn't be isolating the "missing seller_type" variable.
    """
    ti = _stock_deal_base(
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.PARTNERSHIP,  # non-corp → no QSP overlap
        seller_type=None,                # unknown at extraction time
        percent_acquired=Decimal("100"),
    )
    r = classify_eligibility(ti)

    h10 = _route(r, RuleID.R_338H10_1)
    # §338(h)(10) requires corp buyer AND qualifying seller — buyer is
    # non-corp so this is UNAVAILABLE regardless of seller_type
    assert h10.status == AvailabilityStatus.UNAVAILABLE, \
        "§338(h)(10) should be UNAVAILABLE — non-corp buyer"

    s336e = _route(r, RuleID.R_336E_1)
    assert s336e.status == AvailabilityStatus.CONDITIONALLY_AVAILABLE, \
        f"§336(e) should be CONDITIONAL on missing seller_type when buyer is non-corp; got {s336e.status}"
    assert "seller_type" in s336e.missing_facts

    # §338(g) unavailable (non-corp buyer), NOT because of seller_type
    s338g = _route(r, RuleID.R_338G_1)
    assert s338g.status == AvailabilityStatus.UNAVAILABLE

    # Gating facts aggregation should include seller_type (from §336(e))
    assert "seller_type" in r.gating_facts_needed

    _passed("Missing seller_type + non-corp buyer: §336(e) CONDITIONAL with seller_type flagged")


# ---------------------------------------------------------------------------
# S corp target, missing consent field — CONDITIONAL for §338(h)(10) / §336(e)
# ---------------------------------------------------------------------------

def test_scorp_missing_consent_conditional():
    ti = _stock_deal_base(
        target_entity_type=EntityType.S_CORP,
        buyer_entity_type=EntityType.C_CORP,
        seller_type=SellerType.S_CORP_SHAREHOLDERS,
        s_corp_all_shareholder_consent=None,  # unknown
        percent_acquired=Decimal("100"),
    )
    r = classify_eligibility(ti)

    h10 = _route(r, RuleID.R_338H10_1)
    assert h10.status == AvailabilityStatus.CONDITIONALLY_AVAILABLE
    assert "s_corp_all_shareholder_consent" in h10.missing_facts

    _passed("S corp missing consent: §338(h)(10) CONDITIONAL with consent flagged")


# ---------------------------------------------------------------------------
# §351 rollover — should produce CONDITIONAL for §338(g) and §336(e)
# ---------------------------------------------------------------------------

def test_section_351_stock_issued_triggers_conditional_for_336e_only():
    """
    The locked routing engine's _route_338g() does NOT test §351. Only
    _route_336e() does (to evaluate the QSP overlap rule). Package 9
    mirrors this: §351 triggers CONDITIONAL for §336(e) only.

    Spec Section 1 lines 205-224 indicate §351 affects 'purchase' status
    generally — so arguably §338(g) should also test §351 — but that is a
    statutory precision improvement that must be made symmetrically in
    both layers via a cross-package change. Tracked as a follow-up.
    """
    ti = _stock_deal_base(
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.C_CORP,
        seller_type=SellerType.C_CORP,
        percent_acquired=Decimal("100"),
        section_351_stock_issued=True,   # rollover equity issued
    )
    r = classify_eligibility(ti)

    # §338(g) does NOT test §351 (mirrors routing engine)
    s338g = _route(r, RuleID.R_338G_1)
    assert s338g.status == AvailabilityStatus.AVAILABLE, \
        "§338(g) does not test §351 in current baseline"

    # §336(e) DOES test §351 (mirrors routing engine)
    s336e = _route(r, RuleID.R_336E_1)
    assert s336e.status == AvailabilityStatus.CONDITIONALLY_AVAILABLE, \
        "§336(e) should be CONDITIONAL pending §351 control determination"
    assert "section_351_control_determination" in s336e.missing_facts

    _passed("§351 rollover: §336(e) CONDITIONAL; §338(g) unaffected (mirrors routing engine)")


# ---------------------------------------------------------------------------
# Foreign buyer — ambiguous corporate status triggers CONDITIONAL
# ---------------------------------------------------------------------------

def test_foreign_buyer_treated_as_non_corp():
    """
    Per the locked routing engine (line 206 of routing/engine.py),
    EntityType.FOREIGN is NOT in (C_CORP, S_CORP) → treated as non-corporate.

    Planning classifier mirrors this. A future cross-package change could
    harmonize both layers to a more nuanced treatment (foreign entity that
    is classified as a corp under U.S. rules CAN be a §338 purchaser), but
    that would be a coordinated refactor, not silent drift inside Package 9.
    """
    ti = _stock_deal_base(
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.FOREIGN,
        seller_type=SellerType.C_CORP,
        percent_acquired=Decimal("100"),
    )
    r = classify_eligibility(ti)

    s338g = _route(r, RuleID.R_338G_1)
    assert s338g.status == AvailabilityStatus.UNAVAILABLE, \
        "Foreign buyer → §338(g) UNAVAILABLE per routing engine baseline"

    s338h10 = _route(r, RuleID.R_338H10_1)
    assert s338h10.status == AvailabilityStatus.UNAVAILABLE, \
        "Foreign buyer → §338(h)(10) UNAVAILABLE per routing engine baseline"

    # §336(e) should be AVAILABLE (foreign/non-corp buyer → no QSP overlap,
    # assuming other conditions met). C_CORP seller qualifies.
    s336e = _route(r, RuleID.R_336E_1)
    assert s336e.status == AvailabilityStatus.AVAILABLE, \
        "Foreign buyer doesn't create QSP → §336(e) available if other facts qualify"

    _passed("Foreign buyer: §338 routes UNAVAILABLE (mirrors routing engine); §336(e) AVAILABLE")


# ---------------------------------------------------------------------------
# Non-corporate target → all election paths UNAVAILABLE.
# (Partnership target on STOCK_SALE is a malformed input but the classifier
# should handle it gracefully.)
# ---------------------------------------------------------------------------

def test_noncorp_target_blocks_all_elections():
    ti = _stock_deal_base(
        target_entity_type=EntityType.PARTNERSHIP,
        buyer_entity_type=EntityType.C_CORP,
        seller_type=SellerType.PARTNERSHIP,
        percent_acquired=Decimal("100"),
    )
    r = classify_eligibility(ti)

    assert _route(r, RuleID.R_338G_1).status == AvailabilityStatus.UNAVAILABLE
    assert _route(r, RuleID.R_338H10_1).status == AvailabilityStatus.UNAVAILABLE
    assert _route(r, RuleID.R_336E_1).status == AvailabilityStatus.UNAVAILABLE

    _passed("Non-corp target on STOCK_SALE: all election paths UNAVAILABLE")


# ---------------------------------------------------------------------------
# Bucket invariants — mutually exclusive, no duplicates across buckets,
# all four routes accounted for
# ---------------------------------------------------------------------------

def test_bucket_invariants():
    ti = _stock_deal_base(
        target_entity_type=EntityType.S_CORP,
        buyer_entity_type=EntityType.C_CORP,
        seller_type=SellerType.S_CORP_SHAREHOLDERS,
        s_corp_all_shareholder_consent=True,
        percent_acquired=Decimal("100"),
    )
    r = classify_eligibility(ti)

    all_rule_ids = [ra.rule_id for ra in r.all_routes()]
    assert len(all_rule_ids) == 4, \
        f"Expected 4 routes, got {len(all_rule_ids)}: {all_rule_ids}"

    # No duplicates
    assert len(set(all_rule_ids)) == 4, "Duplicate routes across buckets"

    # All four expected rule IDs present
    expected = {RuleID.R_338G_1, RuleID.R_338H10_1, RuleID.R_336E_1, RuleID.R_STOCK_NOELECT}
    assert set(all_rule_ids) == expected, f"Missing rules: {expected - set(all_rule_ids)}"

    _passed("Bucket invariants: exactly 4 routes, no duplicates, complete coverage")


# ---------------------------------------------------------------------------
# Out-of-scope transaction forms: in_scope = False
# ---------------------------------------------------------------------------

def test_asset_sale_out_of_scope():
    ti = _stock_deal_base(transaction_form=TransactionForm.ASSET_SALE)
    r = classify_eligibility(ti)
    assert not r.in_scope
    assert r.scope_note is not None
    assert "single route" in r.scope_note or "1060" in r.scope_note.lower() or "R-1060" in r.scope_note
    _passed("Asset sale: in_scope=False with scope_note")


def test_partnership_sale_scheduled_as_package_14():
    """Package 14 landed — partnership-interest sale is now in-scope for
    planning, with R-743B-Adjustment, R-PSHIP-NOELECT, R-743B-Mandatory,
    R-TIERED-743B, and R-PSHIP-MERGER-708 classified. Prior Build 3 behavior
    (in_scope=False, scope_note points to Package 14) is superseded."""
    ti = _stock_deal_base(transaction_form=TransactionForm.PARTNERSHIP_INTEREST_SALE)
    r = classify_eligibility(ti)
    assert r.in_scope, "partnership-interest sale should now be in-scope after Package 14"
    # total routes classified across the three buckets should be the five
    # Package 14 partnership routes — no stock-deal routes should leak in
    total_routes = len(r.available) + len(r.conditionally_available) + len(r.unavailable)
    assert total_routes == 5, \
        f"expected 5 partnership routes classified, got {total_routes}"
    _passed("Partnership sale: in_scope=True post-Package 14; 5 routes classified")


def test_smllc_sale_out_of_scope():
    ti = _stock_deal_base(transaction_form=TransactionForm.SMLLC_INTEREST_SALE)
    r = classify_eligibility(ti)
    assert not r.in_scope
    _passed("SMLLC sale: in_scope=False (single-route DE-1)")


# ---------------------------------------------------------------------------
# Gating facts aggregation — two routes with same missing fact should
# produce one entry in gating_facts_needed, not two
# ---------------------------------------------------------------------------

def test_gating_facts_deduplicated():
    ti = _stock_deal_base(
        target_entity_type=EntityType.S_CORP,
        buyer_entity_type=EntityType.C_CORP,
        seller_type=None,                # missing — both §338(h)(10) and §336(e) flag
        s_corp_all_shareholder_consent=None,  # also missing
        percent_acquired=Decimal("100"),
    )
    r = classify_eligibility(ti)

    # seller_type should appear exactly once
    assert r.gating_facts_needed.count("seller_type") == 1, \
        "seller_type should be deduplicated across routes"
    assert "s_corp_all_shareholder_consent" in r.gating_facts_needed

    _passed("Gating facts: deduplicated across routes")


# ---------------------------------------------------------------------------
# TEST-HARDENING — additions per ChatGPT Package 9 review
# ---------------------------------------------------------------------------

# TEST-HARDENING #2: stale gating_facts regression
# Exact fact pattern ChatGPT supplied in the finding 3 test case.
def test_gating_facts_excludes_unavailable_routes():
    """
    Regression test for finding 3: if a route accumulates missing_facts but
    subsequently becomes UNAVAILABLE via a hard blocker, those missing_facts
    must NOT propagate to gating_facts_needed.

    Fact pattern: corp buyer, seller_type=None, percent_acquired=60.
      §338(h)(10) reads seller_type=None → adds 'seller_type' to missing_facts
                   then hits 80% gate → UNAVAILABLE
      §336(e) same path → UNAVAILABLE
    Neither route ends CONDITIONAL; gating_facts_needed should be empty.
    Supplying seller_type would NOT change the outcome (80% gate still blocks).
    """
    ti = _stock_deal_base(
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.C_CORP,
        seller_type=None,
        percent_acquired=Decimal("60"),
    )
    r = classify_eligibility(ti)

    assert _route(r, RuleID.R_338H10_1).status == AvailabilityStatus.UNAVAILABLE
    assert _route(r, RuleID.R_336E_1).status == AvailabilityStatus.UNAVAILABLE

    assert r.gating_facts_needed == [], \
        f"gating_facts_needed must be empty when no conditional routes exist; " \
        f"got {r.gating_facts_needed}. 80% gate hard-blocks both routes; " \
        f"supplying seller_type would not change outcome."

    _passed("Gating facts: stale missing_facts from UNAVAILABLE routes do NOT leak")


# TEST-HARDENING #1: parity harness
# Verify the classifier returns the same eligibility answer as the routing
# engine for a set of canonical fixtures. This would have caught findings 1
# and 2 immediately.
def test_routing_engine_parity():
    """
    For each fixture, the planning classifier's AVAILABLE/UNAVAILABLE status
    for a given election type must match what the routing engine produces
    when that election is tried.

    Parity definition:
      - Planning AVAILABLE      ↔ routing engine returns the corresponding
                                   R-338*-1 / R-336E-1 rule_id (not R_STOCK_NOELECT)
      - Planning UNAVAILABLE    ↔ routing engine returns R_STOCK_NOELECT with
                                   review_required=True
      - Planning CONDITIONAL is a planning-layer concept (missing facts);
                                   the routing engine does not have this state.
                                   CONDITIONAL fixtures are NOT parity-tested here.
    """
    from app.routing.engine import route

    fixtures = [
        # (label, TaxInput kwargs, expected_planning_statuses by rule_id)
        (
            "row1_ccorp_individual_corp_buyer",
            dict(
                target_entity_type=EntityType.C_CORP,
                buyer_entity_type=EntityType.C_CORP,
                seller_type=SellerType.INDIVIDUAL,
                percent_acquired=Decimal("100"),
            ),
            {
                RuleID.R_338G_1: AvailabilityStatus.AVAILABLE,
                RuleID.R_338H10_1: AvailabilityStatus.UNAVAILABLE,
                RuleID.R_336E_1: AvailabilityStatus.UNAVAILABLE,
            },
        ),
        (
            "row3_ccorp_consolidated_corp_buyer",
            dict(
                target_entity_type=EntityType.C_CORP,
                buyer_entity_type=EntityType.C_CORP,
                seller_type=SellerType.CONSOLIDATED_GROUP,
                consolidated_group_status=True,
                percent_acquired=Decimal("100"),
            ),
            {
                RuleID.R_338G_1: AvailabilityStatus.AVAILABLE,
                RuleID.R_338H10_1: AvailabilityStatus.AVAILABLE,
                RuleID.R_336E_1: AvailabilityStatus.UNAVAILABLE,  # QSP overlap
            },
        ),
        (
            "row5_scorp_pe_buyer",
            dict(
                target_entity_type=EntityType.S_CORP,
                buyer_entity_type=EntityType.PARTNERSHIP,
                seller_type=SellerType.S_CORP_SHAREHOLDERS,
                s_corp_all_shareholder_consent=True,
                percent_acquired=Decimal("100"),
            ),
            {
                RuleID.R_338G_1: AvailabilityStatus.UNAVAILABLE,
                RuleID.R_338H10_1: AvailabilityStatus.UNAVAILABLE,
                RuleID.R_336E_1: AvailabilityStatus.AVAILABLE,
            },
        ),
        (
            "foreign_buyer_ccorp_target",
            dict(
                target_entity_type=EntityType.C_CORP,
                buyer_entity_type=EntityType.FOREIGN,
                seller_type=SellerType.C_CORP,
                percent_acquired=Decimal("100"),
            ),
            {
                RuleID.R_338G_1: AvailabilityStatus.UNAVAILABLE,
                RuleID.R_338H10_1: AvailabilityStatus.UNAVAILABLE,
                RuleID.R_336E_1: AvailabilityStatus.AVAILABLE,
            },
        ),
        (
            "below_80pct",
            dict(
                target_entity_type=EntityType.S_CORP,
                buyer_entity_type=EntityType.C_CORP,
                seller_type=SellerType.S_CORP_SHAREHOLDERS,
                s_corp_all_shareholder_consent=True,
                percent_acquired=Decimal("60"),
            ),
            {
                RuleID.R_338G_1: AvailabilityStatus.UNAVAILABLE,
                RuleID.R_338H10_1: AvailabilityStatus.UNAVAILABLE,
                RuleID.R_336E_1: AvailabilityStatus.UNAVAILABLE,
            },
        ),
        (
            "scorp_consent_false",
            dict(
                target_entity_type=EntityType.S_CORP,
                buyer_entity_type=EntityType.C_CORP,
                seller_type=SellerType.S_CORP_SHAREHOLDERS,
                s_corp_all_shareholder_consent=False,
                percent_acquired=Decimal("100"),
            ),
            {
                # §338(g) unaffected by consent (unilateral election)
                RuleID.R_338G_1: AvailabilityStatus.AVAILABLE,
                RuleID.R_338H10_1: AvailabilityStatus.UNAVAILABLE,
                RuleID.R_336E_1: AvailabilityStatus.UNAVAILABLE,
            },
        ),
    ]

    election_for_rule = {
        RuleID.R_338G_1: ElectionType.SEC_338G,
        RuleID.R_338H10_1: ElectionType.SEC_338H10,
        RuleID.R_336E_1: ElectionType.SEC_336E,
    }

    for label, kwargs, expected in fixtures:
        # Run classifier once (no election) to get per-route statuses
        ti_classify = _stock_deal_base(**kwargs)
        classification = classify_eligibility(ti_classify)

        for rule_id, expected_status in expected.items():
            # Classifier side
            ra = _route(classification, rule_id)
            assert ra is not None, f"{label}: rule {rule_id} missing from classification"
            assert ra.status == expected_status, \
                f"{label} / {rule_id}: classifier status mismatch — " \
                f"expected {expected_status}, got {ra.status}"

            # Routing engine side: set election and run
            ti_route = _stock_deal_base(
                election_made=election_for_rule[rule_id],
                **kwargs,
            )
            routing_result = route(ti_route)

            if expected_status == AvailabilityStatus.AVAILABLE:
                assert routing_result.rule_id == rule_id, \
                    f"{label} / {rule_id}: PARITY FAIL — classifier says " \
                    f"AVAILABLE but routing engine returned {routing_result.rule_id}"
            elif expected_status == AvailabilityStatus.UNAVAILABLE:
                assert routing_result.rule_id == RuleID.R_STOCK_NOELECT, \
                    f"{label} / {rule_id}: PARITY FAIL — classifier says " \
                    f"UNAVAILABLE but routing engine returned {routing_result.rule_id}"
                assert routing_result.review_required, \
                    f"{label} / {rule_id}: routing engine should flag review_required " \
                    f"when falling back to R_STOCK_NOELECT"

    _passed(f"Parity harness: {len(fixtures)} fixtures × 3 routes = "
            f"{len(fixtures) * 3} classifier/routing agreements verified")




def run_all():
    tests = [
        test_row1_ccorp_individual_seller_corp_buyer,
        test_row2_ccorp_affiliate_seller_corp_buyer_qsp_blocks_336e,
        test_row3_ccorp_consolidated_sub_corp_buyer,
        test_consolidated_sub_to_partnership_buyer_336e_available,
        test_row4_scorp_consent_corp_buyer,
        test_row5_scorp_consent_noncorp_buyer,
        test_row6_scorp_partial_consent,
        test_below_80pct_all_elections_unavailable,
        test_missing_seller_type_produces_conditional_availability,
        test_scorp_missing_consent_conditional,
        test_section_351_stock_issued_triggers_conditional_for_336e_only,
        test_foreign_buyer_treated_as_non_corp,
        test_noncorp_target_blocks_all_elections,
        test_bucket_invariants,
        test_asset_sale_out_of_scope,
        test_partnership_sale_scheduled_as_package_14,
        test_smllc_sale_out_of_scope,
        test_gating_facts_deduplicated,
        # TEST-HARDENING additions per ChatGPT Package 9 review
        test_gating_facts_excludes_unavailable_routes,
        test_routing_engine_parity,
    ]
    passed = 0
    failed = 0
    for t in tests:
        try:
            t()
            passed += 1
        except AssertionError as e:
            print(f"  FAIL: {t.__name__}: {e}")
            failed += 1
        except Exception as e:
            print(f"  ERROR: {t.__name__}: {type(e).__name__}: {e}")
            failed += 1
    print(f"\n=== RESULTS: {passed} passed, {failed} failed out of {len(tests)} ===")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    run_all()
