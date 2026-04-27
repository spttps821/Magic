"""Tests for Package 14 Tranche 6 — integration hardening."""
import os
import sys
import tempfile
from decimal import Decimal
from types import SimpleNamespace

from openpyxl import Workbook, load_workbook

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.shared.enums import (
    TransactionForm,
    EntityType,
    RuleID,
    ElectionType,
)
from app.shared.models import TaxInput
from app.planning.models import (
    PlanningEligibilityResult,
    RouteAvailability,
    ScenarioComparison,
    PlanningComparison,
    AvailabilityStatus,
)
import app.planning.scenario_runner as runner_mod
import app.outputs.planning_memo_builder as memo_mod
import app.outputs.workbook_builder as workbook_mod


def _passed(name: str):
    print(f"  PASS: {name}")


def _base_input():
    return TaxInput(
        transaction_form=TransactionForm.PARTNERSHIP_INTEREST_SALE,
        target_entity_type=EntityType.PARTNERSHIP,
        buyer_entity_type=EntityType.INDIVIDUAL,
        purchase_price=Decimal("5000000"),
        transaction_costs_seller=Decimal("100000"),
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


def _workbook_values(path: str):
    wb = load_workbook(path)
    ws = wb[workbook_mod.SHEET_NAME]
    out = []
    for row in ws.iter_rows(values_only=True):
        out.extend([v for v in row if v not in (None, "")])
    return out


def test_executed_route_flows_runner_to_memo_and_workbook():
    orig_run_engine = runner_mod.run_engine
    orig_validate = runner_mod.validate_consistency
    orig_has_errors = runner_mod.has_errors
    orig_issues_as_warnings = runner_mod.issues_as_warnings
    orig_base_workbook = workbook_mod._build_existing_workbook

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

    def fake_base_workbook(engine_result, tax_input, output_path):
        wb = Workbook()
        wb.active.title = "Inputs_Assumptions"
        wb.save(output_path)
        return output_path

    runner_mod.run_engine = fake_run_engine
    runner_mod.validate_consistency = lambda _ti: []
    runner_mod.has_errors = lambda _issues: False
    runner_mod.issues_as_warnings = lambda _issues: []
    workbook_mod._build_existing_workbook = fake_base_workbook

    try:
        ti = _base_input()
        eligibility = PlanningEligibilityResult(
            transaction_form=TransactionForm.PARTNERSHIP_INTEREST_SALE,
            in_scope=True,
            available=[_route(RuleID.R_743B_ADJUSTMENT, ElectionType.SEC_754, "§743(b)")],
        )
        comparison = runner_mod.run_scenarios(ti, eligibility)
        memo = memo_mod.build_planning_memo(comparison, tax_input=ti)

        fd, path = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
        workbook_mod.build_workbook(None, ti, path, planning_comparison=comparison)
        values = _workbook_values(path)

        assert len(comparison.scenarios) == 1
        assert comparison.scenarios[0].executed is True
        assert comparison.scenarios[0].buyer_npv_tax_shield == Decimal("123456")
        assert comparison.scenarios[0].step_up_amount == Decimal("900000")
        assert "| §743(b) |" in memo
        assert "Route Comparison" in values
        assert "§743(b)" in values
        os.remove(path)
        _passed("executed route flows through runner, memo, workbook")
    finally:
        runner_mod.run_engine = orig_run_engine
        runner_mod.validate_consistency = orig_validate
        runner_mod.has_errors = orig_has_errors
        runner_mod.issues_as_warnings = orig_issues_as_warnings
        workbook_mod._build_existing_workbook = orig_base_workbook
        if 'path' in locals() and os.path.exists(path):
            os.remove(path)


def test_skipped_and_conditional_routes_remain_honest_across_outputs():
    orig_run_engine = runner_mod.run_engine
    orig_validate = runner_mod.validate_consistency
    orig_has_errors = runner_mod.has_errors
    orig_issues_as_warnings = runner_mod.issues_as_warnings
    orig_base_workbook = workbook_mod._build_existing_workbook

    def fake_run_engine(_ti):
        return SimpleNamespace(
            routing=SimpleNamespace(rule_id=RuleID.R_743B_ADJUSTMENT, review_required_reasons=[]),
            computed=False,
            warnings=[],
            computation_skipped_reason="Engine returned computed=False.",
        )

    def fake_base_workbook(engine_result, tax_input, output_path):
        wb = Workbook()
        wb.active.title = "Inputs_Assumptions"
        wb.save(output_path)
        return output_path

    runner_mod.run_engine = fake_run_engine
    runner_mod.validate_consistency = lambda _ti: []
    runner_mod.has_errors = lambda _issues: False
    runner_mod.issues_as_warnings = lambda _issues: []
    workbook_mod._build_existing_workbook = fake_base_workbook

    try:
        ti = _base_input()
        eligibility = PlanningEligibilityResult(
            transaction_form=TransactionForm.PARTNERSHIP_INTEREST_SALE,
            in_scope=True,
            available=[_route(RuleID.R_743B_ADJUSTMENT, ElectionType.SEC_754, "§743(b)")],
            conditionally_available=[
                _route(
                    RuleID.R_743B_MANDATORY,
                    ElectionType.NONE,
                    "Mandatory §743(d)",
                    AvailabilityStatus.CONDITIONALLY_AVAILABLE,
                    missing_facts=["section_754_election"],
                    reasons=["Election fact missing."],
                )
            ],
            gating_facts_needed=["section_754_election"],
        )
        comparison = runner_mod.run_scenarios(ti, eligibility)
        memo = memo_mod.build_planning_memo(comparison, tax_input=ti)

        fd, path = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
        workbook_mod.build_workbook(None, ti, path, planning_comparison=comparison)
        values = _workbook_values(path)

        assert len(comparison.scenarios) == 1
        assert comparison.scenarios[0].executed is False

        # Memo assertions
        assert "## Skipped Scenarios" in memo
        assert "Engine returned computed=False." in memo
        assert "Conditionally Available Routes" in memo
        assert "section_754_election" in memo
        assert "## Next Steps" in memo
        assert "To evaluate additional partnership routes, confirm the following gating facts:" in memo

        # Workbook assertions
        assert "Skipped Scenarios" in values
        assert "Engine returned computed=False." in values
        assert "Conditionally Available Routes" in values
        assert "No executed scenarios to compare." in values
        assert "Next Steps" in values
        assert "To evaluate additional partnership routes, confirm the following gating facts:" in values

        os.remove(path)
        _passed("skipped and conditional routes remain transparent across outputs")
    finally:
        runner_mod.run_engine = orig_run_engine
        runner_mod.validate_consistency = orig_validate
        runner_mod.has_errors = orig_has_errors
        runner_mod.issues_as_warnings = orig_issues_as_warnings
        workbook_mod._build_existing_workbook = orig_base_workbook
        if 'path' in locals() and os.path.exists(path):
            os.remove(path)


def test_seller_kpi_gap_remains_consistent_across_outputs():
    orig_run_engine = runner_mod.run_engine
    orig_validate = runner_mod.validate_consistency
    orig_has_errors = runner_mod.has_errors
    orig_issues_as_warnings = runner_mod.issues_as_warnings
    orig_base_workbook = workbook_mod._build_existing_workbook

    def fake_run_engine(_ti):
        return SimpleNamespace(
            routing=SimpleNamespace(rule_id=RuleID.R_743B_ADJUSTMENT, review_required_reasons=[]),
            computed=True,
            warnings=[],
            buyer_da=SimpleNamespace(npv_tax_shield=Decimal("100")),
            seller_tax=None,
            sec743b=SimpleNamespace(step_up_amount=Decimal("500")),
            computation_skipped_reason="",
        )

    def fake_base_workbook(engine_result, tax_input, output_path):
        wb = Workbook()
        wb.active.title = "Inputs_Assumptions"
        wb.save(output_path)
        return output_path

    runner_mod.run_engine = fake_run_engine
    runner_mod.validate_consistency = lambda _ti: []
    runner_mod.has_errors = lambda _issues: False
    runner_mod.issues_as_warnings = lambda _issues: []
    workbook_mod._build_existing_workbook = fake_base_workbook

    try:
        ti = _base_input()
        eligibility = PlanningEligibilityResult(
            transaction_form=TransactionForm.PARTNERSHIP_INTEREST_SALE,
            in_scope=True,
            available=[_route(RuleID.R_743B_ADJUSTMENT, ElectionType.SEC_754, "§743(b)")],
        )
        comparison = runner_mod.run_scenarios(ti, eligibility)
        memo = memo_mod.build_planning_memo(comparison, tax_input=ti)

        fd, path = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
        workbook_mod.build_workbook(None, ti, path, planning_comparison=comparison)
        values = _workbook_values(path)

        assert any("Seller-side KPIs unavailable" in w for w in comparison.scenarios[0].warnings)
        assert "Not available" in memo
        assert "Not available" in values
        os.remove(path)
        _passed("seller KPI gap remains consistent across outputs")
    finally:
        runner_mod.run_engine = orig_run_engine
        runner_mod.validate_consistency = orig_validate
        runner_mod.has_errors = orig_has_errors
        runner_mod.issues_as_warnings = orig_issues_as_warnings
        workbook_mod._build_existing_workbook = orig_base_workbook
        if 'path' in locals() and os.path.exists(path):
            os.remove(path)


def run_all():
    tests = [
        ("Executed route end-to-end", test_executed_route_flows_runner_to_memo_and_workbook),
        ("Skipped + conditional transparency", test_skipped_and_conditional_routes_remain_honest_across_outputs),
        ("Seller KPI gap consistency", test_seller_kpi_gap_remains_consistent_across_outputs),
    ]
    passed = 0
    failed = 0
    print("\n=== PACKAGE 14 STAGE 6: INTEGRATION HARDENING TESTS ===\n")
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
