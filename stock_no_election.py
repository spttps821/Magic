"""
Section 4.5A — §751 Hot Asset Recharacterization (R-751-HotAssets).

Spec v10.7 Section 4.5A computation steps:
  Step 1: Identify hot assets — unrealized receivables (§751(c)) and inventory (§751(d))
  Step 2: Unrealized receivables INCLUDE §1245/§1250 recapture amounts
  Step 3: Compute hypothetical sale of all partnership assets at FMV
  Step 4: Determine seller's share of gain/loss attributable to hot assets
  Step 5: That portion = ordinary income to seller
  Step 6: Remainder = capital gain/loss under §741
  Step 7: §751 applies BEFORE §741 capital gain treatment

Authority: IRC §751(a)-(d); Treas. Reg. §1.751-1(a)-(c)
"""
from dataclasses import dataclass, field
from decimal import Decimal

from app.shared.decimal_utils import ZERO
from app.shared.models import TaxInput


@dataclass
class HotAssetDetail:
    """Per-asset hot asset analysis."""
    description: str = ""
    asset_class: str = ""
    fmv: Decimal = ZERO
    tax_basis: Decimal = ZERO
    gain_loss: Decimal = ZERO
    is_hot: bool = False
    hot_category: str = ""  # "unrealized_receivable", "inventory", "recapture"
    sellers_share: Decimal = ZERO


@dataclass
class Sec751Result:
    """Complete Section 4.5A computation output."""
    # Asset-level analysis
    asset_details: list[HotAssetDetail] = field(default_factory=list)

    # Totals
    total_hot_asset_gain: Decimal = ZERO
    sellers_hot_asset_ordinary: Decimal = ZERO
    sellers_capital_gain: Decimal = ZERO
    sellers_total_gain: Decimal = ZERO
    seller_ownership_pct: Decimal = ZERO

    # Substantially appreciated inventory test
    inventory_fmv: Decimal = ZERO
    inventory_basis: Decimal = ZERO
    inventory_substantially_appreciated: bool = False  # FMV > 120% of basis

    warnings: list[str] = field(default_factory=list)
    intermediates: dict = field(default_factory=dict)


def compute_751_hot_assets(tax_input: TaxInput, seller_total_gain: Decimal = ZERO) -> Sec751Result:
    """
    Run Section 4.5A — §751 hot asset recharacterization.

    Determines what portion of the seller's gain is ordinary (from hot assets)
    vs capital (under §741).
    """
    ti = tax_input
    warnings = []
    intermediates = {}

    pct = (ti.percent_acquired or Decimal("100")) / Decimal("100")

    # Step 1-3: Hypothetical sale of all partnership assets at FMV
    asset_details = []
    total_hot_gain = ZERO
    total_non_hot_gain = ZERO
    inventory_fmv = ZERO
    inventory_basis = ZERO

    for asset in ti.asset_classes:
        gain = asset.fmv - asset.tax_basis
        is_hot = False
        hot_category = ""
        dep_taken = asset.depreciation_taken or ZERO

        # Class IV = inventory items (§751(d))
        if asset.asset_class == "IV":
            is_hot = True
            hot_category = "inventory"
            inventory_fmv += asset.fmv
            inventory_basis += asset.tax_basis

        # Class III = receivables (accounts receivable are hot under §751(c))
        elif asset.asset_class == "III":
            is_hot = True
            hot_category = "unrealized_receivable"

        # §1245/§1250 recapture amounts are unrealized receivables under §751(c)
        elif asset.asset_class in ("V", "VI") and dep_taken > ZERO:
            recapture = min(dep_taken, max(ZERO, gain))
            if recapture > ZERO:
                is_hot = True
                hot_category = "recapture"
                # Only the recapture portion is hot; remainder is not
                # We split: hot portion = recapture, non-hot = gain - recapture
                hot_detail = HotAssetDetail(
                    description=f"{asset.description} (recapture)",
                    asset_class=asset.asset_class,
                    fmv=asset.fmv,
                    tax_basis=asset.tax_basis,
                    gain_loss=recapture,
                    is_hot=True,
                    hot_category="recapture",
                    sellers_share=recapture * pct,
                )
                asset_details.append(hot_detail)
                total_hot_gain += recapture * pct

                # Non-hot remainder
                remainder = gain - recapture
                if remainder != ZERO:
                    non_hot_detail = HotAssetDetail(
                        description=f"{asset.description} (§1231)",
                        asset_class=asset.asset_class,
                        fmv=asset.fmv,
                        tax_basis=asset.tax_basis,
                        gain_loss=remainder,
                        is_hot=False,
                        hot_category="",
                        sellers_share=remainder * pct,
                    )
                    asset_details.append(non_hot_detail)
                    total_non_hot_gain += remainder * pct
                continue  # Already added, skip the generic append below

        sellers_share = gain * pct
        asset_details.append(HotAssetDetail(
            description=asset.description,
            asset_class=asset.asset_class,
            fmv=asset.fmv,
            tax_basis=asset.tax_basis,
            gain_loss=gain,
            is_hot=is_hot,
            hot_category=hot_category,
            sellers_share=sellers_share,
        ))
        if is_hot:
            total_hot_gain += sellers_share
        else:
            total_non_hot_gain += sellers_share

    # Step 5-6: Ordinary vs capital split
    # §751 ordinary = seller's share of hot asset gain (from hypothetical sale)
    # §751 applies BEFORE §741 — ordinary is NOT capped by total gain.
    # Remainder (which can be negative) flows to §741 capital treatment.
    sellers_hot_ordinary = total_hot_gain
    sellers_capital = seller_total_gain - sellers_hot_ordinary

    intermediates["total_hot_gain"] = str(total_hot_gain)
    intermediates["total_non_hot_gain"] = str(total_non_hot_gain)
    intermediates["sellers_hot_ordinary"] = str(sellers_hot_ordinary)
    intermediates["sellers_capital"] = str(sellers_capital)

    # Substantially appreciated inventory test: FMV > 120% of basis
    inv_appreciated = False
    if inventory_basis > ZERO:
        threshold = inventory_basis * Decimal("1.2")
        inv_appreciated = inventory_fmv > threshold

    if sellers_hot_ordinary > ZERO:
        warnings.append(
            f"§751 recharacterization: ${sellers_hot_ordinary} of seller's gain is "
            f"ORDINARY income from hot assets. §751 applies BEFORE §741."
        )

    if inv_appreciated:
        warnings.append(
            f"Substantially appreciated inventory: FMV ${inventory_fmv} > "
            f"120% of basis ${inventory_basis}."
        )

    return Sec751Result(
        asset_details=asset_details,
        total_hot_asset_gain=total_hot_gain,
        sellers_hot_asset_ordinary=sellers_hot_ordinary,
        sellers_capital_gain=sellers_capital,
        sellers_total_gain=seller_total_gain,
        seller_ownership_pct=pct,
        inventory_fmv=inventory_fmv,
        inventory_basis=inventory_basis,
        inventory_substantially_appreciated=inv_appreciated,
        warnings=warnings,
        intermediates=intermediates,
    )
