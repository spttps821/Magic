"""Tests for Package 14 Tranche 3 — partnership planning scenario-runner extension."""
import sys
import os
from decimal import Decimal
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.shared.enums import (
    TransactionForm,
    EntityType,
    RuleID,
    ElectionType,
)
from app.shared.models import TaxInput
from app.shared.decimal_utils import ZERO
from app.planning.models import (
    AvailabilityStatus,
    PlanningEligibilityResult,
    RouteAvailability,
)
import app.planning.scenario_runner as mod


def _passed(name: str):
    print(f"  PASS: {name}")


def _make_eligibility(*routes):
    r = PlanningEligibilityResult(
        transaction_form=TransactionForm.PARTNERSHIP_INTEREST_SALE,
        in_scope=True,
    )
    for route in routes:
        if route.status == AvailabilityStatus.AVAILABLE:
            r.available.append(route)
        elif route.status == AvailabilityStatus.CONDITIONALLY_AVAILABLE:
            r.conditionally_available.append(route)
        else:
            r.unavailable.append(route)
    return r


def _route(rule_id, election_type, display_name, status=AvailabilityStatus.AVAILABLE):
    return RouteAvailability(
        rule_id=rule_id,
        election_type=election_type,
        display_name=display_name,
        status=status,
    )


def _base_input():
    return TaxInput(
        transaction_form=TransactionForm.PARTNERSHIP_INTEREST_SALE,
        target_entity_type=EntityType.PARTNERSHIP,
        buyer_entity_type=EntityType.INDIVIDUAL,
        purchase_price=Decimal("5000000"),
        transaction_costs_seller=Decimal("100000"),
    )


def test_non_partnership_forms_use_existing_base_path():
    original_single = mod._run_single_scenario

    def fake_single(ti, route, consistency_blocks_run, consistency_warnings, consistency_issues):
        return mod.ScenarioComparison(
            rule_id=route.rule_id,
            election_type=route.election_type,
            display_name="stock-base-path",
        )

    mod._run_single_scenario = fake_single
    try:
        ti = TaxInput(
            transaction_form=TransactionForm.STOCK_SALE,
            target_entity_type=EntityType.C_CORP,
            buyer_entity_type=EntityType.C_CORP,
            purchase_price=Decimal("1000000"),
        )
        eligibility = PlanningEligibilityResult(
            transaction_form=TransactionForm.STOCK_SALE,
            in_scope=True,
            available=[_route(RuleID.R_STOCK_NOELECT, ElectionType.NONE, "Stock sale")],
        )
        out = mod.run_scenarios(ti, eligibility, deal_id="D1", run_id="R1")
        assert len(out.scenarios) == 1
        assert out.scenarios[0].display_name == "stock-base-path"
        _passed("non-partnership forms continue through existing base path")
    finally:
        mod._run_single_scenario = original_single


def test_available_743b_route_executes_and_populates_buyer_kpis():
    original_run_engine = mod.run_engine
    original_validate = mod.validate_consistency
    original_has_errors = mod.has_errors
    original_warnings = mod.issues_as_warnings

    def fake_run_engine(_ti):
        return SimpleNamespace(
            routing=SimpleNamespace(rule_id=RuleID.R_743B_ADJUSTMENT, review_required_reasons=[]),
            computed=True,
            warnings=[],
            buyer_da=SimpleNamespace(npv_tax_shield=Decimal("123456")),
            seller_tax=SimpleNamespace(total_seller_tax=Decimal("250000")),
            sec743b=SimpleNamespace(step_up_amount=Decimal("900000")),
            computation_skipped_reason="",
        )

    mod.run_engine = fake_run_engine
    mod.validate_consistency = lambda _ti: []
    mod.has_errors = lambda _issues: False
    mod.issues_as_warnings = lambda _issues: []

    try:
        ti = _base_input()
        eligibility = _make_eligibility(
            _route(RuleID.R_743B_ADJUSTMENT, ElectionType.SEC_754, "§743(b)")
        )
        out = mod.run_scenarios(ti, eligibility)
        assert len(out.scenarios) == 1
        s = out.scenarios[0]
        assert s.executed is True
        assert s.buyer_npv_tax_shield == Decimal("123456")
        assert s.step_up_amount == Decimal("900000")
        assert s.total_tax_leakage == Decimal("250000")
        assert s.seller_after_tax_proceeds == Decimal("4650000")
        _passed("available §743(b) route executes and populates KPIs")
    finally:
        mod.run_engine = original_run_engine
        mod.validate_consistency = original_validate
        mod.has_errors = original_has_errors
        mod.issues_as_warnings = original_warnings


