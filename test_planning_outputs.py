"""
Tests for Build 2 Deferred Computation Paths.

Covers:
  Section 4.8:  §331 Taxable Liquidation (R-331-LIQ)
  Section 4.9:  Partnership No §754 Election (R-PSHIP-NOELECT)
  Section 4.10: CTB Conversion (R-CTB-1)
  Section 4.5A: §751 Hot Asset Recharacterization
  Section 4.5B: Mandatory §743(d)
  Section 4.5C: §734(b) Adjustments on Distributions
  Section 4.5D: §732(d) Substitute Basis Adjustment
  Section 4.5E: Subsequent Transfer Rules
"""
import sys
import os
from decimal import Decimal
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.shared.enums import (
    TransactionForm, EntityType, ElectionType, SellerType, RuleID,
    PostAcquisitionAction,
)
from app.shared.models import TaxInput, AssetDetail, ShareholderDetail
from app.shared.decimal_utils import ZERO, truncate_2dp

from app.engine.section4.section331_liq import compute_331_liquidation
from app.engine.section4.partnership_no754 import compute_partnership_no_election
from app.engine.section4.ctb_conversion import compute_ctb_conversion
from app.engine.section4.sec751_hot_assets import compute_751_hot_assets
from app.engine.section4.mandatory_743d import compute_mandatory_743d
from app.engine.section4.section734b import compute_734b_adjustment
from app.engine.section4.section732d import compute_732d_adjustment
from app.engine.section4.subsequent_transfer import compute_subsequent_transfer


# ---------------------------------------------------------------------------
# Section 4.8: §331 Taxable Liquidation
# ---------------------------------------------------------------------------

def test_331_basic():
    """
    §331 basic: Non-corp buyer acquires C corp, target liquidates.
    Spec numeric example: $25M purchase, $8M basis, $18M FMV, $3M liabilities.
    Target gain: $10M, target tax: $2.1M.
    Buyer §331: ($18M - $3M - $2.1M) - $25M = -$12.1M loss.
    """
    ti = TaxInput(
        transaction_form=TransactionForm.STOCK_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.PARTNERSHIP,
        purchase_price=Decimal("25000000"),
        liabilities_assumed=Decimal("3000000"),
        federal_corporate_rate=Decimal("0.21"),
        federal_capital_gains_rate=Decimal("0.20"),
        asset_classes=[
            AssetDetail(asset_class="V", description="Assets",
                        fmv=Decimal("18000000"), tax_basis=Decimal("8000000")),
        ],
    )

    result = compute_331_liquidation(ti)

    # Target: $18M FMV - $8M basis = $10M gain
    assert result.target_total_gain == Decimal("10000000"), f"Target gain: {result.target_total_gain}"
    # Target tax: $10M × 21% = $2.1M
    assert result.target_tax == Decimal("2100000"), f"Target tax: {result.target_tax}"
    # Buyer received: $18M - $3M - $2.1M = $12.9M
    assert result.buyer_amount_received == Decimal("12900000"), f"Received: {result.buyer_amount_received}"
    # Buyer §331: $12.9M - $25M = -$12.1M (loss)
    assert result.buyer_gain_loss == Decimal("-12100000"), f"Buyer gain: {result.buyer_gain_loss}"
    # Buyer basis = FMV = $18M
    assert result.buyer_asset_basis_total == Decimal("18000000")
    # Double tax warnings
    assert any("DOUBLE TAX" in w for w in result.warnings)
    assert any("LOSS" in w for w in result.warnings)

    print(f"  PASS: §331 basic — target tax=${truncate_2dp(result.target_tax)}, "
          f"buyer loss=${truncate_2dp(result.buyer_gain_loss)}")


