"""
Build 1 Interactive Runner — Run the M&A Step-Up Engine.

This is the front door. Edit the deal facts below, run the script,
and get all 5 outputs in the outputs/ folder.

Usage:
  cd Magic-Step
  python run_deal.py

Outputs generated:
  outputs/deal-internal-memo.md
  outputs/deal-client-memo.md
  outputs/deal-summary.md
  outputs/deal-checklist.md
  outputs/deal-workbook.xlsx
"""
import sys
import os
from decimal import Decimal
from datetime import date

# Add repo root to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.shared.enums import (
    TransactionForm, EntityType, SellerType, ElectionType,
)
from app.shared.models import TaxInput, AssetDetail, ShareholderDetail, RDSHolder
from app.shared.decimal_utils import ZERO, truncate_2dp
from app.engine.orchestrator import run_engine
from app.outputs.memo_builder import build_internal_memo, build_client_memo
from app.outputs.summary_builder import build_summary
from app.outputs.checklist_builder import build_checklist
from app.outputs.workbook_builder import build_workbook


# ============================================================================
# EDIT YOUR DEAL FACTS HERE
# ============================================================================

deal = TaxInput(

    # --- What kind of deal? ---
    transaction_form=TransactionForm.STOCK_SALE,       # ASSET_SALE, STOCK_SALE, PARTNERSHIP_INTEREST_SALE, SMLLC_INTEREST_SALE
    target_entity_type=EntityType.S_CORP,              # C_CORP, S_CORP, PARTNERSHIP, LLC_DRE
    buyer_entity_type=EntityType.C_CORP,               # C_CORP, S_CORP, PARTNERSHIP, INDIVIDUAL, LLC_DRE
    seller_type=SellerType.S_CORP_SHAREHOLDERS,        # C_CORP, S_CORP_SHAREHOLDERS, INDIVIDUAL, PARTNERSHIP, CONSOLIDATED_GROUP
    election_made=ElectionType.SEC_338H10,             # SEC_338G, SEC_338H10, SEC_336E, NONE

    # --- Deal economics ---
    purchase_price=Decimal("150000000"),                # Total cash + FMV of property + notes
    liabilities_assumed=Decimal("30000000"),            # Buyer assumes these
    transaction_costs_buyer=Decimal("3000000"),         # Buyer's legal/advisory/facilitative costs
    transaction_costs_seller=Decimal("1500000"),        # Seller's costs
    percent_acquired=Decimal("100"),                    # Percentage of target acquired
    transaction_date="2026-09-15",                      # Closing date (affects D&A proration + deadlines)

    # --- Tax rates (defaults are current law — override if needed) ---
    federal_corporate_rate=Decimal("0.21"),
    federal_ordinary_rate=Decimal("0.37"),
    federal_capital_gains_rate=Decimal("0.20"),
    niit_applicable=False,                             # True if seller subject to 3.8% NIIT
    discount_rate=Decimal("0.10"),                     # For NPV of tax shield

    # --- S corp BIG tax fields (only if S corp target with §338(h)(10) or §336(e)) ---
    s_corp_built_in_gain=Decimal("50000000"),           # Remaining NUBIG
    s_corp_recognition_period_remaining=True,           # Still within 5-year recognition period?
    s_corp_NUBIG_at_election=Decimal("60000000"),       # Original NUBIG at S election
    s_corp_taxable_income_as_C_corp=Decimal("200000000"),  # TI limitation
    s_corp_cumulative_prior_NRBIG=Decimal("10000000"),  # Prior year NRBIG recognized
    s_corp_all_shareholder_consent=True,

    # --- Shareholders (for pass-through + stock sale computations) ---
    shareholder_list=[
        ShareholderDetail(name="Founder A", pct=Decimal("60"), stock_basis=Decimal("15000000")),
        ShareholderDetail(name="Founder B", pct=Decimal("25"), stock_basis=Decimal("8000000")),
        ShareholderDetail(name="Early Investor", pct=Decimal("15"), stock_basis=Decimal("5000000")),
    ],

    # --- Assets (required for allocation and D&A) ---
    # Classes: I=Cash, II=Securities, III=Receivables, IV=Inventory,
    #          V=Tangible property, VI=§197 intangibles (not goodwill), VII=Goodwill
    asset_classes=[
        AssetDetail(asset_class="III", description="Accounts Receivable",
                    fmv=Decimal("8000000"), tax_basis=Decimal("8000000")),
        AssetDetail(asset_class="IV", description="Inventory",
                    fmv=Decimal("12000000"), tax_basis=Decimal("9000000")),
        AssetDetail(asset_class="V", description="Equipment & Machinery",
                    fmv=Decimal("45000000"), tax_basis=Decimal("15000000"),
                    macrs_class="7_year", depreciation_taken=Decimal("10000000")),
        AssetDetail(asset_class="V", description="Vehicles",
                    fmv=Decimal("5000000"), tax_basis=Decimal("2000000"),
                    macrs_class="5_year", depreciation_taken=Decimal("3000000")),
        AssetDetail(asset_class="V", description="Commercial Building",
                    fmv=Decimal("25000000"), tax_basis=Decimal("18000000"),
                    macrs_class="39_year", depreciation_taken=Decimal("7000000")),
        AssetDetail(asset_class="VI", description="Customer Relationships",
                    fmv=Decimal("20000000"), tax_basis=ZERO),
        AssetDetail(asset_class="VI", description="Trade Names",
                    fmv=Decimal("10000000"), tax_basis=ZERO),
        AssetDetail(asset_class="VII", description="Goodwill",
                    fmv=ZERO, tax_basis=ZERO),  # Residual — computed by §1060
    ],

    # --- §336(e) per-holder inputs (REQUIRED for §336(e) — uncomment if testing §336(e)) ---
    # §336(e) AGUB is computed from per-holder RDS cost data, NOT from purchase_price.
    # Without these, AGUB = liabilities only and will be materially understated.
    #
    # recently_disposed_stock_holders=[
    #     RDSHolder(holder_id="Founder A", pct_rds=Decimal("60"),
    #               rds_cost_excl_acq_costs=Decimal("90000000"), rds_acq_costs=Decimal("500000")),
    #     RDSHolder(holder_id="Founder B", pct_rds=Decimal("25"),
    #               rds_cost_excl_acq_costs=Decimal("37500000"), rds_acq_costs=Decimal("200000")),
    #     RDSHolder(holder_id="Early Investor", pct_rds=Decimal("15"),
    #               rds_cost_excl_acq_costs=Decimal("22500000"), rds_acq_costs=Decimal("100000")),
    # ],
)

