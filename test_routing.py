"""
Tests for the Package 17 decision trace renderer.

Covers:
- Happy path: full EngineResult with routing populated renders all sections
- Defensive behavior: None engine_result, missing routing, missing subfields
- Markdown structure: heading level + text control, section ordering
- Rows shape: DecisionTraceRow groups in deterministic order
- Consistency issues rendering (planning path)
- Review-required reasons rendering
- Engine warnings rendering
- Computation skipped rendering
"""
import os
import sys
from dataclasses import dataclass, field
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.shared.decimal_utils import ZERO
from app.shared.enums import RuleID, StepUpResult
from app.shared.models import (
    AssetDetail,
    RoutingResult,
    ShareholderDetail,
    TaxInput,
)
from app.shared.enums import (
    ElectionType,
    EntityType,
    SellerType,
    TransactionForm,
)
from app.engine.orchestrator import run_engine
from app.outputs.decision_trace_renderer import (
    DecisionTraceRow,
    render_decision_trace_markdown,
    render_decision_trace_rows,
)


# ---------------------------------------------------------------------------
# Minimal test doubles
# ---------------------------------------------------------------------------

@dataclass
class _FakeConsistencyIssue:
    severity: str = "warn"
    rule_name: str = "test_rule"
    message: str = "test message"
    fields_involved: list = field(default_factory=list)


@dataclass
class _FakeEngineResultLike:
    """Duck-type stand-in for EngineResult when we need exact control."""

    routing: RoutingResult | None = None
    computed: bool = True
    computation_skipped_reason: str = ""
    warnings: list = field(default_factory=list)
    consistency_issues: list = field(default_factory=list)


def _build_real_engine_result():
    """Real engine run for integration tests; guarantees realistic shape."""

    ti = TaxInput(
        transaction_form=TransactionForm.STOCK_SALE,
        target_entity_type=EntityType.S_CORP,
        buyer_entity_type=EntityType.C_CORP,
        seller_type=SellerType.INDIVIDUAL,
        purchase_price=Decimal("50000000"),
        percent_acquired=Decimal("100"),
        liabilities_assumed=Decimal("2000000"),
        election_made=ElectionType.SEC_338H10,
        asset_classes=[
            AssetDetail(asset_class="V", fmv=Decimal("40000000"), tax_basis=Decimal("10000000"))
        ],
        shareholder_list=[
            ShareholderDetail(name="Holder", pct=Decimal("100"), stock_basis=Decimal("5000000"))
        ],
    )
    return run_engine(ti)


# ---------------------------------------------------------------------------
# Happy path — real engine result
# ---------------------------------------------------------------------------

def test_markdown_renders_real_engine_result_successfully():
    er = _build_real_engine_result()
    md = render_decision_trace_markdown(er)
    assert md.startswith("## How This Was Computed")
    assert "**Route selected**" in md
    assert "Rule ID" in md
    assert "Computation reference" in md
    print("  PASS: markdown renders real EngineResult cleanly")


def test_rows_returns_ordered_DecisionTraceRow_entries():
    er = _build_real_engine_result()
    rows = render_decision_trace_rows(er)
    assert all(isinstance(r, DecisionTraceRow) for r in rows)
    groups = [r.group for r in rows]
    assert "Route selected" in groups, "Route selection group must be present"
    # Rule ID must be the first row's label
    assert rows[0].label == "Rule ID"
    print("  PASS: rows are DecisionTraceRow instances in expected order")


# ---------------------------------------------------------------------------
# Defensive behavior
# ---------------------------------------------------------------------------

def test_none_engine_result_does_not_raise():
    md = render_decision_trace_markdown(None)
    assert "No engine result" in md
    rows = render_decision_trace_rows(None)
    assert rows == []
    print("  PASS: None engine_result handled cleanly")


def test_missing_routing_returns_short_note():
    er = _FakeEngineResultLike(routing=None)
    md = render_decision_trace_markdown(er)
    assert "did not produce a routing result" in md
    rows = render_decision_trace_rows(er)
    assert rows == []
    print("  PASS: missing routing returns fallback note")


def test_missing_routing_path_is_omitted_gracefully():
    routing = RoutingResult(
        rule_id=RuleID.R_1060_1,
        computation_ref="Section 4.1",
        routing_path=[],
    )
    er = _FakeEngineResultLike(routing=routing, computed=True)
    md = render_decision_trace_markdown(er)
    # Route-selected block must render
    assert "**Route selected**" in md
    # Routing path block should not render when list is empty
    assert "**Routing path**" not in md
    print("  PASS: empty routing_path section omitted, route-selected still renders")


