"""
Tests for §1374 BIG Tax Computation — spec v10.7 Section 4.3 Step 7.

RT-2, RT-3, RT-4 are release-gate numeric tests.
"""
import sys
import os
from decimal import Decimal

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.shared.decimal_utils import ZERO, truncate_2dp
from app.engine.section4.big_tax_1374 import compute_1374_big_tax, final_net_rbig


# ---------------------------------------------------------------------------
# RT-2: §1374 Full Computation Chain
# ---------------------------------------------------------------------------

def test_rt2_1374_full_chain():
    """
    RT-2: §1374 full computation chain.
    Spec: Ord RBIG $8M, Cap RBIG $5M, Cap RBIL ($2M), Carryover $1M ord,
          TI=$9M, NUBIG=$20M, NOL=$2M, CL=$500K
    Expected: NRBIG = $6.5M; Tax = $1,365,000

    Walkthrough:
      PLA = ($8M + $5M) - $2M + $1M = $12M
      NRBIG = min($12M, $9M, $20M) = $9M (TI binds)
      Ratable factor = $9M / $12M = 0.75
      Ordinary share = ($8M + $1M) × 0.75 = $6.75M
      Capital share = ($5M - $2M) × 0.75 = $2.25M
      NOL used = min($2M, $9M) = $2M; factor = 7/9
      Ordinary after NOL = $6.75M × 7/9 = $5.25M
      Capital after NOL = $2.25M × 7/9 = $1.75M
      CL offset = min($500K, $1.75M) = $500K
      Capital after CL = $1.75M - $500K = $1.25M
      Final NRBIG = max(0, $5.25M + $1.25M) = $6.5M
      Tax = $6.5M × 0.21 = $1,365,000
    """
    result = compute_1374_big_tax(
        ordinary_rbig=Decimal("8000000"),
        capital_rbig=Decimal("5000000"),
        ordinary_rbil=ZERO,
        capital_rbil=Decimal("2000000"),
        prior_year_carryover_ordinary=Decimal("1000000"),
        prior_year_carryover_capital=ZERO,
        taxable_income_as_c_corp=Decimal("9000000"),
        nubig_at_election=Decimal("20000000"),
        cumulative_prior_nrbig=ZERO,
        c_corp_nol=Decimal("2000000"),
        c_corp_cl=Decimal("500000"),
        c_corp_credits=ZERO,
        tax_rate=Decimal("0.21"),
    )

    # NRBIG after all offsets = $6.5M
    expected_nrbig = Decimal("6500000")
    assert result.nrbig_after_all_offsets == expected_nrbig, (
        f"RT-2: expected NRBIG={expected_nrbig}, got {result.nrbig_after_all_offsets}"
    )

    # Tax = $1,365,000
    expected_tax = Decimal("1365000")
    assert result.big_tax == expected_tax, (
        f"RT-2: expected tax={expected_tax}, got {result.big_tax}"
    )

    # Verify intermediate values
    assert result.pre_limitation_amount == Decimal("12000000"), f"PLA={result.pre_limitation_amount}"
    assert result.nrbig == Decimal("9000000"), f"NRBIG pre-offset={result.nrbig}"
    assert result.binding_constraint == "taxable_income"
    assert result.nol_used == Decimal("2000000")
    assert result.cl_offset == Decimal("500000")

    # Verify carryover (TI binds, so carryover = PLA - TI = $3M)
    assert result.rbig_carryover == Decimal("3000000"), f"Carryover={result.rbig_carryover}"

    print(f"  RT-2 PASS: NRBIG=${result.nrbig_after_all_offsets}, Tax=${result.big_tax}, "
          f"carryover=${result.rbig_carryover}")


# ---------------------------------------------------------------------------
# RT-3: §1374 Netting Edge Case (Negative Ordinary)
# ---------------------------------------------------------------------------