def test_engine_computed_false_becomes_skipped():
    original_run_engine = mod.run_engine
    original_validate = mod.validate_consistency
    original_has_errors = mod.has_errors
    original_warnings = mod.issues_as_warnings

    mod.run_engine = lambda _ti: SimpleNamespace(
        routing=SimpleNamespace(rule_id=RuleID.R_PSHIP_NOELECT, review_required_reasons=[]),
        computed=False,
        warnings=[],
        computation_skipped_reason="Section 4.9 compute path not available from current engine.",
    )
    mod.validate_consistency = lambda _ti: []
    mod.has_errors = lambda _issues: False
    mod.issues_as_warnings = lambda _issues: []

    try:
        ti = _base_input()
        eligibility = _make_eligibility(
            _route(RuleID.R_PSHIP_NOELECT, ElectionType.NONE, "No §754")
        )
        out = mod.run_scenarios(ti, eligibility)
        s = out.scenarios[0]
        assert s.executed is False
        assert "Section 4.9" in s.skip_reason
        _passed("computed=False path becomes skipped")
    finally:
        mod.run_engine = original_run_engine
        mod.validate_consistency = original_validate
        mod.has_errors = original_has_errors
        mod.issues_as_warnings = original_warnings


def test_route_mismatch_skips_fail_closed():
    original_run_engine = mod.run_engine
    original_validate = mod.validate_consistency
    original_has_errors = mod.has_errors
    original_warnings = mod.issues_as_warnings

    mod.run_engine = lambda _ti: SimpleNamespace(
        routing=SimpleNamespace(rule_id=RuleID.R_PSHIP_NOELECT, review_required_reasons=[]),
        computed=True,
        warnings=[],
        buyer_da=None,
        seller_tax=None,
        computation_skipped_reason="",
    )
    mod.validate_consistency = lambda _ti: []
    mod.has_errors = lambda _issues: False
    mod.issues_as_warnings = lambda _issues: []

    try:
        ti = _base_input()
        eligibility = _make_eligibility(
            _route(RuleID.R_743B_ADJUSTMENT, ElectionType.SEC_754, "§743(b)")
        )
        out = mod.run_scenarios(ti, eligibility)
        s = out.scenarios[0]
        assert s.executed is False
        assert "Route mismatch" in s.skip_reason
        _passed("route mismatch skips fail closed")
    finally:
        mod.run_engine = original_run_engine
        mod.validate_consistency = original_validate
        mod.has_errors = original_has_errors
        mod.issues_as_warnings = original_warnings


def test_conditionals_stay_out_of_comparison_rows():
    original_validate = mod.validate_consistency
    original_has_errors = mod.has_errors
    original_warnings = mod.issues_as_warnings
    try:
        mod.validate_consistency = lambda _ti: []
        mod.has_errors = lambda _issues: False
        mod.issues_as_warnings = lambda _issues: []
        ti = _base_input()
        eligibility = PlanningEligibilityResult(
            transaction_form=TransactionForm.PARTNERSHIP_INTEREST_SALE,
            in_scope=True,
        )
        eligibility.conditionally_available.append(
            _route(RuleID.R_743B_ADJUSTMENT, ElectionType.SEC_754, "§743(b)", AvailabilityStatus.CONDITIONALLY_AVAILABLE)
        )
        out = mod.run_scenarios(ti, eligibility)
        assert out.scenarios == []
        _passed("conditionally available routes stay out of comparison rows")
    finally:
        mod.validate_consistency = original_validate
        mod.has_errors = original_has_errors
        mod.issues_as_warnings = original_warnings


def test_missing_seller_kpis_warning_and_ranking_exclusion():
    original_run_engine = mod.run_engine
    original_validate = mod.validate_consistency
    original_has_errors = mod.has_errors
    original_warnings = mod.issues_as_warnings

    calls = []
    def fake_run_engine(_ti):
        calls.append(True)
        if len(calls) == 1:
            return SimpleNamespace(
                routing=SimpleNamespace(rule_id=RuleID.R_743B_ADJUSTMENT, review_required_reasons=[]),
                computed=True,
                warnings=[],
                buyer_da=SimpleNamespace(npv_tax_shield=Decimal("100")),
                seller_tax=None,
                sec743b=SimpleNamespace(step_up_amount=Decimal("500")),
                computation_skipped_reason="",
            )
        return SimpleNamespace(
            routing=SimpleNamespace(rule_id=RuleID.R_743B_MANDATORY, review_required_reasons=[]),
            computed=True,
            warnings=[],
            buyer_da=SimpleNamespace(npv_tax_shield=Decimal("90")),
            seller_tax=SimpleNamespace(total_seller_tax=Decimal("50")),
            mandatory_743d=SimpleNamespace(step_up_amount=ZERO, step_down_amount=Decimal("400")),
            computation_skipped_reason="",
        )

    mod.run_engine = fake_run_engine
    mod.validate_consistency = lambda _ti: []
    mod.has_errors = lambda _issues: False
    mod.issues_as_warnings = lambda _issues: []

    try:
        ti = _base_input()
        eligibility = _make_eligibility(
            _route(RuleID.R_743B_ADJUSTMENT, ElectionType.SEC_754, "§743(b)"),
            _route(RuleID.R_743B_MANDATORY, ElectionType.NONE, "Mandatory §743(d)")
        )
        out = mod.run_scenarios(ti, eligibility)
        assert len(out.scenarios) == 2

        s0, s1 = out.scenarios
        assert any("Seller-side KPIs unavailable" in w for w in s0.warnings)
        assert s0.total_tax_leakage == ZERO
        assert s0.seller_after_tax_proceeds == ZERO

        assert out.ranking_by_buyer_npv == [0, 1]
        assert out.ranking_by_seller_proceeds == [1]
        assert s0.seller_side_kpis_complete is False
        _passed("seller-side KPI warning and seller-ranking exclusion")
    finally:
        mod.run_engine = original_run_engine
        mod.validate_consistency = original_validate
        mod.has_errors = original_has_errors
        mod.issues_as_warnings = original_warnings