def test_review_required_row_shows_no_on_clean_run():
    # Package 17 post-review fix: the Route selected table must explicitly
    # print "Review required | No" on clean runs, preserving parity with
    # the pre-Package-17 internal-memo Section 12 which always showed the
    # Review Required: True/False line. Without this row, the clean-run
    # output would imply "no info" rather than the definite "not flagged"
    # state.
    routing = RoutingResult(
        rule_id=RuleID.R_1060_1,
        computation_ref="Section 4.1",
        review_required=False,
    )
    er = _FakeEngineResultLike(routing=routing, computed=True)
    md = render_decision_trace_markdown(er)
    assert "| Review required | No |" in md
    print("  PASS: Review required: No row renders explicitly on clean run")


def test_review_required_row_shows_yes_when_flagged():
    routing = RoutingResult(
        rule_id=RuleID.R_338H10_1,
        computation_ref="Section 4.3",
        review_required=True,
        review_required_reasons=["seller not qualifying"],
    )
    er = _FakeEngineResultLike(routing=routing, computed=True)
    md = render_decision_trace_markdown(er)
    assert "| Review required | Yes |" in md
    print("  PASS: Review required: Yes row renders when flagged")


def test_planning_wrapper_does_not_emit_misleading_no_routing_fallback():
    # Package 17 post-review fix (High finding): before the fix, the
    # planning wrapper passed PlanningComparison into the generic decision
    # trace renderer, which returned the "did not produce a routing result"
    # fallback because PlanningComparison has no routing attribute. That
    # text implied a validation error occurred even on normal planning
    # runs. After the fix, the wrapper writes its own planning-specific
    # intro and never drives the generic renderer down that path.
    from app.outputs.planning_memo_builder import _render_decision_trace_for_planning

    # Minimal duck-typed PlanningComparison stand-in: has consistency_issues
    # but no routing attribute, matching the real shape.
    class _FakeComparison:
        scenarios = []
        consistency_issues = []

    lines = _render_decision_trace_for_planning(_FakeComparison())
    rendered = "\n".join(lines)
    # Must NOT contain the misleading generic fallback
    assert "did not produce a routing result" not in rendered
    assert "validation error surfaced before the router executed" not in rendered
    # Must contain the planning-specific intro
    assert "Each route was evaluated independently" in rendered
    assert "## How This Was Computed" in rendered
    print("  PASS: planning wrapper emits planning-specific intro, not misleading fallback")


# ---------------------------------------------------------------------------
# Heading control
# ---------------------------------------------------------------------------

def test_heading_level_controls_hashes():
    er = _build_real_engine_result()
    md_h2 = render_decision_trace_markdown(er, heading_level=2)
    md_h3 = render_decision_trace_markdown(er, heading_level=3)
    assert md_h2.startswith("## ")
    assert md_h3.startswith("### ")
    print("  PASS: heading_level controls hash count")


def test_heading_text_override_flows_through():
    er = _build_real_engine_result()
    md = render_decision_trace_markdown(er, heading_text="12. Audit Trail Summary")
    assert md.startswith("## 12. Audit Trail Summary")
    print("  PASS: heading_text override flows through")


def test_heading_level_clamps_to_markdown_range():
    er = _build_real_engine_result()
    md_low = render_decision_trace_markdown(er, heading_level=0)
    md_high = render_decision_trace_markdown(er, heading_level=99)
    assert md_low.startswith("# ")
    assert md_high.startswith("###### ")
    print("  PASS: heading_level clamped to 1-6")


# ---------------------------------------------------------------------------
# Specific section rendering
# ---------------------------------------------------------------------------

def test_review_required_reasons_render_with_warning_marker():
    routing = RoutingResult(
        rule_id=RuleID.R_338H10_1,
        computation_ref="Section 4.3",
        routing_path=["stock_sale", "338h10"],
        review_required=True,
        review_required_reasons=["Seller is not a US individual"],
    )
    er = _FakeEngineResultLike(routing=routing, computed=True)
    md = render_decision_trace_markdown(er)
    assert "⚠️ Review required" in md
    assert "Seller is not a US individual" in md
    print("  PASS: review-required reasons render with warning marker")


def test_computation_skipped_reason_renders_when_present():
    routing = RoutingResult(
        rule_id=RuleID.R_NONSTEPUP_1,
        computation_ref="N/A",
        routing_path=["no_step_up"],
    )
    er = _FakeEngineResultLike(
        routing=routing,
        computed=False,
        computation_skipped_reason="No computation module for rule R-NONSTEPUP-1",
    )
    md = render_decision_trace_markdown(er)
    assert "**Computation skipped**" in md
    assert "No computation module" in md
    print("  PASS: computation-skipped reason renders when present")


