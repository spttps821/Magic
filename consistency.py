"""
Decision trace renderer — Package 17.

Renders a "How this was computed" section showing the engine's routing
decision, computation reference, consistency issues (when present), and
review_required reasons. All data read from `EngineResult` — this is a
rendering pass on existing instrumentation, not new data capture.

Design intent: practitioners auditing a memo or workbook need to see
not just the numbers, but the *path* by which the engine arrived at
them. Route selection alone isn't enough — the reviewer needs the
routing path (which branch conditions fired), the computation
reference (which section of the spec drives the math), and any
review_required reasons (what the engine flagged as needing human
judgment).

Parallel to `assumptions_renderer` in shape: public markdown and rows
functions, pure, read-only, defensible against missing fields.
"""
from dataclasses import dataclass
from typing import Optional


# ---------------------------------------------------------------------------
# Public — markdown rendering
# ---------------------------------------------------------------------------

def render_decision_trace_markdown(
    engine_result: object,
    heading_level: int = 2,
    heading_text: str = "How This Was Computed",
) -> str:
    """Render a decision-trace section as markdown.

    Args:
        engine_result: the EngineResult returned by `run_engine`. Must
            have `routing` attribute (may be None); may also have
            `consistency_issues`, `warnings`, `computation_skipped_reason`,
            and `computed`.
        heading_level: markdown heading depth, 1-6.
        heading_text: section heading text.

    Returns:
        Markdown string with routing, computation reference, routing
        path, consistency issues (when present), and review_required
        reasons. Sections with no data are omitted.

    The renderer is defensive: if `engine_result` is None or has no
    routing data (e.g., the engine short-circuited before routing), a
    single line noting the absence is returned rather than raising.
    """

    hashes = "#" * max(1, min(6, heading_level))
    lines: list[str] = [f"{hashes} {heading_text}", ""]

    if engine_result is None:
        lines.append(
            "No engine result was supplied for decision-trace rendering. "
            "This section is normally populated from EngineResult after "
            "`run_engine` completes."
        )
        return "\n".join(lines)

    routing = getattr(engine_result, "routing", None)

    if routing is None:
        lines.append(
            "The engine did not produce a routing result for this run, so "
            "no decision trace is available. This typically indicates a "
            "validation error surfaced before the router executed."
        )
        return "\n".join(lines)

    lines.append(
        "The engine reached its output through the following routing and "
        "computation chain. Every element here is pulled directly from "
        "the engine's instrumentation — no interpretation is applied."
    )
    lines.append("")

    # Route selection and computation reference
    rule_id_display = _safe_enum_value(getattr(routing, "rule_id", None))
    step_up_display = _safe_enum_value(getattr(routing, "step_up_result", None))
    computation_ref = getattr(routing, "computation_ref", "") or "—"

    lines.append("**Route selected**")
    lines.append("")
    lines.append("| Element | Value |")
    lines.append("|---|---|")
    lines.append(f"| Rule ID | {rule_id_display} |")
    lines.append(f"| Step-up result | {step_up_display} |")
    lines.append(f"| Computation reference | {computation_ref} |")
    lines.append(
        f"| Computation completed | "
        f"{'Yes' if getattr(engine_result, 'computed', False) else 'No'} |"
    )
    # Explicit Review required row — preserves parity with the pre-Package-17
    # internal-memo Section 12 which always printed "Review Required: True/False"
    # (ChatGPT review of Package 17, Low finding). The expanded "Review
    # required" subsection below only renders when reasons are present; this
    # row ensures the negative state is visible on clean runs.
    lines.append(
        f"| Review required | "
        f"{'Yes' if getattr(routing, 'review_required', False) else 'No'} |"
    )
    lines.append("")

    # Routing path — ordered list of branch decisions
    routing_path = getattr(routing, "routing_path", []) or []
    if routing_path:
        lines.append("**Routing path**")
        lines.append("")
        lines.append(
            "Ordered sequence of decision-tree branches the router traversed."
        )
        lines.append("")
        for i, step in enumerate(routing_path, start=1):
            lines.append(f"{i}. {step}")
        lines.append("")

    # Review-required reasons — flag items that need human judgment
    reasons = getattr(routing, "review_required_reasons", []) or []
    review_required = getattr(routing, "review_required", False)
    if review_required or reasons:
        lines.append("**⚠️ Review required**")
        lines.append("")
        lines.append(
            "The router flagged this route as needing practitioner review "
            "for one or more reasons before the output can be relied upon."
        )
        lines.append("")
        if reasons:
            for reason in reasons:
                lines.append(f"- {reason}")
        else:
            lines.append("- (No specific reasons supplied; see computed result.)")
        lines.append("")

    # Computation skipped reason — only present when engine chose not to run
    skipped_reason = getattr(engine_result, "computation_skipped_reason", "")
    if skipped_reason:
        lines.append("**Computation skipped**")
        lines.append("")
        lines.append(skipped_reason)
        lines.append("")

    # Warnings — may be populated by any layer of the engine
    warnings = getattr(engine_result, "warnings", []) or []
    if warnings:
        lines.append("**Engine warnings**")
        lines.append("")
        for w in warnings:
            lines.append(f"- {w}")
        lines.append("")

    # Consistency issues — planning-layer validator output; may be absent
    # on single-run EngineResult objects, but present on planning
    # comparisons. Duck-typed so both paths work.
    consistency_issues = getattr(engine_result, "consistency_issues", None)
    if consistency_issues:
        lines.append("**Consistency findings**")
        lines.append("")
        lines.append("| Severity | Rule | Message | Fields involved |")
        lines.append("|---|---|---|---|")
        for issue in consistency_issues:
            severity = _safe_enum_value(getattr(issue, "severity", ""))
            rule_name = getattr(issue, "rule_name", "") or ""
            message = getattr(issue, "message", "") or ""
            fields_involved = ", ".join(getattr(issue, "fields_involved", []) or [])
            lines.append(
                f"| {severity} | {rule_name} | {message} | {fields_involved} |"
            )
        lines.append("")

    # Drop trailing blank line so callers can decide vertical spacing.
    while lines and lines[-1] == "":
        lines.pop()

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Public — workbook rows rendering
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DecisionTraceRow:
    """A single row of decision-trace data for workbook rendering.

    Group is the subsection header ("Route selected", "Routing path",
    "Review required", "Consistency findings", "Engine warnings").
    label is column A, value is column B/C.
    """

    group: str
    label: str
    value: str


