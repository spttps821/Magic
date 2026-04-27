"""
Tests for the computation orchestrator, buyer D&A, and seller tax.

These prove the full end-to-end pipeline: input → route → compute → D&A → seller tax.
"""
import sys
import os
from decimal import Decimal

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.shared.enums import (
    TransactionForm, EntityType, SellerType, ElectionType, RuleID, StepUpResult,
)
from app.shared.models import TaxInput, AssetDetail, ShareholderDetail, RDSHolder
from app.shared.decimal_utils import ZERO, ONE, truncate_2dp
from app.engine.orchestrator import run_engine
from app.engine.buyer_recovery.depreciation import compute_buyer_da
from app.engine.allocations.residual_1060 import allocate_residual


# ---------------------------------------------------------------------------
# Orchestrator end-to-end
# ---------------------------------------------------------------------------

def test_orchestrator_direct_asset():
    """Full pipeline: direct asset sale → compute → D&A → seller tax."""
    ti = TaxInput(
        transaction_form=TransactionForm.ASSET_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.C_CORP,
        purchase_price=Decimal("50000000"),
        liabilities_assumed=Decimal("10000000"),
        transaction_costs_buyer=Decimal("500000"),
        transaction_costs_seller=Decimal("300000"),
        federal_corporate_rate=Decimal("0.21"),
        asset_classes=[
            AssetDetail(asset_class="V", description="Equipment",
                        fmv=Decimal("30000000"), tax_basis=Decimal("10000000"),
                        macrs_class="7_year", depreciation_taken=Decimal("5000000")),
            AssetDetail(asset_class="VI", description="Customer list",
                        fmv=Decimal("5000000"), tax_basis=ZERO),
            AssetDetail(asset_class="VII", description="Goodwill",
                        fmv=ZERO, tax_basis=ZERO),
        ],
    )

    result = run_engine(ti)

    assert result.computed is True
    assert result.routing.rule_id == RuleID.R_1060_1
    assert result.direct_asset is not None
    assert result.direct_asset.total_consideration > ZERO

    # Buyer D&A should be populated
    assert result.buyer_da is not None
    assert result.buyer_da.total_deductions > ZERO
    assert result.buyer_da.npv_tax_shield > ZERO
    assert len(result.buyer_da.asset_schedules) > 0

    # Seller tax should be populated
    assert result.seller_tax is not None
    assert result.seller_tax.total_seller_tax > ZERO

    print(f"  PASS: orchestrator direct asset — "
          f"D&A total=${truncate_2dp(result.buyer_da.total_deductions)}, "
          f"NPV shield=${truncate_2dp(result.buyer_da.npv_tax_shield)}, "
          f"seller tax=${truncate_2dp(result.seller_tax.total_seller_tax)}")


def test_orchestrator_stock_no_election():
    """Full pipeline: stock sale no election → compute → no D&A → seller tax."""
    ti = TaxInput(
        transaction_form=TransactionForm.STOCK_SALE,
        target_entity_type=EntityType.S_CORP,
        buyer_entity_type=EntityType.C_CORP,
        election_made=ElectionType.NONE,
        percent_acquired=Decimal("100"),
        purchase_price=Decimal("20000000"),
        shareholder_list=[
            ShareholderDetail(name="Seller", pct=Decimal("100"), stock_basis=Decimal("5000000")),
        ],
    )

    result = run_engine(ti)

    assert result.computed is True
    assert result.routing.rule_id == RuleID.R_STOCK_NOELECT
    assert result.stock_no_election is not None

    # No D&A for stock sale (no step-up)
    assert result.buyer_da is None

    # Seller tax: $15M capital gain
    assert result.seller_tax is not None
    assert result.seller_tax.total_seller_tax > ZERO

    print(f"  PASS: orchestrator stock no election — "
          f"no D&A (correct), seller tax=${truncate_2dp(result.seller_tax.total_seller_tax)}")


