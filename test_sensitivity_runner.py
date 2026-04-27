"""Tests for Package 14 Tranche 4 — partnership planning memo output extension."""
import sys
import os
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.shared.enums import TransactionForm, EntityType, RuleID, ElectionType
from app.shared.models import TaxInput
from app.planning.models import (
    PlanningEligibilityResult,
    RouteAvailability,
    ScenarioComparison,
    PlanningComparison,
    AvailabilityStatus,
)
import app.outputs.planning_memo_builder as mod


def _passed(name: str):
    print(f"  PASS: {name}")


def _base_tax_input(form=TransactionForm.PARTNERSHIP_INTEREST_SALE):
    return TaxInput(
        transaction_form=form,
        target_entity_type=EntityType.PARTNERSHIP if form == TransactionForm.PARTNERSHIP_INTEREST_SALE else EntityType.C_CORP,
        buyer_entity_type=EntityType.INDIVIDUAL,
        purchase_price=Decimal("5000000"),
    )


def _route(rule_id, election_type, display_name, status=AvailabilityStatus.AVAILABLE, missing_facts=None, reasons=None):
    return RouteAvailability(
        rule_id=rule_id,
        election_type=election_type,
        display_name=display_name,
        status=status,
        missing_facts=missing_facts or [],
        reasons=reasons or [],
    )


def _comparison_with_routes(executed_scenarios=None, conditional=None, unavailable=None):
    elig = PlanningEligibilityResult(
        transaction_form=TransactionForm.PARTNERSHIP_INTEREST_SALE,
        in_scope=True,
        available=[],
        conditionally_available=conditional or [],
        unavailable=unavailable or [],
        gating_facts_needed=[],
    )
    comp = PlanningComparison(eligibility=elig)
    comp.scenarios = executed_scenarios or []
    executed_indexes = [i for i, s in enumerate(comp.scenarios) if getattr(s, "executed", False)]
    if executed_indexes:
        comp.ranking_by_buyer_npv = list(executed_indexes)
        comp.ranking_by_seller_proceeds = [
            i for i in executed_indexes
            if not any("Seller-side KPIs unavailable" in w for w in getattr(comp.scenarios[i], "warnings", []))
        ]
    for ra in conditional or []:
        for fact in ra.missing_facts:
            if fact not in comp.eligibility.gating_facts_needed:
                comp.eligibility.gating_facts_needed.append(fact)
    return comp


def test_non_partnership_delegates_when_existing_builder_available():
    original = mod._build_existing_planning_memo
    calls = []

    def fake_builder(comparison, tax_input=None):
        calls.append((comparison, tax_input.transaction_form if tax_input else comparison.eligibility.transaction_form))
        return "delegated memo"

    mod._build_existing_planning_memo = fake_builder
    try:
        ti = _base_tax_input(TransactionForm.STOCK_SALE)
        comp = PlanningComparison(
            eligibility=PlanningEligibilityResult(
                transaction_form=TransactionForm.STOCK_SALE,
                in_scope=True,
            )
        )
        out = mod.build_planning_memo(comp, tax_input=ti)
        assert out == "delegated memo"
        assert calls[0][1] == TransactionForm.STOCK_SALE

        calls.clear()
        out2 = mod.build_planning_memo(comp, tax_input=None)
        assert out2 == "delegated memo"
        assert calls[0][1] == TransactionForm.STOCK_SALE
        _passed("non-partnership forms delegate to existing builder")
    finally:
        mod._build_existing_planning_memo = original


def test_executed_routes_render_comparison_rows_only():
    s1 = ScenarioComparison(
        rule_id=RuleID.R_743B_ADJUSTMENT,
        election_type=ElectionType.SEC_754,
        display_name="§743(b)",
        buyer_npv_tax_shield=Decimal("100"),
        seller_after_tax_proceeds=Decimal("450"),
        total_tax_leakage=Decimal("50"),
        step_up_amount=Decimal("500"),
        executed=True,
    )
    cond = _route(
        RuleID.R_743B_MANDATORY,
        ElectionType.NONE,
        "Mandatory §743(d)",
        AvailabilityStatus.CONDITIONALLY_AVAILABLE,
        missing_facts=["section_754_election"],
        reasons=["Could be available depending on facts."],
    )
    comp = _comparison_with_routes(executed_scenarios=[s1], conditional=[cond])
    text = mod.build_planning_memo(comp, tax_input=_base_tax_input())
    assert "| §743(b) |" in text
    assert "Mandatory §743(d)" in text
    assert text.count("| §743(b) |") == 1
    _passed("executed routes only appear in comparison rows")


