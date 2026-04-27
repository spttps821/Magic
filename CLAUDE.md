"""
Tests for Package 11 output builders.

Coverage:
  - planning_memo_builder renders all expected sections
  - Out-of-scope transaction forms get abbreviated memo with scope note
  - Skipped scenarios render with skip_reason
  - §338(g) rendering carries incomplete-KPI footnote / asterisks
  - workbook_builder without planning_comparison = Build 1 behavior unchanged
    (4 tabs, Tabs 1-4 identical modulo pre-existing run_id variance)
  - workbook_builder with planning_comparison = adds Tab 5 strictly additively
  - Tab 5 contains route names, rankings, and skipped-scenario info
  - Tab 5 styles incomplete seller-side KPIs distinctively (red italic)
"""
import sys
import os
import re
import hashlib
from dataclasses import replace
from decimal import Decimal
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.shared.enums import (
    TransactionForm, EntityType, SellerType, ElectionType, RuleID,
    ContingentConsiderationType,
)
from app.shared.models import TaxInput, AssetDetail, ShareholderDetail, RDSHolder
from app.planning.eligibility import classify_eligibility
from app.planning.scenario_runner import run_scenarios
from app.engine.orchestrator import run_engine
from app.outputs.planning_memo_builder import build_planning_memo
from app.outputs.workbook_builder import build_workbook

from openpyxl import load_workbook


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _scorp_pe_deal() -> TaxInput:
    return TaxInput(
        transaction_form=TransactionForm.STOCK_SALE,
        target_entity_type=EntityType.S_CORP,
        buyer_entity_type=EntityType.PARTNERSHIP,
        seller_type=SellerType.S_CORP_SHAREHOLDERS,
        s_corp_all_shareholder_consent=True,
        percent_acquired=Decimal("100"),
        purchase_price=Decimal("150000000"),
        liabilities_assumed=Decimal("20000000"),
        target_aggregate_tax_basis=Decimal("40000000"),
        transaction_date=date(2026, 6, 1),
        transaction_year=2026,
        contingent_consideration_type=ContingentConsiderationType.NONE,
        asset_classes=[
            AssetDetail("I", "Cash", Decimal("5000000"), Decimal("5000000")),
            AssetDetail("V", "Equipment", Decimal("30000000"), Decimal("15000000"),
                        macrs_class="7_year", depreciation_taken=Decimal("5000000")),
            AssetDetail("VI", "Customer list", Decimal("40000000"), Decimal("3000000")),
        ],
        shareholder_list=[
            ShareholderDetail("A", Decimal("60"), Decimal("3000000")),
            ShareholderDetail("B", Decimal("40"), Decimal("2000000")),
        ],
        recently_disposed_stock_holders=[
            RDSHolder(holder_id="A", pct_rds=Decimal("60"),
                      rds_cost_excl_acq_costs=Decimal("90000000")),
            RDSHolder(holder_id="B", pct_rds=Decimal("40"),
                      rds_cost_excl_acq_costs=Decimal("60000000")),
        ],
        discount_rate=Decimal("0.08"),
    )


def _scorp_corp_buyer_deal() -> TaxInput:
    base = _scorp_pe_deal()
    return replace(base, buyer_entity_type=EntityType.C_CORP)


def _passed(name):
    print(f"  PASS: {name}")


def _hash_sheet(wb, name):
    ws = wb[name]
    return hashlib.sha256(
        "\n".join(repr(row) for row in ws.iter_rows(values_only=True)).encode()
    ).hexdigest()


def _tab_text(wb, name):
    """Flatten all cell values in a sheet to a single lowercase string for search."""
    ws = wb[name]
    return " ".join(
        str(c.value) for row in ws.iter_rows(values_only=False) for c in row
        if c.value is not None
    ).lower()


# ---------------------------------------------------------------------------
# Memo builder — structure and sections
# ---------------------------------------------------------------------------

def test_memo_renders_expected_top_level_sections():
    ti = _scorp_pe_deal()
    eligibility = classify_eligibility(ti)
    comparison = run_scenarios(ti, eligibility, deal_id="test-1")
    memo = build_planning_memo(comparison, tax_input=ti)

    # Required sections
    for section in [
        "# Planning Analysis",
        "## Executive Summary",
        "## Route Comparison",
        "## Route-by-Route Detail",
        "## Next Steps",
        "Phase 0 directional guidance",
    ]:
        assert section in memo, f"Missing section/phrase: {section!r}"

    _passed("Memo renders all top-level sections")