def test_orchestrator_route_only():
    """Route-only path (e.g., tiered partnership) → no computation."""
    ti = TaxInput(
        transaction_form=TransactionForm.PARTNERSHIP_INTEREST_SALE,
        target_entity_type=EntityType.PARTNERSHIP,
        buyer_entity_type=EntityType.INDIVIDUAL,
        section_754_election=True,
        target_holds_partnership_interest=True,
        lower_tier_section_754_election=True,
        purchase_price=Decimal("10000000"),
    )

    result = run_engine(ti)

    assert result.computed is False
    assert result.routing.review_required is True
    assert "route-and-flag" in result.computation_skipped_reason.lower() or "Route-and-flag" in result.computation_skipped_reason

    print(f"  PASS: orchestrator route-only — skipped computation, review_required")


# ---------------------------------------------------------------------------
# Buyer D&A specific tests
# ---------------------------------------------------------------------------

def test_buyer_da_bonus_depreciation():
    """Bonus-eligible equipment gets 100% Year 1 deduction."""
    assets = [
        AssetDetail(asset_class="V", description="Equipment",
                    fmv=Decimal("10000000"), tax_basis=Decimal("3000000"),
                    macrs_class="7_year"),
    ]
    allocation = allocate_residual(Decimal("10000000"), assets)
    ti = TaxInput(
        transaction_form=TransactionForm.ASSET_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.C_CORP,
        purchase_price=Decimal("10000000"),
        federal_corporate_rate=Decimal("0.21"),
    )

    da = compute_buyer_da(ti, allocation)

    equip = da.asset_schedules[0]
    assert equip.recovery_method == "bonus_100pct"
    assert equip.bonus_amount == Decimal("10000000")
    assert equip.annual_deductions[0] == Decimal("10000000")  # 100% Year 1
    assert equip.annual_deductions[1] == ZERO  # nothing after

    print(f"  PASS: buyer D&A bonus — $10M equipment = 100% Year 1")


def test_buyer_da_sec197_amortization():
    """§197 intangibles get 15-year straight-line."""
    assets = [
        AssetDetail(asset_class="VI", description="Customer list",
                    fmv=Decimal("15000000"), tax_basis=ZERO),
    ]
    allocation = allocate_residual(Decimal("15000000"), assets)
    ti = TaxInput(
        transaction_form=TransactionForm.ASSET_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.C_CORP,
        purchase_price=Decimal("15000000"),
        federal_corporate_rate=Decimal("0.21"),
    )

    da = compute_buyer_da(ti, allocation)

    intangible = da.asset_schedules[0]
    assert intangible.recovery_method == "sl_197"
    assert intangible.recovery_period_years == 15
    assert "NOT eligible for bonus" in intangible.notes
    # Annual = $15M / 15 = $1M
    expected_annual = Decimal("1000000")
    assert intangible.annual_deductions[0] == expected_annual
    assert intangible.annual_deductions[14] == expected_annual  # Year 15

    print(f"  PASS: buyer D&A §197 — $15M / 15yr = $1M/yr")


def test_buyer_da_npv():
    """NPV of tax shield computation."""
    assets = [
        AssetDetail(asset_class="VII", description="Goodwill",
                    fmv=ZERO, tax_basis=ZERO),
    ]
    # $30M goodwill (residual)
    allocation = allocate_residual(Decimal("30000000"), assets)
    ti = TaxInput(
        transaction_form=TransactionForm.ASSET_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.C_CORP,
        purchase_price=Decimal("30000000"),
        federal_corporate_rate=Decimal("0.21"),
        discount_rate=Decimal("0.10"),
    )

    da = compute_buyer_da(ti, allocation, projection_years=15)

    # Goodwill: $30M / 15yr = $2M/yr × 21% = $420K tax shield/yr
    # NPV at 10% over 15 years ≈ $420K × 7.606 ≈ $3.195M
    assert da.npv_tax_shield > Decimal("3000000")
    assert da.npv_tax_shield < Decimal("3500000")

    print(f"  PASS: buyer D&A NPV — goodwill $30M, shield NPV=${truncate_2dp(da.npv_tax_shield)}")