def test_331_positive_buyer_gain():
    """§331 where buyer actually has a gain (FMV >> purchase price)."""
    ti = TaxInput(
        transaction_form=TransactionForm.STOCK_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.INDIVIDUAL,
        purchase_price=Decimal("5000000"),
        liabilities_assumed=ZERO,
        federal_corporate_rate=Decimal("0.21"),
        federal_capital_gains_rate=Decimal("0.20"),
        asset_classes=[
            AssetDetail(asset_class="V", description="Equipment",
                        fmv=Decimal("10000000"), tax_basis=Decimal("3000000")),
        ],
    )
    result = compute_331_liquidation(ti)

    # Target gain: $7M, tax: $1.47M
    assert result.target_tax == Decimal("1470000")
    # Buyer received: $10M - $0 - $1.47M = $8.53M
    # Buyer gain: $8.53M - $5M = $3.53M
    assert result.buyer_gain_loss == Decimal("3530000")
    assert result.total_double_tax > result.target_tax  # Buyer gain adds tax

    print(f"  PASS: §331 buyer gain — double tax=${truncate_2dp(result.total_double_tax)}")


# ---------------------------------------------------------------------------
# Section 4.9: Partnership No §754
# ---------------------------------------------------------------------------

def test_pship_no754_basic():
    """Partnership purchase, no §754 election. No inside step-up."""
    ti = TaxInput(
        transaction_form=TransactionForm.PARTNERSHIP_INTEREST_SALE,
        target_entity_type=EntityType.PARTNERSHIP,
        buyer_entity_type=EntityType.INDIVIDUAL,
        percent_acquired=Decimal("50"),
        purchase_price=Decimal("10000000"),
        liabilities_assumed=Decimal("3000000"),
        transaction_costs_buyer=Decimal("100000"),
        partnership_inside_basis_share=Decimal("8000000"),
        shareholder_list=[
            ShareholderDetail(name="Selling Partner", pct=Decimal("50"), stock_basis=Decimal("6000000")),
        ],
        asset_classes=[
            AssetDetail(asset_class="IV", description="Inventory",
                        fmv=Decimal("5000000"), tax_basis=Decimal("3000000")),
            AssetDetail(asset_class="V", description="Equipment",
                        fmv=Decimal("15000000"), tax_basis=Decimal("10000000")),
            AssetDetail(asset_class="VII", description="Goodwill",
                        fmv=Decimal("10000000"), tax_basis=ZERO),
        ],
    )

    result = compute_partnership_no_election(ti)

    assert result.inside_basis_unchanged is True
    # Outside basis = $10M + $3M + $0.1M = $13.1M
    assert result.buyer_outside_basis == Decimal("13100000")
    # Seller AR = $10M + $3M = $13M
    assert result.seller_amount_realized == Decimal("13000000")
    # Seller gain = $13M - $6M = $7M
    assert result.seller_total_gain == Decimal("7000000")
    # Hot assets should produce some ordinary income
    assert result.hot_asset_ordinary_income > ZERO
    # Basis mismatch
    assert result.outside_inside_mismatch == Decimal("5100000")  # $13.1M - $8M
    # No mandatory §743(d) — built-in gain, not loss
    assert result.mandatory_adjustment_triggered is False

    print(f"  PASS: partnership no §754 — seller gain=${truncate_2dp(result.seller_total_gain)}, "
          f"hot asset ordinary=${truncate_2dp(result.hot_asset_ordinary_income)}")


def test_pship_no754_mandatory_trigger():
    """Partnership with substantial built-in LOSS triggers mandatory §743(d)."""
    ti = TaxInput(
        transaction_form=TransactionForm.PARTNERSHIP_INTEREST_SALE,
        target_entity_type=EntityType.PARTNERSHIP,
        buyer_entity_type=EntityType.INDIVIDUAL,
        percent_acquired=Decimal("100"),
        purchase_price=Decimal("5000000"),
        liabilities_assumed=ZERO,
        partnership_inside_basis_share=Decimal("8000000"),
        shareholder_list=[
            ShareholderDetail(name="Seller", pct=Decimal("100"), stock_basis=Decimal("8000000")),
        ],
        asset_classes=[
            # Basis >> FMV → built-in loss
            AssetDetail(asset_class="V", description="Depreciated equipment",
                        fmv=Decimal("3000000"), tax_basis=Decimal("6500000")),
            AssetDetail(asset_class="VII", description="Impaired goodwill",
                        fmv=Decimal("2000000"), tax_basis=Decimal("5000000")),
        ],
    )

    result = compute_partnership_no_election(ti)

    # Total basis = $11.5M, total FMV = $5M → built-in loss = $6.5M > $250K
    assert result.substantial_built_in_loss is True
    assert result.built_in_loss_amount == Decimal("6500000")
    assert result.mandatory_adjustment_triggered is True
    assert result.second_prong_not_evaluated is False, (
        "When test (a) triggers, second-prong question is resolved"
    )
    assert any("MANDATORY" in w for w in result.warnings)

    print(f"  PASS: partnership mandatory trigger — BIL=${truncate_2dp(result.built_in_loss_amount)}")


