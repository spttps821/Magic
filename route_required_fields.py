"""
Sensitivity Analysis Memo Builder — Package 13.

Produces a one-page markdown memo from a SensitivityDiff. Strictly
additive — does not modify any Build 1-3 output.

Anti-drift guarantee: this module is a pure reader of SensitivityDiff.
No tax computation, no re-invocation of the engine, no new KPIs. All
numbers and flags flow from the populated SensitivityDiff object.

Consumed by:
  - run_deal.py / future sensitivity-mode driver, writes
    deal-sensitivity-comparison.md alongside existing outputs
  - Unicus U-3 UI surface (future) for inline display
"""
from datetime import date
from decimal import Decimal
from typing import Optional

from app.shared.decimal_utils import ZERO, truncate_2dp
from app.sensitivity.models import SensitivityDiff, FieldDelta, KPIDelta


def build_sensitivity_memo(
    diff: SensitivityDiff,
    title_suffix: Optional[str] = None,
) -> str:
    """
    Generate the one-page sensitivity comparison memo (Markdown).

    Args:
      diff: populated SensitivityDiff from sensitivity_runner.run_sensitivity
      title_suffix: optional short tag for the header (e.g. "Q3 Pricing
                    Sensitivity"). Defaults to generic title.

    Returns: Markdown string ready to write to a file.
    """
    lines: list[str] = []

    # ─── Header ────────────────────────────────────────────────────────────
    if title_suffix:
        lines.append(f"# Sensitivity Analysis — {title_suffix}")
    else:
        lines.append("# Sensitivity Analysis — M&A Tax Basis Step-Up")
    lines.append("")
    lines.append(f"**Date:** {date.today().isoformat()}  ")
    lines.append(f"**Baseline Route:** `{diff.baseline_rule_id or 'N/A'}`  ")
    if diff.route_changed:
        lines.append(f"**Modified Route:** `{diff.modified_rule_id or 'N/A'}` ⚠️  ")
    else:
        lines.append(f"**Modified Route:** `{diff.modified_rule_id or 'N/A'}` (unchanged)  ")
    lines.append("")
    lines.append(
        "**Phase 0 directional guidance — not a tax opinion.** This memo compares "
        "two engine runs (baseline vs. modified) with the field changes listed below. "
        "All computations flagged `review_required: true` require human practitioner "
        "review before reliance."
    )
    lines.append("")
    lines.append("---")
    lines.append("")

    # ─── 1. Input Changes ──────────────────────────────────────────────────
    lines.extend(_render_input_changes(diff))
    lines.append("")

    # ─── 2. Route Change (if any — appears BEFORE KPIs so readers see it first) ─
    if diff.route_changed:
        lines.extend(_render_route_change(diff))
        lines.append("")

    # ─── 3. KPI Comparison ─────────────────────────────────────────────────
    lines.extend(_render_kpi_comparison(diff))
    lines.append("")

    # ─── 4. D&A Schedule Comparison ────────────────────────────────────────
    lines.extend(_render_da_comparison(diff))
    lines.append("")

    # ─── 5. Flag Changes ───────────────────────────────────────────────────
    flag_section = _render_flag_changes(diff)
    if flag_section:
        lines.extend(flag_section)
        lines.append("")

    # ─── 6. Interpretation Notes ───────────────────────────────────────────
    lines.extend(_render_interpretation(diff))

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Section renderers
# ---------------------------------------------------------------------------

def _render_input_changes(diff: SensitivityDiff) -> list[str]:
    lines = ["## Input Changes"]
    lines.append("")
    if not diff.input_deltas:
        lines.append(
            "_No input changes applied. This is a baseline sanity-check "
            "run — all KPI deltas should be zero._"
        )
        return lines

    lines.append("| Field | Baseline | Modified |")
    lines.append("|---|---|---|")
    for fd in diff.input_deltas:
        old_str = _fmt_value(fd.old_value, fd.field_name)
        new_str = _fmt_value(fd.new_value, fd.field_name)
        lines.append(f"| {fd.display_label} | {old_str} | {new_str} |")
    return lines


