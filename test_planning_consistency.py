"""
Tests for the Package 16 assumptions renderer.

Covers:
- Catalog coverage — both markdown and row renderings surface all 20
  cataloged defaults.
- Source classification — Engine default / User-supplied / Regulatory-
  structural labels track the underlying manifest.
- Grouping — rates and policy values come before regulatory-structural.
- Value formatting — rates render as percentages, periods as "N years/months"
  without scientific-notation promotion for integer-valued Decimals,
  proration fractions render as raw Decimal strings.
- Heading control — heading level and text override arguments flow through.
- EngineResult passthrough — when `named_defaults_used` is populated on
  the engine result, the renderer uses it verbatim rather than computing
  a local manifest.
"""
import os
import sys
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.shared.decimal_utils import ZERO
from app.shared.models import TaxInput
from app.shared.named_defaults import ENGINE_DEFAULTS
from app.planning.sufficiency import build_manifest_defaults
from app.planning.sufficiency_report import ManifestDefault
from app.outputs.assumptions_renderer import (
    render_assumptions_markdown,
    render_assumptions_rows,
)


# ---------------------------------------------------------------------------
# Catalog coverage
# ---------------------------------------------------------------------------

def test_rows_output_covers_every_cataloged_default():
    ti = TaxInput(purchase_price=Decimal("1"))
    rows = render_assumptions_rows(ti)
    catalog_rows = [r for r in rows if r[0] != "Run-time flags"]
    assert len(catalog_rows) == len(ENGINE_DEFAULTS) == 20
    flag_rows = [r for r in rows if r[0] == "Run-time flags"]
    assert len(flag_rows) >= 1, "run-time flags section must render at least NIIT applicable"
    print(f"  PASS: row rendering covers all 20 cataloged defaults plus {len(flag_rows)} runtime flag(s)")


def test_markdown_output_contains_every_cataloged_default_label():
    ti = TaxInput(purchase_price=Decimal("1"))
    md = render_assumptions_markdown(ti)
    for nd in ENGINE_DEFAULTS:
        assert nd.label in md, f"{nd.key} label missing from markdown output"
    print("  PASS: markdown rendering includes all 20 default labels")


# ---------------------------------------------------------------------------
# Source classification
# ---------------------------------------------------------------------------

def test_pristine_taxinput_marks_rates_as_engine_default():
    # With no rate fields supplied beyond dataclass defaults, catalog fallback
    # binds for corporate/ordinary/capital-gains/NIIT. The aligned discount
    # rate also matches. All five should be "Engine default".
    ti = TaxInput(purchase_price=Decimal("1"))
    rows = render_assumptions_rows(ti)
    rates_rows = [r for r in rows if r[0] == "Tax rates and policy values"]
    sources = {r[3] for r in rates_rows}
    assert sources == {"Engine default"}, (
        f"Expected all rates 'Engine default' on pristine TaxInput; got {sources}"
    )
    print("  PASS: pristine TaxInput rate fields all render as Engine default")


def test_user_supplied_rate_flips_source_label():
    # A non-default corporate rate should surface as "User-supplied" in the
    # renderer, matching the underlying manifest's user_overridden=True.
    ti = TaxInput(
        purchase_price=Decimal("1"),
        federal_corporate_rate=Decimal("0.25"),
    )
    rows = render_assumptions_rows(ti)
    corp_row = next(r for r in rows if r[1] == "Federal corporate tax rate fallback")
    assert corp_row[3] == "User-supplied", (
        f"Non-default corporate rate must render as User-supplied; got {corp_row[3]}"
    )
    assert corp_row[2] == "25.0%"
    print("  PASS: user-supplied rate renders as User-supplied with correct value")


