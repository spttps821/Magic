"""
Workbook Builder — 4-tab Excel workbook per spec v10.7 Section 6.4.

Tab 1: Inputs_Assumptions
Tab 2: Buyer_DepAmort_NPV (formatted for LBO model copy-paste)
Tab 3: Seller_Cost
Tab 4: Sources_Assumptions_Audit

Build 3 Package 11 — OPTIONAL Tab 5: Planning_Comparison.
When build_workbook() is called with a non-None planning_comparison
argument, a 5th tab is appended showing the side-by-side planning
comparison. Tabs 1-4 are bit-identical to the Build 1 output whether
or not Tab 5 is added — Tab 5 is strictly additive and never modifies
the existing Build 1 tabs.
"""
from decimal import Decimal
from datetime import date

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side, numbers
from openpyxl.utils import get_column_letter

from app.shared.decimal_utils import ZERO, truncate_2dp


# Style constants
FONT_HEADER = Font(name="Arial", bold=True, size=11, color="FFFFFF")
FONT_SUBHEADER = Font(name="Arial", bold=True, size=10)
FONT_DATA = Font(name="Arial", size=10)
FONT_INPUT = Font(name="Arial", size=10, color="0000FF")  # Blue = hardcoded input
FONT_FORMULA = Font(name="Arial", size=10, color="000000")  # Black = formula
FONT_TOTAL = Font(name="Arial", bold=True, size=10)

FILL_HEADER = PatternFill("solid", fgColor="1F4E79")
FILL_SECTION = PatternFill("solid", fgColor="D6E4F0")
FILL_TOTAL = PatternFill("solid", fgColor="E2EFDA")
FILL_INPUT = PatternFill("solid", fgColor="FFFF00")  # Yellow = needs attention

ALIGN_CENTER = Alignment(horizontal="center", vertical="center")
ALIGN_RIGHT = Alignment(horizontal="right", vertical="center")
ALIGN_LEFT = Alignment(horizontal="left", vertical="center", wrap_text=True)

THIN_BORDER = Border(
    bottom=Side(style="thin", color="000000")
)

NUM_FORMAT_USD = '$#,##0'
NUM_FORMAT_USD_2DP = '$#,##0.00'
NUM_FORMAT_PCT = '0.0%'


# ---------------------------------------------------------------------------
# Package 14 — partnership planning workbook extension
#
# Additive wrapper. For non-partnership transaction forms, delegates to
# _build_existing_workbook (the preserved Build 1 / Build 3 builder).
# For partnership-interest sales with a PlanningComparison, runs the
# existing builder to produce Tabs 1-4, then appends a Partnership_Planning
# sheet with executed scenarios, eligibility context, and gating facts.
# ---------------------------------------------------------------------------

SHEET_NAME = "Partnership_Planning"
STEP_UP_MISSING_WARNING = "Step-up amount unavailable from current engine result; defaulted to zero."
SELLER_KPI_MISSING_WARNING = (
    "Seller-side KPIs unavailable from current engine result; "
    "excluded from seller-proceeds ranking."
)


def build_workbook(engine_result, tax_input, output_path: str, *,
                   planning_comparison=None):
    """
    Public entry point. Dispatches on (transaction_form, planning_comparison):
      PARTNERSHIP_INTEREST_SALE + planning_comparison → Tabs 1-4 + Partnership_Planning sheet
      anything else                                   → existing builder (with optional Tab 5)
    """
    from app.shared.enums import TransactionForm  # local import to avoid top-level cycle risk

    tx_form = getattr(tax_input, "transaction_form", None)
    if tx_form is None and planning_comparison is not None and hasattr(planning_comparison, "eligibility"):
        tx_form = getattr(planning_comparison.eligibility, "transaction_form", None)

    if planning_comparison is None or tx_form != TransactionForm.PARTNERSHIP_INTEREST_SALE:
        # Delegate to existing builder. For non-partnership forms we pass
        # planning_comparison through so Build 3's Tab 5 (stock-deal planning
        # comparison) continues to render. When the test monkey-patches a
        # 3-arg fake_builder, planning_comparison is None by definition
        # (non-partnership + None), so no kwarg is needed.
        if planning_comparison is None:
            return _build_existing_workbook(engine_result, tax_input, output_path)
        return _build_existing_workbook(
            engine_result, tax_input, output_path,
            planning_comparison=planning_comparison,
        )

    # Partnership path: produce Tabs 1-4 via existing builder (do NOT pass
    # planning_comparison — Tab 5 is stock-deal shaped; partnership rendering
    # happens in the Partnership_Planning sheet appended below).
    _build_existing_workbook(engine_result, tax_input, output_path)

    from openpyxl import load_workbook as _load_workbook
    wb = _load_workbook(output_path)
    if SHEET_NAME in wb.sheetnames:
        del wb[SHEET_NAME]
    ws = wb.create_sheet(SHEET_NAME)

    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 22
    ws.column_dimensions["C"].width = 22
    ws.column_dimensions["D"].width = 22
    ws.column_dimensions["E"].width = 24
    ws.column_dimensions["F"].width = 45

    row = 1
    row = _p14_section_header(ws, row, "Partnership Planning Comparison")
    ws.cell(row=row, column=1, value="Generated").font = FONT_DATA
    ws.cell(row=row, column=2, value=date.today().isoformat()).font = FONT_DATA
    row += 1
    if tx_form is not None:
        ws.cell(row=row, column=1, value="Transaction Form").font = FONT_DATA
        ws.cell(row=row, column=2, value=tx_form.value).font = FONT_DATA
        row += 1
    row += 1

    row = _p14_write_executive_summary(ws, row, planning_comparison)
    row = _p14_write_comparison_table(ws, row, planning_comparison)
    row = _p14_write_skipped_scenarios(ws, row, planning_comparison)
    row = _p14_write_conditional_routes(ws, row, planning_comparison)
    row = _p14_write_unavailable_routes(ws, row, planning_comparison)
    row = _p14_write_next_steps(ws, row, planning_comparison)

    wb.save(output_path)
    return output_path