def test_conditional_routes_stay_in_eligibility_section():
    cond = _route(
        RuleID.R_743B_ADJUSTMENT,
        ElectionType.SEC_754,
        "§743(b)",
        AvailabilityStatus.CONDITIONALLY_AVAILABLE,
        missing_facts=["section_754_election"],
        reasons=["Election fact missing."],
    )
    comp = _comparison_with_routes(conditional=[cond])
    text = mod.build_planning_memo(comp, tax_input=_base_tax_input())
    assert "## Conditionally Available Routes" in text
    assert "section_754_election" in text
    assert "No executed scenarios to compare." in text
    _passed("conditional routes remain in eligibility section")


def test_seller_kpi_missing_displays_not_available():
    s1 = ScenarioComparison(
        rule_id=RuleID.R_743B_ADJUSTMENT,
        election_type=ElectionType.SEC_754,
        display_name="§743(b)",
        buyer_npv_tax_shield=Decimal("100"),
        seller_after_tax_proceeds=Decimal("0"),
        total_tax_leakage=Decimal("0"),
        step_up_amount=Decimal("500"),
        warnings=[mod.SELLER_KPI_MISSING_WARNING],
        executed=True,
    )
    comp = _comparison_with_routes(executed_scenarios=[s1])
    text = mod.build_planning_memo(comp, tax_input=_base_tax_input())
    assert "Not available" in text
    assert "seller KPIs incomplete" in text
    _passed("seller KPI missing note appears in memo")


def test_no_executed_routes_renders_gating_next_steps():
    cond = _route(
        RuleID.R_743B_ADJUSTMENT,
        ElectionType.SEC_754,
        "§743(b)",
        AvailabilityStatus.CONDITIONALLY_AVAILABLE,
        missing_facts=["section_754_election"],
        reasons=["Missing election fact."],
    )
    comp = _comparison_with_routes(conditional=[cond])
    text = mod.build_planning_memo(comp, tax_input=_base_tax_input())
    assert "No partnership planning scenario could be executed" in text
    assert "To evaluate additional partnership routes" in text
    assert "section_754_election" in text
    _passed("no executed routes still render next-step guidance")


def test_skipped_scenarios_render_skip_reason():
    s1 = ScenarioComparison(
        rule_id=RuleID.R_743B_ADJUSTMENT,
        election_type=ElectionType.SEC_754,
        display_name="§743(b)",
        buyer_npv_tax_shield=Decimal("0"),
        seller_after_tax_proceeds=Decimal("0"),
        total_tax_leakage=Decimal("0"),
        step_up_amount=Decimal("0"),
        executed=False,
        skip_reason="Engine returned computed=False.",
    )
    comp = _comparison_with_routes(executed_scenarios=[s1])
    text = mod.build_planning_memo(comp, tax_input=_base_tax_input())
    assert "## Skipped Scenarios" in text
    assert "Engine returned computed=False." in text
    assert "No executed scenarios to compare." in text
    _passed("skipped scenarios render their skip reason transparently")


def run_all():
    tests = [
        ("Non-partnership delegation", test_non_partnership_delegates_when_existing_builder_available),
        ("Executed routes in comparison rows", test_executed_routes_render_comparison_rows_only),
        ("Conditional routes in eligibility only", test_conditional_routes_stay_in_eligibility_section),
        ("Seller KPI missing display", test_seller_kpi_missing_displays_not_available),
        ("No executed routes guidance", test_no_executed_routes_renders_gating_next_steps),
        ("Skipped scenarios display reason", test_skipped_scenarios_render_skip_reason),
    ]

    passed = 0
    failed = 0
    print("\n=== PACKAGE 14 STAGE 4: PARTNERSHIP PLANNING MEMO OUTPUT TESTS ===\n")
    for name, test_fn in tests:
        try:
            test_fn()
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
