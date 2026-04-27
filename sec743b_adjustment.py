"""
Section 4.9 — Partnership Interest Purchase with No §754 Election (R-PSHIP-NOELECT).

Spec v10.7 Section 4.9 computation steps:
  Step 1: Buyer's outside basis = Amount paid + share of partnership liabilities
  Step 2: Inside basis UNCHANGED — no §743(b) adjustment
  Step 3: Seller gain/loss under §741: AR (cash + liability reduction) - outside basis
  Step 4: §751 hot asset ordinary income applies to seller regardless

MANDATORY OVERRIDE: If substantial built-in loss (>$250K), route to R-743b-Mandatory.

Authority: IRC §741, §742, §754; IRC §732(d); Reg. §1.754-1
"""
from dataclasses import dataclass, field
from decimal import Decimal

from app.shared.decimal_utils import ZERO
from app.shared.models import TaxInput


@dataclass
class PartnershipNoElectResult:
    """Complete Section 4.9 computation output."""
    # Buyer
    buyer_outside_basis: Decimal = ZERO
    buyer_share_of_liabilities: Decimal = ZERO

    # Inside basis
    inside_basis_unchanged: bool = True

    # Seller
    seller_amount_realized: Decimal = ZERO
    seller_outside_basis: Decimal = ZERO  # need from shareholder_list
    seller_total_gain: Decimal = ZERO

    # §751 hot asset breakdown (seller character)
    hot_asset_ordinary_income: Decimal = ZERO
    capital_gain: Decimal = ZERO

    # Basis mismatch
    outside_inside_mismatch: Decimal = ZERO

    # §743(d) mandatory check
    substantial_built_in_loss: bool = False
    built_in_loss_amount: Decimal = ZERO
    mandatory_adjustment_triggered: bool = False
    second_prong_not_evaluated: bool = True  # True until full transferee-loss test is implemented

    warnings: list[str] = field(default_factory=list)
    intermediates: dict = field(default_factory=dict)