def render_decision_trace_rows(engine_result: object) -> list[DecisionTraceRow]:
    """Render the decision-trace section as structured rows for workbook.

    Returns a list of `DecisionTraceRow` entries. Callers iterate and
    write each row as a section header (at group transitions) or a
    label/value pair.
    """

    rows: list[DecisionTraceRow] = []
    if engine_result is None:
        return rows

    routing = getattr(engine_result, "routing", None)
    if routing is None:
        return rows

    # Route selection
    rows.append(DecisionTraceRow(
        "Route selected",
        "Rule ID",
        _safe_enum_value(getattr(routing, "rule_id", None)),
    ))
    rows.append(DecisionTraceRow(
        "Route selected",
        "Step-up result",
        _safe_enum_value(getattr(routing, "step_up_result", None)),
    ))
    rows.append(DecisionTraceRow(
        "Route selected",
        "Computation reference",
        getattr(routing, "computation_ref", "") or "—",
    ))
    rows.append(DecisionTraceRow(
        "Route selected",
        "Computation completed",
        "Yes" if getattr(engine_result, "computed", False) else "No",
    ))
    rows.append(DecisionTraceRow(
        "Route selected",
        "Review required",
        "Yes" if getattr(routing, "review_required", False) else "No",
    ))

    # Routing path
    for i, step in enumerate(getattr(routing, "routing_path", []) or [], start=1):
        rows.append(DecisionTraceRow("Routing path", f"Step {i}", step))

    # Review required
    reasons = getattr(routing, "review_required_reasons", []) or []
    review_required = getattr(routing, "review_required", False)
    if review_required or reasons:
        if reasons:
            for i, reason in enumerate(reasons, start=1):
                rows.append(DecisionTraceRow("Review required", f"Reason {i}", reason))
        else:
            rows.append(DecisionTraceRow(
                "Review required",
                "Status",
                "Flagged without specific reasons — see computed output.",
            ))

    # Skipped reason
    skipped = getattr(engine_result, "computation_skipped_reason", "")
    if skipped:
        rows.append(DecisionTraceRow("Computation skipped", "Reason", skipped))

    # Warnings
    for i, w in enumerate(getattr(engine_result, "warnings", []) or [], start=1):
        rows.append(DecisionTraceRow("Engine warnings", f"Warning {i}", w))

    # Consistency findings
    for i, issue in enumerate(
        getattr(engine_result, "consistency_issues", []) or [], start=1
    ):
        severity = _safe_enum_value(getattr(issue, "severity", ""))
        rule_name = getattr(issue, "rule_name", "") or ""
        message = getattr(issue, "message", "") or ""
        rows.append(DecisionTraceRow(
            "Consistency findings",
            f"[{severity}] {rule_name}",
            message,
        ))

    return rows


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------

def _safe_enum_value(value) -> str:
    """Return `.value` for enums, str() for anything else, 'N/A' for None."""

    if value is None:
        return "N/A"
    if hasattr(value, "value"):
        return str(value.value)
    return str(value)


__all__ = [
    "render_decision_trace_markdown",
    "render_decision_trace_rows",
    "DecisionTraceRow",
]
