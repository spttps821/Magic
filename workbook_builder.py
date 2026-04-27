"""
Assumptions renderer — Package 16.

Shared rendering for the "Assumptions Used" section that appears in every
output surface (single-scenario memo, planning memo, workbook). Reads the
Package 15 `ENGINE_DEFAULTS` catalog and the caller's TaxInput, then
produces markdown tables for memo-style outputs and list-of-tuples for
workbook cell rendering.

Design decisions pinned:

1. **Show all 20 cataloged defaults in every rendering site.** The
   alternative — "only show defaults that actually bound" — was rejected
   because structural constants (MACRS recovery periods, §197 15-year
   life, mid-month convention, projection horizon, bonus rate) always
   bind silently, and a senior associate reviewing the memo needs to see
   them to evaluate whether the computed numbers are defensible.

2. **Group by value type, not by alphabetical key.** Rates (corporate,
   ordinary, capital gains, NIIT, discount) cluster at the top because
   they are the values a reviewer most often challenges. Structural
   constants (MACRS, §197, mid-month, projection, bonus) follow. This
   matches how a practitioner scans the section.

3. **Read from EngineResult.named_defaults_used when present, otherwise
   compute from catalog.** The orchestrator does not populate
   `named_defaults_used` today; the Package 15 integration left that as
   an additive field for callers. Until a Unicus-hosted orchestrator
   wires the pre-run manifest to the engine result, the renderer
   computes the manifest locally from `build_manifest_defaults(tax_input)`.
   When `engine_result.named_defaults_used` is populated (future state),
   the renderer uses it directly to preserve any Unicus-side overrides.

4. **Source labels reflect the actual binding, not a display hardcoded
   string.** Prior to Package 16, memo and workbook both labeled every
   default as "Defaulted" regardless of whether the user supplied a
   TaxInput value. Package 16 uses three labels derived from the
   manifest: "Engine default" (cataloged value binds), "User-supplied"
   (TaxInput field overrides the fallback), and "Regulatory-structural"
   (MACRS, §197, mid-month, projection, bonus — cannot be overridden
   from TaxInput).

The renderer does not mutate its inputs. It does not read disk. It has
no side effects. All returned strings are pure functions of the catalog
and TaxInput state at call time.
"""
from decimal import Decimal
from typing import Optional

from app.planning.sufficiency import build_manifest_defaults
from app.planning.sufficiency_report import ManifestDefault
from app.shared.models import TaxInput


# ---------------------------------------------------------------------------
# Classification and grouping
# ---------------------------------------------------------------------------

_STRUCTURAL_VALUE_TYPES = frozenset({
    "period_years",
    "period_months",
    "proration_fraction",
})

# Catalog keys whose value_type is "rate" but which have no TaxInput
# override path and must classify as structural. Today only
# bonus_depreciation_rate fits this pattern — OBBBA §70301 is current law
# rather than a policy choice, and there is no TaxInput field to override
# it. Any future catalog entry with value_type="rate" and no matching
# _DEFAULT_TO_TAXINPUT_ATTR entry must be added here.
_STRUCTURAL_KEYS = frozenset({
    "bonus_depreciation_rate",
})


def _source_label(manifest_entry: ManifestDefault) -> str:
    """Classify a manifest entry as Engine default / User-supplied / Regulatory-structural.

    Regulatory-structural covers constants that cannot be overridden from
    TaxInput today (MACRS recovery periods, §197 15-year life, mid-month
    convention, bonus rate, 7-year MACRS inference fallback). Engine
    default covers rate fallbacks where TaxInput supplied no value.
    User-supplied covers rate fallbacks where TaxInput's value binds.
    """

    nd = manifest_entry.named_default
    if nd.value_type in _STRUCTURAL_VALUE_TYPES or nd.key in _STRUCTURAL_KEYS:
        return "Regulatory-structural"
    if manifest_entry.user_overridden:
        return "User-supplied"
    return "Engine default"


def _group_rows(
    manifest: list[ManifestDefault],
) -> tuple[list[ManifestDefault], list[ManifestDefault]]:
    """Partition manifest entries into (rates_and_policy, structural).

    The first group is what reviewers challenge most — tax rates, NIIT,
    discount rate. The second group is structural convention constants.
    Order within each group is preserved from ENGINE_DEFAULTS so the
    catalog's own ordering (which was chosen deliberately) is respected.
    """

    rates_and_policy: list[ManifestDefault] = []
    structural: list[ManifestDefault] = []
    for entry in manifest:
        if _source_label(entry) == "Regulatory-structural":
            structural.append(entry)
        else:
            rates_and_policy.append(entry)
    return rates_and_policy, structural


