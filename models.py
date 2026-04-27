"""
Planning Comparison Memo Builder — Build 3 Package 11.

Produces a one-page markdown comparison memo from a PlanningComparison.
Strictly additive — does NOT replace or modify any Build 1 output.

Anti-drift guarantee: this module is a pure reader of PlanningComparison.
No tax computation, no re-invocation of the engine, no new KPIs. All
numbers and flags flow from the populated ScenarioComparison objects.

Consumed by:
  - `run_deal.py` / future planning-mode driver when planning_comparison
    is populated, writes `deal-planning-comparison.md` alongside the
    existing five Build 1 outputs.
"""
from datetime import date

from app.shared.decimal_utils import ZERO, truncate_2dp
from app.shared.enums import TransactionForm
from app.planning.models import (
    PlanningComparison, ScenarioComparison, ConsistencyIssueSeverity,
)


# ---------------------------------------------------------------------------
# Package 14 — partnership planning memo output extension
#
# Additive wrapper: non-partnership forms delegate to the existing Build 3
# planning memo (preserved below as _build_existing_planning_memo). Partnership
# forms render executed-scenarios-only comparisons and conditional-routes
# gating-fact guidance. No tax arithmetic — pure PlanningComparison reader.
# ---------------------------------------------------------------------------

STEP_UP_MISSING_WARNING = "Step-up amount unavailable from current engine result; defaulted to zero."
SELLER_KPI_MISSING_WARNING = (
    "Seller-side KPIs unavailable from current engine result; "
    "excluded from seller-proceeds ranking."
)


def build_planning_memo(comparison: PlanningComparison, tax_input=None) -> str:
    """
    Public entry point. Dispatches on transaction_form:
      PARTNERSHIP_INTEREST_SALE  → _build_partnership_planning_memo
      anything else              → _build_existing_planning_memo (Build 3 path)
    """
    tx_form = getattr(tax_input, "transaction_form", None)
    if tx_form is None and comparison is not None and hasattr(comparison, "eligibility"):
        tx_form = getattr(comparison.eligibility, "transaction_form", None)

    if tx_form == TransactionForm.PARTNERSHIP_INTEREST_SALE:
        return _build_partnership_planning_memo(comparison, tax_input=tax_input)
    return _build_existing_planning_memo(comparison, tax_input=tax_input)


def _build_partnership_planning_memo(comparison, tax_input=None) -> str:
    """Render a planning comparison memo for partnership-interest-sale routes."""
    tx_form = getattr(tax_input, "transaction_form", None)

    lines: list[str] = []
    lines.append("# Partnership Planning Comparison Memo")
    lines.append("")
    lines.append(f"**Generated:** {date.today().isoformat()}")
    if tax_input is not None:
        lines.append(f"**Transaction Form:** {tax_input.transaction_form.value}")
        lines.append(f"**Target Entity Type:** {tax_input.target_entity_type.value}")
        lines.append(f"**Buyer Entity Type:** {tax_input.buyer_entity_type.value}")
    elif tx_form is not None:
        lines.append(f"**Transaction Form:** {tx_form.value}")
    lines.append("")

    _p14_append_executive_summary(lines, comparison)
    _p14_append_route_comparison(lines, comparison)
    # Package 16: full catalog rendering via shared helper. Inserted after the
    # side-by-side comparison table so a reader has reviewed the headline
    # numbers before seeing the assumptions underlying them.
    # Package 17: applied_assumptions aggregated across executed scenarios.
    if tax_input is not None:
        from app.outputs.assumptions_renderer import render_assumptions_markdown
        applied = _aggregate_applied_assumptions(comparison)
        lines.append(render_assumptions_markdown(
            tax_input,
            engine_result=None,
            heading_level=2,
            heading_text="Assumptions Used",
            applied_assumptions=applied,
        ))
        lines.append("")
    _p14_append_route_detail(lines, comparison)
    _p14_append_skipped_scenarios(lines, comparison)
    _p14_append_unavailable_routes(lines, comparison)
    _p14_append_conditional_routes(lines, comparison)
    _p14_append_flags_and_caveats(lines, comparison)
    _p14_append_next_steps(lines, comparison)

    # Package 17: decision trace — same placement as the stock-deals path.
    lines.append("")
    lines.extend(_render_decision_trace_for_planning(comparison))

    return "\n".join(lines)