def _render_route_change(diff: SensitivityDiff) -> list[str]:
    """
    Route-change section. Per design: do NOT compute a step-up delta.
    Show both values side-by-side with rule IDs, let the practitioner
    draw their own conclusion.
    """
    lines = ["## ⚠️ Route Change Detected"]
    lines.append("")
    lines.append(
        f"The sensitivity crossed a routing boundary. The baseline and modified "
        f"runs use **different tax regimes**, so step-up amounts are not directly "
        f"comparable as a delta. Both values are shown separately below."
    )
    lines.append("")
    if diff.route_change_reason:
        lines.append(f"**Reason:** {diff.route_change_reason}")
        lines.append("")

    # Step-up values shown side-by-side (not as a delta)
    base_stepup = _extract_step_up_from_result(diff.baseline_input, diff.baseline_result)
    mod_stepup = _extract_step_up_from_result(diff.modified_input, diff.modified_result)
    lines.append("### Step-Up Amount (labeled, not differenced)")
    lines.append("")
    lines.append("| Scenario | Route | Step-Up Amount |")
    lines.append("|---|---|---|")
    lines.append(f"| Baseline | `{diff.baseline_rule_id}` | {_fmt_money(base_stepup)} |")
    lines.append(f"| Modified | `{diff.modified_rule_id}` | {_fmt_money(mod_stepup)} |")
    return lines


def _render_kpi_comparison(diff: SensitivityDiff) -> list[str]:
    lines = ["## KPI Comparison"]
    lines.append("")

    # Persistent-KPI-incompleteness disclosure — surfaces even when the
    # same incomplete route is used on both sides and the warning delta
    # would otherwise be empty. Fix for ChatGPT Package 13 Round 1 #3.
    if diff.seller_side_kpis_incomplete:
        lines.append(f"⚠️ **Seller-side KPIs incomplete:** {diff.seller_side_incomplete_reason}")
        lines.append("")

    if not diff.kpi_deltas:
        lines.append("_No KPI deltas available._")
        return lines

    if diff.route_changed:
        lines.append(
            "_Step-up amount is omitted from this table because the route "
            "changed — see the Route Change section above for labeled values._"
        )
        lines.append("")

    lines.append("| KPI | Baseline | Modified | Δ | % Δ |")
    lines.append("|---|---|---|---|---|")
    for kd in diff.kpi_deltas:
        base_str = _fmt_kpi_value(kd.metric_name, kd.baseline_value)
        mod_str = _fmt_kpi_value(kd.metric_name, kd.modified_value)
        delta_str = _fmt_kpi_delta(kd.metric_name, kd.absolute_change)
        pct_str = _fmt_pct(kd.pct_change)
        lines.append(f"| {kd.display_label} | {base_str} | {mod_str} | {delta_str} | {pct_str} |")
    return lines


def _render_da_comparison(diff: SensitivityDiff) -> list[str]:
    """
    Full year-keyed D&A schedule. Per user direction: year-1 alone is
    insufficient for deals with long-lived property (39-year SL buildings).
    Show both schedules, year-by-year, with the delta.
    """
    lines = ["## Buyer D&A Schedule (Year-by-Year)"]
    lines.append("")

    base_years = diff.da_year_totals_baseline or {}
    mod_years = diff.da_year_totals_modified or {}

    if not base_years and not mod_years:
        lines.append("_No D&A schedules available (no buyer depreciation in either run)._")
        return lines

    all_years = sorted(set(base_years.keys()) | set(mod_years.keys()))
    lines.append("| Year | Baseline | Modified | Δ |")
    lines.append("|---|---|---|---|")
    total_base = ZERO
    total_mod = ZERO
    for yr in all_years:
        b = base_years.get(yr, ZERO) or ZERO
        m = mod_years.get(yr, ZERO) or ZERO
        delta = m - b
        total_base += b
        total_mod += m
        lines.append(
            f"| {yr} | {_fmt_money(b)} | {_fmt_money(m)} | {_fmt_signed_money(delta)} |"
        )
    # Total row (sum of shown years only — NOT a recomputation, just arithmetic
    # across engine-produced numbers)
    total_delta = total_mod - total_base
    lines.append(
        f"| **Total (shown)** | **{_fmt_money(total_base)}** | "
        f"**{_fmt_money(total_mod)}** | **{_fmt_signed_money(total_delta)}** |"
    )
    return lines