def test_pship_no754_hot_exceeds_total_gain():
    """Partnership no §754: hot asset ordinary > total gain due to non-hot losses."""
    ti = TaxInput(
        transaction_form=TransactionForm.PARTNERSHIP_INTEREST_SALE,
        target_entity_type=EntityType.PARTNERSHIP,
        buyer_entity_type=EntityType.INDIVIDUAL,
        percent_acquired=Decimal("100"),
        purchase_price=Decimal("6000000"),
        liabilities_assumed=ZERO,
        partnership_inside_basis_share=Decimal("6000000"),
        shareholder_list=[
            ShareholderDetail(name="Seller", pct=Decimal("100"), stock_basis=Decimal("0")),
        ],
        asset_classes=[
            AssetDetail(asset_class="IV", description="Inventory",
                        fmv=Decimal("10000000"), tax_basis=ZERO),  # $10M hot gain
            AssetDetail(asset_class="VII", description="Impaired goodwill",
                        fmv=Decimal("2000000"), tax_basis=Decimal("6000000")),  # $4M loss
        ],
    )

    result = compute_partnership_no_election(ti)

    # Hot ordinary = $10M (NOT capped at total gain of $6M)
    assert result.hot_asset_ordinary_income == Decimal("10000000"), (
        f"Hot ordinary should be $10M, got {result.hot_asset_ordinary_income}"
    )
    # Capital = $6M - $10M = -$4M
    assert result.capital_gain == Decimal("-4000000"), (
        f"Capital should be -$4M, got {result.capital_gain}"
    )

    print(f"  PASS: partnership no §754 hot > total — ordinary=${truncate_2dp(result.hot_asset_ordinary_income)}, "
          f"capital=${truncate_2dp(result.capital_gain)}")


def test_pship_no754_second_prong_not_evaluated():
    """Partnership no §754: when test (a) doesn't trigger, second_prong_not_evaluated=True
    and result includes REVIEW REQUIRED — the 'no mandatory adjustment' is provisional."""
    ti = TaxInput(
        transaction_form=TransactionForm.PARTNERSHIP_INTEREST_SALE,
        target_entity_type=EntityType.PARTNERSHIP,
        buyer_entity_type=EntityType.INDIVIDUAL,
        percent_acquired=Decimal("50"),
        purchase_price=Decimal("5000000"),
        liabilities_assumed=ZERO,
        partnership_inside_basis_share=Decimal("5000000"),
        shareholder_list=[
            ShareholderDetail(name="Seller", pct=Decimal("50"), stock_basis=Decimal("3000000")),
        ],
        asset_classes=[
            AssetDetail(asset_class="V", description="Equipment",
                        fmv=Decimal("10000000"), tax_basis=Decimal("10000000")),
        ],
    )

    result = compute_partnership_no_election(ti)

    # Test (a) didn't trigger (no built-in loss)
    assert result.mandatory_adjustment_triggered is False
    # But second prong was NOT evaluated — result is inconclusive
    assert result.second_prong_not_evaluated is True, (
        "When test (a) doesn't trigger, second_prong_not_evaluated must be True"
    )
    # Must contain REVIEW REQUIRED
    assert any("REVIEW REQUIRED" in w for w in result.warnings), (
        f"Must flag REVIEW REQUIRED when test (b) not evaluated. Warnings: {result.warnings}"
    )
    # Must contain second-prong limitation
    assert any("second-prong" in w for w in result.warnings)

    print(f"  PASS: partnership no §754 — second-prong not evaluated, review required")


