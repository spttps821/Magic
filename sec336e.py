"""
Section 4.1 — Direct Asset Acquisition (R-1060-1).

Spec v10.7 Section 4.1 computation steps:
  Step 1: Compute Total Consideration (TC)
  Step 2: Compute Seller Amount Realized (AR)
  Step 3: Allocate TC among asset Classes I-VII (§1060 residual method)
  Step 4: Buyer's basis per asset = Allocated TC per asset
  Step 5: Seller's gain/loss per asset

This module contains ONLY the computation logic for direct asset acquisitions.
The §1060 residual allocation is in app/engine/allocations/residual_1060.py.
"""
from dataclasses import dataclass, field
from decimal import Decimal

from app.shared.decimal_utils import ZERO, to_decimal
from app.shared.models import TaxInput
from app.engine.allocations.residual_1060 import (
    allocate_residual, AllocationResult, AssetAllocationDetail,
)


@dataclass
class SellerAssetResult:
    """Seller gain/loss for one asset — bucketed by character per spec Section 4.1 Step 5."""
    description: str = ""
    asset_class: str = ""
    amount_realized: Decimal = ZERO
    adjusted_basis: Decimal = ZERO
    gain_loss: Decimal = ZERO

    # Character buckets (one asset can produce multiple characters)
    ordinary_component: Decimal = ZERO      # §1245/§1250/§291 recapture, inventory
    section_1231_component: Decimal = ZERO   # trade/business property after recapture
    capital_component: Decimal = ZERO        # true §1221 capital assets

    character_summary: str = ""


@dataclass
class DirectAssetResult:
    """Complete Section 4.1 computation output."""
    # Step 1
    total_consideration: Decimal = ZERO

    # Step 2
    seller_amount_realized: Decimal = ZERO

    # Step 3-4: Allocation
    allocation: AllocationResult = field(default_factory=AllocationResult)

    # Step 5: Seller results
    seller_asset_results: list[SellerAssetResult] = field(default_factory=list)
    seller_total_gain: Decimal = ZERO

    # Metadata
    warnings: list[str] = field(default_factory=list)
    intermediates: dict = field(default_factory=dict)