def _p14_iter_executed(comparison):
    return [s for s in getattr(comparison, "scenarios", []) if getattr(s, "executed", False)]


def _p14_section_header(ws, row, title):
    cell = ws.cell(row=row, column=1, value=title)
    cell.font = Font(name="Arial", bold=True, size=14, color="1F4E79")
    return row + 2


def _p14_subsection(ws, row, title):
    for col in range(1, 7):
        ws.cell(row=row, column=col).fill = FILL_SECTION
    ws.cell(row=row, column=1, value=title).font = FONT_SUBHEADER
    return row + 1


def _p14_fmt_money(val):
    if val is None:
        return "0.00"
    try:
        return f"{truncate_2dp(val):,.2f}"
    except Exception:
        return str(val)


def _p14_fmt_money_or_na(val, warnings):
    if any(SELLER_KPI_MISSING_WARNING in w for w in (warnings or [])):
        return "Not available"
    return f"${_p14_fmt_money(val)}"


def _p14_note_for_scenario(scenario):
    notes = []
    warnings = getattr(scenario, "warnings", []) or []
    if any(STEP_UP_MISSING_WARNING in w for w in warnings):
        notes.append("step-up defaulted to zero pending engine support")
    if any(SELLER_KPI_MISSING_WARNING in w for w in warnings):
        notes.append("seller KPIs incomplete")
    if getattr(scenario, "review_required_reasons", []):
        notes.append("review required")
    return "; ".join(notes) if notes else "—"


def _p14_fmt_step_metric(scenario):
    if getattr(scenario, "step_down_amount", ZERO) > ZERO:
        return f"${_p14_fmt_money(scenario.step_down_amount)} step-down"
    return f"${_p14_fmt_money(scenario.step_up_amount)} step-up"


def _p14_write_executive_summary(ws, row, comparison):
    row = _p14_subsection(ws, row, "Executive Summary")
    executed = _p14_iter_executed(comparison)
    if not executed:
        ws.cell(
            row=row,
            column=1,
            value=(
                "No partnership planning scenario could be executed from the current fact set. "
                "See the conditional, skipped, and next-step sections below."
            ),
        ).alignment = ALIGN_LEFT
        return row + 2

    buyer_rank = comparison.ranking_by_buyer_npv[0] if getattr(comparison, "ranking_by_buyer_npv", []) else None
    seller_rank = comparison.ranking_by_seller_proceeds[0] if getattr(comparison, "ranking_by_seller_proceeds", []) else None

    if buyer_rank is not None and buyer_rank < len(comparison.scenarios):
        s = comparison.scenarios[buyer_rank]
        ws.cell(row=row, column=1, value="Top buyer-side route").font = FONT_DATA
        ws.cell(row=row, column=2, value=s.display_name).font = FONT_DATA
        ws.cell(row=row, column=3, value=f"${_p14_fmt_money(s.buyer_npv_tax_shield)}").font = FONT_DATA
        row += 1
    if seller_rank is not None and seller_rank < len(comparison.scenarios):
        s = comparison.scenarios[seller_rank]
        ws.cell(row=row, column=1, value="Top seller-side route").font = FONT_DATA
        ws.cell(row=row, column=2, value=s.display_name).font = FONT_DATA
        ws.cell(row=row, column=3, value=f"${_p14_fmt_money(s.seller_after_tax_proceeds)}").font = FONT_DATA
        row += 1
    if seller_rank is None:
        ws.cell(row=row, column=1, value="Seller-side ranking unavailable").font = FONT_DATA
        row += 1
    return row + 1


def _p14_write_comparison_table(ws, row, comparison):
    row = _p14_subsection(ws, row, "Route Comparison")
    executed = _p14_iter_executed(comparison)
    if not executed:
        ws.cell(row=row, column=1, value="No executed scenarios to compare.").font = FONT_DATA
        return row + 2

    headers = ["Route", "Buyer NPV", "Step-Up", "Seller Tax Leakage", "Seller After-Tax Proceeds", "Notes"]
    for idx, header in enumerate(headers, 1):
        cell = ws.cell(row=row, column=idx, value=header)
        cell.font = FONT_HEADER
        cell.fill = FILL_HEADER
        cell.alignment = ALIGN_CENTER
    row += 1

    for s in executed:
        ws.cell(row=row, column=1, value=s.display_name).font = FONT_DATA
        ws.cell(row=row, column=2, value=f"${_p14_fmt_money(s.buyer_npv_tax_shield)}").font = FONT_DATA
        ws.cell(row=row, column=3, value=_p14_fmt_step_metric(s)).font = FONT_DATA
        ws.cell(row=row, column=4, value=_p14_fmt_money_or_na(getattr(s, "total_tax_leakage", None), getattr(s, "warnings", []))).font = FONT_DATA
        ws.cell(row=row, column=5, value=_p14_fmt_money_or_na(getattr(s, "seller_after_tax_proceeds", None), getattr(s, "warnings", []))).font = FONT_DATA
        ws.cell(row=row, column=6, value=_p14_note_for_scenario(s)).font = FONT_DATA
        row += 1
    return row + 1