def test_orchestrator_336e_buyer_da():
    """CI-1: §336(e) must populate buyer D&A from AGUB allocation."""
    ti = TaxInput(
        transaction_form=TransactionForm.STOCK_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.PARTNERSHIP,
        seller_type=SellerType.C_CORP,
        election_made=ElectionType.SEC_336E,
        percent_acquired=Decimal("100"),
        liabilities_assumed=Decimal("5000000"),
        transaction_costs_seller=ZERO,
        target_aggregate_tax_basis=Decimal("10000000"),
        federal_corporate_rate=Decimal("0.21"),
        recently_disposed_stock_holders=[
            RDSHolder(holder_id="A", pct_rds=Decimal("100"),
                      rds_cost_excl_acq_costs=Decimal("25000000"), rds_acq_costs=ZERO),
        ],
        nonrecently_disposed_stock_holders=[],
        asset_classes=[
            AssetDetail(asset_class="V", description="Equipment",
                        fmv=Decimal("20000000"), tax_basis=Decimal("8000000"), macrs_class="7_year"),
            AssetDetail(asset_class="VII", description="Goodwill", fmv=ZERO, tax_basis=ZERO),
        ],
    )
    result = run_engine(ti)
    assert result.routing.rule_id == RuleID.R_336E_1
    assert result.buyer_da is not None, "§336(e) must produce buyer D&A"
    assert result.buyer_da.total_deductions > ZERO
    print(f"  PASS: §336(e) → buyer D&A populated, total=${truncate_2dp(result.buyer_da.total_deductions)}")


def test_orchestrator_partial_smllc_buyer_da():
    """CI-2: Partial SMLLC must produce buyer D&A for sold fraction."""
    ti = TaxInput(
        transaction_form=TransactionForm.SMLLC_INTEREST_SALE,
        target_entity_type=EntityType.LLC_DRE,
        buyer_entity_type=EntityType.PARTNERSHIP,
        percent_acquired=Decimal("40"),
        purchase_price=Decimal("4000000"),
        liabilities_assumed=ZERO,
        federal_corporate_rate=Decimal("0.21"),
        asset_classes=[
            AssetDetail(asset_class="V", description="Equipment",
                        fmv=Decimal("10000000"), tax_basis=Decimal("5000000"), macrs_class="7_year"),
        ],
    )
    result = run_engine(ti)
    assert result.routing.rule_id == RuleID.R_DE_1
    assert result.disregarded_entity is not None
    assert result.disregarded_entity.branch == "branch_b_partial"
    assert result.buyer_da is not None, "Partial SMLLC must produce buyer D&A for sold slice"
    assert result.buyer_da.total_deductions > ZERO
    print(f"  PASS: partial SMLLC → buyer D&A populated, total=${truncate_2dp(result.buyer_da.total_deductions)}")


def test_buyer_da_197_mid_month_proration():
    """CI-3: §197 with Sept 15 date should prorate Year 1."""
    assets = [
        AssetDetail(asset_class="VII", description="Goodwill",
                    fmv=Decimal("15000000"), tax_basis=ZERO),
    ]
    allocation = allocate_residual(Decimal("15000000"), assets)
    ti = TaxInput(
        transaction_form=TransactionForm.ASSET_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.C_CORP,
        purchase_price=Decimal("15000000"),
        federal_corporate_rate=Decimal("0.21"),
        transaction_date="2026-09-15",
    )
    da = compute_buyer_da(ti, allocation)
    gw = [s for s in da.asset_schedules if s.description == "Goodwill"][0]

    annual = Decimal("15000000") / Decimal("15")  # $1M/yr
    # Sept placement: (12-9 + 0.5)/12 = 3.5/12 ≈ 0.2917
    assert gw.annual_deductions[0] < annual, (
        f"Year 1 should be prorated, got {gw.annual_deductions[0]} vs full {annual}"
    )
    assert gw.first_year_proration < Decimal("1")
    print(f"  PASS: §197 mid-month — Year 1=${truncate_2dp(gw.annual_deductions[0])}, "
          f"proration={gw.first_year_proration:.4f}")