# ---------------------------------------------------------------------------
# Value formatting
# ---------------------------------------------------------------------------

def _format_value(manifest_entry: ManifestDefault) -> str:
    """Format a manifest entry's effective value for display.

    Rates render as percentages with one decimal place. Period values
    render as "N years" or "N months" with integers collapsed cleanly
    (e.g., "10 years" not "1E+1 years" — avoiding Decimal.normalize()'s
    scientific-notation promotion for trailing zeros). Proration fractions
    render as their raw Decimal string.
    """

    nd = manifest_entry.named_default
    value = manifest_entry.effective_value
    vt = nd.value_type

    if vt == "rate":
        return f"{float(value) * 100:.1f}%"
    if vt == "period_years":
        return f"{_fmt_decimal(value)} years"
    if vt == "period_months":
        return f"{_fmt_decimal(value)} months"
    if vt == "proration_fraction":
        return _fmt_decimal(value)
    return _fmt_decimal(value)


def _fmt_decimal(value: Decimal) -> str:
    """Format a Decimal for display without scientific notation.

    Decimal.normalize() promotes integers with trailing zeros to scientific
    notation (e.g. Decimal("10") → 1E+1). For user-facing display this is
    wrong. This helper renders integers as plain integers and non-integers
    with their original precision.
    """

    if value == value.to_integral_value():
        return str(int(value))
    return str(value)


# ---------------------------------------------------------------------------
# Memo-style markdown rendering
# ---------------------------------------------------------------------------

def render_assumptions_markdown(
    tax_input: TaxInput,
    engine_result: Optional[object] = None,
    heading_level: int = 2,
    heading_text: str = "Assumptions Used",
    applied_assumptions: Optional[list] = None,
) -> str:
    """Render the full assumptions section as markdown for memo outputs.

    Args:
        tax_input: the TaxInput the engine ran on (or will run on).
        engine_result: optional EngineResult. If its `named_defaults_used`
            field is populated (non-empty), that list is used verbatim so
            any Unicus-side overrides are preserved. Otherwise the
            manifest is computed locally from ENGINE_DEFAULTS + tax_input.
        heading_level: 1-6, markdown heading depth. Defaults to 2 for
            top-level memo sections; planning memos use 3 for subsections.
        heading_text: the heading text. Callers can customize to match
            their document structure (e.g., "4. Assumptions Used" for
            the numbered internal memo sections).
        applied_assumptions: optional list of assumption objects (Package
            15's ManifestAssumption OR Build 3's AppliedAssumption). Both
            shapes are accepted via duck-typing. When the list is non-empty,
            an "Applied assumptions" subsection is rendered after the
            regulatory-structural constants and run-time flags. Package 17
            populates this from Unicus U-1 extraction in production; tests
            use the fake assumption producer at
            `tests/utils/fake_assumption_producer.py`.

    Returns:
        A markdown string: heading, lead paragraph, rates-and-policy
        table, structural-constants table, run-time flags, and optional
        applied-assumptions table. No trailing whitespace.
    """

    manifest = _resolve_manifest(tax_input, engine_result)
    rates_group, structural_group = _group_rows(manifest)

    hashes = "#" * max(1, min(6, heading_level))
    lines: list[str] = [f"{hashes} {heading_text}", ""]
    lines.append(
        "The following cataloged default rates and structural constants were "
        "surfaced for review for this run. Some values bind only when the "
        "relevant tax bucket, asset class, or convention is implicated by the "
        "deal — showing the full catalog ensures every assumption the engine "
        "could fall back on is visible before the memo is relied upon."
    )
    lines.append("")

    if rates_group:
        lines.append("**Tax rates and policy values**")
        lines.append("")
        lines.append("| Assumption | Value | Source |")
        lines.append("|---|---|---|")
        for entry in rates_group:
            label = entry.named_default.label
            value = _format_value(entry)
            source = _source_label(entry)
            lines.append(f"| {label} | {value} | {source} |")
        lines.append("")

    if structural_group:
        lines.append("**Regulatory-structural constants**")
        lines.append("")
        lines.append("| Assumption | Value | Source |")
        lines.append("|---|---|---|")
        for entry in structural_group:
            label = entry.named_default.label
            value = _format_value(entry)
            source = _source_label(entry)
            lines.append(f"| {label} | {value} | {source} |")
        lines.append("")

    # Run-time flags — TaxInput booleans that gate whether the cataloged
    # rates above actually bind. Most importantly, niit_applicable tells
    # the reviewer whether the 3.8% NIIT rate row above was multiplied
    # into the seller's tax or sat as an unused default.
    flag_rows = _runtime_flag_rows(tax_input)
    if flag_rows:
        lines.append("**Run-time flags**")
        lines.append("")
        lines.append("| Flag | Value | Source |")
        lines.append("|---|---|---|")
        for label, value, source in flag_rows:
            lines.append(f"| {label} | {value} | {source} |")
        lines.append("")

    # Applied assumptions — Package 17 addition. Rendered only when the
    # caller supplies a non-empty list. The caller is typically a planning
    # scenario runner or a Unicus-hosted orchestrator that populated the
    # list from extracted document facts; when no such producer exists
    # (today's standalone engine runs), the section is omitted rather
    # than rendered empty.
    applied_rows = _applied_assumption_rows(applied_assumptions)
    if applied_rows:
        lines.append("**Applied assumptions**")
        lines.append("")
        lines.append(
            "Assumptions the engine used in lieu of user-confirmed facts. "
            "Every row names the field, the assumed value, where the "
            "assumption came from, and how confident the producer is. Rows "
            "marked editable can be overridden before the engine re-runs."
        )
        lines.append("")
        lines.append("| Field | Assumed value | Source | Confidence | Editable |")
        lines.append("|---|---|---|---|---|")
        for field_label, value, source, confidence, editable in applied_rows:
            lines.append(
                f"| {field_label} | {value} | {source} | {confidence} | {editable} |"
            )
        lines.append("")

    # Drop trailing blank line so callers can decide vertical spacing.
    while lines and lines[-1] == "":
        lines.pop()

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Workbook-style structured rendering
# ---------------------------------------------------------------------------