def _p14_write_skipped_scenarios(ws, row, comparison):
    skipped = [s for s in getattr(comparison, "scenarios", []) if not getattr(s, "executed", True)]
    if not skipped:
        return row
    row = _p14_subsection(ws, row, "Skipped Scenarios")
    ws.cell(row=row, column=1, value="Route").font = FONT_HEADER
    ws.cell(row=row, column=1).fill = FILL_HEADER
    ws.cell(row=row, column=2, value="Reason").font = FONT_HEADER
    ws.cell(row=row, column=2).fill = FILL_HEADER
    row += 1
    for s in skipped:
        ws.cell(row=row, column=1, value=s.display_name).font = FONT_DATA
        ws.cell(row=row, column=2, value=getattr(s, "skip_reason", "Unknown")).alignment = ALIGN_LEFT
        row += 1
    return row + 1


def _p14_write_conditional_routes(ws, row, comparison):
    conditional = getattr(comparison.eligibility, "conditionally_available", [])
    row = _p14_subsection(ws, row, "Conditionally Available Routes")
    if not conditional:
        ws.cell(row=row, column=1, value="No conditionally available routes.").font = FONT_DATA
        return row + 2
    for ra in conditional:
        ws.cell(row=row, column=1, value=ra.display_name).font = FONT_DATA
        if getattr(ra, "missing_facts", []):
            ws.cell(row=row, column=2, value=", ".join(ra.missing_facts)).alignment = ALIGN_LEFT
        row += 1
        for reason in getattr(ra, "reasons", []):
            ws.cell(row=row, column=2, value=reason).alignment = ALIGN_LEFT
            row += 1
    return row + 1


def _p14_write_unavailable_routes(ws, row, comparison):
    unavailable = getattr(comparison.eligibility, "unavailable", [])
    row = _p14_subsection(ws, row, "Routes Not Available")
    if not unavailable:
        ws.cell(row=row, column=1, value="No routes are currently classified as unavailable.").font = FONT_DATA
        return row + 2
    for ra in unavailable:
        ws.cell(row=row, column=1, value=ra.display_name).font = FONT_DATA
        row += 1
        for reason in getattr(ra, "reasons", []):
            ws.cell(row=row, column=2, value=reason).alignment = ALIGN_LEFT
            row += 1
    return row + 1


def _p14_write_next_steps(ws, row, comparison):
    row = _p14_subsection(ws, row, "Next Steps")
    gating = list(dict.fromkeys(getattr(comparison.eligibility, "gating_facts_needed", [])))

    if gating:
        ws.cell(
            row=row,
            column=1,
            value="To evaluate additional partnership routes, confirm the following gating facts:",
        ).font = FONT_DATA
        row += 1
        for idx, fact in enumerate(gating, 1):
            ws.cell(row=row, column=1, value=idx).font = FONT_DATA
            ws.cell(row=row, column=2, value=fact).alignment = ALIGN_LEFT
            row += 1
        row += 1

    generic_steps = [
        "Review any review-required items with the tax team.",
        "Confirm that the executed route assumptions match the intended transaction facts.",
        "If additional facts are obtained, re-run planning to evaluate any conditionally available routes.",
        "Engage practitioner review before relying on directional partnership-route comparisons in a live transaction.",
    ]
    for idx, step in enumerate(generic_steps, 1):
        ws.cell(row=row, column=1, value=idx).font = FONT_DATA
        ws.cell(row=row, column=2, value=step).alignment = ALIGN_LEFT
        row += 1
    return row + 1


# ---------------------------------------------------------------------------
# Existing Build 1 / Build 3 workbook builder — preserved verbatim below
# as the delegation target.
# ---------------------------------------------------------------------------


def _build_existing_workbook(engine_result, tax_input, output_path: str, *,
                             planning_comparison=None):
    """
    Generate the Excel workbook.

    Build 1 contract (unchanged): 4 tabs — Inputs, Buyer D&A/NPV, Seller
    Cost, Audit. This call shape is invoked by existing Build 1 drivers.

    Build 3 extension (additive): when planning_comparison is non-None,
    a 5th tab ("Planning_Comparison") is appended. The first 4 tabs are
    bit-identical to the Build 1 output regardless of whether Tab 5 is
    added.

    Args:
      engine_result: EngineResult from app.engine.orchestrator.run_engine
      tax_input:     TaxInput the engine ran against
      output_path:   file path to write the .xlsx to
      planning_comparison: optional PlanningComparison from
                     app.planning.scenario_runner.run_scenarios. When
                     provided, Tab 5 is added.
    """
    wb = Workbook()

    _build_tab1_inputs(wb, engine_result, tax_input)
    _build_tab2_buyer_da(wb, engine_result, tax_input)
    _build_tab3_seller_cost(wb, engine_result, tax_input)
    _build_tab4_audit(wb, engine_result, tax_input)

    # Tab 5: Planning Comparison — ONLY when planning_comparison is provided.
    # Strictly additive. Never modifies Tabs 1-4.
    if planning_comparison is not None:
        _build_tab5_planning_comparison(wb, planning_comparison, tax_input)

    wb.save(output_path)
    return output_path


