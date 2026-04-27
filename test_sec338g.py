"""
Integration Tests — End-to-End Deal Scenarios.

These tests exercise the full pipeline (route → compute → D&A → seller tax)
with realistic deal facts that stress boundary conditions and cross-module
interactions. Each test simulates a deal that a practitioner would actually see.

Purpose:
  - Validate that modules work together, not just individually
  - Cross-check: does seller tax match what you'd compute from Section 4 intermediates?
  - Stress: mixed asset classes, mid-year closings, multi-shareholder, edge cases
  - Smoke test for Package 8: can output generators consume this EngineResult?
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


# ---------------------------------------------------------------------------
# Scenario 1: $500M PE Buyout — §338(h)(10), BIG Tax, Mixed Assets, Mid-Year
# ---------------------------------------------------------------------------

def test_scenario_1_pe_buyout_338h10():
    """
    PE fund acquires 100% of S Corp target for $500M, July 15 closing.
    §338(h)(10) election. Target was C corp that elected S 3 years ago.
    BIG tax applies. Multiple shareholders with different bases.
    Mixed assets: equipment (bonus-eligible), building (39-year), goodwill (§197).

    This is the most common PE deal pattern. Tests:
      - Full §338(h)(10) → §1374 chain
      - Multi-shareholder pass-through with different bases
      - Mixed D&A schedules (bonus + SL + §197)
      - Mid-year closing → first-year proration for real property + §197
      - Seller tax consuming Batch A shareholder pass-throughs
    """
    ti = TaxInput(
        transaction_form=TransactionForm.STOCK_SALE,
        target_entity_type=EntityType.S_CORP,
        buyer_entity_type=EntityType.C_CORP,
        seller_type=SellerType.S_CORP_SHAREHOLDERS,
        election_made=ElectionType.SEC_338H10,
        percent_acquired=Decimal("100"),
        purchase_price=Decimal("500000000"),
        liabilities_assumed=Decimal("50000000"),
        transaction_costs_buyer=Decimal("5000000"),
        transaction_costs_seller=Decimal("2000000"),
        transaction_date="2026-07-15",
        target_aggregate_tax_basis=Decimal("150000000"),
        s_corp_built_in_gain=Decimal("200000000"),
        s_corp_recognition_period_remaining=True,
        s_corp_NUBIG_at_election=Decimal("250000000"),
        s_corp_taxable_income_as_C_corp=Decimal("400000000"),
        s_corp_cumulative_prior_NRBIG=Decimal("50000000"),
        s_corp_all_shareholder_consent=True,
        federal_corporate_rate=Decimal("0.21"),
        federal_ordinary_rate=Decimal("0.37"),
        federal_capital_gains_rate=Decimal("0.20"),
        niit_applicable=True,
        niit_rate=Decimal("0.038"),
        discount_rate=Decimal("0.10"),
        shareholder_list=[
            ShareholderDetail(name="Founder A", pct=Decimal("60"), stock_basis=Decimal("30000000")),
            ShareholderDetail(name="Founder B", pct=Decimal("25"), stock_basis=Decimal("10000000")),
            ShareholderDetail(name="Early Investor", pct=Decimal("15"), stock_basis=Decimal("20000000")),
        ],
        asset_classes=[
            AssetDetail(asset_class="I", description="Cash", fmv=Decimal("10000000"), tax_basis=Decimal("10000000")),
            AssetDetail(asset_class="III", description="Receivables", fmv=Decimal("25000000"), tax_basis=Decimal("25000000")),
            AssetDetail(asset_class="IV", description="Inventory", fmv=Decimal("20000000"), tax_basis=Decimal("15000000")),
            AssetDetail(asset_class="V", description="Equipment", fmv=Decimal("100000000"), tax_basis=Decimal("40000000"),
                        macrs_class="7_year", depreciation_taken=Decimal("30000000")),
            AssetDetail(asset_class="V", description="Building", fmv=Decimal("80000000"), tax_basis=Decimal("50000000"),
                        macrs_class="39_year", depreciation_taken=Decimal("10000000")),
            AssetDetail(asset_class="VI", description="Customer relationships", fmv=Decimal("60000000"), tax_basis=ZERO),
            AssetDetail(asset_class="VII", description="Goodwill", fmv=ZERO, tax_basis=ZERO),
        ],
    )

    result = run_engine(ti)

    # Routing
    assert result.computed is True
    assert result.routing.rule_id == RuleID.R_338H10_1
    assert result.routing.step_up_result == StepUpResult.FULL_INSIDE

    # Section 4.3 computation
    assert result.sec338h10 is not None
    assert result.sec338h10.agub_result.agub > ZERO, "AGUB must be positive"
    assert result.sec338h10.big_tax_amount > ZERO, "BIG tax should apply (within recognition period)"
    assert result.sec338h10.deemed_sale_gain > ZERO
    assert len(result.sec338h10.shareholder_passthroughs) == 3, "Should have 3 shareholders"

    # D&A should cover mixed asset classes
    assert result.buyer_da is not None
    assert result.buyer_da.total_deductions > ZERO
    assert result.buyer_da.npv_tax_shield > ZERO
    methods = {s.recovery_method for s in result.buyer_da.asset_schedules}
    assert "bonus_100pct" in methods, "Equipment should get bonus"
    assert "sl_macrs" in methods, "Building should get SL MACRS"
    assert "sl_197" in methods, "Customer relationships should get §197"

    # Mid-year proration for real property and §197
    building_schedules = [s for s in result.buyer_da.asset_schedules if "Building" in s.description]
    if building_schedules:
        assert building_schedules[0].first_year_proration < ONE, "July closing → prorated Year 1"

    # Seller tax should have entity-level BIG tax + shareholder pass-through
    assert result.seller_tax is not None
    assert result.seller_tax.entity_tax > ZERO, "BIG tax at entity level"
    assert result.seller_tax.shareholder_tax > ZERO, "Shareholder pass-through tax"
    assert result.seller_tax.total_seller_tax > result.seller_tax.entity_tax, "Total > entity-only"
    assert len(result.seller_tax.tax_by_character) > 0, "Should have character detail"

    print(f"  PASS: $500M PE buyout §338(h)(10)")
    print(f"    AGUB=${truncate_2dp(result.sec338h10.agub_result.agub)}")
    print(f"    BIG tax=${truncate_2dp(result.sec338h10.big_tax_amount)}")
    print(f"    D&A total=${truncate_2dp(result.buyer_da.total_deductions)}, "
          f"NPV shield=${truncate_2dp(result.buyer_da.npv_tax_shield)}")
    print(f"    Seller: entity=${truncate_2dp(result.seller_tax.entity_tax)}, "
          f"SH=${truncate_2dp(result.seller_tax.shareholder_tax)}, "
          f"total=${truncate_2dp(result.seller_tax.total_seller_tax)}")


# ---------------------------------------------------------------------------
# Scenario 2: §336(e) C Corp — Basic Pipeline
# ---------------------------------------------------------------------------

def test_scenario_2_336e_ccorp():
    """
    Partnership buyer acquires 85% of C corp via §336(e).
    No NRDS holders in this scenario — tests the basic §336(e) → AGUB → D&A
    → C corp seller tax pipeline without GRE complexity.
    """
    ti = TaxInput(
        transaction_form=TransactionForm.STOCK_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.PARTNERSHIP,
        seller_type=SellerType.C_CORP,
        election_made=ElectionType.SEC_336E,
        percent_acquired=Decimal("85"),
        liabilities_assumed=Decimal("10000000"),
        transaction_costs_seller=Decimal("500000"),
        target_aggregate_tax_basis=Decimal("30000000"),
        federal_corporate_rate=Decimal("0.21"),
        transaction_date="2026-03-15",
        discount_rate=Decimal("0.10"),
        recently_disposed_stock_holders=[
            RDSHolder(holder_id="Buyer", pct_rds=Decimal("85"),
                      rds_cost_excl_acq_costs=Decimal("85000000"), rds_acq_costs=Decimal("2000000")),
        ],
        nonrecently_disposed_stock_holders=[],
        asset_classes=[
            AssetDetail(asset_class="V", description="Machinery", fmv=Decimal("40000000"),
                        tax_basis=Decimal("15000000"), macrs_class="7_year",
                        depreciation_taken=Decimal("10000000")),
            AssetDetail(asset_class="VI", description="Patents", fmv=Decimal("20000000"), tax_basis=ZERO),
            AssetDetail(asset_class="VII", description="Goodwill", fmv=ZERO, tax_basis=ZERO),
        ],
    )

    result = run_engine(ti)

    assert result.computed is True
    assert result.routing.rule_id == RuleID.R_336E_1
    assert result.sec336e is not None
    assert result.sec336e.agub > ZERO

    # D&A populated
    assert result.buyer_da is not None
    assert result.buyer_da.npv_tax_shield > ZERO

    # Seller tax for C corp
    assert result.seller_tax is not None
    assert result.seller_tax.total_seller_tax > ZERO

    print(f"  PASS: §336(e) C corp")
    print(f"    ADADP=${truncate_2dp(result.sec336e.adadp)}, AGUB=${truncate_2dp(result.sec336e.agub)}")
    print(f"    D&A NPV=${truncate_2dp(result.buyer_da.npv_tax_shield)}")
    print(f"    Seller tax=${truncate_2dp(result.seller_tax.total_seller_tax)}")


# ---------------------------------------------------------------------------
# Scenario 3: Direct Asset Sale — C Corp, Bargain Elements
# ---------------------------------------------------------------------------

def test_scenario_3_direct_asset_ccorp():
    """
    C corp sells assets directly for $75M. Mixed asset classes with
    recapture, §1231, and residual goodwill.

    Tests the basic §1060 allocation + character bucketing + C corp flat rate.
    """
    ti = TaxInput(
        transaction_form=TransactionForm.ASSET_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.C_CORP,
        seller_type=SellerType.C_CORP,
        purchase_price=Decimal("75000000"),
        liabilities_assumed=Decimal("15000000"),
        transaction_costs_buyer=Decimal("1500000"),
        transaction_costs_seller=Decimal("750000"),
        transaction_date="2026-10-01",
        federal_corporate_rate=Decimal("0.21"),
        discount_rate=Decimal("0.10"),
        asset_classes=[
            AssetDetail(asset_class="I", description="Cash", fmv=Decimal("5000000"), tax_basis=Decimal("5000000")),
            AssetDetail(asset_class="III", description="A/R", fmv=Decimal("8000000"), tax_basis=Decimal("8000000")),
            AssetDetail(asset_class="V", description="Vehicles", fmv=Decimal("12000000"),
                        tax_basis=Decimal("4000000"), macrs_class="5_year",
                        depreciation_taken=Decimal("6000000")),
            AssetDetail(asset_class="V", description="Office building", fmv=Decimal("25000000"),
                        tax_basis=Decimal("18000000"), macrs_class="39_year",
                        depreciation_taken=Decimal("7000000")),
            AssetDetail(asset_class="VI", description="Trade name", fmv=Decimal("10000000"), tax_basis=ZERO),
            AssetDetail(asset_class="VII", description="Goodwill", fmv=ZERO, tax_basis=ZERO),
        ],
    )

    result = run_engine(ti)

    assert result.computed is True
    assert result.routing.rule_id == RuleID.R_1060_1
    assert result.direct_asset is not None

    # TC = $75M + $15M + $1.5M = $91.5M
    expected_tc = Decimal("91500000")
    assert result.direct_asset.total_consideration == expected_tc, (
        f"TC={result.direct_asset.total_consideration}, expected {expected_tc}"
    )

    # D&A should have mixed methods
    assert result.buyer_da is not None
    methods = {s.recovery_method for s in result.buyer_da.asset_schedules}
    assert "bonus_100pct" in methods, "Vehicles get bonus"
    assert "sl_macrs" in methods, "Building gets SL"
    assert "sl_197" in methods, "Trade name gets §197"

    # Seller tax: C corp flat rate
    assert result.seller_tax is not None
    assert result.seller_tax.seller_type == "c_corp"
    assert result.seller_tax.total_seller_tax > ZERO

    print(f"  PASS: $75M direct asset sale C corp")
    print(f"    TC=${truncate_2dp(result.direct_asset.total_consideration)}")
    print(f"    D&A=${truncate_2dp(result.buyer_da.total_deductions)}, "
          f"NPV=${truncate_2dp(result.buyer_da.npv_tax_shield)}")
    print(f"    Seller tax=${truncate_2dp(result.seller_tax.total_seller_tax)} "
          f"(eff rate={truncate_2dp(result.seller_tax.effective_rate * 100)}%)")


# ---------------------------------------------------------------------------
# Scenario 4: Partial SMLLC — Split Basis with Mixed Assets
# ---------------------------------------------------------------------------

def test_scenario_4_partial_smllc_mixed_assets():
    """
    Buyer acquires 35% of SMLLC. DRE owned by individual.
    Mixed assets: equipment + building + intangibles.
    Tests split basis, §721 formation, and D&A on the buyer's sold-fraction allocation.
    """
    ti = TaxInput(
        transaction_form=TransactionForm.SMLLC_INTEREST_SALE,
        target_entity_type=EntityType.LLC_DRE,
        buyer_entity_type=EntityType.INDIVIDUAL,
        seller_type=SellerType.INDIVIDUAL,
        percent_acquired=Decimal("35"),
        purchase_price=Decimal("7000000"),
        liabilities_assumed=Decimal("2000000"),
        transaction_date="2026-05-15",
        federal_ordinary_rate=Decimal("0.37"),
        federal_capital_gains_rate=Decimal("0.20"),
        federal_corporate_rate=Decimal("0.21"),
        discount_rate=Decimal("0.10"),
        asset_classes=[
            AssetDetail(asset_class="V", description="Equipment", fmv=Decimal("8000000"),
                        tax_basis=Decimal("3000000"), macrs_class="7_year",
                        depreciation_taken=Decimal("2000000")),
            AssetDetail(asset_class="V", description="Building", fmv=Decimal("6000000"),
                        tax_basis=Decimal("4000000"), macrs_class="39_year"),
            AssetDetail(asset_class="VII", description="Goodwill", fmv=Decimal("6000000"),
                        tax_basis=ZERO),
        ],
    )

    result = run_engine(ti)

    assert result.computed is True
    assert result.routing.rule_id == RuleID.R_DE_1
    assert result.disregarded_entity is not None
    assert result.disregarded_entity.branch == "branch_b_partial"
    assert result.disregarded_entity.sale_fraction == Decimal("0.35")

    # Split basis = buyer cost + seller carryover
    pib = result.disregarded_entity.partnership_total_inside_basis
    assert pib > ZERO
    buyer_cost = result.disregarded_entity.total_buyer_cost_basis
    seller_carryover = result.disregarded_entity.total_seller_carryover_basis
    assert buyer_cost + seller_carryover == pib

    # Seller gain
    assert result.disregarded_entity.seller_total_gain > ZERO

    # D&A on sold fraction
    assert result.buyer_da is not None
    assert result.buyer_da.total_deductions > ZERO

    # Seller tax for pass-through DRE owner
    assert result.seller_tax is not None
    assert result.seller_tax.seller_type == "passthrough_dre_owner"

    print(f"  PASS: 35% SMLLC partial sale")
    print(f"    Partnership basis=${truncate_2dp(pib)} "
          f"(buyer ${truncate_2dp(buyer_cost)} + seller ${truncate_2dp(seller_carryover)})")
    print(f"    D&A=${truncate_2dp(result.buyer_da.total_deductions)}")
    print(f"    Seller tax=${truncate_2dp(result.seller_tax.total_seller_tax)}")


# ---------------------------------------------------------------------------
# Scenario 5: Stock No Election — C Corp Seller vs Individual Seller
# ---------------------------------------------------------------------------

def test_scenario_5_stock_no_election_rate_comparison():
    """
    Same deal, two seller types: C corp parent selling sub stock (21%)
    vs individual shareholders selling stock (20% LTCG + 3.8% NIIT).

    Tests that seller_cost correctly applies different rate regimes.
    """
    base_input = dict(
        transaction_form=TransactionForm.STOCK_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.C_CORP,
        election_made=ElectionType.NONE,
        percent_acquired=Decimal("100"),
        purchase_price=Decimal("50000000"),
        federal_corporate_rate=Decimal("0.21"),
        federal_capital_gains_rate=Decimal("0.20"),
        niit_rate=Decimal("0.038"),
    )

    # Case A: C corp seller
    ti_corp = TaxInput(
        **base_input,
        seller_type=SellerType.C_CORP,
        niit_applicable=False,
        shareholder_list=[
            ShareholderDetail(name="Parent Corp", pct=Decimal("100"), stock_basis=Decimal("15000000")),
        ],
    )
    result_corp = run_engine(ti_corp)
    assert result_corp.seller_tax.seller_type == "c_corp_stock_seller"
    corp_tax = result_corp.seller_tax.total_seller_tax

    # Case B: Individual seller with NIIT
    ti_indiv = TaxInput(
        **base_input,
        seller_type=SellerType.INDIVIDUAL,
        niit_applicable=True,
        shareholder_list=[
            ShareholderDetail(name="Individual Owner", pct=Decimal("100"), stock_basis=Decimal("15000000")),
        ],
    )
    result_indiv = run_engine(ti_indiv)
    assert result_indiv.seller_tax.seller_type == "shareholder_stock_seller"
    indiv_tax = result_indiv.seller_tax.total_seller_tax

    # Gain = $50M - $15M = $35M
    gain = Decimal("35000000")
    expected_corp = gain * Decimal("0.21")  # $7.35M
    expected_indiv_base = gain * Decimal("0.20")  # $7.0M
    expected_niit = gain * Decimal("0.038")  # $1.33M
    expected_indiv_total = expected_indiv_base + expected_niit  # $8.33M

    assert corp_tax == expected_corp, f"Corp: {corp_tax} vs {expected_corp}"
    assert indiv_tax == expected_indiv_total, f"Indiv: {indiv_tax} vs {expected_indiv_total}"

    # Individual pays more due to NIIT
    assert indiv_tax > corp_tax, "Individual + NIIT should exceed corp rate"

    print(f"  PASS: stock no election rate comparison")
    print(f"    Corp seller: ${truncate_2dp(corp_tax)} (21%)")
    print(f"    Individual seller: ${truncate_2dp(indiv_tax)} "
          f"(20% + 3.8% NIIT = {truncate_2dp((indiv_tax/gain)*100)}%)")


# ---------------------------------------------------------------------------
# Scenario 6: §338(g) — Double Tax, C Corp
# ---------------------------------------------------------------------------

def test_scenario_6_338g_double_tax():
    """
    C corp buyer acquires 100% of C corp target, §338(g) election.
    This produces DOUBLE TAX: target-level deemed sale tax + seller stock-level tax.
    Tests the §338(g) specific path where ADSP may differ from AGUB.
    """
    ti = TaxInput(
        transaction_form=TransactionForm.STOCK_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.C_CORP,
        seller_type=SellerType.INDIVIDUAL,
        election_made=ElectionType.SEC_338G,
        percent_acquired=Decimal("100"),
        purchase_price=Decimal("40000000"),
        liabilities_assumed=Decimal("5000000"),
        transaction_costs_buyer=Decimal("800000"),
        target_aggregate_tax_basis=Decimal("15000000"),
        federal_corporate_rate=Decimal("0.21"),
        federal_capital_gains_rate=Decimal("0.20"),
        transaction_date="2026-08-15",
        discount_rate=Decimal("0.10"),
        asset_classes=[
            AssetDetail(asset_class="V", description="Equipment", fmv=Decimal("20000000"),
                        tax_basis=Decimal("8000000"), macrs_class="7_year"),
            AssetDetail(asset_class="VI", description="IP portfolio", fmv=Decimal("10000000"), tax_basis=ZERO),
            AssetDetail(asset_class="VII", description="Goodwill", fmv=ZERO, tax_basis=ZERO),
        ],
    )

    result = run_engine(ti)

    assert result.computed is True
    assert result.routing.rule_id == RuleID.R_338G_1
    assert result.sec338g is not None
    assert result.sec338g.adsp_result.adsp > ZERO
    assert result.sec338g.target_level_tax > ZERO

    # D&A should be populated from AGUB allocation
    assert result.buyer_da is not None
    assert result.buyer_da.npv_tax_shield > ZERO

    # Seller tax: entity-level only (stock tax noted but needs seller basis)
    assert result.seller_tax is not None
    assert "DOUBLE TAX" in " ".join(result.seller_tax.warnings)

    print(f"  PASS: §338(g) double tax")
    print(f"    ADSP=${truncate_2dp(result.sec338g.adsp_result.adsp)}")
    print(f"    Target tax=${truncate_2dp(result.sec338g.target_level_tax)}")
    print(f"    D&A NPV=${truncate_2dp(result.buyer_da.npv_tax_shield)}")


# ---------------------------------------------------------------------------
# Scenario 7: Route-Only — Verify Graceful Handling
# ---------------------------------------------------------------------------

def test_scenario_7_route_only_graceful():
    """
    Tiered partnership and partnership merger — should route correctly and
    return review_required without crashing. No computation, no D&A, no seller tax.
    """
    # Tiered partnership
    ti_tiered = TaxInput(
        transaction_form=TransactionForm.PARTNERSHIP_INTEREST_SALE,
        target_entity_type=EntityType.PARTNERSHIP,
        buyer_entity_type=EntityType.INDIVIDUAL,
        section_754_election=True,
        target_holds_partnership_interest=True,
        lower_tier_section_754_election=True,
        purchase_price=Decimal("25000000"),
    )
    result = run_engine(ti_tiered)
    assert result.computed is False
    assert result.routing.rule_id == RuleID.R_TIERED_743B
    assert result.routing.review_required is True
    assert result.buyer_da is None
    assert result.seller_tax is None

    # Partnership merger
    ti_merger = TaxInput(
        transaction_form=TransactionForm.PARTNERSHIP_INTEREST_SALE,
        target_entity_type=EntityType.PARTNERSHIP,
        buyer_entity_type=EntityType.PARTNERSHIP,
        partnership_merger_flag=True,
        purchase_price=Decimal("10000000"),
    )
    result2 = run_engine(ti_merger)
    assert result2.computed is False
    assert result2.routing.rule_id == RuleID.R_PSHIP_MERGER_708
    assert result2.routing.review_required is True

    print(f"  PASS: route-only paths handled gracefully (tiered + merger)")


# ---------------------------------------------------------------------------
# Scenario 8: §338(h)(10) — No BIG Tax (Outside Recognition Period)
# ---------------------------------------------------------------------------

def test_scenario_8_338h10_no_big_tax():
    """
    S corp target that was ALWAYS an S corp (or converted > 5 years ago).
    No §1374 recognition period remaining → BIG tax = 0.
    Tests the branch where s_corp_recognition_period_remaining = False.
    """
    ti = TaxInput(
        transaction_form=TransactionForm.STOCK_SALE,
        target_entity_type=EntityType.S_CORP,
        buyer_entity_type=EntityType.C_CORP,
        seller_type=SellerType.S_CORP_SHAREHOLDERS,
        election_made=ElectionType.SEC_338H10,
        percent_acquired=Decimal("100"),
        purchase_price=Decimal("40000000"),
        liabilities_assumed=Decimal("5000000"),
        transaction_costs_buyer=Decimal("500000"),
        target_aggregate_tax_basis=Decimal("15000000"),
        s_corp_recognition_period_remaining=False,
        s_corp_all_shareholder_consent=True,
        federal_corporate_rate=Decimal("0.21"),
        federal_ordinary_rate=Decimal("0.37"),
        federal_capital_gains_rate=Decimal("0.20"),
        discount_rate=Decimal("0.10"),
        shareholder_list=[
            ShareholderDetail(name="Owner", pct=Decimal("100"), stock_basis=Decimal("8000000")),
        ],
        asset_classes=[
            AssetDetail(asset_class="V", description="Equipment", fmv=Decimal("25000000"),
                        tax_basis=Decimal("10000000"), macrs_class="7_year"),
            AssetDetail(asset_class="VII", description="Goodwill", fmv=ZERO, tax_basis=ZERO),
        ],
    )

    result = run_engine(ti)

    assert result.computed is True
    assert result.routing.rule_id == RuleID.R_338H10_1
    assert result.sec338h10 is not None

    # No BIG tax — outside recognition period
    assert result.sec338h10.big_tax_amount == ZERO, (
        f"BIG tax should be 0 (outside recognition period), got {result.sec338h10.big_tax_amount}"
    )

    # D&A still populated (step-up still happens)
    assert result.buyer_da is not None
    assert result.buyer_da.total_deductions > ZERO

    # Seller tax: entity-level BIG = 0, but shareholder pass-through still exists
    assert result.seller_tax is not None
    assert result.seller_tax.entity_tax == ZERO

    print(f"  PASS: §338(h)(10) no BIG tax (outside recognition period)")
    print(f"    BIG tax=$0, AGUB=${truncate_2dp(result.sec338h10.agub_result.agub)}")
    print(f"    D&A=${truncate_2dp(result.buyer_da.total_deductions)}")


# ---------------------------------------------------------------------------
# Scenario 9: 100% SMLLC Sale — Branch A (Full Asset Sale)
# ---------------------------------------------------------------------------

def test_scenario_9_smllc_100pct_branch_a():
    """
    100% sale of SMLLC → Branch A (full deemed asset sale).
    Should delegate to compute_direct_asset() and produce
    full character-bucketed results identical to a direct asset sale.
    """
    ti = TaxInput(
        transaction_form=TransactionForm.SMLLC_INTEREST_SALE,
        target_entity_type=EntityType.LLC_DRE,
        buyer_entity_type=EntityType.C_CORP,
        seller_type=SellerType.INDIVIDUAL,
        percent_acquired=Decimal("100"),
        purchase_price=Decimal("15000000"),
        liabilities_assumed=Decimal("3000000"),
        transaction_costs_buyer=Decimal("200000"),
        federal_ordinary_rate=Decimal("0.37"),
        federal_capital_gains_rate=Decimal("0.20"),
        federal_corporate_rate=Decimal("0.21"),
        discount_rate=Decimal("0.10"),
        transaction_date="2026-04-01",
        asset_classes=[
            AssetDetail(asset_class="V", description="Equipment", fmv=Decimal("10000000"),
                        tax_basis=Decimal("4000000"), macrs_class="7_year",
                        depreciation_taken=Decimal("3000000")),
            AssetDetail(asset_class="VI", description="Customer list", fmv=Decimal("3000000"),
                        tax_basis=ZERO),
            AssetDetail(asset_class="VII", description="Goodwill", fmv=ZERO, tax_basis=ZERO),
        ],
    )

    result = run_engine(ti)

    assert result.computed is True
    assert result.routing.rule_id == RuleID.R_DE_1
    assert result.disregarded_entity is not None
    assert result.disregarded_entity.branch == "branch_a_full"

    # Branch A delegates to direct asset — should have allocation
    assert result.disregarded_entity.full_sale_allocation is not None
    assert result.disregarded_entity.full_sale_direct_asset is not None

    # D&A populated
    assert result.buyer_da is not None
    assert result.buyer_da.total_deductions > ZERO

    # Seller tax for individual DRE owner — pass-through rates
    assert result.seller_tax is not None
    assert result.seller_tax.seller_type == "passthrough_dre_owner"
    # Character detail: should have ordinary recapture from equipment
    ordinary_buckets = [b for b in result.seller_tax.tax_by_character if "ordinary" in b.character]
    assert any(b.amount > ZERO for b in ordinary_buckets), "Should have ordinary recapture"

    print(f"  PASS: 100% SMLLC Branch A")
    print(f"    Seller gain=${truncate_2dp(result.disregarded_entity.seller_total_gain)}")
    print(f"    D&A=${truncate_2dp(result.buyer_da.total_deductions)}")
    print(f"    Seller tax=${truncate_2dp(result.seller_tax.total_seller_tax)}")


# ---------------------------------------------------------------------------
# Cross-Validation: EngineResult Internal Consistency + Numeric Identities
# ---------------------------------------------------------------------------

def test_cross_validation_engine_result_consistency():
    """
    Verify that the EngineResult is internally consistent:
    - D&A asset count matches allocation asset count (for depreciable assets)
    - Year totals sum ≤ total_deductions
    - Each schedule sums to allocated_basis
    - Seller tax total = entity + shareholder + NIIT
    - Allocation total = sum of allocated_basis across assets
    - No NaN, no negative where shouldn't be
    """
    ti = TaxInput(
        transaction_form=TransactionForm.ASSET_SALE,
        target_entity_type=EntityType.C_CORP,
        buyer_entity_type=EntityType.C_CORP,
        seller_type=SellerType.C_CORP,
        purchase_price=Decimal("30000000"),
        liabilities_assumed=Decimal("5000000"),
        transaction_costs_buyer=Decimal("500000"),
        federal_corporate_rate=Decimal("0.21"),
        transaction_date="2026-06-15",
        discount_rate=Decimal("0.10"),
        asset_classes=[
            AssetDetail(asset_class="V", description="Equipment", fmv=Decimal("15000000"),
                        tax_basis=Decimal("5000000"), macrs_class="7_year"),
            AssetDetail(asset_class="VI", description="IP", fmv=Decimal("5000000"), tax_basis=ZERO),
            AssetDetail(asset_class="VII", description="Goodwill", fmv=ZERO, tax_basis=ZERO),
        ],
    )

    result = run_engine(ti)
    assert result.computed

    # --- Allocation identity: sum of allocated_basis = total_consideration ---
    alloc = result.direct_asset.allocation
    alloc_sum = sum(d.allocated_basis for d in alloc.asset_details)
    assert alloc_sum == alloc.total_consideration, (
        f"Allocation sum ({alloc_sum}) != TC ({alloc.total_consideration})"
    )

    # --- D&A consistency ---
    da = result.buyer_da
    assert da is not None
    year_total_sum = sum(da.year_totals.values())
    # year_totals covers projection_years; some schedules extend beyond
    assert year_total_sum <= da.total_deductions + Decimal("1"), (
        f"year_totals sum ({year_total_sum}) should ≤ total_deductions ({da.total_deductions})"
    )

    # Each depreciable schedule: sum(annual_deductions) should = allocated_basis
    for sched in da.asset_schedules:
        if sched.recovery_method != "none":
            sched_sum = sum(sched.annual_deductions)
            assert sched_sum == sched.allocated_basis, (
                f"{sched.description}: schedule sum ({sched_sum}) != basis ({sched.allocated_basis})"
            )

    # D&A asset count: should match depreciable/amortizable assets in allocation
    depreciable_alloc_count = sum(
        1 for d in alloc.asset_details
        if d.asset_class not in ("I", "II", "III", "IV") and d.allocated_basis > ZERO
    )
    da_active_count = sum(1 for s in da.asset_schedules if s.recovery_method != "none")
    assert da_active_count == depreciable_alloc_count, (
        f"D&A active schedules ({da_active_count}) != depreciable allocations ({depreciable_alloc_count})"
    )

    # --- Seller tax consistency ---
    st = result.seller_tax
    assert st is not None
    expected_total = st.entity_tax + st.shareholder_tax + st.niit_amount
    assert st.total_seller_tax == expected_total, (
        f"Seller tax total ({st.total_seller_tax}) != "
        f"entity ({st.entity_tax}) + sh ({st.shareholder_tax}) + niit ({st.niit_amount})"
    )

    # No negative taxes
    assert st.total_seller_tax >= ZERO
    assert da.npv_tax_shield >= ZERO

    print(f"  PASS: EngineResult internal consistency + numeric identities verified")
    print(f"    Allocation: sum=${truncate_2dp(alloc_sum)} = TC=${truncate_2dp(alloc.total_consideration)}")
    print(f"    D&A: {da_active_count} active schedules, "
          f"year_totals sum=${truncate_2dp(year_total_sum)}")
    print(f"    Seller: total=${truncate_2dp(st.total_seller_tax)}, "
          f"effective rate={truncate_2dp(st.effective_rate * 100)}%")


# ---------------------------------------------------------------------------
# Run all
# ---------------------------------------------------------------------------

def run_all():
    tests = [
        ("Scenario 1: $500M PE buyout §338(h)(10)", test_scenario_1_pe_buyout_338h10),
        ("Scenario 2: §336(e) C corp", test_scenario_2_336e_ccorp),
        ("Scenario 3: Direct asset sale C corp", test_scenario_3_direct_asset_ccorp),
        ("Scenario 4: 35% SMLLC partial + mixed assets", test_scenario_4_partial_smllc_mixed_assets),
        ("Scenario 5: Stock no election rate comparison", test_scenario_5_stock_no_election_rate_comparison),
        ("Scenario 6: §338(g) double tax", test_scenario_6_338g_double_tax),
        ("Scenario 7: Route-only graceful handling", test_scenario_7_route_only_graceful),
        ("Scenario 8: §338(h)(10) no BIG tax", test_scenario_8_338h10_no_big_tax),
        ("Scenario 9: 100% SMLLC Branch A", test_scenario_9_smllc_100pct_branch_a),
        ("Cross-validation: EngineResult consistency", test_cross_validation_engine_result_consistency),
    ]

    passed = 0
    failed = 0
    print("\n=== INTEGRATION TESTS: END-TO-END DEAL SCENARIOS ===\n")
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
        print("ALL INTEGRATION TESTS PASSED ✅")
    return failed == 0


if __name__ == "__main__":
    success = run_all()
    sys.exit(0 if success else 1)