def test_buyer_da_real_property_mid_month():
    """CI-3: 39-year real property with Nov 15 date should prorate Year 1."""
    assets = [
        AssetDetail(asset_class="V", description="Building",
                    fmv=Decimal("10000000"), tax_basis=Decimal("5000000"), macrs_class="39_year"),
    ]
    allocation = allocate_residual(Decimal("10000000"), assets)
    ti = TaxInput(
        transaction_form=TransactionForm.ASSET_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.C_CORP,
        purchase_price=Decimal("10000000"),
        federal_corporate_rate=Decimal("0.21"),
        transaction_date="2026-11-15",
    )
    da = compute_buyer_da(ti, allocation)
    bldg = [s for s in da.asset_schedules if s.description == "Building"][0]

    annual = Decimal("10000000") / Decimal("39")
    # Nov placement: (12-11 + 0.5)/12 = 1.5/12 = 0.125
    assert bldg.annual_deductions[0] < annual
    assert bldg.first_year_proration < Decimal("1")
    print(f"  PASS: 39-year mid-month — Year 1=${truncate_2dp(bldg.annual_deductions[0])}, "
          f"proration={bldg.first_year_proration:.4f}")


def test_seller_tax_338h10_full_chain():
    """CI-4: §338(h)(10) seller tax uses Batch A shareholder pass-throughs."""
    ti = TaxInput(
        transaction_form=TransactionForm.STOCK_SALE,
        target_entity_type=EntityType.S_CORP,
        buyer_entity_type=EntityType.C_CORP,
        seller_type=SellerType.S_CORP_SHAREHOLDERS,
        election_made=ElectionType.SEC_338H10,
        percent_acquired=Decimal("100"),
        purchase_price=Decimal("30000000"),
        liabilities_assumed=ZERO,
        target_aggregate_tax_basis=Decimal("10000000"),
        s_corp_built_in_gain=Decimal("20000000"),
        s_corp_recognition_period_remaining=True,
        s_corp_NUBIG_at_election=Decimal("20000000"),
        s_corp_taxable_income_as_C_corp=Decimal("50000000"),
        s_corp_all_shareholder_consent=True,
        federal_corporate_rate=Decimal("0.21"),
        federal_ordinary_rate=Decimal("0.37"),
        federal_capital_gains_rate=Decimal("0.20"),
        shareholder_list=[
            ShareholderDetail(name="Owner", pct=Decimal("100"), stock_basis=Decimal("5000000")),
        ],
        asset_classes=[
            AssetDetail(asset_class="V", description="Equipment",
                        fmv=Decimal("30000000"), tax_basis=Decimal("10000000"),
                        depreciation_taken=Decimal("5000000")),
        ],
    )
    result = run_engine(ti)
    st = result.seller_tax
    assert st.entity_tax > ZERO, "Should have BIG tax"
    assert st.shareholder_tax > ZERO, "Should have shareholder pass-through tax"
    assert len(st.tax_by_character) > 0, "Should have character detail"
    assert st.total_seller_tax > st.entity_tax, "Total should exceed entity-only"
    print(f"  PASS: §338(h)(10) seller tax — entity=${truncate_2dp(st.entity_tax)}, "
          f"sh=${truncate_2dp(st.shareholder_tax)}, total=${truncate_2dp(st.total_seller_tax)}")


def test_seller_tax_stock_no_election_corp_seller():
    """CI-6: Corporate seller should be taxed at corp rate, not LTCG rate."""
    ti = TaxInput(
        transaction_form=TransactionForm.STOCK_SALE,
        target_entity_type=EntityType.S_CORP,
        buyer_entity_type=EntityType.C_CORP,
        seller_type=SellerType.C_CORP,
        election_made=ElectionType.NONE,
        percent_acquired=Decimal("100"),
        purchase_price=Decimal("20000000"),
        federal_corporate_rate=Decimal("0.21"),
        federal_capital_gains_rate=Decimal("0.20"),
        shareholder_list=[
            ShareholderDetail(name="Parent Corp", pct=Decimal("100"), stock_basis=Decimal("5000000")),
        ],
    )
    result = run_engine(ti)
    st = result.seller_tax
    assert st.seller_type == "c_corp_stock_seller"
    expected_tax = Decimal("15000000") * Decimal("0.21")
    assert st.total_seller_tax == expected_tax, f"Corp seller should use 21%, got {st.total_seller_tax}"
    print(f"  PASS: stock no election corp seller — rate=21%, tax=${truncate_2dp(st.total_seller_tax)}")