def _p14_append_executive_summary(lines: list[str], comparison) -> None:
    lines.append("## Executive Summary")
    lines.append("")

    executed = [s for s in comparison.scenarios if getattr(s, "executed", False)]
    if not executed:
        lines.append(
            "No partnership planning scenario could be executed from the current fact set. "
            "See the eligibility and next-steps sections below for the gating facts that must be resolved."
        )
        lines.append("")
        return

    buyer_rank = comparison.ranking_by_buyer_npv[0] if comparison.ranking_by_buyer_npv else None
    seller_rank = comparison.ranking_by_seller_proceeds[0] if comparison.ranking_by_seller_proceeds else None

    if buyer_rank is not None and buyer_rank < len(comparison.scenarios):
        best_buyer = comparison.scenarios[buyer_rank]
        lines.append(
            f"**Top buyer-side route:** {best_buyer.display_name} "
            f"(NPV of tax shield: ${_p14_fmt_money(best_buyer.buyer_npv_tax_shield)})"
        )
    if seller_rank is not None and seller_rank < len(comparison.scenarios):
        best_seller = comparison.scenarios[seller_rank]
        lines.append(
            f"**Top seller-side route with complete seller KPIs:** {best_seller.display_name} "
            f"(after-tax proceeds: ${_p14_fmt_money(best_seller.seller_after_tax_proceeds)})"
        )
    if seller_rank is None:
        lines.append(
            "**Seller-side ranking unavailable:** No executed scenario had a complete seller-side KPI set."
        )
    lines.append("")


def _p14_append_route_comparison(lines: list[str], comparison) -> None:
    lines.append("## Route Comparison")
    lines.append("")
    executed = [s for s in comparison.scenarios if getattr(s, "executed", False)]
    if not executed:
        lines.append("No executed scenarios to compare.")
        lines.append("")
        return

    lines.append("| Route | Buyer NPV | Step Metric | Seller Tax Leakage | Seller After-Tax Proceeds | Notes |")
    lines.append("|:---|:---|:---|:---|:---|:---|")
    for s in executed:
        seller_leak = _p14_fmt_money_or_na(s.total_tax_leakage, getattr(s, "warnings", []))
        seller_proceeds = _p14_fmt_money_or_na(s.seller_after_tax_proceeds, getattr(s, "warnings", []))
        note = _p14_note_for_scenario(s)
        lines.append(
            f"| {s.display_name} | ${_p14_fmt_money(s.buyer_npv_tax_shield)} | {_p14_fmt_step_metric(s)} | "
            f"{seller_leak} | {seller_proceeds} | {note} |"
        )
    lines.append("")


def _p14_append_route_detail(lines: list[str], comparison) -> None:
    lines.append("## Route-by-Route Detail")
    lines.append("")
    executed = [s for s in comparison.scenarios if getattr(s, "executed", False)]
    if not executed:
        lines.append("No executed routes available for detailed discussion.")
        lines.append("")
        return

    for s in executed:
        lines.append(f"### {s.display_name}")
        lines.append("")
        lines.append(f"- Rule ID: `{s.rule_id.value}`")
        lines.append(f"- Buyer NPV of tax shield: ${_p14_fmt_money(s.buyer_npv_tax_shield)}")
        lines.append(f"- Step-up amount: ${_p14_fmt_money(s.step_up_amount)}")
        if getattr(s, "step_down_amount", ZERO) > ZERO:
            lines.append(f"- Step-down amount: ${_p14_fmt_money(s.step_down_amount)}")
        if _p14_seller_kpis_available(s):
            lines.append(f"- Total seller tax leakage: ${_p14_fmt_money(s.total_tax_leakage)}")
            lines.append(f"- Seller after-tax proceeds: ${_p14_fmt_money(s.seller_after_tax_proceeds)}")
        else:
            lines.append("- Seller-side KPIs: not available from current engine result")
        if getattr(s, "review_required_reasons", []):
            lines.append("- Review-required reasons:")
            for reason in s.review_required_reasons:
                lines.append(f"  - {reason}")
        if getattr(s, "warnings", []):
            lines.append("- Warnings:")
            for w in s.warnings:
                lines.append(f"  - {w}")
        lines.append("")


def _p14_append_skipped_scenarios(lines: list[str], comparison) -> None:
    skipped = [s for s in comparison.scenarios if not getattr(s, "executed", True)]
    if not skipped:
        return

    lines.append("## Skipped Scenarios")
    lines.append("")
    lines.append("The following routes were classified as available but could not be executed:")
    lines.append("")
    for s in skipped:
        lines.append(f"### {s.display_name}")
        lines.append(f"- Reason skipped: {getattr(s, 'skip_reason', 'Unknown')}")
        lines.append("")