# ---------------------------------------------------------------------------
# Section 4.10: CTB Conversion
# ---------------------------------------------------------------------------

def test_ctb_corp_to_dre_noncorp():
    """CTB: Corp → DRE, non-corp buyer. Deemed §331 liquidation."""
    ti = TaxInput(
        transaction_form=TransactionForm.STOCK_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.PARTNERSHIP,
        purchase_price=Decimal("25000000"),
        liabilities_assumed=Decimal("3000000"),
        target_aggregate_tax_basis=Decimal("8000000"),
        federal_corporate_rate=Decimal("0.21"),
        asset_classes=[
            AssetDetail(asset_class="V", description="Assets",
                        fmv=Decimal("18000000"), tax_basis=Decimal("8000000")),
        ],
    )

    result = compute_ctb_conversion(ti)

    assert result.conversion_path == "corp_to_dre_noncorp"
    assert result.step_up_achieved is True
    assert result.sec331_result is not None
    assert result.target_tax > ZERO
    assert any("§338 is NOT available" in w for w in result.warnings)

    print(f"  PASS: CTB corp→DRE (non-corp) — target tax=${truncate_2dp(result.target_tax)}")


def test_ctb_corp_to_dre_corp_buyer():
    """CTB: Corp → DRE, corporate buyer with 80%+. §332 carryover — NO step-up."""
    ti = TaxInput(
        transaction_form=TransactionForm.STOCK_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.C_CORP,
        percent_acquired=Decimal("100"),
        purchase_price=Decimal("25000000"),
        target_aggregate_tax_basis=Decimal("8000000"),
        asset_classes=[
            AssetDetail(asset_class="V", description="Assets",
                        fmv=Decimal("18000000"), tax_basis=Decimal("8000000")),
        ],
    )

    result = compute_ctb_conversion(ti)

    assert result.conversion_path == "corp_to_dre_corp"
    assert result.step_up_achieved is False
    assert result.carryover_basis is True
    assert result.carryover_basis_total == Decimal("8000000")
    assert result.total_tax == ZERO
    assert any("§332" in w for w in result.warnings)
    assert any("NO STEP-UP" in w or "no step-up" in w.lower() for w in result.warnings)

    print(f"  PASS: CTB corp→DRE (corp buyer) — carryover=${truncate_2dp(result.carryover_basis_total)}")


def test_ctb_dre_to_corp():
    """CTB: DRE → Corp. §351 contribution. Carryover basis."""
    ti = TaxInput(
        target_entity_type=EntityType.LLC_DRE,
        target_aggregate_tax_basis=Decimal("5000000"),
        asset_classes=[
            AssetDetail(asset_class="V", description="Assets",
                        fmv=Decimal("10000000"), tax_basis=Decimal("5000000")),
        ],
    )

    result = compute_ctb_conversion(ti)

    assert result.conversion_path == "dre_to_corp"
    assert result.sec351_applies is True
    assert result.step_up_achieved is False
    assert result.total_tax == ZERO

    print(f"  PASS: CTB DRE→Corp — §351, carryover")


def test_ctb_corp_buyer_below_80():
    """CTB: Corp → DRE, corporate buyer below 80%. §332 does NOT apply."""
    ti = TaxInput(
        transaction_form=TransactionForm.STOCK_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.C_CORP,
        percent_acquired=Decimal("50"),
        purchase_price=Decimal("15000000"),
        target_aggregate_tax_basis=Decimal("8000000"),
        asset_classes=[
            AssetDetail(asset_class="V", description="Assets",
                        fmv=Decimal("18000000"), tax_basis=Decimal("8000000")),
        ],
    )

    result = compute_ctb_conversion(ti)

    assert result.conversion_path == "corp_buyer_below_80", f"Got: {result.conversion_path}"
    assert result.step_up_achieved is False
    assert any("below 80%" in w for w in result.warnings)

    print(f"  PASS: CTB corp buyer below 80% — review required, §332 does not apply")