def test_seller_tax_de_branch_a_character():
    """CI-5: DE Branch A seller tax should preserve character from direct_asset."""
    ti = TaxInput(
        transaction_form=TransactionForm.SMLLC_INTEREST_SALE,
        target_entity_type=EntityType.LLC_DRE,
        buyer_entity_type=EntityType.PARTNERSHIP,
        percent_acquired=Decimal("100"),
        purchase_price=Decimal("20000000"),
        liabilities_assumed=ZERO,
        federal_ordinary_rate=Decimal("0.37"),
        federal_capital_gains_rate=Decimal("0.20"),
        asset_classes=[
            AssetDetail(asset_class="V", description="Equipment",
                        fmv=Decimal("15000000"), tax_basis=Decimal("5000000"),
                        depreciation_taken=Decimal("3000000")),
            AssetDetail(asset_class="VII", description="Goodwill", fmv=ZERO, tax_basis=ZERO),
        ],
    )
    result = run_engine(ti)
    st = result.seller_tax
    assert st.seller_type == "passthrough_dre_owner"
    assert len(st.tax_by_character) >= 2, "Should have ordinary + §1231 character detail"
    ordinary_buckets = [b for b in st.tax_by_character if "ordinary" in b.character]
    assert any(b.amount > ZERO for b in ordinary_buckets), "Should have ordinary recapture"
    print(f"  PASS: DE Branch A seller tax — character preserved, "
          f"{len(st.tax_by_character)} buckets")


# ---------------------------------------------------------------------------
# Round 2 CI fixes
# ---------------------------------------------------------------------------

def test_seller_tax_de_corp_owner_uses_corp_rate():
    """CI-1 (R2): DRE owned by C corp must use 21% flat rate, not pass-through rates.
    A DRE is disregarded — the OWNER is the taxpayer. C corps don't get
    preferential capital gains rates."""
    ti = TaxInput(
        transaction_form=TransactionForm.SMLLC_INTEREST_SALE,
        target_entity_type=EntityType.LLC_DRE,
        buyer_entity_type=EntityType.PARTNERSHIP,
        seller_type=SellerType.C_CORP,
        percent_acquired=Decimal("100"),
        purchase_price=Decimal("20000000"),
        liabilities_assumed=ZERO,
        federal_corporate_rate=Decimal("0.21"),
        federal_ordinary_rate=Decimal("0.37"),
        federal_capital_gains_rate=Decimal("0.20"),
        asset_classes=[
            AssetDetail(asset_class="V", description="Equipment",
                        fmv=Decimal("15000000"), tax_basis=Decimal("5000000"),
                        depreciation_taken=Decimal("3000000")),
            AssetDetail(asset_class="VII", description="Goodwill", fmv=ZERO, tax_basis=ZERO),
        ],
    )
    result = run_engine(ti)
    st = result.seller_tax
    assert st.seller_type == "c_corp_dre_owner", f"Expected c_corp_dre_owner, got {st.seller_type}"
    # C corp: all character buckets taxed at 21%, not 37%/20%
    for bucket in st.tax_by_character:
        assert bucket.rate == Decimal("0.21"), (
            f"C corp DRE owner bucket '{bucket.character}' should use 21%, got {bucket.rate}"
        )
    # Compare: if we incorrectly used pass-through rates, tax would be higher
    # (37% on ordinary > 21%). Corp rate should produce LOWER total.
    expected_total = st.total_gain * Decimal("0.21")
    assert st.total_seller_tax == expected_total, (
        f"Expected flat 21% on all gain: {expected_total}, got {st.total_seller_tax}"
    )
    print(f"  PASS: DE C corp owner — flat 21% on all character buckets, "
          f"tax=${truncate_2dp(st.total_seller_tax)}")