def _render_flag_changes(diff: SensitivityDiff) -> list[str]:
    """
    Flag changes section. Only rendered if there's something to report —
    review_required flip, new warnings, or resolved warnings.
    """
    has_content = (
        diff.review_required_changed
        or diff.new_warnings
        or diff.resolved_warnings
    )
    if not has_content:
        return []

    lines = ["## Flag Changes"]
    lines.append("")

    if diff.review_required_changed:
        if diff.review_required_modified and not diff.review_required_baseline:
            lines.append(
                "⚠️ **`review_required` flipped from False → True.** The modified "
                "scenario now triggers human-review requirements that did not apply "
                "in the baseline. Inspect the modified run's routing flags."
            )
        elif diff.review_required_baseline and not diff.review_required_modified:
            lines.append(
                "✅ **`review_required` flipped from True → False.** The modified "
                "scenario no longer triggers review requirements. Confirm this "
                "matches expectations before relying on the simplified treatment."
            )
        lines.append("")

    if diff.new_warnings:
        lines.append("**New warnings (appeared in modified run):**")
        lines.append("")
        for w in diff.new_warnings:
            lines.append(f"- {w}")
        lines.append("")

    if diff.resolved_warnings:
        lines.append("**Resolved warnings (present in baseline, absent in modified):**")
        lines.append("")
        for w in diff.resolved_warnings:
            lines.append(f"- {w}")
        lines.append("")

    return lines


def _render_interpretation(diff: SensitivityDiff) -> list[str]:
    """
    Closing notes section. Summarizes the nature of the sensitivity
    (input-only change, route change, or flag-only change) and reminds
    the reader of scope.
    """
    lines = ["## Interpretation Notes"]
    lines.append("")

    notes: list[str] = []

    if not diff.input_deltas:
        notes.append(
            "This was a zero-delta run — no input changes applied. Useful as a "
            "sanity check that the engine is deterministic across calls."
        )
    else:
        changed_fields = ", ".join(f"`{d.field_name}`" for d in diff.input_deltas)
        notes.append(f"Inputs changed: {changed_fields}.")

    if diff.route_changed:
        notes.append(
            f"The route changed from `{diff.baseline_rule_id}` to "
            f"`{diff.modified_rule_id}`. Step-up cross-regime comparison is "
            f"not meaningful — treat this as a methodology change, not a "
            f"numeric variance."
        )
    else:
        notes.append(
            "Route is unchanged, so all KPI deltas reflect the same tax regime "
            "responding to the input change. This is the straightforward "
            "sensitivity case."
        )

    if diff.review_required_changed:
        notes.append(
            "`review_required` flag changed between runs — see the Flag Changes "
            "section. This is qualitatively significant independent of the "
            "numeric deltas."
        )

    notes.append(
        "This memo is a pure reader of the underlying `SensitivityDiff`. It "
        "performs no tax computation of its own; all numbers come from two "
        "engine runs over the baseline and modified `TaxInput`."
    )

    for note in notes:
        lines.append(f"- {note}")
    return lines


# ---------------------------------------------------------------------------
# Value formatting helpers
# ---------------------------------------------------------------------------

def _fmt_value(v, field_name: Optional[str] = None) -> str:
    """Generic value formatter for the input-changes table.

    If field_name is provided, rate/percent fields are formatted with '%'
    rather than '$'. Without field_name the old money default holds.
    """
    if v is None:
        return "_(none)_"
    if hasattr(v, "value"):   # enum
        return f"`{v.value}`"
    if isinstance(v, bool):
        return "True" if v else "False"
    if isinstance(v, Decimal):
        # Percentage/rate fields — no dollar sign
        if field_name in _PCT_INPUT_FIELDS:
            return f"{v}%"
        # Rate scalars (e.g. discount_rate=0.08) — multiply by 100
        if field_name in _RATE_INPUT_FIELDS:
            return _fmt_pct_scalar(v)
        return _fmt_money(v)
    return f"`{v}`"