def _p14_append_unavailable_routes(lines: list[str], comparison) -> None:
    lines.append("## Routes Not Available")
    lines.append("")
    unavailable = comparison.eligibility.unavailable
    if not unavailable:
        lines.append("No routes are currently classified as unavailable.")
        lines.append("")
        return

    for ra in unavailable:
        lines.append(f"### {ra.display_name}")
        for reason in ra.reasons:
            lines.append(f"- {reason}")
        lines.append("")


def _p14_append_conditional_routes(lines: list[str], comparison) -> None:
    lines.append("## Conditionally Available Routes")
    lines.append("")
    conditional = comparison.eligibility.conditionally_available
    if not conditional:
        lines.append("No conditionally available routes.")
        lines.append("")
        return

    for ra in conditional:
        lines.append(f"### {ra.display_name}")
        if ra.missing_facts:
            lines.append("- Missing / gating facts:")
            for fact in ra.missing_facts:
                lines.append(f"  - {fact}")
        for reason in ra.reasons:
            lines.append(f"- {reason}")
        lines.append("")


def _p14_append_flags_and_caveats(lines: list[str], comparison) -> None:
    lines.append("## Flags and Caveats")
    lines.append("")

    flags: list[str] = []
    for s in comparison.scenarios:
        for reason in getattr(s, "review_required_reasons", []):
            if reason not in flags:
                flags.append(reason)
        for warning in getattr(s, "warnings", []):
            if warning not in flags:
                flags.append(warning)

    if not flags:
        lines.append("No additional flags or caveats.")
        lines.append("")
        return

    for flag in flags:
        lines.append(f"- {flag}")
    lines.append("")


def _p14_append_next_steps(lines: list[str], comparison) -> None:
    lines.append("## Next Steps")
    lines.append("")
    gating = list(dict.fromkeys(comparison.eligibility.gating_facts_needed))
    if gating:
        lines.append("To evaluate additional partnership routes, confirm the following gating facts:")
        for idx, fact in enumerate(gating, 1):
            lines.append(f"{idx}. {fact}")
        lines.append("")

    lines.append("1. Review any review-required items with the tax team.")
    lines.append("2. Confirm that the executed route assumptions match the intended transaction facts.")
    lines.append("3. If additional facts are obtained, re-run planning to evaluate any conditionally available routes.")
    lines.append("4. Engage practitioner review before relying on directional partnership-route comparisons in a live transaction.")
    lines.append("")


def _p14_seller_kpis_available(scenario) -> bool:
    return not any(SELLER_KPI_MISSING_WARNING in w for w in getattr(scenario, "warnings", []))


def _p14_fmt_money(val) -> str:
    if val is None:
        return "0.00"
    try:
        return f"{truncate_2dp(val):,.2f}"
    except Exception:
        return str(val)


def _p14_fmt_money_or_na(val, warnings: list[str]) -> str:
    if any(SELLER_KPI_MISSING_WARNING in w for w in warnings):
        return "Not available"
    return f"${_p14_fmt_money(val)}"


def _p14_note_for_scenario(scenario) -> str:
    notes: list[str] = []
    if any(STEP_UP_MISSING_WARNING in w for w in getattr(scenario, "warnings", [])):
        notes.append("step-up defaulted to zero pending engine support")
    if any(SELLER_KPI_MISSING_WARNING in w for w in getattr(scenario, "warnings", [])):
        notes.append("seller KPIs incomplete")
    if getattr(scenario, "review_required_reasons", []):
        notes.append("review required")
    return "; ".join(notes) if notes else "—"


def _p14_fmt_step_metric(scenario) -> str:
    if getattr(scenario, "step_down_amount", ZERO) > ZERO:
        return f"${_p14_fmt_money(scenario.step_down_amount)} step-down"
    return f"${_p14_fmt_money(scenario.step_up_amount)} step-up"


# ---------------------------------------------------------------------------
# Existing Build 3 / Package 11 memo — preserved verbatim below as the
# delegation target for non-partnership transaction forms.
# ---------------------------------------------------------------------------