def test_memo_includes_deal_header_from_tax_input():
    ti = _scorp_pe_deal()
    comparison = run_scenarios(ti, classify_eligibility(ti))
    memo = build_planning_memo(comparison, tax_input=ti)

    assert "S Corp" in memo
    assert "Partnership" in memo
    assert "Stock Sale" in memo
    assert "$150,000,000" in memo
    assert "100%" in memo

    _passed("Memo header shows target/buyer/form/price from TaxInput")


def test_memo_runs_without_tax_input():
    """tax_input is optional — memo should still render, header abbreviated."""
    ti = _scorp_pe_deal()
    comparison = run_scenarios(ti, classify_eligibility(ti), deal_id="d2")
    memo = build_planning_memo(comparison, tax_input=None)

    assert "# Planning Analysis" in memo
    assert "Deal ID:** d2" in memo
    # Header fields that come from ti should be absent — no "Target: S Corp" line
    assert "**Target:**" not in memo

    _passed("Memo renders without tax_input (abbreviated header)")


def test_memo_out_of_scope_shows_scope_note_only():
    ti = _scorp_pe_deal()
    ti = replace(ti, transaction_form=TransactionForm.ASSET_SALE)
    eligibility = classify_eligibility(ti)
    comparison = run_scenarios(ti, eligibility)
    memo = build_planning_memo(comparison, tax_input=ti)

    assert "Planning Mode Not Applicable" in memo
    # Full comparison sections should NOT render
    assert "## Route Comparison" not in memo
    assert "## Route-by-Route Detail" not in memo

    _passed("Out-of-scope transaction form: memo shows scope note only")


# ---------------------------------------------------------------------------
# Memo builder — route rendering
# ---------------------------------------------------------------------------

def test_memo_shows_executed_routes_in_comparison_table():
    ti = _scorp_pe_deal()
    comparison = run_scenarios(ti, classify_eligibility(ti))
    memo = build_planning_memo(comparison, tax_input=ti)

    # Both routes should appear in the comparison
    assert "§336(e)" in memo
    assert "Plain stock" in memo or "plain stock" in memo.lower()

    # Comparison table header present
    assert "| Route | Status | Step-Up | Buyer NPV |" in memo

    _passed("Memo comparison table includes all executed routes with KPIs")


def test_memo_shows_skipped_scenarios_with_skip_reason():
    """§336(e) without RDS data gets skipped; memo must show why."""
    ti = _scorp_pe_deal()
    ti = replace(ti, recently_disposed_stock_holders=None)
    comparison = run_scenarios(ti, classify_eligibility(ti))
    memo = build_planning_memo(comparison, tax_input=ti)

    # Skipped scenarios render in per-route detail with their reason
    assert "Not executed" in memo or "Skipped" in memo
    assert "structurally unreliable" in memo.lower()

    _passed("Skipped scenarios render with skip_reason in memo")


def test_memo_338g_carries_incomplete_kpi_footnote_and_asterisk():
    """§338(g) scenario should show \\* asterisk in table + footnote explanation."""
    ti = _scorp_corp_buyer_deal()
    comparison = run_scenarios(ti, classify_eligibility(ti))
    memo = build_planning_memo(comparison, tax_input=ti)

    # Sanity: §338(g) ran
    s338g = next(s for s in comparison.scenarios if s.rule_id == RuleID.R_338G_1)
    assert s338g.executed
    assert not s338g.seller_side_kpis_complete

    # Asterisk appears on the seller-side numbers (escaped \* in markdown)
    # and a footnote explains it
    assert "\\*" in memo, "Expected \\* asterisk marker for §338(g) incomplete KPIs"
    assert "target-level tax only" in memo
    assert "seller-side ranking" in memo

    _passed("§338(g) in memo: asterisk in table + footnote explaining incompleteness")