def render_assumptions_rows(
    tax_input: TaxInput,
    engine_result: Optional[object] = None,
    applied_assumptions: Optional[list] = None,
) -> list[tuple[str, str, str, str]]:
    """Render the full assumptions section as structured rows for Excel.

    Returns a list of (group, label, value, source) tuples in display order.
    Callers iterate and write cells directly. The `group` column lets the
    workbook renderer apply a section header row at each group transition.

    When `applied_assumptions` is non-empty, rows are appended after the
    run-time flags section with group label "Applied assumptions". Each
    row compresses source+confidence+editable into the source column with
    a `conf=X, editable=Y` suffix so the workbook stays in three columns
    like the other groups; callers who need the full five-column shape
    should use `render_assumptions_markdown` or read from the
    ManifestAssumption / AppliedAssumption list directly.

    This is the structured counterpart to `render_assumptions_markdown`.
    Both functions read the same manifest so memo and workbook stay
    in sync: anything shown in one is shown in the other.
    """

    manifest = _resolve_manifest(tax_input, engine_result)
    rates_group, structural_group = _group_rows(manifest)

    rows: list[tuple[str, str, str, str]] = []
    for entry in rates_group:
        rows.append((
            "Tax rates and policy values",
            entry.named_default.label,
            _format_value(entry),
            _source_label(entry),
        ))
    for entry in structural_group:
        rows.append((
            "Regulatory-structural constants",
            entry.named_default.label,
            _format_value(entry),
            _source_label(entry),
        ))
    for label, value, source in _runtime_flag_rows(tax_input):
        rows.append(("Run-time flags", label, value, source))

    # Applied assumptions — Package 17. Compressed into 4-column shape to
    # stay consistent with the other groups. The source column carries
    # "source (conf=X, editable=Y)" so every ManifestAssumption /
    # AppliedAssumption field survives into the workbook cell.
    for field_label, value, source, confidence, editable in _applied_assumption_rows(applied_assumptions):
        combined_source = f"{source} (conf={confidence}, editable={editable})"
        rows.append(("Applied assumptions", field_label, value, combined_source))

    return rows