def test_rt3_1374_negative_ordinary():
    """
    RT-3: §1374 netting edge case (negative ordinary).
    Spec: ORDINARY_AFTER_NOL = -$1M, CAPITAL_AFTER_CL = +$500K
    Expected: NRBIG = $0; Tax = $0

    The spec defines POST-OFFSET values. The exact test is on the final
    signed-netting step: max(0, -$1M + $500K) = max(0, -$500K) = $0.
    """
    # Exact spec fixture: test the final netting step directly
    result = final_net_rbig(Decimal("-1000000"), Decimal("500000"))
    assert result == ZERO, f"RT-3: expected 0, got {result}"

    print(f"  RT-3 PASS: final_net_rbig(-$1M, +$500K) = $0")


def test_rt3_full_chain_negative_pla():
    """RT-3 supplemental: full chain where gross RBIL > gross RBIG → PLA ≤ 0 → zero tax."""
    result = compute_1374_big_tax(
        ordinary_rbig=ZERO,
        capital_rbig=Decimal("500000"),
        ordinary_rbil=Decimal("1000000"),
        capital_rbil=ZERO,
        taxable_income_as_c_corp=Decimal("10000000"),
        nubig_at_election=Decimal("10000000"),
        c_corp_nol=ZERO,
        c_corp_cl=ZERO,
        tax_rate=Decimal("0.21"),
    )
    assert result.big_tax == ZERO
    print(f"  PASS: RT-3 supplemental — negative PLA → zero tax")


# ---------------------------------------------------------------------------
# RT-4: §1374 Mirror Netting (Negative Capital)
# ---------------------------------------------------------------------------

def test_rt4_1374_negative_capital():
    """
    RT-4: §1374 mirror netting (negative capital).
    Spec: Ordinary $10M, Capital RBIL ($6M), TI=$4M, NOL=0, CL=0
    Expected: NRBIG = $4M; Tax = $840K

    Walkthrough:
      PLA = $10M - $6M = $4M
      NRBIG = min($4M, $4M, large) = $4M (PLA = TI, both bind)
      Ratable factor = 1.0 (no reduction)
      Ordinary share = $10M, Capital share = -$6M
      No NOL, no CL
      Final NRBIG = max(0, $10M + (-$6M)) = $4M
      Tax = $4M × 0.21 = $840,000
    """
    result = compute_1374_big_tax(
        ordinary_rbig=Decimal("10000000"),
        capital_rbig=ZERO,
        ordinary_rbil=ZERO,
        capital_rbil=Decimal("6000000"),
        taxable_income_as_c_corp=Decimal("4000000"),
        nubig_at_election=Decimal("50000000"),  # not binding
        cumulative_prior_nrbig=ZERO,
        c_corp_nol=ZERO,
        c_corp_cl=ZERO,
        tax_rate=Decimal("0.21"),
    )

    # NRBIG after offsets = $4M
    expected_nrbig = Decimal("4000000")
    assert result.nrbig_after_all_offsets == expected_nrbig, (
        f"RT-4: expected NRBIG={expected_nrbig}, got {result.nrbig_after_all_offsets}"
    )

    # Tax = $840K
    expected_tax = Decimal("840000")
    assert result.big_tax == expected_tax, (
        f"RT-4: expected tax={expected_tax}, got {result.big_tax}"
    )

    # Verify character preservation
    assert result.ordinary_share == Decimal("10000000")
    assert result.capital_share == Decimal("-6000000")

    print(f"  RT-4 PASS: NRBIG=${result.nrbig_after_all_offsets}, Tax=${result.big_tax} "
          f"(negative capital offsets ordinary)")


# ---------------------------------------------------------------------------
# Additional §1374 tests
# ---------------------------------------------------------------------------

