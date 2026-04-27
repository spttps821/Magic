"""
Tests for §1060 residual allocation and Section 4.1 direct asset computation.

The §1060 allocator is tested independently (it's a shared dependency).
The direct asset computation tests the full pipeline: input → route → compute → output.
"""
import sys
import os
from decimal import Decimal

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.shared.enums import TransactionForm, EntityType, ElectionType, RuleID
from app.shared.models import TaxInput, AssetDetail
from app.shared.decimal_utils import ZERO, truncate_2dp
from app.engine.allocations.residual_1060 import allocate_residual
from app.engine.section4.direct_asset import compute_direct_asset
from app.routing.engine import route


# ---------------------------------------------------------------------------
# §1060 Allocation Tests
# ---------------------------------------------------------------------------

def test_1060_basic_allocation():
    """Basic §1060 waterfall: TC > total FMV, residual goes to Class VII."""
    assets = [
        AssetDetail(asset_class="I", description="Cash", fmv=Decimal("1000000"), tax_basis=Decimal("1000000")),
        AssetDetail(asset_class="III", description="Receivables", fmv=Decimal("3000000"), tax_basis=Decimal("2800000")),
        AssetDetail(asset_class="V", description="Equipment", fmv=Decimal("8000000"), tax_basis=Decimal("3000000")),
        AssetDetail(asset_class="VI", description="Customer lists", fmv=Decimal("2000000"), tax_basis=Decimal("0")),
        AssetDetail(asset_class="VII", description="Goodwill", fmv=Decimal("0"), tax_basis=Decimal("0")),
    ]
    total_fmv = sum(a.fmv for a in assets)  # $14M
    tc = Decimal("20000000")  # $20M — exceeds FMV by $6M

    result = allocate_residual(tc, assets)

    # Classes I-VI should get full FMV
    assert result.class_allocations[0].allocated_amount == Decimal("1000000")  # Class I
    assert result.class_allocations[2].allocated_amount == Decimal("3000000")  # Class III
    assert result.class_allocations[4].allocated_amount == Decimal("8000000")  # Class V
    assert result.class_allocations[5].allocated_amount == Decimal("2000000")  # Class VI

    # Class VII gets residual: $20M - $14M = $6M
    assert result.class_allocations[6].allocated_amount == Decimal("6000000")
    assert result.residual_to_goodwill == Decimal("6000000")
    assert result.is_bargain_purchase is False
    print("  PASS: §1060 basic allocation — residual $6M to goodwill")


def test_1060_bargain_purchase():
    """
    Bargain purchase: TC < total FMV.
    Spec Section 5: pro rata within the exhaustion class.
    """
    assets = [
        AssetDetail(asset_class="I", description="Cash", fmv=Decimal("1000000"), tax_basis=Decimal("1000000")),
        AssetDetail(asset_class="III", description="Receivables", fmv=Decimal("3000000"), tax_basis=Decimal("2800000")),
        AssetDetail(asset_class="IV", description="Inventory", fmv=Decimal("4000000"), tax_basis=Decimal("3000000")),
        AssetDetail(asset_class="V", description="Equipment", fmv=Decimal("10000000"), tax_basis=Decimal("5000000")),
        AssetDetail(asset_class="VI", description="Trademarks", fmv=Decimal("2000000"), tax_basis=Decimal("0")),
    ]
    tc = Decimal("15000000")  # $15M < $20M total FMV

    result = allocate_residual(tc, assets)

    # Classes I, III, IV get full FMV ($1M + $3M + $4M = $8M; $7M remains)
    assert result.class_allocations[0].allocated_amount == Decimal("1000000")  # Class I
    assert result.class_allocations[2].allocated_amount == Decimal("3000000")  # Class III
    assert result.class_allocations[3].allocated_amount == Decimal("4000000")  # Class IV

    # Class V: $7M allocated pro rata to $10M FMV → 70% of each asset
    assert result.class_allocations[4].allocated_amount == Decimal("7000000")
    assert result.class_allocations[4].is_pro_rata is True

    # Class VI: $0 (exhausted)
    assert result.class_allocations[5].allocated_amount == ZERO

    # Class VII: $0
    assert result.class_allocations[6].allocated_amount == ZERO
    assert result.residual_to_goodwill == ZERO

    assert result.is_bargain_purchase is True
    print("  PASS: §1060 bargain purchase — pro rata at Class V, zero goodwill")