def test_seller_tax_niit_uses_net_passthrough_not_gross():
    """CI-2 (R2): NIIT must use NET §1366(f)(2) passthrough amounts, not gross.
    BIG-tax loss reduces shareholder income; NIIT applies to NET investment income."""
    from app.engine.seller_tax.seller_cost import _tax_from_shareholder_passthroughs
    from app.engine.section4.passthrough_1366f2 import (
        ShareholderPassThrough, CharacterBucket,
    )

    # Construct a passthrough where BIG tax loss materially reduces net income
    pt = ShareholderPassThrough(
        name="Test SH",
        ownership_pct=Decimal("100"),
        gross_income=CharacterBucket(
            ordinary=Decimal("5000000"),
            section_1231=Decimal("3000000"),
            capital=Decimal("2000000"),
        ),
        big_tax_loss=CharacterBucket(
            ordinary=Decimal("1000000"),
            section_1231=Decimal("600000"),
            capital=Decimal("400000"),
        ),
        liquidation_gain=Decimal("1000000"),
    )

    niit_rate = Decimal("0.038")
    result = _tax_from_shareholder_passthroughs(
        [pt], Decimal("2000000"), Decimal("10000000"),
        Decimal("0.37"), Decimal("0.20"), True, niit_rate,
    )

    # Correct NIIT base: net §1231 ($2.4M) + net capital ($1.6M) + liq gain ($1M) = $5.0M
    # Wrong (gross) would be: $3M + $2M + $1M = $6.0M
    expected_niit = Decimal("5000000") * niit_rate  # $190,000
    wrong_niit = Decimal("6000000") * niit_rate     # $228,000

    assert result.niit_amount == expected_niit, (
        f"NIIT should be ${expected_niit} (net), got ${result.niit_amount}. "
        f"If ${wrong_niit}, still using gross."
    )
    print(f"  PASS: NIIT uses net passthrough — ${truncate_2dp(result.niit_amount)} "
          f"(gross would have been ${truncate_2dp(wrong_niit)})")


def test_buyer_da_mid_month_projected_total_matches_schedule():
    """CI-3 (R2): 39-year building — schedule extends to full life including stub.
    total_deductions = basis. year_totals/NPV capped at projection_years."""
    assets = [
        AssetDetail(asset_class="V", description="Building",
                    fmv=Decimal("10000000"), tax_basis=Decimal("5000000"), macrs_class="39_year"),
    ]
    allocation = allocate_residual(Decimal("10000000"), assets)
    ti = TaxInput(
        transaction_form=TransactionForm.ASSET_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.C_CORP,
        purchase_price=Decimal("10000000"),
        federal_corporate_rate=Decimal("0.21"),
        transaction_date="2026-06-15",
    )
    da = compute_buyer_da(ti, allocation, projection_years=15)
    bldg = [s for s in da.asset_schedules if s.description == "Building"][0]

    # Schedule must extend beyond 15 years to cover 39-year life + stub
    assert len(bldg.annual_deductions) > 15, (
        f"Schedule should extend to full life, got {len(bldg.annual_deductions)} entries"
    )
    # Full basis recovered in the schedule
    schedule_sum = sum(bldg.annual_deductions)
    assert schedule_sum == bldg.allocated_basis, (
        f"Schedule sum ({schedule_sum}) should equal basis ({bldg.allocated_basis})"
    )
    assert bldg.total_deductions == bldg.allocated_basis
    # year_totals only covers projection_years
    assert len(da.year_totals) == 15
    # NPV excludes deductions beyond Year 15
    assert any("NPV" in w or "excluded" in w for w in da.warnings), (
        f"Should warn that NPV excludes post-projection deductions. Warnings: {da.warnings}"
    )

    print(f"  PASS: 39-year building — {len(bldg.annual_deductions)}-year schedule, "
          f"full basis=${truncate_2dp(bldg.total_deductions)}, "
          f"year_totals capped at {len(da.year_totals)} years")