def compute_partnership_no_election(tax_input: TaxInput) -> PartnershipNoElectResult:
    """
    Run Section 4.9 — partnership interest purchase, no §754 election.

    Key: NO inside step-up. Creates basis mismatch.
    """
    ti = tax_input
    warnings = []
    intermediates = {}

    # Step 1: Buyer's outside basis
    buyer_share_of_liabilities = ti.liabilities_assumed or ZERO
    buyer_outside_basis = ti.purchase_price + buyer_share_of_liabilities + ti.transaction_costs_buyer

    intermediates["buyer_outside_basis"] = str(buyer_outside_basis)

    # Step 2: Inside basis unchanged
    warnings.append(
        "NO inside step-up without §754 election. Buyer continues partnership's "
        "existing inside basis. This creates a basis mismatch that will cause "
        "phantom gain/loss on future asset sales by the partnership."
    )

    # Step 3: Seller gain/loss under §741
    seller_outside_basis = ZERO
    if ti.shareholder_list and len(ti.shareholder_list) > 0:
        # Use seller's basis from shareholder_list (seller = the transferring partner)
        seller_outside_basis = ti.shareholder_list[0].stock_basis

    # Seller's amount realized = cash + FMV of property + reduction in liabilities
    seller_liability_reduction = ti.liabilities_assumed or ZERO  # seller relieved of their share
    seller_amount_realized = ti.purchase_price + seller_liability_reduction
    seller_total_gain = seller_amount_realized - seller_outside_basis

    intermediates["seller_amount_realized"] = str(seller_amount_realized)
    intermediates["seller_outside_basis"] = str(seller_outside_basis)
    intermediates["seller_total_gain"] = str(seller_total_gain)

    # Step 4: §751 hot asset ordinary income
    # Identify hot assets from asset_classes
    hot_asset_gain = ZERO
    for asset in ti.asset_classes:
        if asset.asset_class == "IV":
            # Inventory — hot asset
            asset_gain = asset.fmv - asset.tax_basis
            if asset_gain > ZERO:
                # Seller's share (proportional to percent_acquired)
                pct = (ti.percent_acquired or Decimal("100")) / Decimal("100")
                hot_asset_gain += asset_gain * pct
        elif asset.asset_class in ("V", "VI"):
            # Check for §1245/§1250 recapture amounts — also hot
            dep = asset.depreciation_taken or ZERO
            if dep > ZERO:
                recapture = min(dep, max(ZERO, asset.fmv - asset.tax_basis))
                pct = (ti.percent_acquired or Decimal("100")) / Decimal("100")
                hot_asset_gain += recapture * pct

    # §751 applies BEFORE §741 — ordinary is NOT capped by total gain.
    # Hot asset ordinary from hypothetical sale; remainder (can be negative) is capital.
    hot_asset_ordinary = hot_asset_gain
    capital_gain = seller_total_gain - hot_asset_ordinary

    intermediates["hot_asset_ordinary"] = str(hot_asset_ordinary)
    intermediates["capital_gain"] = str(capital_gain)

    if hot_asset_ordinary > ZERO:
        warnings.append(
            f"§751 hot asset ordinary income: ${hot_asset_ordinary}. "
            "This portion is ordinary regardless of §754 election status."
        )

    # Basis mismatch computation
    inside_basis_share = ti.partnership_inside_basis_share or ZERO
    outside_inside_mismatch = buyer_outside_basis - inside_basis_share

    intermediates["outside_inside_mismatch"] = str(outside_inside_mismatch)
    if outside_inside_mismatch != ZERO:
        warnings.append(
            f"Basis mismatch: outside (${buyer_outside_basis}) vs inside share "
            f"(${inside_basis_share}) = ${outside_inside_mismatch}. "
            "Partnership SHOULD make a §754 election."
        )

    # §743(d) mandatory check — substantial built-in loss
    # NOTE: Build 2 only automates test (a) — aggregate built-in loss.
    # Test (b) (transferee hypothetical-loss allocation) requires partnership agreement
    # allocation terms (special allocations, §704(c) layers) not available in current inputs.
    total_fmv = sum(a.fmv for a in ti.asset_classes)
    total_basis = sum(a.tax_basis for a in ti.asset_classes)
    built_in_loss_amount = total_basis - total_fmv  # Positive = built-in loss
    substantial_built_in_loss = built_in_loss_amount > Decimal("250000")
    mandatory_triggered = substantial_built_in_loss

    if mandatory_triggered:
        warnings.append(
            f"MANDATORY §743(d) adjustment triggered: built-in loss ${built_in_loss_amount} "
            f"exceeds $250,000 threshold. Adjustment required even without §754 election. "
            "See R-743b-Mandatory / Section 4.5B."
        )
    else:
        # Test (a) did not trigger — but test (b) has NOT been evaluated.
        # The "no mandatory adjustment" conclusion is PROVISIONAL, not final.
        warnings.append(
            f"§743(d) test (a) not triggered: aggregate built-in loss ${built_in_loss_amount} "
            f"does not exceed $250,000. However, test (b) (transferee hypothetical-loss "
            "allocation) has not been evaluated — mandatory adjustment may still apply "
            "if the transferee would be allocated >$250K loss under the partnership agreement. "
            "REVIEW REQUIRED."
        )

    # Second-prong limitation warning — always present
    warnings.append(
        "§743(d) second-prong transferee-loss test is not fully automated in Build 2. "
        "Only the aggregate built-in loss test (test (a)) is evaluated. If the partnership "
        "has special allocations or §704(c) layers, verify the transferee hypothetical-loss "
        "test independently."
    )

    warnings.append("Consider making §754 election to eliminate basis mismatch.")
    warnings.append("§732(d) provides limited relief for distributions within 2 years.")

    return PartnershipNoElectResult(
        buyer_outside_basis=buyer_outside_basis,
        buyer_share_of_liabilities=buyer_share_of_liabilities,
        inside_basis_unchanged=True,
        seller_amount_realized=seller_amount_realized,
        seller_outside_basis=seller_outside_basis,
        seller_total_gain=seller_total_gain,
        hot_asset_ordinary_income=hot_asset_ordinary,
        capital_gain=capital_gain,
        outside_inside_mismatch=outside_inside_mismatch,
        substantial_built_in_loss=substantial_built_in_loss,
        built_in_loss_amount=built_in_loss_amount,
        mandatory_adjustment_triggered=mandatory_triggered,
        second_prong_not_evaluated=not mandatory_triggered,  # resolved if test (a) triggered
        warnings=warnings,
        intermediates=intermediates,
    )