def test_1060_exact_fmv():
    """TC exactly equals total FMV — no residual, no bargain."""
    assets = [
        AssetDetail(asset_class="V", description="Equipment", fmv=Decimal("5000000"), tax_basis=Decimal("2000000")),
        AssetDetail(asset_class="VI", description="IP", fmv=Decimal("3000000"), tax_basis=Decimal("500000")),
    ]
    tc = Decimal("8000000")

    result = allocate_residual(tc, assets)

    assert result.class_allocations[4].allocated_amount == Decimal("5000000")  # Class V
    assert result.class_allocations[5].allocated_amount == Decimal("3000000")  # Class VI
    assert result.class_allocations[6].allocated_amount == ZERO  # Class VII
    assert result.is_bargain_purchase is False
    print("  PASS: §1060 exact FMV — zero goodwill, not bargain")


def test_1060_empty_classes():
    """Classes with no assets should allocate zero and pass through."""
    assets = [
        AssetDetail(asset_class="V", description="Equipment", fmv=Decimal("10000000"), tax_basis=Decimal("4000000")),
        AssetDetail(asset_class="VII", description="Goodwill", fmv=Decimal("0"), tax_basis=Decimal("0")),
    ]
    tc = Decimal("15000000")

    result = allocate_residual(tc, assets)

    # Classes I-IV and VI are empty, should be zero
    for i in range(4):
        assert result.class_allocations[i].allocated_amount == ZERO

    assert result.class_allocations[4].allocated_amount == Decimal("10000000")
    assert result.class_allocations[5].allocated_amount == ZERO  # Class VI empty
    assert result.class_allocations[6].allocated_amount == Decimal("5000000")  # Class VII residual
    print("  PASS: §1060 empty classes — skipped correctly, residual to VII")


# ---------------------------------------------------------------------------
# Direct Asset (Section 4.1) End-to-End Tests
# ---------------------------------------------------------------------------

def test_direct_asset_end_to_end():
    """
    Full pipeline: route → compute for a direct asset acquisition.
    $50M purchase, $10M liabilities, $500K buyer costs, $300K seller costs.
    Assets: Class V $30M (basis $10M), Class VI $5M (basis $0), Class VII residual.
    """
    ti = TaxInput(
        transaction_form=TransactionForm.ASSET_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.C_CORP,
        purchase_price=Decimal("50000000"),
        liabilities_assumed=Decimal("10000000"),
        transaction_costs_buyer=Decimal("500000"),
        transaction_costs_seller=Decimal("300000"),
        asset_classes=[
            AssetDetail(asset_class="V", description="Equipment", fmv=Decimal("30000000"), tax_basis=Decimal("10000000")),
            AssetDetail(asset_class="VI", description="Customer list", fmv=Decimal("5000000"), tax_basis=Decimal("0")),
            AssetDetail(asset_class="VII", description="Goodwill", fmv=Decimal("0"), tax_basis=Decimal("0")),
        ],
    )

    # Step 1: Route
    routing_result = route(ti)
    assert routing_result.rule_id == RuleID.R_1060_1

    # Step 2: Compute
    result = compute_direct_asset(ti)

    # TC = $50M + $10M + $500K = $60.5M
    expected_tc = Decimal("60500000")
    assert result.total_consideration == expected_tc, f"TC: expected {expected_tc}, got {result.total_consideration}"

    # Seller AR = $50M + $10M - $300K = $59.7M
    expected_ar = Decimal("59700000")
    assert result.seller_amount_realized == expected_ar, f"AR: expected {expected_ar}, got {result.seller_amount_realized}"

    # Allocation: Class V = $30M, Class VI = $5M, Class VII = $60.5M - $35M = $25.5M
    class_v = result.allocation.class_allocations[4]
    class_vi = result.allocation.class_allocations[5]
    class_vii = result.allocation.class_allocations[6]

    assert class_v.allocated_amount == Decimal("30000000"), f"Class V: {class_v.allocated_amount}"
    assert class_vi.allocated_amount == Decimal("5000000"), f"Class VI: {class_vi.allocated_amount}"
    assert class_vii.allocated_amount == Decimal("25500000"), f"Class VII: {class_vii.allocated_amount}"

    # Seller gain: total should be positive
    assert result.seller_total_gain > ZERO

    print(f"  PASS: direct asset end-to-end — TC=$60.5M, AR=$59.7M, goodwill=$25.5M")