def test_warnings_render_when_populated():
    routing = RoutingResult(
        rule_id=RuleID.R_1060_1,
        computation_ref="Section 4.1",
        routing_path=["asset_sale"],
    )
    er = _FakeEngineResultLike(
        routing=routing,
        computed=True,
        warnings=["Asset class V has zero FMV"],
    )
    md = render_decision_trace_markdown(er)
    assert "**Engine warnings**" in md
    assert "Asset class V has zero FMV" in md
    print("  PASS: engine warnings rendered when populated")


def test_consistency_issues_render_with_severity_column():
    routing = RoutingResult(
        rule_id=RuleID.R_1060_1,
        computation_ref="Section 4.1",
    )
    er = _FakeEngineResultLike(
        routing=routing,
        computed=True,
        consistency_issues=[
            _FakeConsistencyIssue(
                severity="warn",
                rule_name="purchase_price_vs_basis_ratio",
                message="Purchase price is 10x aggregate basis — sanity check",
                fields_involved=["purchase_price", "target_aggregate_tax_basis"],
            ),
        ],
    )
    md = render_decision_trace_markdown(er)
    assert "**Consistency findings**" in md
    assert "purchase_price_vs_basis_ratio" in md
    assert "warn" in md
    print("  PASS: consistency issues render with severity column")


def test_consistency_issues_section_omitted_when_empty():
    er = _build_real_engine_result()
    md = render_decision_trace_markdown(er)
    assert "**Consistency findings**" not in md
    print("  PASS: consistency findings section omitted when no issues")


# ---------------------------------------------------------------------------
# Row-based rendering
# ---------------------------------------------------------------------------

def test_rows_include_warnings_as_separate_group():
    routing = RoutingResult(
        rule_id=RuleID.R_1060_1,
        computation_ref="Section 4.1",
    )
    er = _FakeEngineResultLike(
        routing=routing,
        computed=True,
        warnings=["W1", "W2"],
    )
    rows = render_decision_trace_rows(er)
    warning_rows = [r for r in rows if r.group == "Engine warnings"]
    assert len(warning_rows) == 2
    assert warning_rows[0].label == "Warning 1"
    assert warning_rows[0].value == "W1"
    print("  PASS: warnings rendered as numbered rows in Engine warnings group")


def test_rows_include_consistency_with_severity_bracket():
    routing = RoutingResult(
        rule_id=RuleID.R_1060_1,
        computation_ref="Section 4.1",
    )
    er = _FakeEngineResultLike(
        routing=routing,
        computed=True,
        consistency_issues=[
            _FakeConsistencyIssue(
                severity="error",
                rule_name="hypothetical_rule",
                message="Severe test finding",
            ),
        ],
    )
    rows = render_decision_trace_rows(er)
    cf = [r for r in rows if r.group == "Consistency findings"]
    assert len(cf) == 1
    assert cf[0].label.startswith("[error]")
    print("  PASS: consistency rows prefix label with [severity]")


# ---------------------------------------------------------------------------
# Purity
# ---------------------------------------------------------------------------

def test_renderer_does_not_mutate_engine_result():
    er = _build_real_engine_result()
    before = repr(er.routing)
    _ = render_decision_trace_markdown(er)
    _ = render_decision_trace_rows(er)
    after = repr(er.routing)
    assert before == after, "renderer must not mutate engine_result"
    print("  PASS: renderer does not mutate engine_result")


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

def main():
    print("\n=== PACKAGE 17 — DECISION TRACE RENDERER TESTS ===\n")
    tests = [
        test_markdown_renders_real_engine_result_successfully,
        test_rows_returns_ordered_DecisionTraceRow_entries,
        test_none_engine_result_does_not_raise,
        test_missing_routing_returns_short_note,
        test_missing_routing_path_is_omitted_gracefully,
        test_review_required_row_shows_no_on_clean_run,
        test_review_required_row_shows_yes_when_flagged,
        test_planning_wrapper_does_not_emit_misleading_no_routing_fallback,
        test_heading_level_controls_hashes,
        test_heading_text_override_flows_through,
        test_heading_level_clamps_to_markdown_range,
        test_review_required_reasons_render_with_warning_marker,
        test_computation_skipped_reason_renders_when_present,
        test_warnings_render_when_populated,
        test_consistency_issues_render_with_severity_column,
        test_consistency_issues_section_omitted_when_empty,
        test_rows_include_warnings_as_separate_group,
        test_rows_include_consistency_with_severity_bracket,
        test_renderer_does_not_mutate_engine_result,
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
        print("ALL PACKAGE 17 DECISION TRACE TESTS PASSED ✅")
    return failed == 0


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