def test_structural_constants_always_render_as_regulatory_structural():
    # MACRS, §197, mid-month, bonus, projection-horizon, and inferred-fallback
    # defaults cannot be overridden from TaxInput. They must always classify
    # as Regulatory-structural regardless of TaxInput state.
    ti = TaxInput(
        purchase_price=Decimal("1"),
        federal_corporate_rate=Decimal("0.25"),  # changes classification upstream
    )
    rows = render_assumptions_rows(ti)
    structural_rows = [r for r in rows if r[0] == "Regulatory-structural constants"]
    sources = {r[3] for r in structural_rows}
    assert sources == {"Regulatory-structural"}, (
        f"Structural defaults must classify as Regulatory-structural; got {sources}"
    )
    print(f"  PASS: {len(structural_rows)} structural defaults all render correctly")


# ---------------------------------------------------------------------------
# Grouping and ordering
# ---------------------------------------------------------------------------

def test_group_order_rates_then_structural():
    ti = TaxInput(purchase_price=Decimal("1"))
    rows = render_assumptions_rows(ti)
    groups_in_order = [r[0] for r in rows]
    rates_idx = max(i for i, g in enumerate(groups_in_order) if g == "Tax rates and policy values")
    structural_idx = min(
        i for i, g in enumerate(groups_in_order) if g == "Regulatory-structural constants"
    )
    assert rates_idx < structural_idx, (
        "Tax rates group must appear entirely before regulatory-structural group"
    )
    print("  PASS: rates group precedes structural group in row order")


def test_markdown_structure_has_both_subsection_headers():
    ti = TaxInput(purchase_price=Decimal("1"))
    md = render_assumptions_markdown(ti)
    assert "**Tax rates and policy values**" in md
    assert "**Regulatory-structural constants**" in md
    rates_pos = md.find("**Tax rates and policy values**")
    structural_pos = md.find("**Regulatory-structural constants**")
    assert rates_pos < structural_pos, "rates subsection must come first"
    print("  PASS: markdown includes both subsection headers in correct order")


# ---------------------------------------------------------------------------
# Value formatting
# ---------------------------------------------------------------------------

def test_rates_render_as_percentages_with_one_decimal():
    ti = TaxInput(purchase_price=Decimal("1"))
    rows = render_assumptions_rows(ti)
    corp = next(r for r in rows if r[1] == "Federal corporate tax rate fallback")
    assert corp[2] == "21.0%"
    niit = next(r for r in rows if r[1] == "Net investment income tax rate fallback")
    assert niit[2] == "3.8%"
    print("  PASS: rates render as percentages with one decimal place")


def test_integer_period_years_not_promoted_to_scientific_notation():
    # Decimal.normalize() promotes Decimal("10") → 1E+1. The renderer must
    # format integer-valued periods as plain integers so "10 years" and
    # "20 years" appear instead of "1E+1 years" / "2E+1 years".
    ti = TaxInput(purchase_price=Decimal("1"))
    rows = render_assumptions_rows(ti)
    ten_year = next(r for r in rows if "10-year property" in r[1])
    twenty_year = next(r for r in rows if "20-year property" in r[1])
    assert ten_year[2] == "10 years", f"Got {ten_year[2]}"
    assert twenty_year[2] == "20 years", f"Got {twenty_year[2]}"
    print("  PASS: integer periods (10, 20 years) render cleanly")


def test_fractional_period_years_preserved():
    # 27.5 (residential real) must remain visible; the formatter must not
    # collapse it to "27 years" or promote it to "2.75E+1 years".
    ti = TaxInput(purchase_price=Decimal("1"))
    rows = render_assumptions_rows(ti)
    residential = next(r for r in rows if "Residential real" in r[1])
    assert residential[2] == "27.5 years"
    print("  PASS: fractional period (27.5 years) preserved")


def test_period_months_get_months_suffix():
    ti = TaxInput(purchase_price=Decimal("1"))
    rows = render_assumptions_rows(ti)
    months_row = next(r for r in rows if "months-per-year denominator" in r[1])
    assert months_row[2] == "12 months"
    print("  PASS: period_months entries render with 'months' suffix")


# ---------------------------------------------------------------------------
# Heading control
# ---------------------------------------------------------------------------

def test_heading_level_controls_hash_count():
    ti = TaxInput(purchase_price=Decimal("1"))
    md_h2 = render_assumptions_markdown(ti, heading_level=2)
    md_h3 = render_assumptions_markdown(ti, heading_level=3)
    assert md_h2.startswith("## ")
    assert md_h3.startswith("### ")
    print("  PASS: heading_level argument controls hash count")