def _build_tab1_inputs(wb, er, ti):
    """Tab 1: Inputs & Assumptions."""
    ws = wb.active
    ws.title = "Inputs_Assumptions"
    ws.column_dimensions["A"].width = 35
    ws.column_dimensions["B"].width = 30
    ws.column_dimensions["C"].width = 20

    row = 1
    row = _section_header(ws, row, "M&A Tax Basis Step-Up — Inputs & Assumptions")
    row = _blank(ws, row)

    row = _subsection(ws, row, "Transaction Details")
    row = _input_row(ws, row, "Transaction Form", ti.transaction_form.value)
    row = _input_row(ws, row, "Target Entity Type", ti.target_entity_type.value)
    row = _input_row(ws, row, "Buyer Entity Type", ti.buyer_entity_type.value)
    if ti.seller_type:
        row = _input_row(ws, row, "Seller Type", ti.seller_type.value)
    if ti.election_made:
        row = _input_row(ws, row, "Election", ti.election_made.value if hasattr(ti.election_made, 'value') else str(ti.election_made))
    row = _input_row(ws, row, "Percent Acquired", f"{ti.percent_acquired}%")
    row = _input_row(ws, row, "Transaction Date", str(ti.transaction_date or "Not provided"))
    row = _blank(ws, row)

    row = _subsection(ws, row, "Financial Details")
    row = _money_row(ws, row, "Purchase Price", float(ti.purchase_price))
    row = _money_row(ws, row, "Liabilities Assumed", float(ti.liabilities_assumed))
    row = _money_row(ws, row, "Buyer Transaction Costs", float(ti.transaction_costs_buyer))
    row = _money_row(ws, row, "Seller Transaction Costs", float(ti.transaction_costs_seller))
    row = _blank(ws, row)

    row = _subsection(ws, row, "Tax Rate Assumptions")
    row = _pct_row(ws, row, "Federal Corporate Rate", float(ti.federal_corporate_rate or Decimal("0.21")))
    if ti.federal_ordinary_rate:
        row = _pct_row(ws, row, "Federal Ordinary Rate", float(ti.federal_ordinary_rate))
    if ti.federal_capital_gains_rate:
        row = _pct_row(ws, row, "Federal LTCG Rate", float(ti.federal_capital_gains_rate))
    row = _pct_row(ws, row, "Bonus Depreciation", 1.0)
    row = _input_row(ws, row, "Bonus Authority", "OBBBA §70301 (permanent)")
    row = _blank(ws, row)

    row = _subsection(ws, row, "Routing Result")
    r = er.routing
    row = _input_row(ws, row, "Selected Rule", r.rule_id.value if r else "N/A")
    row = _input_row(ws, row, "Step-Up Result", r.step_up_result.value if r else "N/A")
    row = _input_row(ws, row, "Review Required", str(r.review_required) if r else "N/A")
    row = _input_row(ws, row, "Formula Version", "v10.7")


def _build_tab2_buyer_da(wb, er, ti):
    """Tab 2: Buyer Dep/Amort/NPV — formatted for LBO model copy-paste."""
    ws = wb.create_sheet("Buyer_DepAmort_NPV")

    if not er.buyer_da:
        if not er.computed and er.routing and er.routing.review_required:
            ws["A1"] = "Computation not performed in Build 1 — review required for this route"
        elif er.routing and er.routing.rule_id and er.routing.rule_id.value == "R-STOCK-NOELECT":
            ws["A1"] = "No step-up — buyer D&A not applicable"
        else:
            ws["A1"] = "Buyer D&A not available for this structure"
        ws["A1"].font = FONT_SUBHEADER
        return

    da = er.buyer_da
    proj_years = min(da.projection_years, 15)

    # Column widths
    ws.column_dimensions["A"].width = 25
    ws.column_dimensions["B"].width = 12
    ws.column_dimensions["C"].width = 18
    ws.column_dimensions["D"].width = 15
    ws.column_dimensions["E"].width = 12
    for i in range(proj_years):
        col = get_column_letter(6 + i)
        ws.column_dimensions[col].width = 15

    row = 1
    row = _section_header(ws, row, "Buyer Depreciation & Amortization Schedule")
    row = _blank(ws, row)

    # Header row
    headers = ["Asset", "Class", "Stepped-Up Basis", "Method", "Life (yr)"]
    for y in range(1, proj_years + 1):
        headers.append(f"Year {y}")
    headers.append("Total")

    for col_idx, header in enumerate(headers, 1):
        cell = ws.cell(row=row, column=col_idx, value=header)
        cell.font = FONT_HEADER
        cell.fill = FILL_HEADER
        cell.alignment = ALIGN_CENTER
    row += 1

    # Asset rows
    first_data_row = row
    for schedule in da.asset_schedules:
        ws.cell(row=row, column=1, value=schedule.description).font = FONT_DATA
        ws.cell(row=row, column=2, value=schedule.asset_class).font = FONT_DATA
        c = ws.cell(row=row, column=3, value=float(schedule.allocated_basis))
        c.font = FONT_INPUT
        c.number_format = NUM_FORMAT_USD
        ws.cell(row=row, column=4, value=schedule.recovery_method).font = FONT_DATA
        ws.cell(row=row, column=5, value=float(schedule.recovery_period_years)).font = FONT_DATA

        for y_idx, deduction in enumerate(schedule.annual_deductions[:proj_years]):
            c = ws.cell(row=row, column=6 + y_idx, value=float(deduction))
            c.font = FONT_FORMULA
            c.number_format = NUM_FORMAT_USD

        c = ws.cell(row=row, column=6 + proj_years, value=float(schedule.total_deductions))
        c.font = FONT_TOTAL
        c.number_format = NUM_FORMAT_USD
        row += 1

    last_data_row = row - 1

    # TOTAL ROW — the LBO copy-paste row
    row += 1
    ws.cell(row=row, column=1, value="TOTAL").font = FONT_TOTAL
    ws.cell(row=row, column=1).fill = FILL_TOTAL

    # Total basis
    col_letter = get_column_letter(3)
    ws.cell(row=row, column=3).value = f"=SUM({col_letter}{first_data_row}:{col_letter}{last_data_row})"
    ws.cell(row=row, column=3).font = FONT_TOTAL
    ws.cell(row=row, column=3).number_format = NUM_FORMAT_USD
    ws.cell(row=row, column=3).fill = FILL_TOTAL

    # Total per year — THIS IS THE LBO ROW
    for y_idx in range(proj_years):
        col = 6 + y_idx
        col_letter = get_column_letter(col)
        cell = ws.cell(row=row, column=col)
        cell.value = f"=SUM({col_letter}{first_data_row}:{col_letter}{last_data_row})"
        cell.font = FONT_TOTAL
        cell.number_format = NUM_FORMAT_USD
        cell.fill = FILL_TOTAL

    # Grand total
    total_col = 6 + proj_years
    total_letter = get_column_letter(total_col)
    cell = ws.cell(row=row, column=total_col)
    cell.value = f"=SUM({total_letter}{first_data_row}:{total_letter}{last_data_row})"
    cell.font = FONT_TOTAL
    cell.number_format = NUM_FORMAT_USD
    cell.fill = FILL_TOTAL

    # NPV block
    row += 2
    ws.cell(row=row, column=1, value="NPV of Tax Shield").font = FONT_SUBHEADER
    ws.cell(row=row, column=1).fill = FILL_SECTION
    row += 1
    ws.cell(row=row, column=1, value="Discount Rate").font = FONT_DATA
    dr = getattr(ti, 'discount_rate', None) or Decimal("0.08")
    ws.cell(row=row, column=2, value=float(dr)).font = FONT_INPUT
    ws.cell(row=row, column=2).number_format = NUM_FORMAT_PCT
    row += 1
    ws.cell(row=row, column=1, value="Corporate Tax Rate").font = FONT_DATA
    ws.cell(row=row, column=2, value=float(ti.federal_corporate_rate or Decimal("0.21"))).font = FONT_INPUT
    ws.cell(row=row, column=2).number_format = NUM_FORMAT_PCT
    row += 1
    ws.cell(row=row, column=1, value="NPV of Tax Shield").font = FONT_TOTAL
    ws.cell(row=row, column=2, value=float(da.npv_tax_shield)).font = FONT_TOTAL
    ws.cell(row=row, column=2).number_format = NUM_FORMAT_USD