# ============================================================================
# DON'T EDIT BELOW THIS LINE
# ============================================================================

def main():
    print("=" * 60)
    print("M&A Tax Basis Step-Up Engine — Build 1")
    print("=" * 60)
    print()

    # Run the engine
    print("▶ Running computation engine...")
    result = run_engine(deal)

    # Print summary
    r = result.routing
    print(f"  Route: {r.rule_id.value}")
    print(f"  Step-up: {r.step_up_result.value}")
    print(f"  Computed: {result.computed}")
    print(f"  Review required: {r.review_required}")

    if result.buyer_da:
        print(f"  D&A total: ${truncate_2dp(result.buyer_da.total_deductions):,.2f}")
        print(f"  NPV tax shield: ${truncate_2dp(result.buyer_da.npv_tax_shield):,.2f}")

    if result.seller_tax:
        print(f"  Seller tax: ${truncate_2dp(result.seller_tax.total_seller_tax):,.2f}")
        if result.seller_tax.effective_rate > ZERO:
            print(f"  Effective rate: {truncate_2dp(result.seller_tax.effective_rate * 100)}%")

    if result.warnings:
        print(f"\n  ⚠️ {len(result.warnings)} warning(s)")
        for w in result.warnings[:5]:
            print(f"    - {w[:100]}")

    # Generate outputs
    os.makedirs("outputs", exist_ok=True)

    print("\n▶ Generating outputs...")

    memo = build_internal_memo(result, deal)
    with open("outputs/deal-internal-memo.md", "w") as f:
        f.write(memo)
    print("  ✓ outputs/deal-internal-memo.md")

    client = build_client_memo(result, deal)
    with open("outputs/deal-client-memo.md", "w") as f:
        f.write(client)
    print("  ✓ outputs/deal-client-memo.md")

    summary = build_summary(result, deal)
    with open("outputs/deal-summary.md", "w") as f:
        f.write(summary)
    print("  ✓ outputs/deal-summary.md")

    checklist = build_checklist(result, deal)
    with open("outputs/deal-checklist.md", "w") as f:
        f.write(checklist)
    print("  ✓ outputs/deal-checklist.md")

    try:
        build_workbook(result, deal, "outputs/deal-workbook.xlsx")
        print("  ✓ outputs/deal-workbook.xlsx")
    except Exception as e:
        print(f"  ✗ Workbook failed: {e}")
        print("    (openpyxl may not be installed — run: pip install openpyxl)")

    print()
    print("=" * 60)
    print("Done. Open the outputs/ folder to see your deliverables.")
    print("=" * 60)


if __name__ == "__main__":
    main()