# ---------------------------------------------------------------------------
# Section 4.5A: §751 Hot Assets
# ---------------------------------------------------------------------------

def test_751_hot_assets_basic():
    """§751: partnership with inventory and depreciable property."""
    ti = TaxInput(
        percent_acquired=Decimal("40"),
        purchase_price=Decimal("8000000"),
        asset_classes=[
            AssetDetail(asset_class="IV", description="Inventory",
                        fmv=Decimal("6000000"), tax_basis=Decimal("3000000")),
            AssetDetail(asset_class="V", description="Equipment",
                        fmv=Decimal("10000000"), tax_basis=Decimal("5000000"),
                        depreciation_taken=Decimal("3000000")),
            AssetDetail(asset_class="VII", description="Goodwill",
                        fmv=Decimal("4000000"), tax_basis=ZERO),
        ],
    )

    result = compute_751_hot_assets(ti, seller_total_gain=Decimal("5000000"))

    # Inventory: $3M gain × 40% = $1.2M hot
    # Equipment recapture: min($3M dep, $5M gain) = $3M × 40% = $1.2M hot
    assert result.sellers_hot_asset_ordinary > ZERO
    assert result.sellers_capital_gain >= ZERO
    assert result.sellers_hot_asset_ordinary + result.sellers_capital_gain == Decimal("5000000")
    assert any("§751" in w for w in result.warnings)

    print(f"  PASS: §751 — ordinary=${truncate_2dp(result.sellers_hot_asset_ordinary)}, "
          f"capital=${truncate_2dp(result.sellers_capital_gain)}")


def test_751_substantially_appreciated_inventory():
    """§751: inventory FMV > 120% of basis → substantially appreciated."""
    ti = TaxInput(
        percent_acquired=Decimal("100"),
        asset_classes=[
            AssetDetail(asset_class="IV", description="Inventory",
                        fmv=Decimal("5000000"), tax_basis=Decimal("2000000")),  # 250% of basis
            AssetDetail(asset_class="VII", description="Goodwill",
                        fmv=Decimal("5000000"), tax_basis=ZERO),
        ],
    )

    result = compute_751_hot_assets(ti, seller_total_gain=Decimal("8000000"))

    assert result.inventory_substantially_appreciated is True
    assert result.inventory_fmv == Decimal("5000000")
    assert result.inventory_basis == Decimal("2000000")

    print(f"  PASS: §751 substantially appreciated inventory")


def test_751_hot_exceeds_total_gain():
    """§751: hot asset ordinary > total gain because non-hot has losses.
    Ordinary is NOT capped at total gain — §751 applies before §741."""
    ti = TaxInput(
        percent_acquired=Decimal("100"),
        asset_classes=[
            AssetDetail(asset_class="IV", description="Inventory",
                        fmv=Decimal("10000000"), tax_basis=ZERO),  # $10M hot gain
            AssetDetail(asset_class="VII", description="Impaired goodwill",
                        fmv=Decimal("2000000"), tax_basis=Decimal("6000000")),  # $4M loss (non-hot)
        ],
    )

    # Total gain = $6M, but hot = $10M, non-hot = -$4M
    result = compute_751_hot_assets(ti, seller_total_gain=Decimal("6000000"))

    assert result.sellers_hot_asset_ordinary == Decimal("10000000"), (
        f"Hot ordinary should be $10M (not capped), got {result.sellers_hot_asset_ordinary}"
    )
    assert result.sellers_capital_gain == Decimal("-4000000"), (
        f"Capital should be -$4M (loss), got {result.sellers_capital_gain}"
    )

    print(f"  PASS: §751 hot > total — ordinary=${truncate_2dp(result.sellers_hot_asset_ordinary)}, "
          f"capital=${truncate_2dp(result.sellers_capital_gain)}")