def _build_existing_planning_memo(comparison: PlanningComparison, tax_input=None) -> str:
    """
    Generate the one-page planning comparison memo (Markdown).

    Args:
      comparison: populated PlanningComparison from scenario_runner.run_scenarios
      tax_input: optional TaxInput for deal-level context (target type, price,
                 etc.). If None, deal-level context sections are abbreviated.

    Returns: Markdown string ready to write to `deal-planning-comparison.md`.
    """
    ti = tax_input
    lines: list[str] = []

    # Header
    lines.append("# Planning Analysis — M&A Tax Basis Step-Up")
    lines.append("")
    lines.append(f"**Date:** {date.today().isoformat()}  ")
    if comparison.deal_id:
        lines.append(f"**Deal ID:** {comparison.deal_id}  ")
    if comparison.run_id:
        lines.append(f"**Run ID:** {comparison.run_id}  ")
    if ti is not None:
        lines.append(f"**Target:** {_fmt_entity(ti.target_entity_type.value)}  ")
        lines.append(f"**Buyer:** {_fmt_entity(ti.buyer_entity_type.value)}  ")
        lines.append(f"**Transaction Form:** {_fmt_form(ti.transaction_form.value)}  ")
        lines.append(f"**Purchase Price:** {_fmt_money(ti.purchase_price)}  ")
        lines.append(f"**Percent Acquired:** {ti.percent_acquired}%  ")
    lines.append("")
    lines.append("**Phase 0 directional guidance — not a tax opinion.** All "
                 "computations flagged `review_required: true` require human "
                 "practitioner review before reliance.")
    lines.append("")
    lines.append("---")
    lines.append("")

    # Out-of-scope short-circuit
    if not comparison.eligibility.in_scope:
        lines.extend(_render_out_of_scope(comparison))
        return "\n".join(lines)

    # Executive summary
    lines.extend(_render_executive_summary(comparison))

    # Comparison table — the main exhibit
    lines.extend(_render_comparison_table(comparison))

    # Package 16: Assumptions Used. Inserted after the comparison table so a
    # reader has reviewed the headline numbers (NPV, seller cost, leakage)
    # before seeing the tax rates and structural constants underlying them.
    # A tax_input is required; when the memo is rendered without one (pure
    # comparison-only rendering), the assumptions section is omitted.
    #
    # Package 17: if any executed scenario carries a non-empty
    # assumptions_applied list (Unicus U-1 populates this in production;
    # fake_assumption_producer populates it in tests), aggregate across
    # scenarios and render a unified "Applied assumptions" subsection.
    # Scenarios are guaranteed to share the same input TaxInput, so the
    # aggregated list is deduplicated by field_name to avoid five copies
    # of the same extraction surfacing for a 5-route comparison.
    if ti is not None:
        from app.outputs.assumptions_renderer import render_assumptions_markdown
        applied = _aggregate_applied_assumptions(comparison)
        lines.append(render_assumptions_markdown(
            ti,
            engine_result=None,
            heading_level=2,
            heading_text="Assumptions Used",
            applied_assumptions=applied,
        ))
        lines.append("")

    # Per-route narrative
    lines.extend(_render_per_route_narrative(comparison))

    # Unavailable routes — why each was blocked
    lines.extend(_render_unavailable_routes(comparison))

    # Gating facts needed (conditional routes)
    lines.extend(_render_gating_facts(comparison))

    # Flags and caveats
    lines.extend(_render_flags_and_caveats(comparison))

    # Next steps
    lines.extend(_render_next_steps(comparison))

    # Package 17: Decision trace — rendered last as a reference section.
    # Pulls consistency_issues from PlanningComparison (which the stock-
    # deals scenario runner populates) and surfaces any Layer 1 / Layer 3
    # validation findings for practitioner review. When
    # comparison.consistency_issues is empty the section still renders
    # the routing metadata for each executed scenario's representative
    # engine_result, but only if one is available. When no
    # engine_result_ref is attached (pre-Package 10 state), the section
    # falls back to a brief note.
    lines.append("")
    lines.extend(_render_decision_trace_for_planning(comparison))

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Section renderers
# ---------------------------------------------------------------------------

def _render_out_of_scope(comparison: PlanningComparison) -> list[str]:
    lines = []
    lines.append("## Planning Mode Not Applicable")
    lines.append("")
    note = (comparison.eligibility.scope_note
            or "Planning mode is not applicable to this transaction form.")
    lines.append(note)
    lines.append("")
    return lines


