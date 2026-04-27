"""
Tests for Package 17 assumption propagation end-to-end.

Covers the fake assumption producer (tests/utils/fake_assumption_producer.py)
paired with the shared assumptions renderer's applied_assumptions path.
These are integration tests rather than unit tests: the goal is to flush
rendering bugs before Unicus U-1 goes live in production.

Test matrix:

- Fake producer returns the expected five canonical patterns in both shapes
  (ManifestAssumption and AppliedAssumption).
- The renderer accepts both shapes and produces equivalent markdown output.
- Every canonical pattern surfaces correctly in the markdown table.
- Empty and None lists are handled gracefully.
- Source labels and confidence values survive the rendering round-trip.
- Editable flag defaults to "Yes" for AppliedAssumption (no explicit field).
"""
import os
import sys
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.shared.models import TaxInput
from app.planning.models import AppliedAssumption, AssumptionSource
from app.planning.sufficiency_report import ManifestAssumption
from app.outputs.assumptions_renderer import (
    render_assumptions_markdown,
    render_assumptions_rows,
)
from tests.utils.fake_assumption_producer import (
    available_pattern_names,
    make_applied_assumption,
    make_applied_assumption_set,
    make_manifest_assumption,
    make_manifest_assumption_set,
)


# ---------------------------------------------------------------------------
# Producer returns the expected patterns
# ---------------------------------------------------------------------------

def test_available_pattern_names_covers_five_canonical_patterns():
    names = available_pattern_names()
    assert set(names) == {
        "extracted_high",
        "extracted_low",
        "defaulted",
        "inferred",
        "user_confirmed",
    }
    assert len(names) == 5
    print(f"  PASS: 5 canonical pattern names exposed")


def test_manifest_assumption_set_returns_five_entries():
    s = make_manifest_assumption_set()
    assert len(s) == 5
    assert all(isinstance(a, ManifestAssumption) for a in s)
    print("  PASS: manifest assumption set returns 5 ManifestAssumption entries")


def test_applied_assumption_set_returns_five_entries():
    s = make_applied_assumption_set()
    assert len(s) == 5
    assert all(isinstance(a, AppliedAssumption) for a in s)
    print("  PASS: applied assumption set returns 5 AppliedAssumption entries")


def test_individual_pattern_lookup_by_name():
    high = make_manifest_assumption("extracted_high")
    assert high.confidence == "high"
    assert high.source == "extraction"
    low = make_applied_assumption("extracted_low")
    assert low.confidence == Decimal("0.45")
    assert low.source == AssumptionSource.EXTRACTED
    print("  PASS: individual pattern lookup returns correct confidence + source")


def test_unknown_pattern_name_raises_helpful_error():
    try:
        make_manifest_assumption("nonexistent_pattern")
    except KeyError as exc:
        assert "Valid names" in str(exc)
        print("  PASS: unknown pattern name raises KeyError with helpful message")
        return
    raise AssertionError("Expected KeyError for unknown pattern name")


def test_user_confirmed_pattern_is_not_editable():
    # User-confirmed values are locked — they were confirmed by a senior
    # associate during intake; the renderer must not imply they can be
    # overridden without explicit re-confirmation.
    uc = make_manifest_assumption("user_confirmed")
    assert uc.editable is False
    print("  PASS: user_confirmed pattern is not editable")


def test_other_patterns_are_editable():
    for name in ("extracted_high", "extracted_low", "defaulted", "inferred"):
        a = make_manifest_assumption(name)
        assert a.editable is True, f"{name} should be editable by default"
    print("  PASS: non-user_confirmed patterns are editable")


# ---------------------------------------------------------------------------
# Renderer accepts both shapes
# ---------------------------------------------------------------------------

def test_markdown_renders_manifest_assumption_shape():
    ti = TaxInput(purchase_price=Decimal("1"))
    mset = make_manifest_assumption_set()
    md = render_assumptions_markdown(ti, applied_assumptions=mset)
    assert "**Applied assumptions**" in md
    assert "Target entity type" in md
    assert "s_corp" in md
    print("  PASS: markdown renders ManifestAssumption list")


def test_markdown_renders_applied_assumption_shape():
    ti = TaxInput(purchase_price=Decimal("1"))
    aset = make_applied_assumption_set()
    md = render_assumptions_markdown(ti, applied_assumptions=aset)
    assert "**Applied assumptions**" in md
    # AppliedAssumption uses field_name, label falls back to it
    assert "target_entity_type" in md
    # Source value comes through as .value of the enum
    assert "extracted" in md
    print("  PASS: markdown renders AppliedAssumption list")


def test_rows_renders_both_shapes_equivalently():
    ti = TaxInput(purchase_price=Decimal("1"))
    mset = make_manifest_assumption_set()
    aset = make_applied_assumption_set()

    m_rows = [r for r in render_assumptions_rows(ti, applied_assumptions=mset)
              if r[0] == "Applied assumptions"]
    a_rows = [r for r in render_assumptions_rows(ti, applied_assumptions=aset)
              if r[0] == "Applied assumptions"]

    assert len(m_rows) == len(a_rows) == 5
    # Order preserved across both shapes
    for (m, a) in zip(m_rows, a_rows):
        assert m[0] == a[0] == "Applied assumptions"
        # Values in column 3 should match (the assumed value)
        assert m[2] == a[2]
    print("  PASS: both shapes yield 5 equivalent rows in same order")