def test_buyer_da_mid_month_stub_not_lost():
    """CI-3 (R2): §197 with mid-month proration — stub year 16 is in the schedule."""
    assets = [
        AssetDetail(asset_class="VII", description="Goodwill",
                    fmv=Decimal("15000000"), tax_basis=ZERO),
    ]
    allocation = allocate_residual(Decimal("15000000"), assets)
    ti = TaxInput(
        transaction_form=TransactionForm.ASSET_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.C_CORP,
        purchase_price=Decimal("15000000"),
        federal_corporate_rate=Decimal("0.21"),
        transaction_date="2026-09-15",  # proration < 1 → stub in year 16
    )
    da = compute_buyer_da(ti, allocation, projection_years=15)
    gw = [s for s in da.asset_schedules if s.description == "Goodwill"][0]

    # With proration, Year 1 < full annual → stub exists in Year 16
    assert gw.first_year_proration < ONE
    assert len(gw.annual_deductions) >= 16, (
        f"Schedule should include stub year 16, got {len(gw.annual_deductions)} entries"
    )
    # Year 16 should contain the stub amount (≈ Year 1 shortfall)
    stub_amount = gw.annual_deductions[15]  # index 15 = Year 16
    assert stub_amount > ZERO, f"Year 16 stub should be > 0, got {stub_amount}"
    # Full basis recovered
    schedule_sum = sum(gw.annual_deductions)
    assert schedule_sum == gw.allocated_basis, (
        f"Schedule sum ({schedule_sum}) should equal basis ({gw.allocated_basis})"
    )
    # Stub ≈ Year 1 shortfall
    annual = gw.allocated_basis / Decimal("15")
    year_1_shortfall = annual * (ONE - gw.first_year_proration)
    assert abs(stub_amount - year_1_shortfall) < Decimal("1"), (
        f"Stub ({stub_amount}) should ≈ Year 1 shortfall ({year_1_shortfall})"
    )

    print(f"  PASS: §197 stub in schedule — Year 16=${truncate_2dp(stub_amount)}, "
          f"proration={gw.first_year_proration:.4f}, "
          f"schedule covers {len(gw.annual_deductions)} years")


# ---------------------------------------------------------------------------
# Run all
# ---------------------------------------------------------------------------

def run_all():
    tests = [
        ("Orchestrator: direct asset", test_orchestrator_direct_asset),
        ("Orchestrator: stock no election", test_orchestrator_stock_no_election),
        ("Orchestrator: route-only", test_orchestrator_route_only),
        ("Orchestrator: §336(e) buyer D&A", test_orchestrator_336e_buyer_da),
        ("Orchestrator: partial SMLLC buyer D&A", test_orchestrator_partial_smllc_buyer_da),
        ("Buyer D&A: bonus depreciation", test_buyer_da_bonus_depreciation),
        ("Buyer D&A: §197 amortization", test_buyer_da_sec197_amortization),
        ("Buyer D&A: §197 mid-month proration", test_buyer_da_197_mid_month_proration),
        ("Buyer D&A: real property mid-month", test_buyer_da_real_property_mid_month),
        ("Buyer D&A: NPV tax shield", test_buyer_da_npv),
        ("Seller tax: §338(h)(10) full chain", test_seller_tax_338h10_full_chain),
        ("Seller tax: stock no election corp seller", test_seller_tax_stock_no_election_corp_seller),
        ("Seller tax: DE Branch A character", test_seller_tax_de_branch_a_character),
        # Round 2 CI fixes
        ("CI-1 R2: DE C corp owner rate", test_seller_tax_de_corp_owner_uses_corp_rate),
        ("CI-2 R2: NIIT net not gross", test_seller_tax_niit_uses_net_passthrough_not_gross),
        ("CI-3 R2: D&A projected total", test_buyer_da_mid_month_projected_total_matches_schedule),
        ("CI-3 R2: D&A stub tracking", test_buyer_da_mid_month_stub_not_lost),
    ]

    passed = 0
    failed = 0
    print("\n=== PACKAGE 7: ORCHESTRATOR + BUYER D&A + SELLER TAX ===\n")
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
