"""
Tests for Section 4.6 (Disregarded Entity) and Section 4.7 (Stock No Election).

RT-7, RT-8, RT-11 are release-gate numeric tests per spec v10.7 Section 15.
"""
import sys
import os
from decimal import Decimal

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.shared.enums import (
    TransactionForm, EntityType, ElectionType, RuleID,
)
from app.shared.models import TaxInput, AssetDetail, ShareholderDetail
from app.shared.decimal_utils import ZERO, truncate_2dp
from app.engine.section4.disregarded_entity import compute_disregarded_entity
from app.engine.section4.stock_no_election import compute_stock_no_election
from app.routing.engine import route


# ---------------------------------------------------------------------------
# RT-7: Rev. Rul. 99-5 Partial SMLLC
# ---------------------------------------------------------------------------

def test_rt7_partial_smllc():
    """
    RT-7: Rev. Rul. 99-5 partial SMLLC.
    Spec: 50% sale of DE: FMV $10M, basis $4M, price $5M
    Expected: Split basis: partnership inside basis = $7M

    Walkthrough:
      Sale fraction = 50%
      Buyer cost basis in sold slices = $5M (allocated per §1060)
      Seller retained carryover = 50% × $4M = $2M
      Partnership inside basis = $5M + $2M = $7M
    """
    ti = TaxInput(
        transaction_form=TransactionForm.SMLLC_INTEREST_SALE,
        target_entity_type=EntityType.LLC_DRE,
        buyer_entity_type=EntityType.INDIVIDUAL,
        percent_acquired=Decimal("50"),
        purchase_price=Decimal("5000000"),
        asset_classes=[
            # Single asset for simplicity — total FMV $10M, basis $4M
            AssetDetail(asset_class="V", description="Business assets",
                        fmv=Decimal("10000000"), tax_basis=Decimal("4000000")),
        ],
    )

    result = compute_disregarded_entity(ti)

    assert result.branch == "branch_b_partial"
    assert result.sale_fraction == Decimal("0.5")

    # Partnership inside basis = $7M
    expected_basis = Decimal("7000000")
    assert result.partnership_total_inside_basis == expected_basis, (
        f"RT-7: expected basis={expected_basis}, got {result.partnership_total_inside_basis}"
    )

    # Components
    assert result.total_buyer_cost_basis == Decimal("5000000")
    assert result.total_seller_carryover_basis == Decimal("2000000")

    # Seller gain = $5M - (50% × $4M) = $5M - $2M = $3M
    assert result.seller_total_gain == Decimal("3000000"), f"Gain: {result.seller_total_gain}"

    print(f"  RT-7 PASS: partnership basis=${result.partnership_total_inside_basis} "
          f"(buyer $5M + seller carryover $2M), seller gain=$3M")


# ---------------------------------------------------------------------------
# RT-11: Section 4.6 Partial SMLLC (40% sale)
# ---------------------------------------------------------------------------

def test_rt11_partial_smllc_40pct():
    """
    RT-11: Section 4.6 partial SMLLC canonical path.
    Spec: 40% sale of DE; FMV $30M; basis $6M; price $12M
    Expected: New partnership inside basis = $15.6M
              ($12M buyer cost + $3.6M seller carryover)

    Walkthrough:
      Sale fraction = 40%
      Buyer cost = $12M (price allocated per §1060)
      Seller retained = 60% × $6M = $3.6M
      Partnership basis = $12M + $3.6M = $15.6M
    """
    ti = TaxInput(
        transaction_form=TransactionForm.SMLLC_INTEREST_SALE,
        target_entity_type=EntityType.LLC_DRE,
        buyer_entity_type=EntityType.INDIVIDUAL,
        percent_acquired=Decimal("40"),
        purchase_price=Decimal("12000000"),
        asset_classes=[
            AssetDetail(asset_class="V", description="Business assets",
                        fmv=Decimal("30000000"), tax_basis=Decimal("6000000")),
        ],
    )

    result = compute_disregarded_entity(ti)

    assert result.branch == "branch_b_partial"

    # Partnership inside basis = $15.6M
    expected_basis = Decimal("15600000")
    assert truncate_2dp(result.partnership_total_inside_basis) == truncate_2dp(expected_basis), (
        f"RT-11: expected basis={expected_basis}, got {result.partnership_total_inside_basis}"
    )

    # Buyer cost = $12M, Seller carryover = 60% × $6M = $3.6M
    assert result.total_buyer_cost_basis == Decimal("12000000")
    assert result.total_seller_carryover_basis == Decimal("3600000")

    print(f"  RT-11 PASS: partnership basis=${truncate_2dp(result.partnership_total_inside_basis)} "
          f"(buyer $12M + seller carryover $3.6M)")


# ---------------------------------------------------------------------------
# RT-8: 100% Stock Sale, No Election, S Corp
# ---------------------------------------------------------------------------

