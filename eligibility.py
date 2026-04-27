"""
Memo Builder — generates internal working memo and client deliverable memo.

Internal memo: 12 deterministic sections per CLAUDE.md Section 6.1.
Client memo: same analysis, filtered for external delivery per CLAUDE.md Section 6.2.

Spec v10.7 Section 6.1 and 6.2.
"""
from decimal import Decimal
from datetime import date
from uuid import uuid4

from app.shared.decimal_utils import ZERO, truncate_2dp


def build_internal_memo(engine_result, tax_input) -> str:
    """Generate internal working memo (Markdown) — 12 deterministic sections."""
    ti = tax_input
    er = engine_result
    r = er.routing

    rule_display = r.rule_id.value if r else "N/A"
    step_up = r.step_up_result.value if r else "N/A"
    run_id = f"run-{date.today().isoformat()}-{uuid4().hex[:8]}"

    lines = []
    lines.append("# M&A Tax Basis Step-Up — Internal Working Memo")
    lines.append("")
    lines.append(f"**Generated:** {date.today().isoformat()}")
    lines.append(f"**Formula Version:** v10.7")
    lines.append(f"**Mode:** Interactive (Build 1)")
    lines.append(f"**Run ID:** {run_id}")
    lines.append("")

    # --- Section 1: Executive Summary ---
    lines.append("## 1. Executive Summary")
    lines.append("")
    lines.append(f"**Selected Structure:** {rule_display}")
    lines.append(f"**Step-Up Result:** {step_up}")

    if er.buyer_da and er.buyer_da.npv_tax_shield > ZERO:
        lines.append(f"**NPV of Tax Shield:** ${_fmt(er.buyer_da.npv_tax_shield)}")
    if er.seller_tax and er.seller_tax.total_seller_tax > ZERO:
        lines.append(f"**Total Seller Tax Cost:** ${_fmt(er.seller_tax.total_seller_tax)}")
        lines.append(f"**Effective Seller Rate:** {_fmt_pct(er.seller_tax.effective_rate)}")

    if r and r.review_required:
        lines.append("")
        lines.append("⚠️ **REVIEW REQUIRED:**")
        for reason in r.review_required_reasons:
            lines.append(f"- {reason}")
    lines.append("")

    # --- Section 2: Documents Reviewed ---
    lines.append("## 2. Documents Reviewed")
    lines.append("")
    lines.append("Facts provided directly by user in Interactive Mode (Build 1).")
    lines.append("No documents were uploaded or extracted. All inputs are user-confirmed.")
    lines.append("")

    # --- Section 3: Extracted/Provided Facts ---
    lines.append("## 3. Extracted / Provided Facts")
    lines.append("")
    lines.append("| Field | Value |")
    lines.append("|---|---|")
    lines.append(f"| Transaction Form | {ti.transaction_form.value} |")
    lines.append(f"| Target Entity Type | {ti.target_entity_type.value} |")
    lines.append(f"| Buyer Entity Type | {ti.buyer_entity_type.value} |")
    if ti.seller_type:
        lines.append(f"| Seller Type | {ti.seller_type.value} |")
    lines.append(f"| Purchase Price | ${_fmt(ti.purchase_price)} |")
    lines.append(f"| Percent Acquired | {ti.percent_acquired}% |")
    if ti.liabilities_assumed > ZERO:
        lines.append(f"| Liabilities Assumed | ${_fmt(ti.liabilities_assumed)} |")
    if ti.election_made:
        lines.append(f"| Election | {ti.election_made.value if hasattr(ti.election_made, 'value') else ti.election_made} |")
    if ti.transaction_costs_buyer > ZERO:
        lines.append(f"| Buyer Transaction Costs | ${_fmt(ti.transaction_costs_buyer)} |")
    if ti.transaction_costs_seller > ZERO:
        lines.append(f"| Seller Transaction Costs | ${_fmt(ti.transaction_costs_seller)} |")
    if ti.transaction_date:
        lines.append(f"| Transaction Date | {ti.transaction_date} |")
    lines.append("")

    # --- Section 4: Assumptions Used ---
    # Package 16: full catalog rendering via shared helper. This replaces an
    # earlier ad-hoc table that hardcoded 5 of the 20 cataloged defaults and
    # labeled all entries "Defaulted" regardless of whether the user supplied
    # a value. The shared helper reads ENGINE_DEFAULTS and classifies each
    # entry as Engine default / User-supplied / Regulatory-structural.
    from app.outputs.assumptions_renderer import render_assumptions_markdown
    lines.append(render_assumptions_markdown(
        ti,
        engine_result=er,
        heading_level=2,
        heading_text="4. Assumptions Used",
    ))
    lines.append("")

    # --- Section 5: Eligibility and Routing Analysis ---
    lines.append("## 5. Eligibility and Routing Analysis")
    lines.append("")
    if r:
        lines.append(f"**Routing Path:** {' → '.join(r.routing_path)}")
        lines.append(f"**Computation Reference:** {r.computation_ref}")
        lines.append(f"**Rule ID:** {rule_display}")
    lines.append("")

    # --- Section 6: Transaction Permutations Considered ---
    lines.append("## 6. Transaction Permutations Considered")
    lines.append("")
    lines.append("Interactive Mode: single structure analyzed per user-specified election.")
    lines.append("Planning mode comparison (multiple structures side-by-side) is available in Build 4.")
    lines.append("")

    # --- Section 7: Selected Analysis Path ---
    lines.append("## 7. Selected Analysis Path")
    lines.append("")
    lines.append(f"**Rule:** {rule_display}")
    lines.append(f"**Step-Up Result:** {step_up}")
    if r:
        lines.append(f"**Computation Reference:** {r.computation_ref}")
    if not er.computed:
        lines.append(f"**Note:** Computation was not performed. {er.computation_skipped_reason}")
    lines.append("")

    # --- Section 8: Buyer Step-Up / D&A Results ---
    lines.append("## 8. Buyer Step-Up / Depreciation / Amortization")
    lines.append("")
    if er.buyer_da:
        lines.append("| Asset | Class | Basis | Method | Recovery | Year 1 |")
        lines.append("|---|---|---|---|---|---|")
        for s in er.buyer_da.asset_schedules:
            y1 = s.annual_deductions[0] if s.annual_deductions else ZERO
            lines.append(f"| {s.description} | {s.asset_class} | ${_fmt(s.allocated_basis)} | "
                        f"{s.recovery_method} | {s.recovery_period_years}yr | ${_fmt(y1)} |")
        lines.append("")
        lines.append(f"**Total D&A (all years):** ${_fmt(er.buyer_da.total_deductions)}")
        lines.append(f"**NPV of Tax Shield:** ${_fmt(er.buyer_da.npv_tax_shield)}")
        if er.buyer_da.total_remaining_unprojected > ZERO:
            lines.append(f"**Basis beyond projection horizon:** ${_fmt(er.buyer_da.total_remaining_unprojected)}")
    else:
        if not er.computed and r and r.review_required:
            lines.append(
                "Buyer D&A schedule not computed in Build 1 for this route. "
                "Preliminary output provided for review-required path."
            )
        elif r and r.rule_id and r.rule_id.value == "R-STOCK-NOELECT":
            lines.append("No inside step-up — buyer D&A not applicable for this structure.")
        else:
            lines.append("Buyer D&A not available for this structure.")
    lines.append("")

    # --- Section 9: Seller Tax Cost Results ---
    lines.append("## 9. Seller Tax Cost")
    lines.append("")
    if er.seller_tax:
        st = er.seller_tax
        lines.append(f"**Seller Type:** {st.seller_type}")
        lines.append(f"**Total Gain:** ${_fmt(st.total_gain)}")
        lines.append("")
        if st.tax_by_character:
            lines.append("| Character | Amount | Rate | Tax |")
            lines.append("|---|---|---|---|")
            for bucket in st.tax_by_character:
                if bucket.amount != ZERO:
                    lines.append(f"| {bucket.character} | ${_fmt(bucket.amount)} | "
                                f"{_fmt_pct(bucket.rate)} | ${_fmt(bucket.tax)} |")
        lines.append("")
        if st.entity_tax > ZERO:
            lines.append(f"**Entity-Level Tax:** ${_fmt(st.entity_tax)}")
        if st.shareholder_tax > ZERO:
            lines.append(f"**Shareholder-Level Tax:** ${_fmt(st.shareholder_tax)}")
        if st.niit_amount > ZERO:
            lines.append(f"**NIIT (§1411):** ${_fmt(st.niit_amount)}")
        lines.append(f"**Total Seller Tax:** ${_fmt(st.total_seller_tax)}")
        lines.append(f"**Effective Rate:** {_fmt_pct(st.effective_rate)}")
    else:
        lines.append("Seller tax not computed for this structure.")
    lines.append("")

    # --- Section 10: Issues / Flags / Review-Required Items ---
    lines.append("## 10. Issues, Flags, and Review Items")
    lines.append("")
    has_items = False
    if r and r.review_required and r.review_required_reasons:
        for reason in r.review_required_reasons:
            lines.append(f"- {reason}")
            has_items = True
    if er.warnings:
        for w in er.warnings:
            if not (r and r.review_required and w in r.review_required_reasons):
                lines.append(f"- {w}")
                has_items = True
    if not has_items:
        lines.append("No issues or flags identified.")
    lines.append("")

    # --- Section 11: Authorities Cited ---
    lines.append("## 11. Authorities Cited")
    lines.append("")
    lines.append(_get_authorities(rule_display))
    lines.append("")

    # --- Section 12: Audit Trail Summary ---
    # Package 17: replaces the prior 6-line audit metadata block with a
    # full decision trace (routing, computation reference, routing path,
    # review_required reasons, warnings, consistency findings) rendered
    # by the shared decision_trace_renderer, followed by a preserved
    # minimal audit metadata footer (Run ID, Formula Version, Mode,
    # Generated date) for run provenance. The prior structure treated
    # the rule ID and review_required flag as separate line items; those
    # are now surfaced by the decision trace renderer with proper
    # context, so this section no longer duplicates them.
    from app.outputs.decision_trace_renderer import render_decision_trace_markdown
    lines.append(render_decision_trace_markdown(
        er,
        heading_level=2,
        heading_text="12. Audit Trail Summary",
    ))
    lines.append("")
    lines.append("**Run metadata**")
    lines.append("")
    lines.append(f"- **Run ID:** {run_id}")
    lines.append(f"- **Formula Version:** v10.7")
    lines.append(f"- **Generated:** {date.today().isoformat()}")
    lines.append(f"- **Mode:** Interactive (Build 1)")
    lines.append("")

    return "\n".join(lines)