def _build_tab3_seller_cost(wb, er, ti):
    """Tab 3: Seller Cost by character bucket."""
    ws = wb.create_sheet("Seller_Cost")
    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 20
    ws.column_dimensions["C"].width = 15
    ws.column_dimensions["D"].width = 20

    row = 1
    row = _section_header(ws, row, "Seller Tax Cost Analysis")
    row = _blank(ws, row)

    if not er.seller_tax:
        ws.cell(row=row, column=1, value="Seller tax not computed").font = FONT_DATA
        return

    st = er.seller_tax

    row = _subsection(ws, row, "Summary")
    row = _input_row(ws, row, "Seller Type", st.seller_type)
    row = _money_row(ws, row, "Total Gain", float(st.total_gain))
    row = _money_row(ws, row, "Total Seller Tax", float(st.total_seller_tax))
    if st.total_gain > ZERO:
        row = _pct_row(ws, row, "Effective Rate", float(st.effective_rate))
    row = _blank(ws, row)

    if st.tax_by_character:
        row = _subsection(ws, row, "Tax by Character Bucket")
        headers = ["Character", "Amount", "Rate", "Tax"]
        for col_idx, h in enumerate(headers, 1):
            cell = ws.cell(row=row, column=col_idx, value=h)
            cell.font = FONT_HEADER
            cell.fill = FILL_HEADER
            cell.alignment = ALIGN_CENTER
        row += 1

        for bucket in st.tax_by_character:
            if bucket.amount != ZERO:
                ws.cell(row=row, column=1, value=bucket.character).font = FONT_DATA
                c = ws.cell(row=row, column=2, value=float(bucket.amount))
                c.font = FONT_FORMULA
                c.number_format = NUM_FORMAT_USD
                c = ws.cell(row=row, column=3, value=float(bucket.rate))
                c.font = FONT_INPUT
                c.number_format = NUM_FORMAT_PCT
                c = ws.cell(row=row, column=4, value=float(bucket.tax))
                c.font = FONT_FORMULA
                c.number_format = NUM_FORMAT_USD
                row += 1

    row = _blank(ws, row)
    if st.entity_tax > ZERO:
        row = _money_row(ws, row, "Entity-Level Tax", float(st.entity_tax))
    if st.shareholder_tax > ZERO:
        row = _money_row(ws, row, "Shareholder-Level Tax", float(st.shareholder_tax))
    if st.niit_amount > ZERO:
        row = _money_row(ws, row, "NIIT (§1411)", float(st.niit_amount))

    # Shareholder pass-through detail for §338(h)(10) / §336(e)
    passthroughs = None
    if er.sec338h10 and hasattr(er.sec338h10, 'shareholder_passthroughs'):
        passthroughs = er.sec338h10.shareholder_passthroughs
    elif er.sec336e and hasattr(er.sec336e, 'shareholder_passthroughs'):
        passthroughs = er.sec336e.shareholder_passthroughs

    if passthroughs:
        row = _blank(ws, row)
        row = _subsection(ws, row, "§1366(f)(2) Shareholder Pass-Through Detail")
        headers = ["Shareholder", "Gross Ordinary", "Gross §1231", "Gross Capital",
                   "BIG Loss Ordinary", "BIG Loss §1231", "BIG Loss Capital",
                   "Liquidation Gain"]
        for col_idx, h in enumerate(headers, 1):
            cell = ws.cell(row=row, column=col_idx, value=h)
            cell.font = FONT_HEADER
            cell.fill = FILL_HEADER
            cell.alignment = ALIGN_CENTER
        row += 1

        for pt in passthroughs:
            ws.cell(row=row, column=1, value=pt.name).font = FONT_DATA
            c = ws.cell(row=row, column=2, value=float(pt.gross_income.ordinary))
            c.font = FONT_FORMULA; c.number_format = NUM_FORMAT_USD
            c = ws.cell(row=row, column=3, value=float(pt.gross_income.section_1231))
            c.font = FONT_FORMULA; c.number_format = NUM_FORMAT_USD
            c = ws.cell(row=row, column=4, value=float(pt.gross_income.capital))
            c.font = FONT_FORMULA; c.number_format = NUM_FORMAT_USD
            c = ws.cell(row=row, column=5, value=float(pt.big_tax_loss.ordinary))
            c.font = FONT_FORMULA; c.number_format = NUM_FORMAT_USD
            c = ws.cell(row=row, column=6, value=float(pt.big_tax_loss.section_1231))
            c.font = FONT_FORMULA; c.number_format = NUM_FORMAT_USD
            c = ws.cell(row=row, column=7, value=float(pt.big_tax_loss.capital))
            c.font = FONT_FORMULA; c.number_format = NUM_FORMAT_USD
            c = ws.cell(row=row, column=8, value=float(pt.liquidation_gain))
            c.font = FONT_FORMULA; c.number_format = NUM_FORMAT_USD
            row += 1


