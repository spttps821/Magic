"""Tests for Package 14 Tranche 5 — partnership planning workbook extension."""
import os
import sys
import tempfile
from decimal import Decimal

from openpyxl import Workbook, load_workbook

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
import app.outputs.workbook_builder as mod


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


def _comparison(executed=None, conditional=None, unavailable=None):
    elig = PlanningEligibilityResult(
        transaction_form=TransactionForm.PARTNERSHIP_INTEREST_SALE,
        in_scope=True,
        available=[],
        conditionally_available=conditional or [],
        unavailable=unavailable or [],
        gating_facts_needed=[],
    )
    comp = PlanningComparison(eligibility=elig)
    comp.scenarios = executed or []
    executed_indexes = [i for i, s in enumerate(comp.scenarios) if getattr(s, "executed", False)]
    comp.ranking_by_buyer_npv = list(executed_indexes)
    comp.ranking_by_seller_proceeds = [
        i for i in executed_indexes
        if not any(mod.SELLER_KPI_MISSING_WARNING in w for w in getattr(comp.scenarios[i], "warnings", []))
    ]
    for ra in conditional or []:
        for fact in ra.missing_facts:
            if fact not in comp.eligibility.gating_facts_needed:
                comp.eligibility.gating_facts_needed.append(fact)
    return comp


def _all_values(ws):
    out = []
    for row in ws.iter_rows(values_only=True):
        out.extend([v for v in row if v not in (None, "")])
    return out


def test_delegates_when_no_planning_comparison_or_non_partnership():
    original = mod._build_existing_workbook
    calls = []

    def fake_builder(engine_result, tax_input, output_path):
        calls.append((tax_input.transaction_form, output_path))
        wb = Workbook()
        wb.active.title = "Inputs_Assumptions"
        wb.save(output_path)
        return output_path

    mod._build_existing_workbook = fake_builder
    try:
        fd, path = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
        ti = _base_tax_input(TransactionForm.STOCK_SALE)
        out = mod.build_workbook(None, ti, path, planning_comparison=None)
        assert out == path
        assert calls[0][0] == TransactionForm.STOCK_SALE
        wb = load_workbook(path)
        assert mod.SHEET_NAME not in wb.sheetnames
        _passed("delegates when planning comparison absent / non-partnership")
    finally:
        mod._build_existing_workbook = original
        if os.path.exists(path):
            os.remove(path)


def test_partnership_sheet_added_with_executed_rows():
    original = mod._build_existing_workbook

    def fake_builder(engine_result, tax_input, output_path):
        wb = Workbook()
        wb.active.title = "Inputs_Assumptions"
        wb.create_sheet("Buyer_DepAmort_NPV")
        wb.create_sheet("Seller_Cost")
        wb.create_sheet("Sources_Assumptions_Audit")
        wb.save(output_path)
        return output_path

    mod._build_existing_workbook = fake_builder
    try:
        fd, path = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
        s = ScenarioComparison(
            rule_id=RuleID.R_743B_ADJUSTMENT,
            election_type=ElectionType.SEC_754,
            display_name="§743(b)",
            buyer_npv_tax_shield=Decimal("100"),
            seller_after_tax_proceeds=Decimal("450"),
            total_tax_leakage=Decimal("50"),
            step_up_amount=Decimal("500"),
            executed=True,
        )
        comp = _comparison(executed=[s])
        mod.build_workbook(None, _base_tax_input(), path, planning_comparison=comp)
        wb = load_workbook(path)
        assert mod.SHEET_NAME in wb.sheetnames
        values = _all_values(wb[mod.SHEET_NAME])
        assert "§743(b)" in values
        assert "Route Comparison" in values
        _passed("partnership sheet added with executed comparison row")
    finally:
        mod._build_existing_workbook = original
        if os.path.exists(path):
            os.remove(path)


def test_conditional_routes_stay_out_of_comparison_rows():
    original = mod._build_existing_workbook

    def fake_builder(engine_result, tax_input, output_path):
        wb = Workbook()
        wb.active.title = "Inputs_Assumptions"
        wb.save(output_path)
        return output_path

    mod._build_existing_workbook = fake_builder
    try:
        fd, path = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
        cond = _route(
            RuleID.R_743B_ADJUSTMENT,
            ElectionType.SEC_754,
            "§743(b)",
            AvailabilityStatus.CONDITIONALLY_AVAILABLE,
            missing_facts=["section_754_election"],
            reasons=["Election fact missing."],
        )
        comp = _comparison(conditional=[cond])
        mod.build_workbook(None, _base_tax_input(), path, planning_comparison=comp)
        ws = load_workbook(path)[mod.SHEET_NAME]
        values = _all_values(ws)
        assert "Conditionally Available Routes" in values
        assert "§743(b)" in values
        assert "No executed scenarios to compare." in values
        _passed("conditional routes remain informational only")
    finally:
        mod._build_existing_workbook = original
        if os.path.exists(path):
            os.remove(path)