def test_direct_asset_no_liabilities():
    """Simple case: no liabilities, no costs, no CC."""
    ti = TaxInput(
        transaction_form=TransactionForm.ASSET_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.PARTNERSHIP,
        purchase_price=Decimal("10000000"),
        asset_classes=[
            AssetDetail(asset_class="V", description="Equipment", fmv=Decimal("8000000"), tax_basis=Decimal("3000000")),
            AssetDetail(asset_class="VII", description="Goodwill", fmv=Decimal("0"), tax_basis=Decimal("0")),
        ],
    )

    result = compute_direct_asset(ti)

    # TC = $10M (no liabilities, no costs)
    assert result.total_consideration == Decimal("10000000")

    # Class V = $8M, Class VII = $2M residual
    class_v = result.allocation.class_allocations[4]
    class_vii = result.allocation.class_allocations[6]
    assert class_v.allocated_amount == Decimal("8000000")
    assert class_vii.allocated_amount == Decimal("2000000")

    # Seller total gain = $10M - $3M = $7M
    assert result.seller_total_gain == Decimal("7000000"), f"Gain: {result.seller_total_gain}"

    print("  PASS: direct asset simple — TC=$10M, step-up=$7M, goodwill=$2M")


# ---------------------------------------------------------------------------
# Character Bucket Tests (CI-4)
# ---------------------------------------------------------------------------

def test_direct_asset_inventory_is_ordinary():
    """Inventory gains are 100% ordinary."""
    ti = TaxInput(
        transaction_form=TransactionForm.ASSET_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.C_CORP,
        purchase_price=Decimal("5000000"),
        asset_classes=[
            AssetDetail(asset_class="IV", description="Inventory",
                        fmv=Decimal("5000000"), tax_basis=Decimal("3000000")),
        ],
    )
    result = compute_direct_asset(ti)
    inv_result = result.seller_asset_results[0]
    assert inv_result.ordinary_component == Decimal("2000000"), f"Ordinary: {inv_result.ordinary_component}"
    assert inv_result.section_1231_component == ZERO
    assert inv_result.capital_component == ZERO
    assert "ordinary" in inv_result.character_summary
    print("  PASS: inventory gain → 100% ordinary")


def test_direct_asset_equipment_recapture_and_1231():
    """Equipment with depreciation: recapture portion is ordinary, remainder is §1231."""
    ti = TaxInput(
        transaction_form=TransactionForm.ASSET_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.C_CORP,
        purchase_price=Decimal("10000000"),
        asset_classes=[
            AssetDetail(asset_class="V", description="Equipment",
                        fmv=Decimal("10000000"), tax_basis=Decimal("4000000"),
                        depreciation_taken=Decimal("3000000")),
        ],
    )
    result = compute_direct_asset(ti)
    equip = result.seller_asset_results[0]
    # Gain = $10M - $4M = $6M
    # Recapture = min($3M depreciation, $6M gain) = $3M ordinary
    # §1231 remainder = $6M - $3M = $3M
    assert equip.gain_loss == Decimal("6000000")
    assert equip.ordinary_component == Decimal("3000000"), f"Ordinary: {equip.ordinary_component}"
    assert equip.section_1231_component == Decimal("3000000"), f"§1231: {equip.section_1231_component}"
    assert "ordinary" in equip.character_summary
    assert "section_1231" in equip.character_summary
    print("  PASS: equipment — $3M recapture ordinary + $3M §1231")