# ---------------------------------------------------------------------------
# Section 4.5B: Mandatory §743(d)
# ---------------------------------------------------------------------------

def test_mandatory_743d_triggered():
    """Built-in loss > $250K triggers mandatory adjustment."""
    ti = TaxInput(
        percent_acquired=Decimal("100"),
        purchase_price=Decimal("4000000"),
        liabilities_assumed=ZERO,
        partnership_inside_basis_share=Decimal("7000000"),
        asset_classes=[
            AssetDetail(asset_class="V", description="Equipment",
                        fmv=Decimal("2000000"), tax_basis=Decimal("5000000")),
            AssetDetail(asset_class="VII", description="Impaired goodwill",
                        fmv=Decimal("2000000"), tax_basis=Decimal("4000000")),
        ],
    )

    result = compute_mandatory_743d(ti)

    # Total basis $9M, FMV $4M → BIL = $5M > $250K
    assert result.mandatory_triggered is True
    assert result.test_a_triggered is True
    assert result.test_a_amount == Decimal("5000000")
    # When test (a) triggers, second-prong question is resolved
    assert result.second_prong_not_evaluated is False
    # §743(b) = outside ($4M) - inside share ($7M) = -$3M (step-DOWN)
    assert result.adjustment_743b == Decimal("-3000000")
    assert any("MANDATORY" in w for w in result.warnings)

    print(f"  PASS: mandatory §743(d) — adjustment=${truncate_2dp(result.adjustment_743b)}")


def test_mandatory_743d_not_triggered():
    """Built-in loss < $250K — no mandatory adjustment."""
    ti = TaxInput(
        percent_acquired=Decimal("100"),
        purchase_price=Decimal("9800000"),
        liabilities_assumed=ZERO,
        partnership_inside_basis_share=Decimal("10000000"),
        asset_classes=[
            AssetDetail(asset_class="V", description="Equipment",
                        fmv=Decimal("4900000"), tax_basis=Decimal("5000000")),
            AssetDetail(asset_class="VII", description="Goodwill",
                        fmv=Decimal("4900000"), tax_basis=Decimal("5000000")),
        ],
    )

    result = compute_mandatory_743d(ti)

    # BIL = $200K < $250K — test (a) not triggered
    assert result.mandatory_triggered is False
    assert result.test_a_amount == Decimal("200000")
    # But test (b) has NOT been meaningfully evaluated — result is provisional
    assert result.second_prong_not_evaluated is True, (
        "When test (a) doesn't trigger, second_prong_not_evaluated must be True"
    )
    assert any("REVIEW REQUIRED" in w for w in result.warnings), (
        f"Must flag REVIEW REQUIRED when test (b) not evaluated. Warnings: {result.warnings}"
    )

    print(f"  PASS: §743(d) not triggered — BIL=${truncate_2dp(result.test_a_amount)}, review required")


# ---------------------------------------------------------------------------
# Section 4.5C: §734(b) Adjustments
# ---------------------------------------------------------------------------

def test_734b_increase():
    """§734(b): distributee recognizes gain → increase remaining property basis."""
    ti = TaxInput()
    result = compute_734b_adjustment(
        ti,
        distributee_gain=Decimal("500000"),
        distributee_loss=ZERO,
        basis_to_partnership=Decimal("1000000"),
        basis_to_distributee=Decimal("800000"),
    )

    # Increase = gain ($500K) + excess basis ($200K) = $700K
    assert result.adjustment_type == "increase"
    assert result.adjustment_amount == Decimal("700000")

    print(f"  PASS: §734(b) increase — ${truncate_2dp(result.adjustment_amount)}")


def test_734b_decrease():
    """§734(b): distributee recognizes loss → decrease remaining property basis."""
    ti = TaxInput()
    result = compute_734b_adjustment(
        ti,
        distributee_gain=ZERO,
        distributee_loss=Decimal("300000"),
        basis_to_partnership=Decimal("500000"),
        basis_to_distributee=Decimal("700000"),
    )

    # Decrease = loss ($300K) + excess basis ($200K) = $500K
    assert result.adjustment_type == "decrease"
    assert result.adjustment_amount == Decimal("-500000")

    print(f"  PASS: §734(b) decrease — ${truncate_2dp(abs(result.adjustment_amount))}")