def _runtime_flag_rows(tax_input: TaxInput) -> list[tuple[str, str, str]]:
    """TaxInput booleans that gate whether cataloged rates actually bind.

    Currently surfaces `niit_applicable` because a reviewer reading "NIIT
    rate: 3.8%" in the rates group needs to know whether NIIT was actually
    applied to the seller's tax computation. Without this disclosure the
    3.8% rate row is misleading when `niit_applicable=False`.

    Additional gating booleans (e.g. `include_npv`, `include_seller_cost`)
    are run-mode toggles set by the orchestrator, not tax assumptions, so
    they do not appear here. `trade_or_business_flag` is a deal fact rather
    than an assumption and is surfaced in the Facts Provided section.
    """

    return [(
        "NIIT applicable",
        "Yes" if getattr(tax_input, "niit_applicable", False) else "No",
        "User-supplied" if getattr(tax_input, "niit_applicable", False) else "Default",
    )]


def _applied_assumption_rows(
    assumptions: Optional[list],
) -> list[tuple[str, str, str, str, str]]:
    """Normalize both Package 15 ManifestAssumption and Build 3
    AppliedAssumption shapes into 5-tuple display rows.

    Returns (field_label, value, source, confidence, editable) tuples.

    Field mapping between the two dataclass shapes:

    | Display column | ManifestAssumption   | AppliedAssumption         |
    |----------------|----------------------|---------------------------|
    | field_label    | label                | field_name                |
    | value          | assumed_value        | assumed_value             |
    | source         | source               | source.value              |
    | confidence     | confidence (str)     | confidence (Decimal)      |
    | editable       | editable (bool)      | — (always "Yes" implied)  |

    AppliedAssumption has no explicit editability bit — the Build 3 model
    predates the Unicus UI-first design where every applied assumption is
    potentially overridable. We render "Yes" for AppliedAssumption rows as
    the safer default; a reviewer can always override what the engine
    assumed.

    Duck-typed rather than isinstance-gated: the renderer must work with
    ManifestAssumption (Package 15), AppliedAssumption (Build 3), and any
    future assumption dataclass Unicus produces. The minimum required
    attributes are `assumed_value` plus either (`label`, `source`,
    `confidence`, `editable`) or (`field_name`, `source.value`,
    `confidence`, rationale-maybe). Missing attributes default to
    display-friendly placeholders rather than raising.
    """

    if not assumptions:
        return []

    rows: list[tuple[str, str, str, str, str]] = []
    for a in assumptions:
        # Field label — ManifestAssumption uses `label`, AppliedAssumption
        # uses `field_name`. Fall back to field_name if label missing.
        label = getattr(a, "label", None) or getattr(a, "field_name", None) or "<unknown>"

        # Assumed value — both shapes carry it under the same name.
        value = str(getattr(a, "assumed_value", ""))

        # Source — ManifestAssumption has str, AppliedAssumption has
        # AssumptionSource enum with .value. Accept both by reading .value
        # when present, else str().
        raw_source = getattr(a, "source", "")
        source = raw_source.value if hasattr(raw_source, "value") else str(raw_source)

        # Confidence — ManifestAssumption is str ("high"/"medium"/"low"),
        # AppliedAssumption is Decimal (0.0–1.0). Render both as-is but
        # stringify so markdown/cells receive a stable type.
        confidence = str(getattr(a, "confidence", ""))

        # Editable — only ManifestAssumption has it. Default "Yes" for
        # AppliedAssumption shapes per the design note above.
        editable_val = getattr(a, "editable", True)
        editable = "Yes" if editable_val else "No"

        rows.append((label, value, source, confidence, editable))
    return rows


# ---------------------------------------------------------------------------
# Internal — manifest resolution
# ---------------------------------------------------------------------------

def _resolve_manifest(
    tax_input: TaxInput, engine_result: Optional[object]
) -> list[ManifestDefault]:
    """Return the manifest the renderer should use.

    If `engine_result.named_defaults_used` is populated with ManifestDefault
    instances, use the list directly so any Unicus-side overrides are
    preserved. Otherwise, compute the manifest locally from
    `build_manifest_defaults(tax_input)`.

    The `isinstance` check is strict rather than duck-typed — ManifestDefault
    is already imported at module scope and future producers must supply the
    real dataclass, not a look-alike. Passing a list of look-alike objects
    would silently mis-render if attributes like `effective_value` or
    `user_overridden` were named the same but typed differently.
    """

    if engine_result is not None:
        candidate = getattr(engine_result, "named_defaults_used", None)
        if candidate and all(isinstance(e, ManifestDefault) for e in candidate):
            return list(candidate)
    return build_manifest_defaults(tax_input)


__all__ = [
    "render_assumptions_markdown",
    "render_assumptions_rows",
]