# Input fields that are already-percent values (e.g. percent_acquired=81 means 81%).
# Rendered as "81%" not "$81.00".
# Expanded in response to ChatGPT Package 13 Round 1 FORMAT finding — covers
# all scalar percent fields on TaxInput (see app/shared/models.py).
_PCT_INPUT_FIELDS = {
    "percent_acquired",
    "percent_recently_purchased_stock",
    "percent_nonrecently_purchased_stock",
    "percent_recently_disposed_stock",
    "percent_nonrecently_disposed_stock",
    "partnership_profits_interest_pct",
    "seller_rollover_pct",
    # Added Round 2 follow-up:
    "seller_buyer_cross_ownership",
}

# Input fields that are rate scalars (e.g. discount_rate=0.08 means 8%).
# Rendered as "8.00%".
_RATE_INPUT_FIELDS = {
    "discount_rate",
    "federal_corporate_rate",
    "federal_ordinary_rate",
    "federal_capital_gains_rate",
    "niit_rate",
}


def _fmt_money(d) -> str:
    if d is None:
        return "$0.00"
    try:
        return f"${truncate_2dp(Decimal(str(d))):,.2f}"
    except Exception:
        return f"${d}"


def _fmt_signed_money(d) -> str:
    """Money formatter with explicit + / − sign for delta columns."""
    if d is None:
        return "$0.00"
    try:
        val = Decimal(str(d))
        truncated = truncate_2dp(val)
        if truncated > 0:
            return f"+${truncated:,.2f}"
        elif truncated < 0:
            return f"−${abs(truncated):,.2f}"
        else:
            return "$0.00"
    except Exception:
        return f"{d}"


def _fmt_kpi_value(metric_name: str, v: Decimal) -> str:
    """KPI-type-aware formatter. Rates render as %, money as $."""
    if metric_name == "seller_effective_rate":
        return _fmt_pct_scalar(v)
    return _fmt_money(v)


def _fmt_kpi_delta(metric_name: str, v: Decimal) -> str:
    if metric_name == "seller_effective_rate":
        return _fmt_pct_delta(v)
    return _fmt_signed_money(v)


def _fmt_pct(d: Optional[Decimal]) -> str:
    """pct_change is the ratio (modified-baseline)/baseline — render as %"""
    if d is None:
        return "_n/a_"
    try:
        as_pct = Decimal(str(d)) * Decimal("100")
        as_pct = as_pct.quantize(Decimal("0.01"))
        if as_pct > 0:
            return f"+{as_pct}%"
        elif as_pct < 0:
            return f"{as_pct}%"
        else:
            return "0.00%"
    except Exception:
        return f"{d}"


def _fmt_pct_scalar(v: Decimal) -> str:
    """Format a rate like 0.21 as 21.00%."""
    if v is None:
        return "_(none)_"
    try:
        as_pct = (Decimal(str(v)) * Decimal("100")).quantize(Decimal("0.01"))
        return f"{as_pct}%"
    except Exception:
        return f"{v}"


def _fmt_pct_delta(v: Decimal) -> str:
    """Format a rate delta (raw absolute, not ratio) as signed bp-ish."""
    if v is None:
        return "0.00%"
    try:
        as_pct = (Decimal(str(v)) * Decimal("100")).quantize(Decimal("0.01"))
        if as_pct > 0:
            return f"+{as_pct}%"
        elif as_pct < 0:
            return f"{as_pct}%"
        return "0.00%"
    except Exception:
        return f"{v}"


def _extract_step_up_from_result(tax_input, engine_result) -> Decimal:
    """
    Route-change section needs both step-up values side-by-side. Uses the
    sensitivity-layer wrapper (not the planning helper directly), which
    covers Build 2 deferred-path results (CTB, §751, §743(d)-mandatory,
    partnership no-election). Lazy import to avoid circular dependency
    at module load time.
    """
    from app.sensitivity.sensitivity_runner import _extract_step_up_amount
    pre_deal_basis = tax_input.target_aggregate_tax_basis or ZERO
    return _extract_step_up_amount(engine_result, pre_deal_basis)