# ---------------------------------------------------------------------------
# Section 4.5D: §732(d) Substitute Basis
# ---------------------------------------------------------------------------

def test_732d_within_2_years():
    """§732(d): distribution within 2 years → elective adjustment."""
    ti = TaxInput(
        purchase_price=Decimal("5000000"),
        liabilities_assumed=Decimal("1000000"),
        partnership_inside_basis_share=Decimal("4000000"),
        transaction_date="2025-06-15",
        asset_classes=[
            AssetDetail(asset_class="V", description="Equipment",
                        fmv=Decimal("6000000"), tax_basis=Decimal("4000000")),
        ],
    )

    result = compute_732d_adjustment(
        ti,
        distribution_date=date(2026, 12, 1),
        distributed_property_basis=Decimal("4000000"),
    )

    # Hypothetical §743(b) = ($5M + $1M) - $4M = $2M
    assert result.hypothetical_743b_adjustment == Decimal("2000000")
    assert result.within_2_years is True
    assert result.is_elective is True
    # Basis after: $4M + $2M = $6M
    assert result.distributed_property_basis_after == Decimal("6000000")

    print(f"  PASS: §732(d) within 2yr — adjustment=${truncate_2dp(result.adjustment_applied)}")


def test_732d_beyond_2_years():
    """§732(d): distribution beyond 2 years → mandatory only in gross distortion."""
    ti = TaxInput(
        purchase_price=Decimal("5000000"),
        liabilities_assumed=Decimal("1000000"),
        partnership_inside_basis_share=Decimal("4000000"),
        transaction_date="2023-01-15",
        asset_classes=[
            AssetDetail(asset_class="V", description="Equipment",
                        fmv=Decimal("6000000"), tax_basis=Decimal("4000000")),
        ],
    )

    result = compute_732d_adjustment(
        ti,
        distribution_date=date(2026, 6, 1),
        distributed_property_basis=Decimal("4000000"),
    )

    assert result.within_2_years is False
    assert result.is_elective is False
    assert result.adjustment_applied == ZERO, (
        f"Beyond 2 years: adjustment should be zero without gross distortion, got {result.adjustment_applied}"
    )
    assert result.distributed_property_basis_after == Decimal("4000000"), (
        "Basis should be unchanged when adjustment is not applied"
    )
    assert any("MANDATORY only" in w for w in result.warnings)

    print(f"  PASS: §732(d) beyond 2yr — adjustment withheld, mandatory in gross distortion only")


# ---------------------------------------------------------------------------
# Section 4.5E: Subsequent Transfers
# ---------------------------------------------------------------------------

def test_subsequent_transfer_sale():
    """Subsequent sale: fresh §743(b), prior ignored."""
    ti = TaxInput(
        percent_acquired=Decimal("100"),
        purchase_price=Decimal("10000000"),
        liabilities_assumed=Decimal("2000000"),
        partnership_inside_basis_share=Decimal("8000000"),
        asset_classes=[
            AssetDetail(asset_class="V", fmv=Decimal("12000000"), tax_basis=Decimal("8000000")),
        ],
    )

    result = compute_subsequent_transfer(
        ti, transfer_type="sale", prior_743b_adjustment=Decimal("3000000"),
    )

    assert result.transfer_type == "sale"
    # Fresh: ($10M + $2M) - $8M = $4M
    assert result.new_743b_adjustment == Decimal("4000000")
    assert any("FRESH" in w for w in result.warnings)
    assert any("ignored" in w for w in result.warnings)

    print(f"  PASS: subsequent sale — fresh adj=${truncate_2dp(result.new_743b_adjustment)}")