def _render_executive_summary(comparison: PlanningComparison) -> list[str]:
    lines = []
    lines.append("## Executive Summary")
    lines.append("")

    executed = [s for s in comparison.scenarios if s.executed]
    skipped = [s for s in comparison.scenarios if not s.executed]
    available_count = len(comparison.eligibility.available)
    conditional_count = len(comparison.eligibility.conditionally_available)
    unavailable_count = len(comparison.eligibility.unavailable)

    lines.append(f"- **Available routes:** {available_count} (executed: {len(executed)})")
    if conditional_count:
        lines.append(f"- **Conditionally available:** {conditional_count} "
                     f"(pending facts listed below)")
    lines.append(f"- **Unavailable:** {unavailable_count}")
    if skipped:
        lines.append(f"- **Skipped during execution:** {len(skipped)} "
                     f"(see skip reasons below)")
    lines.append("")

    # Best buyer-side
    if comparison.ranking_by_buyer_npv:
        top_buyer_idx = comparison.ranking_by_buyer_npv[0]
        top_buyer = comparison.scenarios[top_buyer_idx]
        lines.append(
            f"**Best buyer-side route (by NPV tax shield):** "
            f"{top_buyer.display_name} — {_fmt_money(top_buyer.buyer_npv_tax_shield)} "
            f"buyer NPV, {_fmt_money(top_buyer.step_up_amount)} step-up"
        )

    # Best seller-side (excludes §338(g) automatically via seller_side_kpis_complete)
    if comparison.ranking_by_seller_proceeds:
        top_seller_idx = comparison.ranking_by_seller_proceeds[0]
        top_seller = comparison.scenarios[top_seller_idx]
        lines.append(
            f"**Best seller-side route (by after-tax proceeds):** "
            f"{top_seller.display_name} — "
            f"{_fmt_money(top_seller.seller_after_tax_proceeds)} seller proceeds, "
            f"{_fmt_money(top_seller.total_tax_leakage)} leakage"
        )

        # Flag if §338(g) was excluded from seller-side ranking
        excluded_from_seller = [
            s for s in comparison.scenarios
            if s.executed and not s.seller_side_kpis_complete
        ]
        if excluded_from_seller:
            names = ", ".join(s.display_name for s in excluded_from_seller)
            lines.append(
                f"  *Note: {names} excluded from seller-side ranking "
                f"(seller-side KPIs incomplete — see flags below).*"
            )

    lines.append("")
    lines.append("---")
    lines.append("")
    return lines


def _render_comparison_table(comparison: PlanningComparison) -> list[str]:
    lines = []
    lines.append("## Route Comparison")
    lines.append("")
    lines.append(
        "| Route | Status | Step-Up | Buyer NPV | Seller Leakage | Seller Proceeds | Flags |"
    )
    lines.append(
        "|---|---|---:|---:|---:|---:|---|"
    )
    for s in comparison.scenarios:
        status = "✓ Executed" if s.executed else "⏭ Skipped"
        if s.executed:
            step_up = _fmt_money(s.step_up_amount)
            npv = _fmt_money(s.buyer_npv_tax_shield)
            if s.seller_side_kpis_complete:
                leakage = _fmt_money(s.total_tax_leakage)
                proceeds = _fmt_money(s.seller_after_tax_proceeds)
            else:
                leakage = f"{_fmt_money(s.total_tax_leakage)}\\*"
                proceeds = f"{_fmt_money(s.seller_after_tax_proceeds)}\\*"
            flags_n = s.review_required_count
            flags = f"{flags_n} review items" if flags_n else "—"
        else:
            step_up = npv = leakage = proceeds = "—"
            flags = "skipped"

        lines.append(
            f"| {s.display_name} | {status} | {step_up} | {npv} | "
            f"{leakage} | {proceeds} | {flags} |"
        )
    lines.append("")

    # Footnote for §338(g) incompleteness
    if any(s.executed and not s.seller_side_kpis_complete for s in comparison.scenarios):
        lines.append(
            "\\* Seller-side KPIs incomplete for this route — displayed number captures "
            "target-level tax only; seller stock-level gain is not included. True "
            "leakage exceeds the displayed number. Excluded from seller-side ranking."
        )
        lines.append("")

    lines.append("---")
    lines.append("")
    return lines


