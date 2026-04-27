"""
Test for RT-12 — §1366(f)(2) tax-bucket test.

This is the final release-gate numeric test. It verifies that the engine
computes shareholder pass-through using character buckets, not a blended scalar.

Authority: §1366(f)(2); Reg. §1.338(h)(10)-1(d)(5)(i)
"""
import sys
import os
from decimal import Decimal

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.shared.decimal_utils import ZERO, truncate_2dp
from app.engine.section4.passthrough_1366f2 import compute_1366f2_passthrough


def test_rt12_1366f2_character_buckets():
    """
    RT-12: §1366(f)(2) tax-bucket test.
    Spec: per-shareholder gross items = $20.84M, BIG-tax loss = $0.84M
    Expected: Shareholder tax computed by character bucket, not blended scalar;
              net basis = $20M

    The test uses a 100% shareholder with gross deemed sale items broken into:
      Ordinary (recapture): $4M
      §1231: $12M
      Capital: $4.84M
      Total: $20.84M

    BIG tax = $0.84M → allocated proportionally:
      Ordinary loss: $0.84M × $4M/$20.84M
      §1231 loss: $0.84M × $12M/$20.84M
      Capital loss: $0.84M × $4.84M/$20.84M

    Key assertions:
      1. BIG tax loss is character-bucketed (not a single scalar)
      2. Each bucket is proportional to corresponding income bucket
      3. Net basis adjustment = $20.84M - $0.84M = $20M exactly
    """
    result = compute_1366f2_passthrough(
        gross_ordinary=Decimal("4000000"),
        gross_section_1231=Decimal("12000000"),
        gross_capital=Decimal("4840000"),
        big_tax=Decimal("840000"),
        shareholder_name="Test Shareholder",
        shareholder_pct=Decimal("100"),
        shareholder_basis=ZERO,
        liquidation_proceeds=Decimal("20000000"),
    )

    # Gross items = $20.84M
    expected_gross = Decimal("20840000")
    assert result.gross_income.total == expected_gross, (
        f"Gross total: {result.gross_income.total}, expected {expected_gross}"
    )

    # BIG tax loss = $0.84M
    expected_loss = Decimal("840000")
    assert result.big_tax_loss.total == expected_loss, (
        f"BIG loss total: {result.big_tax_loss.total}, expected {expected_loss}"
    )

    # KEY ASSERTION 1: BIG tax loss IS character-bucketed
    assert result.big_tax_loss.ordinary > ZERO, "Ordinary BIG tax loss must be > 0"
    assert result.big_tax_loss.section_1231 > ZERO, "§1231 BIG tax loss must be > 0"
    assert result.big_tax_loss.capital > ZERO, "Capital BIG tax loss must be > 0"

    # KEY ASSERTION 2: Proportionality check
    # Ordinary share of loss should equal ordinary share of income
    income_ord_pct = Decimal("4000000") / Decimal("20840000")
    loss_ord_pct = result.big_tax_loss.ordinary / result.big_tax_loss.total
    assert abs(income_ord_pct - loss_ord_pct) < Decimal("0.0001"), (
        f"Proportionality failed: income_ord={income_ord_pct}, loss_ord={loss_ord_pct}"
    )

    # KEY ASSERTION 3: Net basis = $20M
    expected_net = Decimal("20000000")
    assert result.net_basis_adjustment == expected_net, (
        f"RT-12: net basis={result.net_basis_adjustment}, expected {expected_net}"
    )

    # Verify adjusted basis = original + net
    assert result.adjusted_basis == expected_net  # original was ZERO

    # Verify the engine did NOT just subtract a scalar
    # (i.e., each bucket has its own loss amount, not loss/3 or a single deduction)
    assert result.big_tax_loss.ordinary != result.big_tax_loss.section_1231, (
        "Ordinary and §1231 loss buckets should differ (proportional, not equal)"
    )

    print(f"  RT-12 PASS: net basis=${result.net_basis_adjustment}")
    print(f"    Gross: ord=${truncate_2dp(result.gross_income.ordinary)}, "
          f"§1231=${truncate_2dp(result.gross_income.section_1231)}, "
          f"cap=${truncate_2dp(result.gross_income.capital)}")
    print(f"    Loss:  ord=${truncate_2dp(result.big_tax_loss.ordinary)}, "
          f"§1231=${truncate_2dp(result.big_tax_loss.section_1231)}, "
          f"cap=${truncate_2dp(result.big_tax_loss.capital)}")


def run_all():
    tests = [
        ("RT-12 (release gate)", test_rt12_1366f2_character_buckets),
    ]

    passed = 0
    failed = 0
    print("\n=== PACKAGE 6B: §1366(f)(2) CHARACTER BUCKET TEST ===\n")
    for name, test_fn in tests:
        try:
            test_fn()
            passed += 1
        except AssertionError as e:
            print(f"  FAIL: {name} — {e}")
            failed += 1
        except Exception as e:
            print(f"  ERROR: {name} — {type(e).__name__}: {e}")
            failed += 1

    print(f"\n=== RESULTS: {passed} passed, {failed} failed out of {len(tests)} ===")
    if failed == 0:
        print("RELEASE GATE: RT-12 ✓")
    return failed == 0


if __name__ == "__main__":
    success = run_all()
    sys.exit(0 if success else 1)