def test_direct_asset_goodwill_recapture_and_1231():
    """Goodwill (Class VII) with amortization: recapture + §1231."""
    ti = TaxInput(
        transaction_form=TransactionForm.ASSET_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.C_CORP,
        purchase_price=Decimal("8000000"),
        asset_classes=[
            AssetDetail(asset_class="VII", description="Goodwill",
                        fmv=Decimal("8000000"), tax_basis=Decimal("2000000"),
                        depreciation_taken=Decimal("1000000")),
        ],
    )
    result = compute_direct_asset(ti)
    gw = result.seller_asset_results[0]
    # Gain = $8M - $2M = $6M
    # Recapture = min($1M amortization, $6M) = $1M ordinary
    # §1231 = $6M - $1M = $5M
    assert gw.ordinary_component == Decimal("1000000")
    assert gw.section_1231_component == Decimal("5000000")
    print("  PASS: goodwill — $1M recapture ordinary + $5M §1231")


def test_direct_asset_loss_is_1231():
    """Loss on trade/business property → §1231 loss."""
    ti = TaxInput(
        transaction_form=TransactionForm.ASSET_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.C_CORP,
        purchase_price=Decimal("3000000"),
        asset_classes=[
            AssetDetail(asset_class="V", description="Equipment",
                        fmv=Decimal("3000000"), tax_basis=Decimal("5000000")),
        ],
    )
    result = compute_direct_asset(ti)
    equip = result.seller_asset_results[0]
    assert equip.gain_loss == Decimal("-2000000")
    assert equip.section_1231_component == Decimal("-2000000")
    assert equip.ordinary_component == ZERO
    print("  PASS: equipment loss → §1231 loss")


# ---------------------------------------------------------------------------
# Class I Shortfall Test (CI-5)
# ---------------------------------------------------------------------------

def test_1060_class_i_shortfall():
    """TC less than Class I assets → shortfall flagged."""
    assets = [
        AssetDetail(asset_class="I", description="Cash", fmv=Decimal("5000000"), tax_basis=Decimal("5000000")),
        AssetDetail(asset_class="V", description="Equipment", fmv=Decimal("3000000"), tax_basis=Decimal("1000000")),
    ]
    tc = Decimal("3000000")  # Less than Class I FMV of $5M

    result = allocate_residual(tc, assets)

    assert result.class_i_shortfall_ordinary_income == Decimal("2000000"), (
        f"Expected $2M shortfall, got {result.class_i_shortfall_ordinary_income}"
    )
    assert any("CLASS I SHORTFALL" in w for w in result.warnings)
    print("  PASS: Class I shortfall — $2M ordinary income flagged")


def test_1060_unrecognized_asset_class_warning():
    """Unrecognized asset class → warning emitted, asset skipped."""
    assets = [
        AssetDetail(asset_class="BAD", description="Unknown", fmv=Decimal("100"), tax_basis=ZERO),
        AssetDetail(asset_class="VII", description="Goodwill", fmv=ZERO, tax_basis=ZERO),
    ]
    result = allocate_residual(Decimal("1000"), assets)
    assert any("unrecognized class" in w.lower() for w in result.warnings)
    # All $1000 should go to Class VII since BAD was skipped
    assert result.residual_to_goodwill == Decimal("1000")
    print("  PASS: unrecognized asset class → warning, asset skipped")


# ---------------------------------------------------------------------------
# Run all
# ---------------------------------------------------------------------------

def run_all():
    tests = [
        ("§1060 basic allocation", test_1060_basic_allocation),
        ("§1060 bargain purchase", test_1060_bargain_purchase),
        ("§1060 exact FMV", test_1060_exact_fmv),
        ("§1060 empty classes", test_1060_empty_classes),
        ("§1060 Class I shortfall", test_1060_class_i_shortfall),
        ("§1060 unrecognized class", test_1060_unrecognized_asset_class_warning),
        ("Direct asset end-to-end", test_direct_asset_end_to_end),
        ("Direct asset simple", test_direct_asset_no_liabilities),
        ("Inventory is ordinary", test_direct_asset_inventory_is_ordinary),
        ("Equipment recapture + §1231", test_direct_asset_equipment_recapture_and_1231),
        ("Goodwill recapture + §1231", test_direct_asset_goodwill_recapture_and_1231),
        ("Equipment loss → §1231", test_direct_asset_loss_is_1231),
    ]

    passed = 0
    failed = 0
    print("\n=== PACKAGE 2: §1060 ALLOCATION + SECTION 4.1 TESTS ===\n")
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
    return failed == 0


if __name__ == "__main__":
    success = run_all()
    sys.exit(0 if success else 1)
