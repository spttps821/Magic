"""Tests for Package 14 Tranche 2 — partnership planning eligibility extension."""
import sys
import os
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.shared.enums import (
    TransactionForm,
    EntityType,
    PartnershipAllocationMethod,
    RuleID,
)
from app.shared.models import TaxInput, AssetDetail
from app.planning.models import AvailabilityStatus
from app.planning.eligibility import classify_eligibility


def _route(result, rule_id):
    for ra in result.all_routes():
        if ra.rule_id == rule_id:
            return ra
    return None


def _passed(name: str):
    print(f"  PASS: {name}")


def test_754_simple_path_available():
    ti = TaxInput(
        transaction_form=TransactionForm.PARTNERSHIP_INTEREST_SALE,
        target_entity_type=EntityType.PARTNERSHIP,
        buyer_entity_type=EntityType.INDIVIDUAL,
        section_754_election=True,
        percent_acquired=Decimal("50"),
        partnership_profits_interest_pct=Decimal("50"),
        partnership_allocation_method=PartnershipAllocationMethod.PRO_RATA,
        partnership_has_704c_property=False,
        purchase_price=Decimal("5000000"),
        asset_classes=[
            AssetDetail(asset_class="II", description="Securities", fmv=Decimal("6000000"), tax_basis=Decimal("5000000")),
        ],
    )
    r = classify_eligibility(ti)

    assert r.in_scope is True
    assert _route(r, RuleID.R_743B_ADJUSTMENT).status == AvailabilityStatus.AVAILABLE
    assert _route(r, RuleID.R_PSHIP_NOELECT).status == AvailabilityStatus.UNAVAILABLE
    _passed("§754 simple path available")


def test_no754_simple_noelect_available():
    ti = TaxInput(
        transaction_form=TransactionForm.PARTNERSHIP_INTEREST_SALE,
        target_entity_type=EntityType.PARTNERSHIP,
        buyer_entity_type=EntityType.INDIVIDUAL,
        section_754_election=False,
        percent_acquired=Decimal("40"),
        partnership_profits_interest_pct=Decimal("40"),
        partnership_allocation_method=PartnershipAllocationMethod.PRO_RATA,
        partnership_has_704c_property=False,
        purchase_price=Decimal("3000000"),
        asset_classes=[
            AssetDetail(asset_class="II", description="Securities", fmv=Decimal("2500000"), tax_basis=Decimal("2400000")),
        ],
    )
    r = classify_eligibility(ti)

    assert _route(r, RuleID.R_PSHIP_NOELECT).status == AvailabilityStatus.AVAILABLE
    assert _route(r, RuleID.R_743B_MANDATORY).status == AvailabilityStatus.UNAVAILABLE
    _passed("No-§754 simple no-election path available")


def test_no754_mandatory_available_when_aggregate_bil_exceeds_threshold():
    ti = TaxInput(
        transaction_form=TransactionForm.PARTNERSHIP_INTEREST_SALE,
        target_entity_type=EntityType.PARTNERSHIP,
        buyer_entity_type=EntityType.INDIVIDUAL,
        section_754_election=False,
        percent_acquired=Decimal("25"),
        partnership_profits_interest_pct=Decimal("25"),
        partnership_allocation_method=PartnershipAllocationMethod.PRO_RATA,
        partnership_has_704c_property=False,
        purchase_price=Decimal("1000000"),
        asset_classes=[
            AssetDetail(asset_class="II", description="Depressed asset", fmv=Decimal("200000"), tax_basis=Decimal("600000")),
        ],
    )
    r = classify_eligibility(ti)

    assert _route(r, RuleID.R_743B_MANDATORY).status == AvailabilityStatus.AVAILABLE
    assert _route(r, RuleID.R_PSHIP_NOELECT).status == AvailabilityStatus.UNAVAILABLE
    _passed("Mandatory §743(d) route available on aggregate BIL trigger")


def test_tiered_route_conditionally_available():
    ti = TaxInput(
        transaction_form=TransactionForm.PARTNERSHIP_INTEREST_SALE,
        target_entity_type=EntityType.PARTNERSHIP,
        buyer_entity_type=EntityType.INDIVIDUAL,
        section_754_election=True,
        target_holds_partnership_interest=True,
        percent_acquired=Decimal("40"),
        partnership_profits_interest_pct=Decimal("40"),
        partnership_allocation_method=PartnershipAllocationMethod.PRO_RATA,
        purchase_price=Decimal("4000000"),
    )
    r = classify_eligibility(ti)

    assert _route(r, RuleID.R_TIERED_743B).status == AvailabilityStatus.CONDITIONALLY_AVAILABLE
    assert _route(r, RuleID.R_743B_ADJUSTMENT).status == AvailabilityStatus.UNAVAILABLE
    _passed("Tiered route classified as comparison-deferred / conditional")