def test_rt8_stock_no_election_s_corp():
    """
    RT-8: 100% stock sale, no election, S corp.
    Spec: Stock sale at $20M, basis $5M per shareholder
    Expected: Shareholder §1001 stock gain only (NOT §1366)

    Key assertion: gain is computed as pure stock gain under §1001,
    NOT as deemed-asset-sale pass-through under §1366.
    """
    ti = TaxInput(
        transaction_form=TransactionForm.STOCK_SALE,
        target_entity_type=EntityType.S_CORP,
        buyer_entity_type=EntityType.C_CORP,
        election_made=ElectionType.NONE,
        percent_acquired=Decimal("100"),
        purchase_price=Decimal("20000000"),
        shareholder_list=[
            ShareholderDetail(name="Shareholder A", pct=Decimal("50"), stock_basis=Decimal("5000000")),
            ShareholderDetail(name="Shareholder B", pct=Decimal("50"), stock_basis=Decimal("5000000")),
        ],
    )

    # Route — should get R-STOCK-NOELECT
    routing_result = route(ti)
    assert routing_result.rule_id == RuleID.R_STOCK_NOELECT

    # Compute
    result = compute_stock_no_election(ti)

    # No inside step-up
    assert result.inside_basis_unchanged is True

    # Each shareholder: gain = 50% × $20M - $5M = $10M - $5M = $5M
    assert len(result.shareholder_results) == 2
    for sh in result.shareholder_results:
        assert sh.gain_loss == Decimal("5000000"), f"{sh.name}: gain={sh.gain_loss}"
        assert sh.character == "capital_gain"

    # Total = $10M
    assert result.total_seller_gain == Decimal("10000000")

    # Buyer outside basis = $20M (no acq costs in this test)
    assert result.buyer_outside_basis == Decimal("20000000")

    print(f"  RT-8 PASS: {len(result.shareholder_results)} shareholders × $5M capital gain each, "
          f"total=$10M, NO §1366 pass-through")


# ---------------------------------------------------------------------------
# Additional tests
# ---------------------------------------------------------------------------

def test_de_full_sale():
    """100% SMLLC sale → Branch A (full asset sale)."""
    ti = TaxInput(
        transaction_form=TransactionForm.SMLLC_INTEREST_SALE,
        target_entity_type=EntityType.LLC_DRE,
        buyer_entity_type=EntityType.C_CORP,
        percent_acquired=Decimal("100"),
        purchase_price=Decimal("20000000"),
        transaction_costs_buyer=Decimal("500000"),
        liabilities_assumed=Decimal("5000000"),
        asset_classes=[
            AssetDetail(asset_class="V", description="Equipment",
                        fmv=Decimal("15000000"), tax_basis=Decimal("5000000")),
            AssetDetail(asset_class="VII", description="Goodwill",
                        fmv=ZERO, tax_basis=ZERO),
        ],
    )
    result = compute_disregarded_entity(ti)
    assert result.branch == "branch_a_full"
    # TC = $20M + $5M + $500K = $25.5M
    assert result.full_sale_allocation.total_consideration == Decimal("25500000")
    print(f"  PASS: 100% SMLLC → Branch A, TC=$25.5M")


def test_stock_no_election_382():
    """Stock sale with 100% acquisition → §382 warning."""
    ti = TaxInput(
        transaction_form=TransactionForm.STOCK_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.C_CORP,
        election_made=ElectionType.NONE,
        percent_acquired=Decimal("100"),
        purchase_price=Decimal("50000000"),
        shareholder_list=[
            ShareholderDetail(name="Seller", pct=Decimal("100"), stock_basis=Decimal("10000000")),
        ],
    )
    result = compute_stock_no_election(ti)
    assert result.section_382_applies is True
    assert any("382" in w for w in result.warnings)
    assert result.total_seller_gain == Decimal("40000000")
    print(f"  PASS: stock no election — §382 flagged, gain=$40M")


# ---------------------------------------------------------------------------
# Run all
# ---------------------------------------------------------------------------

def run_all():
    tests = [
        ("RT-7 (release gate)", test_rt7_partial_smllc),
        ("RT-11 (release gate)", test_rt11_partial_smllc_40pct),
        ("RT-8 (release gate)", test_rt8_stock_no_election_s_corp),
        ("DE full sale Branch A", test_de_full_sale),
        ("Stock no election §382", test_stock_no_election_382),
    ]

    passed = 0
    failed = 0
    print("\n=== PACKAGE 5: SECTION 4.6 + 4.7 TESTS ===\n")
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
        print("RELEASE GATE: RT-7 ✓ RT-8 ✓ RT-11 ✓")
    return failed == 0


if __name__ == "__main__":
    success = run_all()
    sys.exit(0 if success else 1)
