"""
Section 4.7 — Plain Stock Sale, No Election (R-STOCK-NOELECT).

Spec v10.7 Section 4.7 computation steps:
  Step 1: Buyer's outside basis = Cash + FMV_property + Capitalized costs
  Step 2: Inside basis UNCHANGED — no adjustment
  Step 3: Seller §1001 gain/loss = Amount realized - Adjusted basis in stock
  Step 4: Target attributes transfer (NOLs subject to §382)

This is the simplest computation path — no deemed asset sale,
no election, no §1366 pass-through. Pure stock transaction.

Authority: IRC §1001, §1012; Reg. §1.263(a)-5; IRC §382, §383
"""
from dataclasses import dataclass, field
from decimal import Decimal

from app.shared.decimal_utils import ZERO
from app.shared.models import TaxInput


@dataclass
class ShareholderStockResult:
    """Per-shareholder stock sale result."""
    name: str = ""
    ownership_pct: Decimal = ZERO
    sale_proceeds: Decimal = ZERO
    stock_basis: Decimal = ZERO
    gain_loss: Decimal = ZERO
    character: str = "capital_gain"  # always capital for stock


@dataclass
class StockNoElectionResult:
    """Complete Section 4.7 computation output."""
    # Buyer
    buyer_outside_basis: Decimal = ZERO

    # Inside basis
    inside_basis_unchanged: bool = True

    # Seller(s)
    shareholder_results: list[ShareholderStockResult] = field(default_factory=list)
    total_seller_gain: Decimal = ZERO

    # §382 note
    section_382_applies: bool = False

    warnings: list[str] = field(default_factory=list)
    intermediates: dict = field(default_factory=dict)


def compute_stock_no_election(tax_input: TaxInput) -> StockNoElectionResult:
    """
    Run Section 4.7 — plain stock sale, no election.

    Key: NO inside step-up. NO §1366 pass-through. Pure §1001 stock gain/loss.
    """
    ti = tax_input
    warnings = []
    intermediates = {}

    # Step 1: Buyer's outside basis
    buyer_outside_basis = (
        ti.purchase_price
        + ti.transaction_costs_buyer
    )
    intermediates["buyer_outside_basis"] = str(buyer_outside_basis)

    # Step 2: Inside basis unchanged
    warnings.append("NO inside step-up. Buyer continues target's existing depreciation schedules.")

    # Step 3: Seller gain/loss
    shareholder_results = []
    total_seller_gain = ZERO

    if ti.shareholder_list:
        # Per-shareholder computation
        for sh in ti.shareholder_list:
            proceeds = ti.purchase_price * sh.pct / Decimal("100")
            gain = proceeds - sh.stock_basis
            result = ShareholderStockResult(
                name=sh.name,
                ownership_pct=sh.pct,
                sale_proceeds=proceeds,
                stock_basis=sh.stock_basis,
                gain_loss=gain,
                character="capital_gain" if gain >= ZERO else "capital_loss",
            )
            shareholder_results.append(result)
            total_seller_gain += gain
    else:
        # Single-seller simplified
        gain = ti.purchase_price - ZERO  # no basis info without shareholders
        result = ShareholderStockResult(
            name="Seller (aggregate)",
            ownership_pct=Decimal("100"),
            sale_proceeds=ti.purchase_price,
            stock_basis=ZERO,
            gain_loss=gain,
            character="capital_gain" if gain >= ZERO else "capital_loss",
        )
        shareholder_results.append(result)
        total_seller_gain = gain
        warnings.append("No shareholder_list provided — seller basis defaulted to zero.")

    intermediates["total_seller_gain"] = str(total_seller_gain)

    # Step 4: §382 note
    section_382_applies = ti.percent_acquired >= Decimal("50")
    if section_382_applies:
        warnings.append("§382 ownership change likely triggered. Target NOLs subject to annual limitation.")

    return StockNoElectionResult(
        buyer_outside_basis=buyer_outside_basis,
        inside_basis_unchanged=True,
        shareholder_results=shareholder_results,
        total_seller_gain=total_seller_gain,
        section_382_applies=section_382_applies,
        warnings=warnings,
        intermediates=intermediates,
    )