def test_heading_text_override_appears_in_output():
    ti = TaxInput(purchase_price=Decimal("1"))
    md = render_assumptions_markdown(ti, heading_text="4. Assumptions Used")
    assert md.startswith("## 4. Assumptions Used")
    print("  PASS: heading_text override renders in output")


def test_heading_level_clamps_to_valid_range():
    # Values outside 1-6 should clamp rather than crash.
    ti = TaxInput(purchase_price=Decimal("1"))
    md_low = render_assumptions_markdown(ti, heading_level=0)
    md_high = render_assumptions_markdown(ti, heading_level=99)
    assert md_low.startswith("# ")
    assert md_high.startswith("###### ")
    print("  PASS: heading_level clamped to markdown's 1-6 range")


# ---------------------------------------------------------------------------
# Run-time flags (NIIT applicable disclosure)
# ---------------------------------------------------------------------------

def test_runtime_flags_section_renders_niit_applicable_false():
    # Default TaxInput() has niit_applicable=False. The rates group shows
    # the 3.8% NIIT fallback; the run-time flags section must disclose
    # that NIIT is not actually applied so the 3.8% row is not misleading.
    ti = TaxInput(purchase_price=Decimal("1"))
    rows = render_assumptions_rows(ti)
    flag_rows = [r for r in rows if r[0] == "Run-time flags"]
    niit_flag = next(r for r in flag_rows if r[1] == "NIIT applicable")
    assert niit_flag[2] == "No"
    assert niit_flag[3] == "Default"
    print("  PASS: niit_applicable=False renders as 'No' with Default source")


def test_runtime_flags_section_renders_niit_applicable_true():
    ti = TaxInput(purchase_price=Decimal("1"), niit_applicable=True)
    rows = render_assumptions_rows(ti)
    flag_rows = [r for r in rows if r[0] == "Run-time flags"]
    niit_flag = next(r for r in flag_rows if r[1] == "NIIT applicable")
    assert niit_flag[2] == "Yes"
    assert niit_flag[3] == "User-supplied"
    print("  PASS: niit_applicable=True renders as 'Yes' with User-supplied source")


def test_markdown_includes_runtime_flags_subsection():
    ti = TaxInput(purchase_price=Decimal("1"), niit_applicable=True)
    md = render_assumptions_markdown(ti)
    assert "**Run-time flags**" in md
    assert "| NIIT applicable | Yes | User-supplied |" in md
    print("  PASS: markdown includes Run-time flags subsection with NIIT row")


def test_runtime_flags_appear_after_structural_group():
    # Display order: rates → structural → run-time flags. The reviewer
    # reads top-down, so headline numbers come first and gating flags
    # land at the bottom as the final disclosure.
    ti = TaxInput(purchase_price=Decimal("1"))
    md = render_assumptions_markdown(ti)
    structural_pos = md.find("**Regulatory-structural constants**")
    flags_pos = md.find("**Run-time flags**")
    assert structural_pos < flags_pos
    print("  PASS: Run-time flags section comes after structural group")


# ---------------------------------------------------------------------------
# EngineResult passthrough
# ---------------------------------------------------------------------------

class _FakeEngineResult:
    """Minimal stand-in for EngineResult to exercise the passthrough path."""

    def __init__(self, named_defaults_used):
        self.named_defaults_used = named_defaults_used


def test_engine_result_manifest_used_verbatim_when_populated():
    # When the caller attached a pre-computed manifest to EngineResult, the
    # renderer must use it directly rather than recomputing from TaxInput.
    # This preserves any Unicus-side overrides that a downstream orchestrator
    # might bake into the manifest before handing off to output builders.
    ti = TaxInput(purchase_price=Decimal("1"))
    manifest = build_manifest_defaults(ti)
    # Mutate the manifest: change corporate-rate effective_value to something
    # distinctive so we can see the renderer pick it up.
    for entry in manifest:
        if entry.named_default.key == "federal_corporate_rate_fallback":
            entry.effective_value = Decimal("0.33")
            entry.user_overridden = True
            entry.override_reason = "Unicus override"
            break
    fake_er = _FakeEngineResult(named_defaults_used=manifest)
    rows = render_assumptions_rows(ti, engine_result=fake_er)
    corp = next(r for r in rows if r[1] == "Federal corporate tax rate fallback")
    assert corp[2] == "33.0%"
    assert corp[3] == "User-supplied"
    print("  PASS: EngineResult.named_defaults_used used verbatim when populated")