def compute_direct_asset(tax_input: TaxInput) -> DirectAssetResult:
    """
    Run the Section 4.1 computation for a direct asset acquisition.

    Spec Section 4.1 Steps 1-5. Steps 6-7 (contingent consideration adjustments)
    are handled separately as future-year recomputations.
    """
    ti = tax_input
    warnings = []
    intermediates = {}

    # -----------------------------------------------------------------------
    # Step 1: Compute Total Consideration (TC)
    # TC = Cash_paid + FMV_of_property + Liabilities_assumed + CC + Buyer_costs
    # -----------------------------------------------------------------------
    cc_amount = ZERO
    if ti.contingent_consideration:
        cc = ti.contingent_consideration
        if cc.fmv_ascertainable:
            cc_amount = cc.estimated_fmv
        else:
            warnings.append(
                "Contingent consideration is OPEN TRANSACTION (FMV not ascertainable). "
                "Not included in TC until payment is fixed/received."
            )

    total_consideration = (
        ti.purchase_price
        + ti.liabilities_assumed
        + cc_amount
        + ti.transaction_costs_buyer
    )

    intermediates["purchase_price"] = str(ti.purchase_price)
    intermediates["liabilities_assumed"] = str(ti.liabilities_assumed)
    intermediates["contingent_consideration_included"] = str(cc_amount)
    intermediates["buyer_transaction_costs"] = str(ti.transaction_costs_buyer)
    intermediates["total_consideration"] = str(total_consideration)

    # -----------------------------------------------------------------------
    # Step 2: Compute Seller Amount Realized (AR)
    # AR = Cash_received + FMV_of_property + Liabilities_relieved + CC - Seller_costs
    # For a direct asset sale, cash_received = purchase_price (simplified)
    # -----------------------------------------------------------------------
    seller_amount_realized = (
        ti.purchase_price
        + ti.liabilities_assumed  # liabilities relieved = liabilities assumed by buyer
        + cc_amount
        - ti.transaction_costs_seller
    )

    intermediates["seller_transaction_costs"] = str(ti.transaction_costs_seller)
    intermediates["seller_amount_realized"] = str(seller_amount_realized)

    # -----------------------------------------------------------------------
    # Step 3: Allocate TC among asset Classes I-VII
    # See Section 5 (§1060 residual method waterfall)
    # -----------------------------------------------------------------------
    allocation = allocate_residual(total_consideration, ti.asset_classes)
    warnings.extend(allocation.warnings)

    intermediates["residual_to_goodwill"] = str(allocation.residual_to_goodwill)
    intermediates["is_bargain_purchase"] = str(allocation.is_bargain_purchase)

    # -----------------------------------------------------------------------
    # Step 4: Buyer's basis per asset = Allocated TC per asset
    # (This is already in allocation.asset_details[].allocated_basis)
    # -----------------------------------------------------------------------

    # -----------------------------------------------------------------------
    # Step 5: Seller's gain/loss per asset
    # Per asset: Seller's allocated amount realized - Adjusted basis
    # Character: §1245/§1250 recapture (ordinary), then §1231, then capital
    # -----------------------------------------------------------------------

    # Seller's amount realized is allocated the same way as buyer's basis
    # (using the same §1060 waterfall but with seller's AR instead of TC)
    seller_allocation = allocate_residual(seller_amount_realized, ti.asset_classes)

    seller_asset_results = []
    seller_total_gain = ZERO

    for seller_detail in seller_allocation.asset_details:
        gain_loss = seller_detail.allocated_basis - seller_detail.prior_basis
        buckets = _character_buckets(seller_detail, gain_loss)

        result = SellerAssetResult(
            description=seller_detail.description,
            asset_class=seller_detail.asset_class,
            amount_realized=seller_detail.allocated_basis,
            adjusted_basis=seller_detail.prior_basis,
            gain_loss=gain_loss,
            ordinary_component=buckets["ordinary"],
            section_1231_component=buckets["section_1231"],
            capital_component=buckets["capital"],
            character_summary=buckets["summary"],
        )
        seller_asset_results.append(result)
        seller_total_gain += gain_loss

    intermediates["seller_total_gain"] = str(seller_total_gain)

    return DirectAssetResult(
        total_consideration=total_consideration,
        seller_amount_realized=seller_amount_realized,
        allocation=allocation,
        seller_asset_results=seller_asset_results,
        seller_total_gain=seller_total_gain,
        warnings=warnings,
        intermediates=intermediates,
    )


def _character_buckets(detail: AssetAllocationDetail, gain_loss: Decimal) -> dict:
    """
    Compute gain/loss character buckets per spec Section 4.1 Step 5.

    §1245/§1250/§291 recapture → ordinary (up to depreciation taken).
    Remaining gain on trade/business property → §1231.
    Inventory → ordinary.
    Cash/securities/receivables → ordinary.
    True capital assets → capital.
    Losses on trade/business property → §1231 loss.

    Authority: §1245, §1250, §291, §1231, §1221
    """
    cls = detail.asset_class
    ordinary = ZERO
    sec1231 = ZERO
    capital = ZERO

    if gain_loss <= ZERO:
        # Losses
        if cls in ("V", "VI", "VII"):
            sec1231 = gain_loss
        elif cls == "IV":
            ordinary = gain_loss
        elif cls in ("I", "II", "III"):
            ordinary = gain_loss
        else:
            capital = gain_loss
    else:
        # Gains
        if cls == "IV":
            # Inventory — always ordinary
            ordinary = gain_loss
        elif cls in ("V",):
            # §1245 property: recapture up to depreciation taken, remainder is §1231
            recapture = min(detail.depreciation_taken, gain_loss)
            ordinary = recapture
            sec1231 = gain_loss - recapture
        elif cls in ("VI", "VII"):
            # §197 intangibles: recapture amortization taken, remainder is §1231
            recapture = min(detail.depreciation_taken, gain_loss)
            ordinary = recapture
            sec1231 = gain_loss - recapture
        elif cls in ("I", "II", "III"):
            # Cash, securities, receivables — ordinary
            ordinary = gain_loss
        else:
            capital = gain_loss

    # Build summary
    parts = []
    if ordinary != ZERO:
        parts.append("ordinary")
    if sec1231 != ZERO:
        parts.append("section_1231")
    if capital != ZERO:
        parts.append("capital")

    return {
        "ordinary": ordinary,
        "section_1231": sec1231,
        "capital": capital,
        "summary": "+".join(parts) if parts else "none",
    }