def test_subsequent_transfer_gift():
    """Gift: donee inherits donor's §743(b)."""
    ti = TaxInput(asset_classes=[])

    result = compute_subsequent_transfer(
        ti, transfer_type="gift", prior_743b_adjustment=Decimal("2500000"),
    )

    assert result.transfer_type == "gift"
    assert result.donor_adjustment_carried == Decimal("2500000")

    print(f"  PASS: subsequent gift — inherited adj=${truncate_2dp(result.donor_adjustment_carried)}")


def test_subsequent_transfer_death():
    """Death: fresh §743(b) based on DOD FMV."""
    ti = TaxInput(
        partnership_inside_basis_share=Decimal("5000000"),
        asset_classes=[
            AssetDetail(asset_class="V", fmv=Decimal("8000000"), tax_basis=Decimal("5000000")),
        ],
    )

    result = compute_subsequent_transfer(
        ti, transfer_type="death", dod_fmv=Decimal("9000000"),
    )

    assert result.transfer_type == "death"
    # DOD FMV ($9M) - inside share ($5M) = $4M
    assert result.dod_743b_adjustment == Decimal("4000000")

    print(f"  PASS: subsequent death — fresh adj=${truncate_2dp(result.dod_743b_adjustment)}")


def test_subsequent_transfer_partial():
    """Partial transfer: proportional allocation."""
    ti = TaxInput(asset_classes=[])

    result = compute_subsequent_transfer(
        ti, transfer_type="partial",
        prior_743b_adjustment=Decimal("6000000"),
        transfer_fraction=Decimal("0.25"),
    )

    assert result.transfer_type == "partial"
    assert result.allocated_adjustment == Decimal("1500000")

    print(f"  PASS: subsequent partial — allocated=${truncate_2dp(result.allocated_adjustment)}")


# ---------------------------------------------------------------------------
# Run all
# ---------------------------------------------------------------------------

def run_all():
    tests = [
        # Section 4.8
        ("§331 basic (spec example)", test_331_basic),
        ("§331 buyer gain", test_331_positive_buyer_gain),
        # Section 4.9
        ("Partnership no §754", test_pship_no754_basic),
        ("Partnership mandatory trigger", test_pship_no754_mandatory_trigger),
        ("Partnership no §754 hot > total", test_pship_no754_hot_exceeds_total_gain),
        ("Partnership no §754 second-prong not evaluated", test_pship_no754_second_prong_not_evaluated),
        # Section 4.10
        ("CTB corp→DRE (non-corp)", test_ctb_corp_to_dre_noncorp),
        ("CTB corp→DRE (corp)", test_ctb_corp_to_dre_corp_buyer),
        ("CTB DRE→Corp", test_ctb_dre_to_corp),
        ("CTB corp buyer below 80%", test_ctb_corp_buyer_below_80),
        # Section 4.5A
        ("§751 hot assets basic", test_751_hot_assets_basic),
        ("§751 substantially appreciated", test_751_substantially_appreciated_inventory),
        ("§751 hot exceeds total gain", test_751_hot_exceeds_total_gain),
        # Section 4.5B
        ("§743(d) mandatory triggered", test_mandatory_743d_triggered),
        ("§743(d) not triggered", test_mandatory_743d_not_triggered),
        # Section 4.5C
        ("§734(b) increase", test_734b_increase),
        ("§734(b) decrease", test_734b_decrease),
        # Section 4.5D
        ("§732(d) within 2 years", test_732d_within_2_years),
        ("§732(d) beyond 2 years", test_732d_beyond_2_years),
        # Section 4.5E
        ("Subsequent transfer: sale", test_subsequent_transfer_sale),
        ("Subsequent transfer: gift", test_subsequent_transfer_gift),
        ("Subsequent transfer: death", test_subsequent_transfer_death),
        ("Subsequent transfer: partial", test_subsequent_transfer_partial),
    ]

    passed = 0
    failed = 0
    print("\n=== BUILD 2: DEFERRED COMPUTATION PATHS ===\n")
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
        print("ALL BUILD 2 TESTS PASSED ✅")
    return failed == 0


if __name__ == "__main__":
    success = run_all()
    sys.exit(0 if success else 1)