def _render_per_route_narrative(comparison: PlanningComparison) -> list[str]:
    lines = []
    lines.append("## Route-by-Route Detail")
    lines.append("")

    for s in comparison.scenarios:
        lines.append(f"### {s.display_name}")
        lines.append("")
        if not s.executed:
            lines.append(f"**Not executed.** {s.skip_reason or 'No reason provided.'}")
            lines.append("")
            continue

        lines.append(f"- **Rule ID:** `{s.rule_id.value}`")
        lines.append(f"- **Election:** `{s.election_type.value}`")
        lines.append(f"- **Step-up amount:** {_fmt_money(s.step_up_amount)}")
        lines.append(f"- **Buyer NPV (tax shield from step-up):** "
                     f"{_fmt_money(s.buyer_npv_tax_shield)}")
        if s.seller_side_kpis_complete:
            lines.append(f"- **Seller tax leakage:** {_fmt_money(s.total_tax_leakage)}")
            lines.append(f"- **Seller after-tax proceeds:** "
                         f"{_fmt_money(s.seller_after_tax_proceeds)}")
        else:
            lines.append(f"- **Seller tax leakage (PARTIAL):** "
                         f"{_fmt_money(s.total_tax_leakage)} "
                         "— target-level only; true leakage higher")
            lines.append(f"- **Seller after-tax proceeds (OVERSTATED):** "
                         f"{_fmt_money(s.seller_after_tax_proceeds)}")
        lines.append(f"- **Review items:** {s.review_required_count}")
        if s.review_required_reasons:
            lines.append("- **Review reasons:**")
            for reason in s.review_required_reasons[:5]:  # first 5 for readability
                lines.append(f"  - {reason}")
            if len(s.review_required_reasons) > 5:
                lines.append(f"  - *(+{len(s.review_required_reasons) - 5} more)*")
        if s.warnings:
            lines.append("- **Warnings:**")
            # Limit to unique, first 5
            shown = 0
            for w in s.warnings:
                if shown >= 5:
                    break
                lines.append(f"  - {w}")
                shown += 1
            if len(s.warnings) > 5:
                lines.append(f"  - *(+{len(s.warnings) - 5} more)*")
        lines.append("")

    lines.append("---")
    lines.append("")
    return lines


def _render_unavailable_routes(comparison: PlanningComparison) -> list[str]:
    unavailable = comparison.eligibility.unavailable
    if not unavailable:
        return []

    lines = []
    lines.append("## Routes Not Available — Why")
    lines.append("")
    lines.append(
        "Practitioner-audit trail: each route below is legally or factually "
        "unavailable for this deal. Preserved for transparency about what "
        "was considered and why each was excluded."
    )
    lines.append("")

    for route in unavailable:
        lines.append(f"### {route.display_name} (`{route.rule_id.value}`)")
        lines.append("")
        if route.negative_conditions_fired:
            lines.append("**Blocked by:**")
            for cond in route.negative_conditions_fired:
                lines.append(f"- {cond}")
            lines.append("")
        if route.reasons:
            for reason in route.reasons:
                lines.append(f"> {reason}")
            lines.append("")

    lines.append("---")
    lines.append("")
    return lines


def _render_gating_facts(comparison: PlanningComparison) -> list[str]:
    conditional = comparison.eligibility.conditionally_available
    gating = comparison.eligibility.gating_facts_needed

    if not conditional and not gating:
        return []

    lines = []
    lines.append("## Conditionally Available Routes")
    lines.append("")
    lines.append(
        "These routes could qualify pending additional facts. They are NOT "
        "executed in planning mode — supply the missing facts and re-run to "
        "include them in the comparison."
    )
    lines.append("")

    for route in conditional:
        lines.append(f"### {route.display_name} (`{route.rule_id.value}`)")
        lines.append("")
        if route.missing_facts:
            lines.append("**Facts needed:**")
            for f in route.missing_facts:
                lines.append(f"- `{f}`")
            lines.append("")
        if route.reasons:
            for reason in route.reasons:
                lines.append(f"> {reason}")
            lines.append("")

    if gating:
        lines.append("### Combined Gating Facts (across all conditional routes)")
        lines.append("")
        for f in gating:
            lines.append(f"- `{f}`")
        lines.append("")

    lines.append("---")
    lines.append("")
    return lines