def test_memo_unavailable_routes_rendered_with_blockers():
    """When routes are UNAVAILABLE, memo shows why each was blocked."""
    ti = _scorp_pe_deal()  # PE fund buyer blocks §338(g), §338(h)(10)
    comparison = run_scenarios(ti, classify_eligibility(ti))
    memo = build_planning_memo(comparison, tax_input=ti)

    assert "## Routes Not Available — Why" in memo
    # Should show both blocked routes
    assert "§338(g)" in memo and "§338(h)(10)" in memo

    _passed("Unavailable routes: memo shows 'why blocked' audit trail")


def test_memo_gating_facts_section_renders_when_conditional_routes_exist():
    ti = _scorp_corp_buyer_deal()
    ti = replace(ti, s_corp_all_shareholder_consent=None)  # → CONDITIONAL routes
    eligibility = classify_eligibility(ti)
    assert len(eligibility.conditionally_available) > 0, "Setup: need conditional routes"

    comparison = run_scenarios(ti, eligibility)
    memo = build_planning_memo(comparison, tax_input=ti)

    assert "Conditionally Available Routes" in memo
    assert "Facts needed" in memo or "Gating Facts" in memo

    _passed("Gating facts section renders when conditional routes exist")


def test_memo_no_gating_facts_section_when_no_conditional_routes():
    """Keep the memo clean: don't render an empty Conditionally-Available section."""
    ti = _scorp_pe_deal()  # consent=True → no conditional routes
    eligibility = classify_eligibility(ti)
    assert len(eligibility.conditionally_available) == 0

    comparison = run_scenarios(ti, eligibility)
    memo = build_planning_memo(comparison, tax_input=ti)

    # Section header should not appear
    assert "Conditionally Available Routes" not in memo

    _passed("Conditionally-available section omitted when no conditional routes")


def test_memo_flags_section_shows_consistency_warnings():
    ti = _scorp_pe_deal()
    # Trigger a warning: very high gain ratio
    ti = replace(ti, target_aggregate_tax_basis=Decimal("1000000"))
    comparison = run_scenarios(ti, classify_eligibility(ti))
    memo = build_planning_memo(comparison, tax_input=ti)

    assert "## Flags and Caveats" in memo
    assert "gain_ratio" in memo or "gain ratio" in memo.lower()

    _passed("Consistency warnings surface in Flags and Caveats section")


def test_memo_next_steps_includes_practitioner_review_guidance():
    ti = _scorp_pe_deal()
    comparison = run_scenarios(ti, classify_eligibility(ti))
    memo = build_planning_memo(comparison, tax_input=ti)

    assert "## Next Steps" in memo
    assert "practitioner" in memo.lower() or "review" in memo.lower()

    _passed("Next Steps section includes practitioner review guidance")


# ---------------------------------------------------------------------------
# Workbook builder — Tab 5 additivity and Build 1 contract
# ---------------------------------------------------------------------------

def test_workbook_without_planning_comparison_has_4_tabs():
    """Build 1 contract: default call signature produces 4 tabs, no Tab 5."""
    ti = _scorp_pe_deal()
    er = run_engine(ti)

    path = "/tmp/pkg11_t4.xlsx"
    build_workbook(er, ti, path)
    wb = load_workbook(path)

    assert len(wb.sheetnames) == 4, f"Expected 4 tabs, got {len(wb.sheetnames)}"
    assert "Planning_Comparison" not in wb.sheetnames

    os.remove(path)
    _passed("build_workbook without planning_comparison: 4 tabs (Build 1 contract preserved)")


def test_workbook_with_planning_comparison_adds_tab5():
    ti = _scorp_pe_deal()
    er = run_engine(ti)
    comparison = run_scenarios(ti, classify_eligibility(ti))

    path = "/tmp/pkg11_t5.xlsx"
    build_workbook(er, ti, path, planning_comparison=comparison)
    wb = load_workbook(path)

    assert len(wb.sheetnames) == 5
    assert wb.sheetnames[-1] == "Planning_Comparison", \
        f"Tab 5 should be last: got {wb.sheetnames}"

    os.remove(path)
    _passed("build_workbook with planning_comparison: 5 tabs, Tab 5 named correctly")