def test_1374_nubig_binding():
    """NUBIG is the binding constraint."""
    result = compute_1374_big_tax(
        ordinary_rbig=Decimal("15000000"),
        capital_rbig=ZERO,
        taxable_income_as_c_corp=Decimal("20000000"),
        nubig_at_election=Decimal("5000000"),
        cumulative_prior_nrbig=ZERO,
        tax_rate=Decimal("0.21"),
    )
    assert result.nrbig == Decimal("5000000")
    assert result.binding_constraint == "nubig"
    assert result.big_tax == Decimal("1050000")
    # No carryover when NUBIG binds
    assert result.rbig_carryover == ZERO
    print(f"  PASS: §1374 NUBIG binding — NRBIG=$5M, no carryover")


def test_1374_with_382():
    """§382 limits available NOL."""
    result = compute_1374_big_tax(
        ordinary_rbig=Decimal("10000000"),
        taxable_income_as_c_corp=Decimal("20000000"),
        nubig_at_election=Decimal("20000000"),
        c_corp_nol=Decimal("5000000"),
        section_382_applies=True,
        section_382_limitation=Decimal("800000"),
        section_382_nubig=Decimal("12000000"),
        tax_rate=Decimal("0.21"),
    )
    # §382 expanded limit = $800K + min($10M RBIG, $12M 382-NUBIG) = $800K + $10M = $10.8M
    # Available NOL = min($5M, $10.8M) = $5M
    assert result.section_382_applied is True
    assert result.available_nol == Decimal("5000000")
    assert result.nol_used == Decimal("5000000")
    # NRBIG after NOL = $10M - $5M = $5M
    assert result.nrbig_after_all_offsets == Decimal("5000000")
    assert result.big_tax == Decimal("1050000")
    print(f"  PASS: §1374 + §382 — expanded limit, NOL=$5M used, tax=$1.05M")


def test_1374_credit_offset():
    """§39 business credits reduce BIG tax."""
    result = compute_1374_big_tax(
        ordinary_rbig=Decimal("10000000"),
        taxable_income_as_c_corp=Decimal("20000000"),
        nubig_at_election=Decimal("20000000"),
        c_corp_credits=Decimal("500000"),
        tax_rate=Decimal("0.21"),
    )
    # Tentative tax = $10M × 0.21 = $2.1M
    # Credit offset = $500K
    # BIG tax = $2.1M - $500K = $1.6M
    assert result.tentative_big_tax == Decimal("2100000")
    assert result.credit_offset == Decimal("500000")
    assert result.big_tax == Decimal("1600000")
    print(f"  PASS: §1374 credit offset — tentative $2.1M, credit $500K, final $1.6M")


def test_1374_zero_big_tax():
    """No BIG tax when not in recognition period (no RBIG)."""
    result = compute_1374_big_tax(
        ordinary_rbig=ZERO,
        capital_rbig=ZERO,
        taxable_income_as_c_corp=Decimal("20000000"),
        nubig_at_election=Decimal("20000000"),
        tax_rate=Decimal("0.21"),
    )
    assert result.big_tax == ZERO
    assert result.nrbig_after_all_offsets == ZERO
    print("  PASS: §1374 no RBIG → zero tax")


# ---------------------------------------------------------------------------
# Run all
# ---------------------------------------------------------------------------

def run_all():
    tests = [
        ("RT-2 (release gate)", test_rt2_1374_full_chain),
        ("RT-3 (release gate)", test_rt3_1374_negative_ordinary),
        ("RT-3 full chain supplemental", test_rt3_full_chain_negative_pla),
        ("RT-4 (release gate)", test_rt4_1374_negative_capital),
        ("§1374 NUBIG binding", test_1374_nubig_binding),
        ("§1374 + §382", test_1374_with_382),
        ("§1374 credit offset", test_1374_credit_offset),
        ("§1374 zero BIG tax", test_1374_zero_big_tax),
    ]

    passed = 0
    failed = 0
    print("\n=== PACKAGE 4A: §1374 BIG TAX TESTS ===\n")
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
        print("RELEASE GATE: RT-2 ✓ RT-3 ✓ RT-4 ✓")
    return failed == 0


if __name__ == "__main__":
    success = run_all()
    sys.exit(0 if success else 1)