def test_merger_route_conditionally_available():
    ti = TaxInput(
        transaction_form=TransactionForm.PARTNERSHIP_INTEREST_SALE,
        target_entity_type=EntityType.PARTNERSHIP,
        buyer_entity_type=EntityType.INDIVIDUAL,
        section_754_election=False,
        partnership_merger_flag=True,
        percent_acquired=Decimal("50"),
        partnership_profits_interest_pct=Decimal("50"),
        partnership_allocation_method=PartnershipAllocationMethod.PRO_RATA,
        purchase_price=Decimal("5000000"),
    )
    r = classify_eligibility(ti)

    assert _route(r, RuleID.R_PSHIP_MERGER_708).status == AvailabilityStatus.CONDITIONALLY_AVAILABLE
    _passed("Partnership merger route classified as comparison-deferred / conditional")


def test_704c_or_waterfall_fail_closed():
    ti = TaxInput(
        transaction_form=TransactionForm.PARTNERSHIP_INTEREST_SALE,
        target_entity_type=EntityType.PARTNERSHIP,
        buyer_entity_type=EntityType.INDIVIDUAL,
        section_754_election=True,
        percent_acquired=Decimal("50"),
        partnership_profits_interest_pct=Decimal("50"),
        partnership_allocation_method=PartnershipAllocationMethod.WATERFALL,
        partnership_has_704c_property=True,
        purchase_price=Decimal("5000000"),
        asset_classes=[
            AssetDetail(asset_class="II", description="Asset", fmv=Decimal("6000000"), tax_basis=Decimal("5000000")),
        ],
    )
    r = classify_eligibility(ti)

    route = _route(r, RuleID.R_743B_ADJUSTMENT)
    assert route.status == AvailabilityStatus.CONDITIONALLY_AVAILABLE
    assert len(route.reasons) >= 1
    _passed("704(c)/waterfall facts fail closed")



def test_missing_754_fact_sets_conditional_both_routes():
    ti = TaxInput(
        transaction_form=TransactionForm.PARTNERSHIP_INTEREST_SALE,
        target_entity_type=EntityType.PARTNERSHIP,
        buyer_entity_type=EntityType.INDIVIDUAL,
        section_754_election=None,
        percent_acquired=Decimal("25"),
        partnership_profits_interest_pct=Decimal("25"),
        partnership_allocation_method=PartnershipAllocationMethod.PRO_RATA,
        partnership_has_704c_property=False,
        purchase_price=Decimal("1000000"),
        asset_classes=[
            AssetDetail(asset_class="II", description="Securities", fmv=Decimal("1000000"), tax_basis=Decimal("900000")),
        ],
    )
    r = classify_eligibility(ti)

    assert _route(r, RuleID.R_743B_ADJUSTMENT).status == AvailabilityStatus.CONDITIONALLY_AVAILABLE
    assert _route(r, RuleID.R_PSHIP_NOELECT).status == AvailabilityStatus.CONDITIONALLY_AVAILABLE
    assert "section_754_election" in r.gating_facts_needed
    _passed("missing §754 fact makes both simple routes conditional")


def run_all():
    tests = [
        ("754 simple path", test_754_simple_path_available),
        ("no754 simple noelect", test_no754_simple_noelect_available),
        ("mandatory BIL trigger", test_no754_mandatory_available_when_aggregate_bil_exceeds_threshold),
        ("tiered conditional", test_tiered_route_conditionally_available),
        ("merger conditional", test_merger_route_conditionally_available),
        ("704c/waterfall fail closed", test_704c_or_waterfall_fail_closed),
    ]
    passed = 0
    failed = 0
    print("\n=== PACKAGE 14 STAGE 2: PARTNERSHIP PLANNING ELIGIBILITY TESTS ===\n")
    for name, fn in tests:
        try:
            fn()
            passed += 1
        except AssertionError as e:
            print(f"  FAIL: {name} — {e}")
            failed += 1
        except Exception as e:
            print(f"  ERROR: {name} — {type(e).__name__}: {e}")
            failed += 1
    print(f"\n=== RESULTS: {passed} passed, {failed} failed out of {len(tests)} ===")
    return failed == 0


if __name__ == "__main__":
    success = run_all()
    sys.exit(0 if success else 1)