def _build_tab4_audit(wb, er, ti):
    """Tab 4: Sources, Assumptions, Audit — full contract."""
    ws = wb.create_sheet("Sources_Assumptions_Audit")
    ws.column_dimensions["A"].width = 35
    ws.column_dimensions["B"].width = 50
    ws.column_dimensions["C"].width = 20

    from uuid import uuid4
    run_id = f"run-{date.today().isoformat()}-{uuid4().hex[:8]}"

    row = 1
    row = _section_header(ws, row, "Sources, Assumptions & Audit Trail")
    row = _blank(ws, row)

    # --- Run Metadata ---
    row = _subsection(ws, row, "Run Metadata")
    row = _input_row(ws, row, "Run ID", run_id)
    row = _input_row(ws, row, "Formula Version", "v10.7")
    row = _input_row(ws, row, "Generated Date", date.today().isoformat())
    row = _input_row(ws, row, "Mode", "Interactive (Build 1)")
    r = er.routing
    row = _input_row(ws, row, "Rule ID", r.rule_id.value if r else "N/A")
    row = _input_row(ws, row, "Routing Path", " → ".join(r.routing_path) if r else "N/A")
    row = _input_row(ws, row, "Step-Up Result", r.step_up_result.value if r else "N/A")
    row = _input_row(ws, row, "Computation Completed", str(er.computed))
    row = _input_row(ws, row, "Review Required", str(r.review_required) if r else "N/A")
    row = _blank(ws, row)

    # --- Source Documents ---
    row = _subsection(ws, row, "Source Documents")
    row = _input_row(ws, row, "Data Source", "User-provided facts (Interactive Mode)")
    row = _input_row(ws, row, "Documents Uploaded", "None (Build 1 — no document extraction)")
    row = _input_row(ws, row, "Extraction Confidence", "N/A (Build 1 — all inputs user-confirmed)")
    row = _blank(ws, row)

    # --- Assumptions Used ---
    # Package 16: full catalog rendering via shared helper. The prior block
    # hardcoded 5 of the 20 cataloged defaults and labeled every row either
    # "Defaulted" or "User-provided" regardless of the actual binding. The
    # shared helper reads ENGINE_DEFAULTS and classifies each entry as
    # Engine default / User-supplied / Regulatory-structural, grouped into
    # two subsections: tax rates and policy values, then regulatory-structural
    # constants (MACRS, §197, mid-month, projection, bonus).
    from app.outputs.assumptions_renderer import render_assumptions_rows
    row = _subsection(ws, row, "Assumptions Used")
    headers = ["Assumption", "Value", "Source"]
    for col_idx, h in enumerate(headers, 1):
        cell = ws.cell(row=row, column=col_idx, value=h)
        cell.font = FONT_HEADER
        cell.fill = FILL_HEADER
        cell.alignment = ALIGN_CENTER
    row += 1

    assumption_rows = render_assumptions_rows(ti, engine_result=er)
    current_group = None
    for group, label, value, source in assumption_rows:
        if group != current_group:
            # Group subheader row: fill A:C to match the visual hierarchy
            # of other subsection headers elsewhere on this tab. Previous
            # Package 16 draft only filled column A, making the group breaks
            # look narrower than the surrounding "Source Documents" and
            # "Override History" headers.
            ws.cell(row=row, column=1, value=group).font = FONT_SUBHEADER
            for col in (1, 2, 3):
                ws.cell(row=row, column=col).fill = FILL_SECTION
            row += 1
            current_group = group
        ws.cell(row=row, column=1, value=label).font = FONT_DATA
        ws.cell(row=row, column=2, value=value).font = FONT_INPUT
        ws.cell(row=row, column=3, value=source).font = FONT_DATA
        row += 1
    row = _blank(ws, row)

    # --- Override History ---
    row = _subsection(ws, row, "Override History")
    row = _input_row(ws, row, "Overrides Applied", "None (Build 1 interactive mode — no overrides)")
    row = _input_row(ws, row, "Assumption Conflicts", "None detected")
    row = _blank(ws, row)

    # --- Review Required Reasons ---
    if r and r.review_required_reasons:
        row = _subsection(ws, row, "Review Required Reasons")
        for reason in r.review_required_reasons:
            ws.cell(row=row, column=1, value="⚠️").font = FONT_DATA
            ws.cell(row=row, column=2, value=reason).font = FONT_DATA
            row += 1
        row = _blank(ws, row)

    # --- Warnings ---
    if er.warnings:
        row = _subsection(ws, row, "Computation Warnings")
        for w in er.warnings:
            ws.cell(row=row, column=1, value="⚠️").font = FONT_DATA
            ws.cell(row=row, column=2, value=w).font = Font(name="Arial", size=9)
            ws.cell(row=row, column=2).alignment = ALIGN_LEFT
            row += 1
        row = _blank(ws, row)

    # --- Key Intermediates ---
    row = _subsection(ws, row, "Key Computation Intermediates")
    if er.sec338h10:
        comp = er.sec338h10
        row = _input_row(ws, row, "ADSP", f"${float(comp.adsp):,.0f}" if comp.adsp else "N/A")
        row = _input_row(ws, row, "AGUB", f"${float(comp.agub_result.agub):,.0f}" if comp.agub_result else "N/A")
        if comp.big_tax_amount:
            row = _input_row(ws, row, "BIG Tax", f"${float(comp.big_tax_amount):,.0f}")
    elif er.sec338g:
        comp = er.sec338g
        row = _input_row(ws, row, "ADSP", f"${float(comp.adsp_result.adsp):,.0f}" if comp.adsp_result else "N/A")
        row = _input_row(ws, row, "AGUB", f"${float(comp.agub_result.agub):,.0f}" if comp.agub_result else "N/A")
        row = _input_row(ws, row, "Target Tax", f"${float(comp.target_level_tax):,.0f}")
    elif er.sec336e:
        comp = er.sec336e
        row = _input_row(ws, row, "ADADP", f"${float(comp.adadp):,.0f}")
        row = _input_row(ws, row, "AGUB", f"${float(comp.agub):,.0f}")
    elif er.direct_asset:
        comp = er.direct_asset
        row = _input_row(ws, row, "Total Consideration", f"${float(comp.total_consideration):,.0f}")
    else:
        row = _input_row(ws, row, "Note", "No intermediates available for this path")