def _render_flags_and_caveats(comparison: PlanningComparison) -> list[str]:
    lines = []
    lines.append("## Flags and Caveats")
    lines.append("")

    # Consistency issues — ERRORS first, then WARNINGS
    errors = [i for i in comparison.consistency_issues
              if i.severity == ConsistencyIssueSeverity.ERROR]
    warnings = [i for i in comparison.consistency_issues
                if i.severity == ConsistencyIssueSeverity.WARN]

    any_flags = False

    if errors:
        any_flags = True
        lines.append("### Consistency Errors")
        lines.append("")
        lines.append("These errors prevented scenario execution:")
        lines.append("")
        for issue in errors:
            lines.append(f"- **[{issue.rule_name}]** {issue.message}")
        lines.append("")

    if warnings:
        any_flags = True
        lines.append("### Consistency Warnings")
        lines.append("")
        for issue in warnings:
            lines.append(f"- **[{issue.rule_name}]** {issue.message}")
        lines.append("")

    # Route-specific review-required reasons (deduplicated across scenarios)
    all_review: list[str] = []
    for s in comparison.scenarios:
        if s.executed:
            for r in s.review_required_reasons:
                if r not in all_review:
                    all_review.append(r)

    if all_review:
        any_flags = True
        lines.append("### Review Required (across executed routes)")
        lines.append("")
        for r in all_review:
            lines.append(f"- {r}")
        lines.append("")

    if not any_flags:
        lines.append("No consistency issues or review-required flags on executed routes.")
        lines.append("")

    lines.append("---")
    lines.append("")
    return lines


def _render_next_steps(comparison: PlanningComparison) -> list[str]:
    lines = []
    lines.append("## Next Steps")
    lines.append("")

    # Situation-specific next-step guidance
    executed = [s for s in comparison.scenarios if s.executed]
    conditional = comparison.eligibility.conditionally_available
    gating = comparison.eligibility.gating_facts_needed

    steps: list[str] = []

    if gating:
        steps.append(
            f"**Confirm gating facts** to unlock conditionally-available routes: "
            f"{', '.join(f'`{f}`' for f in gating[:5])}"
            + (f" *(+{len(gating) - 5} more)*" if len(gating) > 5 else "")
        )

    if len(executed) >= 2 and comparison.ranking_by_buyer_npv:
        top = comparison.scenarios[comparison.ranking_by_buyer_npv[0]]
        steps.append(
            f"**Review the recommended buyer-side route** "
            f"({top.display_name}) and confirm it matches intended deal strategy"
        )

    # If any scenarios were skipped with a fixable reason, surface it
    skipped_fixable = [
        s for s in comparison.scenarios
        if not s.executed and s.skip_reason
        and "structurally unreliable" in (s.skip_reason or "")
    ]
    if skipped_fixable:
        steps.append(
            "**Supply missing per-holder data** (e.g., `recently_disposed_stock_holders` "
            "for §336(e)) to unlock routes currently marked as skipped"
        )

    steps.append(
        "**Engage human tax practitioner review** for all flagged items before "
        "relying on any figures — this is Phase 0 directional guidance"
    )

    steps.append(
        "**Select a route** and run the full analysis via Interactive mode "
        "to generate the complete five-output deliverable package "
        "(internal memo, client memo, deal summary, workbook, checklist)"
    )

    for i, step in enumerate(steps, 1):
        lines.append(f"{i}. {step}")

    lines.append("")
    return lines


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------

def _fmt_money(v) -> str:
    """Format a Decimal as $X,XXX,XXX (no cents)."""
    if v is None:
        return "—"
    try:
        return f"${int(v):,}"
    except (TypeError, ValueError):
        return str(v)


def _fmt_entity(v: str) -> str:
    """Convert enum value like 'c_corp' → 'C Corp'."""
    return v.replace("_", " ").title()


def _fmt_form(v: str) -> str:
    """Convert 'stock_sale' → 'Stock Sale'."""
    return v.replace("_", " ").title()


# ---------------------------------------------------------------------------
# Package 17 helpers — applied-assumption aggregation and decision trace
# ---------------------------------------------------------------------------

def _aggregate_applied_assumptions(comparison) -> list:
    """Collect AppliedAssumption entries from a PlanningComparison.

    Every scenario in a planning comparison runs off the same TaxInput,
    so any assumption applied by Unicus U-1 will be attached to all
    executed scenarios. Deduplicate by field_name so the rendering
    surface shows each assumption once.

    Returns an empty list when no scenarios have populated assumptions.
    Build 3 scenarios always carry empty `assumptions_applied` lists —
    this helper gracefully returns [] in that state.
    """

    seen: set[str] = set()
    aggregated: list = []
    for scenario in comparison.scenarios:
        applied_list = getattr(scenario, "assumptions_applied", None) or []
        for a in applied_list:
            key = getattr(a, "field_name", None) or getattr(a, "field_attribute", None)
            if key is None or key in seen:
                continue
            seen.add(key)
            aggregated.append(a)
    return aggregated