def test_missing_step_up_generates_warning():
    original_run_engine = mod.run_engine
    original_validate = mod.validate_consistency
    original_has_errors = mod.has_errors
    original_warnings = mod.issues_as_warnings

    def fake_run_engine(_ti):
        return SimpleNamespace(
            routing=SimpleNamespace(rule_id=RuleID.R_743B_ADJUSTMENT, review_required_reasons=[]),
            computed=True,
            warnings=[],
            buyer_da=SimpleNamespace(npv_tax_shield=Decimal("123456")),
            seller_tax=SimpleNamespace(total_seller_tax=Decimal("250000")),
            sec743b=SimpleNamespace(),
            computation_skipped_reason="",
        )

    mod.run_engine = fake_run_engine
    mod.validate_consistency = lambda _ti: []
    mod.has_errors = lambda _issues: False
    mod.issues_as_warnings = lambda _issues: []

    try:
        ti = _base_input()
        eligibility = _make_eligibility(
            _route(RuleID.R_743B_ADJUSTMENT, ElectionType.SEC_754, "§743(b)")
        )
        out = mod.run_scenarios(ti, eligibility)
        assert len(out.scenarios) == 1
        s = out.scenarios[0]

        assert s.step_up_amount == ZERO
        assert s.step_down_amount == ZERO
        assert any("Step-up amount unavailable" in w for w in s.warnings)
        _passed("missing step-up generates warning and defaults to zero")
    finally:
        mod.run_engine = original_run_engine
        mod.validate_consistency = original_validate
        mod.has_errors = original_has_errors
        mod.issues_as_warnings = original_warnings




def test_mandatory_743d_end_to_end_executes():
    original_run_engine = mod.run_engine
    original_validate = mod.validate_consistency
    original_has_errors = mod.has_errors
    original_warnings = mod.issues_as_warnings

    def fake_run_engine(_ti):
        return SimpleNamespace(
            routing=SimpleNamespace(rule_id=RuleID.R_743B_MANDATORY, review_required_reasons=[]),
            computed=True,
            warnings=[],
            buyer_da=SimpleNamespace(npv_tax_shield=Decimal("80")),
            seller_tax=SimpleNamespace(total_seller_tax=Decimal("40")),
            mandatory_743d=SimpleNamespace(step_up_amount=ZERO, step_down_amount=Decimal("300000")),
            computation_skipped_reason="",
        )

    mod.run_engine = fake_run_engine
    mod.validate_consistency = lambda _ti: []
    mod.has_errors = lambda _issues: False
    mod.issues_as_warnings = lambda _issues: []

    try:
        ti = _base_input()
        eligibility = _make_eligibility(_route(RuleID.R_743B_MANDATORY, ElectionType.NONE, "Mandatory §743(d)"))
        out = mod.run_scenarios(ti, eligibility)
        s = out.scenarios[0]
        assert s.executed is True
        assert s.step_up_amount == ZERO
        assert s.step_down_amount == Decimal("300000")
        _passed("mandatory §743(d) route executes end-to-end")
    finally:
        mod.run_engine = original_run_engine
        mod.validate_consistency = original_validate
        mod.has_errors = original_has_errors
        mod.issues_as_warnings = original_warnings

def run_all():
    tests = [
        ("Non-partnership base path", test_non_partnership_forms_use_existing_base_path),
        ("Execute available §743(b) route", test_available_743b_route_executes_and_populates_buyer_kpis),
        ("Computed false becomes skipped", test_engine_computed_false_becomes_skipped),
        ("Route mismatch skip", test_route_mismatch_skips_fail_closed),
        ("Conditional routes out of comparison", test_conditionals_stay_out_of_comparison_rows),
        ("Seller KPI warning and ranking exclusion", test_missing_seller_kpis_warning_and_ranking_exclusion),
        ("Missing step-up warning", test_missing_step_up_generates_warning),
        ("Mandatory §743(d) end-to-end", test_mandatory_743d_end_to_end_executes),
    ]

    passed = 0
    failed = 0
    print("\n=== PACKAGE 14 STAGE 3: PARTNERSHIP PLANNING SCENARIO RUNNER TESTS ===\n")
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