def test_skipped_scenarios_render_skip_reason():
    original = mod._build_existing_workbook

    def fake_builder(engine_result, tax_input, output_path):
        wb = Workbook()
        wb.active.title = "Inputs_Assumptions"
        wb.save(output_path)
        return output_path

    mod._build_existing_workbook = fake_builder
    try:
        fd, path = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
        skipped = ScenarioComparison(
            rule_id=RuleID.R_743B_ADJUSTMENT,
            election_type=ElectionType.SEC_754,
            display_name="§743(b)",
            executed=False,
            skip_reason="Engine returned computed=False.",
        )
        comp = _comparison(executed=[skipped])
        mod.build_workbook(None, _base_tax_input(), path, planning_comparison=comp)
        values = _all_values(load_workbook(path)[mod.SHEET_NAME])
        assert "Skipped Scenarios" in values
        assert "Engine returned computed=False." in values
        _passed("skipped scenarios render skip reason")
    finally:
        mod._build_existing_workbook = original
        if os.path.exists(path):
            os.remove(path)


def test_seller_kpi_missing_renders_not_available():
    original = mod._build_existing_workbook

    def fake_builder(engine_result, tax_input, output_path):
        wb = Workbook()
        wb.active.title = "Inputs_Assumptions"
        wb.save(output_path)
        return output_path

    mod._build_existing_workbook = fake_builder
    try:
        fd, path = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
        s = ScenarioComparison(
            rule_id=RuleID.R_743B_ADJUSTMENT,
            election_type=ElectionType.SEC_754,
            display_name="§743(b)",
            buyer_npv_tax_shield=Decimal("100"),
            seller_after_tax_proceeds=Decimal("0"),
            total_tax_leakage=Decimal("0"),
            step_up_amount=Decimal("500"),
            executed=True,
            warnings=[mod.SELLER_KPI_MISSING_WARNING],
        )
        comp = _comparison(executed=[s])
        mod.build_workbook(None, _base_tax_input(), path, planning_comparison=comp)
        values = _all_values(load_workbook(path)[mod.SHEET_NAME])
        assert "Not available" in values
        _passed("seller KPI missing renders as Not available")
    finally:
        mod._build_existing_workbook = original
        if os.path.exists(path):
            os.remove(path)


def test_next_steps_renders_gating_facts_with_context():
    original = mod._build_existing_workbook

    def fake_builder(engine_result, tax_input, output_path):
        wb = Workbook()
        wb.active.title = "Inputs_Assumptions"
        wb.save(output_path)
        return output_path

    mod._build_existing_workbook = fake_builder
    try:
        fd, path = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
        cond = _route(
            RuleID.R_743B_ADJUSTMENT,
            ElectionType.SEC_754,
            "§743(b)",
            AvailabilityStatus.CONDITIONALLY_AVAILABLE,
            missing_facts=["section_754_election"],
        )
        comp = _comparison(conditional=[cond])
        mod.build_workbook(None, _base_tax_input(), path, planning_comparison=comp)
        values = _all_values(load_workbook(path)[mod.SHEET_NAME])
        assert "To evaluate additional partnership routes, confirm the following gating facts:" in values
        assert "section_754_election" in values
        assert "Review any review-required items with the tax team." in values
        _passed("next steps render gating facts with proper context")
    finally:
        mod._build_existing_workbook = original
        if os.path.exists(path):
            os.remove(path)


def run_all():
    tests = [
        ("Delegation unchanged", test_delegates_when_no_planning_comparison_or_non_partnership),
        ("Partnership planning sheet appended", test_partnership_sheet_added_with_executed_rows),
        ("Conditional routes informational only", test_conditional_routes_stay_out_of_comparison_rows),
        ("Skipped scenarios render", test_skipped_scenarios_render_skip_reason),
        ("Seller KPI missing renders N/A", test_seller_kpi_missing_renders_not_available),
        ("Next steps context renders", test_next_steps_renders_gating_facts_with_context),
    ]

    passed = 0
    failed = 0
    print("\n=== PACKAGE 14 STAGE 5: PARTNERSHIP PLANNING WORKBOOK TESTS ===\n")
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