def build_client_memo(engine_result, tax_input) -> str:
    """Generate client deliverable memo — filtered version of internal.

    Strips: audit trail, formula version, mode, run ID.
    Adds: Phase 0 directional guidance disclaimer.

    Package 16 note: unlike earlier drafts, this memo retains the full
    "Assumptions Used" table (including the Source column) because every
    assumption underlying the client's numbers is relevant to their review.
    The shared renderer is used for both internal and client memos to
    guarantee they stay in sync.
    """
    ti = tax_input
    er = engine_result
    r = er.routing

    rule_display = r.rule_id.value if r else "N/A"
    step_up = r.step_up_result.value if r else "N/A"

    lines = []
    lines.append("# M&A Tax Basis Step-Up — Analysis Memorandum")
    lines.append("")
    lines.append(f"**Date:** {date.today().isoformat()}")
    lines.append("")

    # Section 1: Executive Summary (same as internal, no run ID)
    lines.append("## 1. Executive Summary")
    lines.append("")
    lines.append(f"**Selected Structure:** {rule_display}")
    lines.append(f"**Step-Up Result:** {step_up}")
    if er.buyer_da and er.buyer_da.npv_tax_shield > ZERO:
        lines.append(f"**NPV of Tax Shield:** ${_fmt(er.buyer_da.npv_tax_shield)}")
    if er.seller_tax and er.seller_tax.total_seller_tax > ZERO:
        lines.append(f"**Total Seller Tax Cost:** ${_fmt(er.seller_tax.total_seller_tax)}")
    if r and r.review_required:
        lines.append("")
        lines.append("⚠️ **Items requiring further review are noted below.**")
    lines.append("")

    # Section 2: Facts Provided
    lines.append("## 2. Facts Provided")
    lines.append("")
    lines.append("| Field | Value |")
    lines.append("|---|---|")
    lines.append(f"| Transaction Form | {ti.transaction_form.value} |")
    lines.append(f"| Target Entity Type | {ti.target_entity_type.value} |")
    lines.append(f"| Buyer Entity Type | {ti.buyer_entity_type.value} |")
    lines.append(f"| Purchase Price | ${_fmt(ti.purchase_price)} |")
    lines.append(f"| Percent Acquired | {ti.percent_acquired}% |")
    if ti.liabilities_assumed > ZERO:
        lines.append(f"| Liabilities Assumed | ${_fmt(ti.liabilities_assumed)} |")
    if ti.election_made:
        lines.append(f"| Election | {ti.election_made.value if hasattr(ti.election_made, 'value') else ti.election_made} |")
    if ti.transaction_costs_buyer > ZERO:
        lines.append(f"| Buyer Transaction Costs | ${_fmt(ti.transaction_costs_buyer)} |")
    if ti.transaction_costs_seller > ZERO:
        lines.append(f"| Seller Transaction Costs | ${_fmt(ti.transaction_costs_seller)} |")
    lines.append("")

    # Section 3: Key Assumptions
    # Package 16: full catalog rendering via shared helper. The client memo
    # uses the same renderer as the internal memo; the additional detail in
    # the structural constants table is appropriate for external delivery
    # because it surfaces every assumption that could affect the numbers
    # shown to a client reviewer.
    from app.outputs.assumptions_renderer import render_assumptions_markdown
    lines.append(render_assumptions_markdown(
        ti,
        engine_result=er,
        heading_level=2,
        heading_text="3. Key Assumptions",
    ))
    lines.append("")

    # Section 4: Routing
    lines.append("## 4. Structure and Eligibility")
    lines.append("")
    if r:
        lines.append(f"**Selected Structure:** {rule_display}")
        lines.append(f"**Step-Up Result:** {step_up}")
    lines.append("")

    # Section 5: Buyer Results
    lines.append("## 5. Buyer Step-Up / Depreciation / Amortization")
    lines.append("")
    if er.buyer_da:
        lines.append("| Asset | Class | Basis | Method | Recovery | Year 1 |")
        lines.append("|---|---|---|---|---|---|")
        for s in er.buyer_da.asset_schedules:
            y1 = s.annual_deductions[0] if s.annual_deductions else ZERO
            lines.append(f"| {s.description} | {s.asset_class} | ${_fmt(s.allocated_basis)} | "
                        f"{s.recovery_method} | {s.recovery_period_years}yr | ${_fmt(y1)} |")
        lines.append("")
        lines.append(f"**Total D&A (all years):** ${_fmt(er.buyer_da.total_deductions)}")
        lines.append(f"**NPV of Tax Shield:** ${_fmt(er.buyer_da.npv_tax_shield)}")
    else:
        if not er.computed and r and r.review_required:
            lines.append(
                "Buyer D&A schedule not computed in Build 1 for this route. "
                "Preliminary output provided for review-required path."
            )
        elif r and r.rule_id and r.rule_id.value == "R-STOCK-NOELECT":
            lines.append("No inside step-up — buyer D&A not applicable for this structure.")
        else:
            lines.append("Buyer D&A not available for this structure.")
    lines.append("")

    # Section 6: Seller Tax Cost
    lines.append("## 6. Seller Tax Cost")
    lines.append("")
    if er.seller_tax and er.seller_tax.total_seller_tax > ZERO:
        st = er.seller_tax
        lines.append(f"**Total Gain:** ${_fmt(st.total_gain)}")
        if st.tax_by_character:
            lines.append("")
            lines.append("| Character | Amount | Rate | Tax |")
            lines.append("|---|---|---|---|")
            for bucket in st.tax_by_character:
                if bucket.amount != ZERO:
                    lines.append(f"| {bucket.character} | ${_fmt(bucket.amount)} | "
                                f"{_fmt_pct(bucket.rate)} | ${_fmt(bucket.tax)} |")
        lines.append("")
        lines.append(f"**Total Seller Tax:** ${_fmt(st.total_seller_tax)}")
    else:
        lines.append("Seller tax not computed or zero for this structure.")
    lines.append("")

    # Section 7: Review items (if any)
    if (r and r.review_required) or er.warnings:
        lines.append("## 7. Items Requiring Review")
        lines.append("")
        if r and r.review_required:
            for reason in r.review_required_reasons:
                lines.append(f"- {reason}")
        if er.warnings:
            for w in er.warnings:
                lines.append(f"- {w}")
        lines.append("")

    # Section 8: Authorities
    lines.append("## 8. Authorities")
    lines.append("")
    lines.append(_get_authorities(rule_display))
    lines.append("")

    # Disclaimer (Phase 0 directional guidance language)
    lines.append("---")
    lines.append("")
    lines.append("*This memorandum provides Phase 0 directional tax guidance based on the "
                "facts provided. It does not constitute a tax opinion and should not be "
                "relied upon for tax return filing positions without independent review "
                "by a qualified tax professional. All computations are subject to "
                "verification against applicable IRC sections, Treasury Regulations, "
                "and relevant judicial and administrative authority.*")

    return "\n".join(lines)


