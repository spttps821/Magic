"""
Section 4.8 — Stock Purchase Followed by Taxable §331 Liquidation (R-331-LIQ).

Spec v10.7 Section 4.8 computation steps:
  Step 1: Target gain under §336(a): per-asset gain = FMV - adjusted basis.
          Target pays corporate tax on total gain.
  Step 2: Buyer's amount received in liquidation = FMV of assets
          - liabilities - target's §336(a) tax liability.
  Step 3: Buyer's gain/loss under §331: Amount received - stock basis.
  Step 4: Buyer's basis in distributed assets = FMV under §334(a).
  Step 5: Allocate basis under §1060 if trade or business.

DOUBLE TAX: Target §336 gain (corporate rate) + Buyer §331 gain/loss (capital rate).
Non-corporate buyer only — if buyer is a corporation with 80%+, §332 applies instead.

Authority: IRC §331(a), §334(a), §336(a); Reg. §1.331-1, §1.334-1;
           Reg. §301.7701-3(g)(1)(ii)-(iii)
"""
from dataclasses import dataclass, field
from decimal import Decimal

from app.shared.decimal_utils import ZERO
from app.shared.models import TaxInput, AssetDetail
from app.engine.allocations.residual_1060 import allocate_residual, AllocationResult


@dataclass
class AssetLiquidationDetail:
    """Per-asset §336(a) gain at target level."""
    description: str = ""
    asset_class: str = ""
    fmv: Decimal = ZERO
    tax_basis: Decimal = ZERO
    gain_loss: Decimal = ZERO
    # Character
    ordinary_component: Decimal = ZERO
    section_1231_component: Decimal = ZERO
    capital_component: Decimal = ZERO


@dataclass
class Sec331Result:
    """Complete Section 4.8 computation output."""
    # Target level — §336(a)
    target_asset_results: list[AssetLiquidationDetail] = field(default_factory=list)
    target_total_gain: Decimal = ZERO
    target_tax: Decimal = ZERO

    # Buyer level — §331
    buyer_amount_received: Decimal = ZERO  # FMV of assets - liabilities - target tax
    buyer_stock_basis: Decimal = ZERO
    buyer_gain_loss: Decimal = ZERO

    # Buyer basis — §334(a) FMV
    buyer_asset_basis_total: Decimal = ZERO  # = aggregate FMV
    allocation: AllocationResult = field(default_factory=AllocationResult)

    # Summary
    total_double_tax: Decimal = ZERO  # target_tax + buyer_tax (if gain)

    warnings: list[str] = field(default_factory=list)
    intermediates: dict = field(default_factory=dict)


def compute_331_liquidation(tax_input: TaxInput) -> Sec331Result:
    """
    Run Section 4.8 — Stock purchase + taxable §331 liquidation.

    CRITICAL: Target tax is computed FIRST. It reduces the amount distributed
    to the buyer, which in turn affects the buyer's §331 gain/loss.
    """
    ti = tax_input
    warnings = []
    intermediates = {}

    corp_rate = ti.federal_corporate_rate or Decimal("0.21")
    cap_gains_rate = ti.federal_capital_gains_rate or Decimal("0.20")

    # Step 1: Target §336(a) gain per asset
    asset_results = []
    target_total_gain = ZERO
    aggregate_fmv = ZERO

    for asset in ti.asset_classes:
        gain = asset.fmv - asset.tax_basis
        aggregate_fmv += asset.fmv

        # Character determination
        ordinary = ZERO
        s1231 = ZERO
        capital = ZERO
        dep_taken = asset.depreciation_taken or ZERO

        if asset.asset_class == "IV":
            ordinary = gain  # Inventory — all ordinary
        elif asset.asset_class in ("V", "VI"):
            recapture = min(dep_taken, max(ZERO, gain))
            ordinary = recapture
            s1231 = gain - recapture
        elif asset.asset_class == "VII":
            s1231 = gain  # Goodwill — §1231
        elif asset.asset_class in ("I", "II", "III"):
            ordinary = gain  # Cash, securities, receivables
        else:
            capital = gain

        asset_results.append(AssetLiquidationDetail(
            description=asset.description,
            asset_class=asset.asset_class,
            fmv=asset.fmv,
            tax_basis=asset.tax_basis,
            gain_loss=gain,
            ordinary_component=ordinary,
            section_1231_component=s1231,
            capital_component=capital,
        ))
        target_total_gain += gain

    # Target tax — flat corporate rate on all gain
    target_tax = max(ZERO, target_total_gain) * corp_rate

    intermediates["aggregate_fmv"] = str(aggregate_fmv)
    intermediates["target_total_gain"] = str(target_total_gain)
    intermediates["target_tax"] = str(target_tax)

    # Step 2: Buyer's amount received in liquidation
    # Net amount = FMV of assets - liabilities - target's tax (reduces cash available)
    liabilities = ti.liabilities_assumed or ZERO
    buyer_amount_received = aggregate_fmv - liabilities - target_tax

    intermediates["buyer_amount_received"] = str(buyer_amount_received)

    # Step 3: Buyer's §331 gain/loss
    buyer_stock_basis = ti.purchase_price  # Stock basis = what buyer paid
    buyer_gain_loss = buyer_amount_received - buyer_stock_basis

    intermediates["buyer_stock_basis"] = str(buyer_stock_basis)
    intermediates["buyer_gain_loss"] = str(buyer_gain_loss)

    # Buyer's §331 tax (capital gain/loss)
    buyer_tax = ZERO
    if buyer_gain_loss > ZERO:
        buyer_tax = buyer_gain_loss * cap_gains_rate

    # Step 4-5: Buyer's basis = FMV under §334(a), allocated per §1060
    # Total consideration for allocation = aggregate FMV (buyer takes FMV basis)
    allocation = allocate_residual(aggregate_fmv, ti.asset_classes)

    total_double_tax = target_tax + buyer_tax

    warnings.append(
        "DOUBLE TAX: Target §336(a) gain taxed at corporate rate + "
        "Buyer §331 gain/loss taxed at capital gains rate."
    )
    if buyer_gain_loss < ZERO:
        warnings.append(
            f"Buyer has §331 LOSS of ${abs(buyer_gain_loss)}. "
            "Capital loss subject to limitations (§1211/§1212)."
        )
    warnings.append("Compare to §338(h)(10) or §336(e) — may produce single-level tax.")

    return Sec331Result(
        target_asset_results=asset_results,
        target_total_gain=target_total_gain,
        target_tax=target_tax,
        buyer_amount_received=buyer_amount_received,
        buyer_stock_basis=buyer_stock_basis,
        buyer_gain_loss=buyer_gain_loss,
        buyer_asset_basis_total=aggregate_fmv,
        allocation=allocation,
        total_double_tax=total_double_tax,
        warnings=warnings,
        intermediates=intermediates,
    )