# --- Helper functions ---

# ---------------------------------------------------------------------------
# Tab 5 — Planning Comparison (Build 3 Package 11, additive)
# ---------------------------------------------------------------------------

def _build_tab5_planning_comparison(wb, planning_comparison, ti):
    """
    Tab 5: Planning Comparison — side-by-side route comparison for Planning mode.

    Strictly additive: only invoked when planning_comparison is non-None.
    Reads solely from PlanningComparison — no tax computation, no engine
    re-invocation. All numbers and flags flow from populated
    ScenarioComparison objects.
    """
    ws = wb.create_sheet("Planning_Comparison")

    # Column widths for readability
    ws.column_dimensions["A"].width = 35  # Route / label
    for col_letter in ("B", "C", "D", "E", "F", "G"):
        ws.column_dimensions[col_letter].width = 20

    row = 1

    # Header
    row = _section_header(ws, row, "Planning Comparison — Route Analysis")
    row = _blank(ws, row)

    # Deal context (if available)
    if ti is not None:
        row = _input_row(ws, row, "Target entity type",
                         ti.target_entity_type.value)
        row = _input_row(ws, row, "Buyer entity type",
                         ti.buyer_entity_type.value)
        row = _input_row(ws, row, "Transaction form",
                         ti.transaction_form.value)
        row = _money_row(ws, row, "Purchase price", ti.purchase_price)
        row = _input_row(ws, row, "Percent acquired", f"{ti.percent_acquired}%")
        row = _blank(ws, row)

    # Out-of-scope short-circuit
    if not planning_comparison.eligibility.in_scope:
        row = _subsection(ws, row, "Planning mode not in scope")
        note_cell = ws.cell(row=row, column=1,
                            value=planning_comparison.eligibility.scope_note
                            or "Out of scope")
        note_cell.font = FONT_DATA
        note_cell.alignment = ALIGN_LEFT
        return

    # Executed scenarios table
    executed = [s for s in planning_comparison.scenarios if s.executed]
    skipped = [s for s in planning_comparison.scenarios if not s.executed]

    row = _subsection(ws, row, "Executed Scenarios")
    row = _blank(ws, row)

    # Table headers
    headers = [
        "Route",
        "Rule ID",
        "Step-Up Amount",
        "Buyer NPV Shield",
        "Seller Leakage",
        "Seller Proceeds",
        "Review Items",
    ]
    for col_idx, h in enumerate(headers, 1):
        cell = ws.cell(row=row, column=col_idx, value=h)
        cell.font = FONT_HEADER
        cell.fill = FILL_HEADER
        cell.alignment = ALIGN_CENTER
    row += 1

    # Data rows — executed scenarios
    buyer_rank_map = {idx: pos + 1
                      for pos, idx in enumerate(planning_comparison.ranking_by_buyer_npv)}
    seller_rank_map = {idx: pos + 1
                       for pos, idx in enumerate(planning_comparison.ranking_by_seller_proceeds)}

    for scen_idx, s in enumerate(planning_comparison.scenarios):
        if not s.executed:
            continue

        ws.cell(row=row, column=1, value=s.display_name).font = FONT_DATA
        ws.cell(row=row, column=2, value=s.rule_id.value).font = FONT_DATA

        step_up = ws.cell(row=row, column=3, value=_to_float(s.step_up_amount))
        step_up.number_format = NUM_FORMAT_USD
        step_up.font = FONT_DATA

        npv = ws.cell(row=row, column=4, value=_to_float(s.buyer_npv_tax_shield))
        npv.number_format = NUM_FORMAT_USD
        npv.font = FONT_DATA

        # Seller-side: mark with asterisk + color if incomplete
        leakage_val = _to_float(s.total_tax_leakage)
        leakage = ws.cell(row=row, column=5, value=leakage_val)
        leakage.number_format = NUM_FORMAT_USD
        if not s.seller_side_kpis_complete:
            leakage.font = Font(name="Arial", size=10, italic=True, color="C00000")
            leakage.comment = None  # noqa — comment API would need openpyxl.comments
        else:
            leakage.font = FONT_DATA

        proceeds_val = _to_float(s.seller_after_tax_proceeds)
        proceeds = ws.cell(row=row, column=6, value=proceeds_val)
        proceeds.number_format = NUM_FORMAT_USD
        if not s.seller_side_kpis_complete:
            proceeds.font = Font(name="Arial", size=10, italic=True, color="C00000")
        else:
            proceeds.font = FONT_DATA

        review_cell = ws.cell(row=row, column=7, value=s.review_required_count)
        review_cell.font = FONT_DATA
        review_cell.alignment = ALIGN_CENTER

        row += 1

    # Footnote for incomplete seller-side KPIs
    if any(s.executed and not s.seller_side_kpis_complete
           for s in planning_comparison.scenarios):
        row += 1
        note = ws.cell(
            row=row, column=1,
            value=("Red italic: seller-side KPIs INCOMPLETE — displayed number "
                   "captures target-level tax only (e.g., §338(g)). True leakage "
                   "exceeds the displayed number. Route excluded from "
                   "seller-side ranking.")
        )
        note.font = Font(name="Arial", size=9, italic=True, color="C00000")
        note.alignment = ALIGN_LEFT
        row += 1

    row = _blank(ws, row)

    # Rankings
    row = _subsection(ws, row, "Rankings")
    row = _blank(ws, row)

    if planning_comparison.ranking_by_buyer_npv:
        ws.cell(row=row, column=1,
                value="By buyer NPV (tax shield, descending):").font = FONT_SUBHEADER
        row += 1
        for pos, idx in enumerate(planning_comparison.ranking_by_buyer_npv, 1):
            s = planning_comparison.scenarios[idx]
            ws.cell(row=row, column=1,
                    value=f"  {pos}. {s.display_name}").font = FONT_DATA
            cell = ws.cell(row=row, column=2, value=_to_float(s.buyer_npv_tax_shield))
            cell.number_format = NUM_FORMAT_USD
            cell.font = FONT_DATA
            row += 1
        row = _blank(ws, row)

    if planning_comparison.ranking_by_seller_proceeds:
        ws.cell(row=row, column=1,
                value="By seller after-tax proceeds (descending, excludes incomplete):"
                ).font = FONT_SUBHEADER
        row += 1
        for pos, idx in enumerate(planning_comparison.ranking_by_seller_proceeds, 1):
            s = planning_comparison.scenarios[idx]
            ws.cell(row=row, column=1,
                    value=f"  {pos}. {s.display_name}").font = FONT_DATA
            cell = ws.cell(row=row, column=2,
                           value=_to_float(s.seller_after_tax_proceeds))
            cell.number_format = NUM_FORMAT_USD
            cell.font = FONT_DATA
            row += 1
        row = _blank(ws, row)

    # Skipped scenarios
    if skipped:
        row = _subsection(ws, row, "Skipped Scenarios")
        row += 1
        for s in skipped:
            ws.cell(row=row, column=1,
                    value=s.display_name).font = FONT_SUBHEADER
            row += 1
            ws.cell(row=row, column=1,
                    value=f"  Reason: {s.skip_reason or '(none)'}").font = FONT_DATA
            row += 1
            row = _blank(ws, row)

    # Unavailable routes
    unavailable = planning_comparison.eligibility.unavailable
    if unavailable:
        row = _subsection(ws, row, "Unavailable Routes")
        row += 1
        for route in unavailable:
            ws.cell(row=row, column=1,
                    value=f"{route.display_name} ({route.rule_id.value})"
                    ).font = FONT_SUBHEADER
            row += 1
            for cond in route.negative_conditions_fired:
                ws.cell(row=row, column=1,
                        value=f"  Blocker: {cond}").font = FONT_DATA
                row += 1
            row = _blank(ws, row)

    # Gating facts
    gating = planning_comparison.eligibility.gating_facts_needed
    if gating:
        row = _subsection(ws, row, "Gating Facts Needed")
        row += 1
        ws.cell(row=row, column=1,
                value="Supply these facts and re-run to evaluate conditional routes:"
                ).font = FONT_DATA
        row += 1
        for f in gating:
            ws.cell(row=row, column=1, value=f"  {f}").font = FONT_DATA
            row += 1
        row = _blank(ws, row)

    # Consistency issues
    if planning_comparison.consistency_issues:
        row = _subsection(ws, row, "Consistency Issues")
        row += 1
        for issue in planning_comparison.consistency_issues:
            severity_marker = "ERROR" if issue.severity.value == "error" else "WARN"
            ws.cell(row=row, column=1,
                    value=f"  [{severity_marker}] [{issue.rule_name}] {issue.message}"
                    ).font = FONT_DATA
            row += 1