def test_empty_engine_result_falls_back_to_local_manifest():
    # When `named_defaults_used` is empty (the current orchestrator state),
    # the renderer must compute locally so outputs still render the full
    # catalog.
    ti = TaxInput(purchase_price=Decimal("1"))
    fake_er = _FakeEngineResult(named_defaults_used=[])
    rows_with_er = render_assumptions_rows(ti, engine_result=fake_er)
    rows_without_er = render_assumptions_rows(ti, engine_result=None)
    assert rows_with_er == rows_without_er, (
        "Empty named_defaults_used must fall back to local computation"
    )
    print("  PASS: empty named_defaults_used falls back to local manifest")


def test_none_engine_result_does_not_raise():
    # Callers may pass None (today's orchestrator doesn't have an EngineResult
    # yet when rendering the assumptions section for a planning memo). Must
    # render cleanly with just the TaxInput.
    ti = TaxInput(purchase_price=Decimal("1"))
    md = render_assumptions_markdown(ti, engine_result=None)
    assert "## Assumptions Used" in md
    assert len(md) > 100
    print("  PASS: engine_result=None renders without error")


# ---------------------------------------------------------------------------
# Purity
# ---------------------------------------------------------------------------

def test_renderer_does_not_mutate_taxinput():
    ti = TaxInput(
        purchase_price=Decimal("1"),
        federal_corporate_rate=Decimal("0.25"),
    )
    original_repr = repr(ti)
    _ = render_assumptions_markdown(ti)
    _ = render_assumptions_rows(ti)
    assert repr(ti) == original_repr
    print("  PASS: renderer does not mutate TaxInput")


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

def main():
    print("\n=== PACKAGE 16 — ASSUMPTIONS RENDERER TESTS ===\n")
    tests = [
        test_rows_output_covers_every_cataloged_default,
        test_markdown_output_contains_every_cataloged_default_label,
        test_pristine_taxinput_marks_rates_as_engine_default,
        test_user_supplied_rate_flips_source_label,
        test_structural_constants_always_render_as_regulatory_structural,
        test_group_order_rates_then_structural,
        test_markdown_structure_has_both_subsection_headers,
        test_rates_render_as_percentages_with_one_decimal,
        test_integer_period_years_not_promoted_to_scientific_notation,
        test_fractional_period_years_preserved,
        test_period_months_get_months_suffix,
        test_heading_level_controls_hash_count,
        test_heading_text_override_appears_in_output,
        test_heading_level_clamps_to_valid_range,
        test_runtime_flags_section_renders_niit_applicable_false,
        test_runtime_flags_section_renders_niit_applicable_true,
        test_markdown_includes_runtime_flags_subsection,
        test_runtime_flags_appear_after_structural_group,
        test_engine_result_manifest_used_verbatim_when_populated,
        test_empty_engine_result_falls_back_to_local_manifest,
        test_none_engine_result_does_not_raise,
        test_renderer_does_not_mutate_taxinput,
    ]
    passed = failed = 0
    for t in tests:
        try:
            t()
            passed += 1
        except AssertionError as e:
            print(f"  FAIL: {t.__name__}: {e}")
            failed += 1
        except Exception as e:
            print(f"  ERROR: {t.__name__}: {type(e).__name__}: {e}")
            failed += 1
    print(f"\n=== RESULTS: {passed} passed, {failed} failed out of {len(tests)} ===")
    if failed == 0:
        print("ALL PACKAGE 16 ASSUMPTIONS RENDERER TESTS PASSED ✅")
    return failed == 0


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