def test_workbook_tabs_1_through_3_bit_identical_between_calls():
    """
    Strict additive guarantee: Tabs 1-3 must be bit-identical whether
    planning_comparison is passed or not. Tab 4 has pre-existing run_id
    variance (not caused by Package 11), so we verify it renders but
    don't hash-compare.
    """
    ti = _scorp_pe_deal()
    er = run_engine(ti)
    comparison = run_scenarios(ti, classify_eligibility(ti))

    p1 = "/tmp/pkg11_no_pc.xlsx"
    p2 = "/tmp/pkg11_with_pc.xlsx"
    build_workbook(er, ti, p1)
    build_workbook(er, ti, p2, planning_comparison=comparison)
    wb1 = load_workbook(p1)
    wb2 = load_workbook(p2)

    stable_tabs = ["Inputs_Assumptions", "Buyer_DepAmort_NPV", "Seller_Cost"]
    for tab in stable_tabs:
        assert _hash_sheet(wb1, tab) == _hash_sheet(wb2, tab), \
            f"Tab {tab} differs between calls — Package 11 broke Build 1 additivity"

    # Tab 4 exists in both; we don't compare hash due to pre-existing run_id variance
    assert "Sources_Assumptions_Audit" in wb1.sheetnames
    assert "Sources_Assumptions_Audit" in wb2.sheetnames

    os.remove(p1)
    os.remove(p2)
    _passed("Tabs 1-3 bit-identical with/without planning_comparison (strictly additive)")


def test_workbook_tab5_contains_executed_route_names():
    ti = _scorp_pe_deal()
    er = run_engine(ti)
    comparison = run_scenarios(ti, classify_eligibility(ti))

    path = "/tmp/pkg11_t5_content.xlsx"
    build_workbook(er, ti, path, planning_comparison=comparison)
    wb = load_workbook(path)
    text = _tab_text(wb, "Planning_Comparison")

    assert "§336(e)" in text or "336(e)" in text
    assert "plain stock" in text

    os.remove(path)
    _passed("Tab 5 contains executed route names")


def test_workbook_tab5_contains_rankings():
    ti = _scorp_pe_deal()
    er = run_engine(ti)
    comparison = run_scenarios(ti, classify_eligibility(ti))

    path = "/tmp/pkg11_t5_rank.xlsx"
    build_workbook(er, ti, path, planning_comparison=comparison)
    wb = load_workbook(path)
    text = _tab_text(wb, "Planning_Comparison")

    assert "ranking" in text or "by buyer npv" in text
    assert "by seller" in text

    os.remove(path)
    _passed("Tab 5 contains rankings (by buyer NPV and by seller proceeds)")


def test_workbook_tab5_shows_skipped_scenario_when_336e_no_rds():
    """When §336(e) is skipped due to missing RDS, Tab 5 surfaces it."""
    ti = _scorp_pe_deal()
    ti = replace(ti, recently_disposed_stock_holders=None)
    er = run_engine(ti)
    comparison = run_scenarios(ti, classify_eligibility(ti))

    path = "/tmp/pkg11_t5_skip.xlsx"
    build_workbook(er, ti, path, planning_comparison=comparison)
    wb = load_workbook(path)
    text = _tab_text(wb, "Planning_Comparison")

    assert "skipped" in text
    assert "structurally unreliable" in text

    os.remove(path)
    _passed("Tab 5 shows skipped scenarios with skip_reason")


def test_workbook_tab5_styles_338g_incomplete_seller_kpis_distinctively():
    """§338(g) seller-side KPI cells must be visibly distinct (red italic)."""
    ti = _scorp_corp_buyer_deal()
    er = run_engine(ti)
    comparison = run_scenarios(ti, classify_eligibility(ti))

    path = "/tmp/pkg11_t5_338g.xlsx"
    build_workbook(er, ti, path, planning_comparison=comparison)
    wb = load_workbook(path)
    ws = wb["Planning_Comparison"]

    # Find the §338(g) row
    s338g_row = None
    for row_idx, row in enumerate(ws.iter_rows(values_only=False), 1):
        for c in row:
            if c.value and "§338(g)" in str(c.value):
                s338g_row = row_idx
                break
        if s338g_row:
            break

    assert s338g_row is not None, "§338(g) row should appear in Tab 5"

    # Seller Leakage is column 5, Seller Proceeds is column 6 per our header layout
    leakage_cell = ws.cell(row=s338g_row, column=5)
    proceeds_cell = ws.cell(row=s338g_row, column=6)

    assert leakage_cell.font.italic, "§338(g) leakage cell should be italic"
    assert leakage_cell.font.color and "C00000" in (leakage_cell.font.color.rgb or ""), \
        "§338(g) leakage cell should be red (C00000)"
    assert proceeds_cell.font.italic, "§338(g) proceeds cell should be italic"

    os.remove(path)
    _passed("Tab 5 styles §338(g) incomplete seller KPIs as red italic")