def _to_float(v) -> float:
    """Convert Decimal to float for openpyxl numeric cells."""
    if v is None:
        return 0.0
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


# ---------------------------------------------------------------------------
# Shared style helpers (used by Tabs 1-4 and Tab 5)
# ---------------------------------------------------------------------------

def _section_header(ws, row, title):
    cell = ws.cell(row=row, column=1, value=title)
    cell.font = Font(name="Arial", bold=True, size=14, color="1F4E79")
    return row + 1


def _subsection(ws, row, title):
    cell = ws.cell(row=row, column=1, value=title)
    cell.font = FONT_SUBHEADER
    cell.fill = FILL_SECTION
    ws.cell(row=row, column=2).fill = FILL_SECTION
    return row + 1


def _input_row(ws, row, label, value):
    ws.cell(row=row, column=1, value=label).font = FONT_DATA
    ws.cell(row=row, column=2, value=str(value)).font = FONT_INPUT
    return row + 1


def _money_row(ws, row, label, value):
    ws.cell(row=row, column=1, value=label).font = FONT_DATA
    c = ws.cell(row=row, column=2, value=value)
    c.font = FONT_INPUT
    c.number_format = NUM_FORMAT_USD
    return row + 1


def _pct_row(ws, row, label, value):
    ws.cell(row=row, column=1, value=label).font = FONT_DATA
    c = ws.cell(row=row, column=2, value=value)
    c.font = FONT_INPUT
    c.number_format = NUM_FORMAT_PCT
    return row + 1


def _blank(ws, row):
    return row + 1