# ---------------------------------------------------------------------------
# Empty / None handling
# ---------------------------------------------------------------------------

def test_markdown_without_applied_assumptions_omits_section():
    ti = TaxInput(purchase_price=Decimal("1"))
    md = render_assumptions_markdown(ti)
    assert "**Applied assumptions**" not in md
    print("  PASS: section omitted when no applied_assumptions passed")


def test_markdown_with_empty_list_omits_section():
    ti = TaxInput(purchase_price=Decimal("1"))
    md = render_assumptions_markdown(ti, applied_assumptions=[])
    assert "**Applied assumptions**" not in md
    print("  PASS: section omitted when applied_assumptions is empty list")


def test_rows_without_applied_assumptions_have_no_applied_group():
    ti = TaxInput(purchase_price=Decimal("1"))
    rows = render_assumptions_rows(ti)
    assert not any(r[0] == "Applied assumptions" for r in rows)
    print("  PASS: row output has no Applied assumptions group when list is absent")


# ---------------------------------------------------------------------------
# Confidence rendering + source labels survive
# ---------------------------------------------------------------------------

def test_low_confidence_extraction_visible_in_markdown():
    ti = TaxInput(purchase_price=Decimal("1"))
    low = make_manifest_assumption("extracted_low")
    md = render_assumptions_markdown(ti, applied_assumptions=[low])
    assert "low" in md
    assert "Liabilities assumed" in md
    print("  PASS: low-confidence extraction label visible in markdown")


def test_decimal_confidence_from_applied_assumption_renders_as_string():
    ti = TaxInput(purchase_price=Decimal("1"))
    low = make_applied_assumption("extracted_low")  # confidence = Decimal("0.45")
    md = render_assumptions_markdown(ti, applied_assumptions=[low])
    assert "0.45" in md
    print("  PASS: Decimal confidence renders as string")


def test_non_editable_pattern_renders_as_No():
    ti = TaxInput(purchase_price=Decimal("1"))
    uc = make_manifest_assumption("user_confirmed")
    md = render_assumptions_markdown(ti, applied_assumptions=[uc])
    # Line format: | label | value | source | conf | editable |
    assert "| No |" in md
    print("  PASS: non-editable assumption renders editable=No")


def test_applied_assumption_defaults_to_editable_Yes_in_rendering():
    # AppliedAssumption has no `editable` attribute. The renderer must
    # treat it as editable=True by default.
    ti = TaxInput(purchase_price=Decimal("1"))
    a = make_applied_assumption("extracted_high")
    md = render_assumptions_markdown(ti, applied_assumptions=[a])
    # Must show "Yes" in the editable column
    assert "| Yes |" in md
    print("  PASS: AppliedAssumption renders editable=Yes by default")


# ---------------------------------------------------------------------------
# Section ordering
# ---------------------------------------------------------------------------

def test_applied_assumptions_renders_after_runtime_flags():
    # The full rendering order must be:
    # Tax rates → Structural → Run-time flags → Applied assumptions
    ti = TaxInput(purchase_price=Decimal("1"))
    md = render_assumptions_markdown(
        ti,
        applied_assumptions=make_manifest_assumption_set(),
    )
    runtime_pos = md.find("**Run-time flags**")
    applied_pos = md.find("**Applied assumptions**")
    assert runtime_pos < applied_pos
    print("  PASS: Applied assumptions section comes after Run-time flags")


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

def main():
    print("\n=== PACKAGE 17 — ASSUMPTION PROPAGATION TESTS ===\n")
    tests = [
        test_available_pattern_names_covers_five_canonical_patterns,
        test_manifest_assumption_set_returns_five_entries,
        test_applied_assumption_set_returns_five_entries,
        test_individual_pattern_lookup_by_name,
        test_unknown_pattern_name_raises_helpful_error,
        test_user_confirmed_pattern_is_not_editable,
        test_other_patterns_are_editable,
        test_markdown_renders_manifest_assumption_shape,
        test_markdown_renders_applied_assumption_shape,
        test_rows_renders_both_shapes_equivalently,
        test_markdown_without_applied_assumptions_omits_section,
        test_markdown_with_empty_list_omits_section,
        test_rows_without_applied_assumptions_have_no_applied_group,
        test_low_confidence_extraction_visible_in_markdown,
        test_decimal_confidence_from_applied_assumption_renders_as_string,
        test_non_editable_pattern_renders_as_No,
        test_applied_assumption_defaults_to_editable_Yes_in_rendering,
        test_applied_assumptions_renders_after_runtime_flags,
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
        print("ALL PACKAGE 17 ASSUMPTION PROPAGATION TESTS PASSED ✅")
    return failed == 0


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