def _render_decision_trace_for_planning(comparison) -> list[str]:
    """Render a planning-level decision-trace section.

    The stock-deals planning memo has a collection of ScenarioComparison
    objects rather than a single EngineResult. This wrapper surfaces:
    - PlanningComparison.consistency_issues (Layer 1 + Layer 3 findings)
    - Per-executed-scenario routing summary (rule, step-up result, warnings)
    - Skipped-scenario reasons

    Uses the generic decision_trace_renderer for a unified heading and
    styling, then appends a scenario-level table the single-scenario
    renderer does not cover.
    """

    lines: list[str] = []

    # Planning comparisons have no single top-level routing — each scenario
    # routes independently, and the per-executed-scenario table below
    # surfaces those. So this wrapper emits its own planning-specific intro
    # instead of passing PlanningComparison into render_decision_trace_markdown,
    # which would return the generic "no routing result" fallback and
    # suggest a validation error occurred (ChatGPT review of Package 17,
    # High finding).
    lines.append("## How This Was Computed")
    lines.append("")
    lines.append(
        "Each route was evaluated independently by the engine. The tables "
        "below summarize which scenarios executed, which were skipped, and "
        "any consistency findings that fired on the underlying TaxInput. "
        "Per-scenario narrative detail appears in the route sections above."
    )
    lines.append("")

    executed = [s for s in comparison.scenarios if getattr(s, "executed", True)]
    if executed:
        lines.append("**Scenarios executed**")
        lines.append("")
        lines.append("| Route | Step-up result | Computation ref |")
        lines.append("|---|---|---|")
        for s in executed:
            # Use _safe_scenario_rule so the Route column falls back to
            # ScenarioComparison.rule_id when engine_result_ref is absent
            # (ChatGPT review of Package 17, Medium finding — the prior
            # implementation would show "—" even when rule_id was present
            # on the scenario itself).
            rule = _safe_scenario_rule(s)
            er = getattr(s, "engine_result_ref", None)
            routing = getattr(er, "routing", None) if er is not None else None
            step_up = _safe_from_routing(routing, "step_up_result")
            comp_ref = getattr(routing, "computation_ref", "—") if routing else "—"
            lines.append(f"| {rule} | {step_up} | {comp_ref} |")
        lines.append("")

    skipped = [s for s in comparison.scenarios if not getattr(s, "executed", True)]
    if skipped:
        lines.append("**Scenarios skipped**")
        lines.append("")
        lines.append("| Route | Reason |")
        lines.append("|---|---|")
        for s in skipped:
            rule = _safe_scenario_rule(s)
            reason = getattr(s, "skip_reason", "") or "—"
            lines.append(f"| {rule} | {reason} |")
        lines.append("")

    # Consistency findings — Layer 1 + Layer 3 validation output that fires
    # on the input TaxInput. Surfaced directly here rather than via the
    # generic decision-trace renderer because PlanningComparison is the
    # native carrier for this data. Empty list omits the subsection.
    consistency_issues = getattr(comparison, "consistency_issues", []) or []
    if consistency_issues:
        lines.append("**Consistency findings**")
        lines.append("")
        lines.append("| Severity | Rule | Message | Fields involved |")
        lines.append("|---|---|---|---|")
        for issue in consistency_issues:
            severity_val = getattr(issue, "severity", "")
            severity = (
                severity_val.value
                if hasattr(severity_val, "value")
                else str(severity_val)
            )
            rule_name = getattr(issue, "rule_name", "") or ""
            message = getattr(issue, "message", "") or ""
            fields_involved = ", ".join(getattr(issue, "fields_involved", []) or [])
            lines.append(
                f"| {severity} | {rule_name} | {message} | {fields_involved} |"
            )
        lines.append("")

    # Drop trailing blank
    while lines and lines[-1] == "":
        lines.pop()

    return lines


def _safe_from_routing(routing, attr: str) -> str:
    """Pull an enum-or-string value from a routing object with graceful fallback."""

    if routing is None:
        return "—"
    value = getattr(routing, attr, None)
    if value is None:
        return "—"
    return value.value if hasattr(value, "value") else str(value)


def _safe_scenario_rule(scenario) -> str:
    """Name a scenario's route for display, falling back to rule_id attr."""

    er = getattr(scenario, "engine_result_ref", None)
    if er is not None:
        routing = getattr(er, "routing", None)
        if routing is not None:
            rule = getattr(routing, "rule_id", None)
            if rule is not None:
                return rule.value if hasattr(rule, "value") else str(rule)
    rule_id = getattr(scenario, "rule_id", None)
    if rule_id is not None:
        return rule_id.value if hasattr(rule_id, "value") else str(rule_id)
    return "—"