def _fmt(val) -> str:
    if val is None or val == ZERO:
        return "—"
    return f"{truncate_2dp(val):,.2f}"


def _fmt_pct(val) -> str:
    if val is None or val == ZERO:
        return "—"
    return f"{truncate_2dp(val * Decimal('100'))}%"


def _get_authorities(rule_id: str) -> str:
    authorities = {
        "R-1060-1": "IRC §1060; Reg. §1.1060-1; Reg. §1.338-6 (residual method); Reg. §1.263(a)-5 (transaction costs)",
        "R-338G-1": "IRC §338(a), (g); Reg. §1.338-4 (ADSP); Reg. §1.338-5 (AGUB); Reg. §1.338-6 (allocation)",
        "R-338H10-1": "IRC §338(h)(10); Reg. §1.338(h)(10)-1; Reg. §1.338-4; Reg. §1.338-5; IRC §1374; IRC §1366(f)(2)",
        "R-336E-1": "IRC §336(e); Reg. §1.336-2; Reg. §1.336-3 (ADADP); Reg. §1.336-4 (AGUB)",
        "R-DE-1": "Rev. Rul. 99-5; Reg. §301.7701-2, -3; IRC §721; IRC §1060",
        "R-STOCK-NOELECT": "IRC §1001, §1012; Reg. §1.263(a)-5; IRC §382, §383",
    }
    return authorities.get(rule_id, "See applicable IRC sections and Treasury Regulations.")
