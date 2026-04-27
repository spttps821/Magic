"""
Release Check — Master Release Gate.

Runs ALL pre-release validation in sequence:
  1. Regression tests (RT-1 through RT-14 numeric + RT-15/RT-16 route-only)
  2. Spec-lint validation framework (24 checks)
  3. Integration tests (10 end-to-end scenarios)

Any failure blocks production release.

Usage:
  python scripts/release_check.py [--spec path/to/spec.md] [--verbose]
"""
import sys
import os
import subprocess
import time

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.join(SCRIPTS_DIR, "..")
DEFAULT_SPEC = os.path.join(PROJECT_ROOT, "ma-step-up-rules-spec-v10.7-production.md")


def run_command(label, cmd, cwd=None):
    """Run a subprocess and return (success, elapsed_seconds)."""
    print(f"\n{'─'*60}")
    print(f"▶ {label}")
    print(f"{'─'*60}")
    start = time.time()
    result = subprocess.run(
        cmd, cwd=cwd or PROJECT_ROOT,
        capture_output=False,  # stream output live
    )
    elapsed = time.time() - start
    success = result.returncode == 0
    status = "✅ PASSED" if success else "❌ FAILED"
    print(f"\n  {status} ({elapsed:.1f}s)")
    return success, elapsed


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Release Gate — All Checks")
    parser.add_argument("--spec", default=DEFAULT_SPEC, help="Path to spec markdown")
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args()

    print(f"\n{'='*60}")
    print(f"RELEASE CHECK — M&A Tax Basis Step-Up Engine")
    print(f"Spec: {os.path.basename(args.spec)}")
    print(f"{'='*60}")

    results = []
    total_start = time.time()

    # ---------------------------------------------------------------------------
    # Gate 1: Unit test suites (Packages 1-7, Build 3 Planning)
    # ---------------------------------------------------------------------------
    test_files = [
        ("Package 1: Routing", [sys.executable, os.path.join("tests", "test_routing.py")]),
        ("Package 2: Allocation + Direct Asset", [sys.executable, os.path.join("tests", "test_allocation_and_direct_asset.py")]),
        ("Package 3: §338(g)", [sys.executable, os.path.join("tests", "test_sec338g.py")]),
        ("Package 4: §1374 BIG Tax", [sys.executable, os.path.join("tests", "test_big_tax_1374.py")]),
        ("Package 5: §338(h)(10)", [sys.executable, os.path.join("tests", "test_sec338h10.py")]),
        ("Package 6: §336(e)", [sys.executable, os.path.join("tests", "test_sec336e.py")]),
        ("Package 6A: §1366(f)(2)", [sys.executable, os.path.join("tests", "test_passthrough_1366f2.py")]),
        ("Package 7A: DE + Stock No Election", [sys.executable, os.path.join("tests", "test_de_and_stock.py")]),
        ("Package 7B: Orchestrator + D&A + Seller Tax", [sys.executable, os.path.join("tests", "test_orchestrator.py")]),
        # Build 3 — Planning Mode
        ("Package 9: Planning Eligibility", [sys.executable, os.path.join("tests", "test_planning_eligibility.py")]),
        ("Package 10: Planning Consistency", [sys.executable, os.path.join("tests", "test_planning_consistency.py")]),
        ("Package 10: Planning Scenario Runner", [sys.executable, os.path.join("tests", "test_planning_scenario_runner.py")]),
        ("Package 11: Planning Outputs", [sys.executable, os.path.join("tests", "test_planning_outputs.py")]),
        # Build 3.5 — Sensitivity (Package 13)
        ("Package 13: Sensitivity Runner", [sys.executable, os.path.join("tests", "test_sensitivity_runner.py")]),
        ("Package 13: Sensitivity Outputs", [sys.executable, os.path.join("tests", "test_sensitivity_outputs.py")]),
        # Build 3.5 — Package 14 — Partnership §743(b) planning
        ("Package 14: §743(b) Compute (Stage 1)", [sys.executable, os.path.join("tests", "test_sec743b_adjustment.py")]),
        ("Package 14: Partnership Planning Eligibility", [sys.executable, os.path.join("tests", "test_partnership_planning_eligibility.py")]),
        ("Package 14: Partnership Planning Scenario Runner", [sys.executable, os.path.join("tests", "test_partnership_planning_scenario_runner.py")]),
        ("Package 14: Partnership Planning Memo", [sys.executable, os.path.join("tests", "test_partnership_planning_memo_builder.py")]),
        ("Package 14: Partnership Planning Workbook", [sys.executable, os.path.join("tests", "test_partnership_planning_workbook_builder.py")]),
        ("Package 14: Integration Hardening", [sys.executable, os.path.join("tests", "test_package14_integration.py")]),
        # Package 15 — Pre-run sufficiency layer
        ("Package 15: Sufficiency", [sys.executable, os.path.join("tests", "test_sufficiency.py")]),
        ("Package 15: Input Validation", [sys.executable, os.path.join("tests", "test_input_validation.py")]),
        # Package 16 — Named defaults surfacing in outputs
        ("Package 16: Assumptions Renderer", [sys.executable, os.path.join("tests", "test_assumptions_renderer.py")]),
        # Package 17 — Assumption propagation + decision trace
        ("Package 17: Decision Trace Renderer", [sys.executable, os.path.join("tests", "test_decision_trace_renderer.py")]),
        ("Package 17: Assumption Propagation", [sys.executable, os.path.join("tests", "test_assumption_propagation.py")]),
    ]

    unit_pass = 0
    unit_fail = 0
    for label, cmd in test_files:
        success, elapsed = run_command(label, cmd)
        results.append((label, success))
        if success:
            unit_pass += 1
        else:
            unit_fail += 1

    # ---------------------------------------------------------------------------
    # Gate 2: Spec-lint validation framework
    # ---------------------------------------------------------------------------
    spec_lint_cmd = [sys.executable, os.path.join("scripts", "run_spec_lint.py"), "--spec", args.spec]
    if args.verbose:
        spec_lint_cmd.append("--verbose")
    success, elapsed = run_command("Spec-Lint (24 checks)", spec_lint_cmd)
    results.append(("Spec-Lint", success))

    # ---------------------------------------------------------------------------
    # Gate 3: Integration tests
    # ---------------------------------------------------------------------------
    integration_cmd = [sys.executable, os.path.join("tests", "test_integration.py")]
    success, elapsed = run_command("Integration Tests (10 scenarios)", integration_cmd)
    results.append(("Integration Tests", success))

    # ---------------------------------------------------------------------------
    # Summary
    # ---------------------------------------------------------------------------
    total_elapsed = time.time() - total_start
    total_passed = sum(1 for _, s in results if s)
    total_failed = sum(1 for _, s in results if not s)

    print(f"\n{'='*60}")
    print(f"RELEASE CHECK SUMMARY")
    print(f"{'='*60}")
    for label, success in results:
        status = "✅" if success else "❌"
        print(f"  {status} {label}")

    print(f"\n  Total: {total_passed}/{len(results)} passed, {total_failed} failed")
    print(f"  Time: {total_elapsed:.1f}s")

    if total_failed == 0:
        print(f"\n  🚀 ALL RELEASE GATES PASSED — READY FOR PRODUCTION 🚀")
    else:
        print(f"\n  🚫 RELEASE BLOCKED — {total_failed} gate(s) failed")

    print(f"{'='*60}\n")
    return total_failed == 0


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