def test_workbook_tab5_shows_gating_facts_when_conditional_routes_exist():
    ti = _scorp_corp_buyer_deal()
    ti = replace(ti, s_corp_all_shareholder_consent=None)
    er = run_engine(ti)
    comparison = run_scenarios(ti, classify_eligibility(ti))

    path = "/tmp/pkg11_t5_gating.xlsx"
    build_workbook(er, ti, path, planning_comparison=comparison)
    wb = load_workbook(path)
    text = _tab_text(wb, "Planning_Comparison")

    assert "gating" in text or "facts needed" in text

    os.remove(path)
    _passed("Tab 5 shows gating facts when conditional routes exist")


def test_workbook_tab5_out_of_scope_shows_scope_note():
    ti = _scorp_pe_deal()
    ti = replace(ti, transaction_form=TransactionForm.ASSET_SALE)
    er = run_engine(ti)
    comparison = run_scenarios(ti, classify_eligibility(ti))

    path = "/tmp/pkg11_t5_oos.xlsx"
    build_workbook(er, ti, path, planning_comparison=comparison)
    wb = load_workbook(path)

    assert "Planning_Comparison" in wb.sheetnames
    text = _tab_text(wb, "Planning_Comparison")
    assert "not in scope" in text or "out of scope" in text

    os.remove(path)
    _passed("Tab 5 out-of-scope form: shows scope note instead of comparison")


# ---------------------------------------------------------------------------
# Build 1 release-gate non-regression
# ---------------------------------------------------------------------------

def test_build1_callers_need_no_code_change():
    """
    The existing Build 1 call signature (positional: er, ti, path) must
    continue to work without passing planning_comparison. This verifies
    Build 1 release-gate drivers are unaffected by Package 11.
    """
    ti = _scorp_pe_deal()
    er = run_engine(ti)

    # Positional call — exactly how existing drivers invoke it
    path = "/tmp/pkg11_build1_compat.xlsx"
    result_path = build_workbook(er, ti, path)

    assert result_path == path
    wb = load_workbook(path)
    assert len(wb.sheetnames) == 4
    assert "Planning_Comparison" not in wb.sheetnames

    os.remove(path)
    _passed("Build 1 positional call signature continues to work unchanged")


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

def run_all():
    tests = [
        # Memo structure
        test_memo_renders_expected_top_level_sections,
        test_memo_includes_deal_header_from_tax_input,
        test_memo_runs_without_tax_input,
        test_memo_out_of_scope_shows_scope_note_only,
        # Memo route rendering
        test_memo_shows_executed_routes_in_comparison_table,
        test_memo_shows_skipped_scenarios_with_skip_reason,
        test_memo_338g_carries_incomplete_kpi_footnote_and_asterisk,
        test_memo_unavailable_routes_rendered_with_blockers,
        test_memo_gating_facts_section_renders_when_conditional_routes_exist,
        test_memo_no_gating_facts_section_when_no_conditional_routes,
        test_memo_flags_section_shows_consistency_warnings,
        test_memo_next_steps_includes_practitioner_review_guidance,
        # Workbook additivity
        test_workbook_without_planning_comparison_has_4_tabs,
        test_workbook_with_planning_comparison_adds_tab5,
        test_workbook_tabs_1_through_3_bit_identical_between_calls,
        # Tab 5 content
        test_workbook_tab5_contains_executed_route_names,
        test_workbook_tab5_contains_rankings,
        test_workbook_tab5_shows_skipped_scenario_when_336e_no_rds,
        test_workbook_tab5_styles_338g_incomplete_seller_kpis_distinctively,
        test_workbook_tab5_shows_gating_facts_when_conditional_routes_exist,
        test_workbook_tab5_out_of_scope_shows_scope_note,
        # Build 1 non-regression
        test_build1_callers_need_no_code_change,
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
            import traceback
            traceback.print_exc()
            failed += 1
    print(f"\n=== RESULTS: {passed} passed, {failed} failed out of {len(tests)} ===")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    run_all()
