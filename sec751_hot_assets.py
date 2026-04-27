"""
§1366(f)(2) Character-Bucket Pass-Through — spec v10.7 Section 4.3 Step 6.

The §1374 BIG tax is treated as a LOSS sustained by the S corporation.
This loss must be allocated proportionately among the recognized built-in
gain character buckets THAT GAVE RISE TO THE TAX — not among the net
deemed-sale items.

The distinction matters: if ordinary RBIG = $8M and capital net = $2M
(from $5M RBIG minus $3M RBIL), the loss allocation base should be
$8M ordinary + $5M capital = $13M total positive RBIG, not $8M + $2M = $10M.

Authority: §1366(f)(2); Reg. §1.1366-1; Reg. §1.338(h)(10)-1(d)(5)(i)
"""
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional

from app.shared.decimal_utils import ZERO


@dataclass
class CharacterBucket:
    """Income/loss by character type."""
    ordinary: Decimal = ZERO
    section_1231: Decimal = ZERO
    capital: Decimal = ZERO

    @property
    def total(self) -> Decimal:
        return self.ordinary + self.section_1231 + self.capital


@dataclass
class ShareholderPassThrough:
    """Per-shareholder §1366 pass-through with character preservation."""
    name: str = ""
    ownership_pct: Decimal = ZERO

    # Gross deemed sale items by character (§1367(a)(1) increases)
    gross_income: CharacterBucket = field(default_factory=CharacterBucket)

    # BIG tax loss items by character (§1367(a)(2)(B) decreases)
    big_tax_loss: CharacterBucket = field(default_factory=CharacterBucket)

    # Net basis adjustment (must equal gross - BIG tax loss)
    net_basis_adjustment: Decimal = ZERO

    # Basis after §1367
    original_basis: Decimal = ZERO
    adjusted_basis: Decimal = ZERO

    # §331 deemed liquidation
    liquidation_proceeds: Decimal = ZERO
    liquidation_gain: Decimal = ZERO  # always capital character


def compute_1366f2_passthrough(
    gross_ordinary: Decimal,
    gross_section_1231: Decimal,
    gross_capital: Decimal,
    big_tax: Decimal,
    shareholder_name: str = "",
    shareholder_pct: Decimal = Decimal("100"),
    shareholder_basis: Decimal = ZERO,
    liquidation_proceeds: Decimal = ZERO,
    # Optional: explicit loss allocation base (positive RBIG buckets).
    # If not provided, falls back to gross income buckets.
    # When provided, BIG-tax loss is allocated proportionally to these
    # positive gain buckets — the items that "gave rise to the tax."
    loss_alloc_base_ordinary: Optional[Decimal] = None,
    loss_alloc_base_section_1231: Optional[Decimal] = None,
    loss_alloc_base_capital: Optional[Decimal] = None,
) -> ShareholderPassThrough:
    """
    Compute §1366(f)(2) character-bucket pass-through for one shareholder.

    BIG tax loss allocation uses the loss_alloc_base if provided (positive RBIG
    buckets), otherwise falls back to gross income totals. This ensures the loss
    is allocated among the items that generated the tax, not among netted amounts.
    """
    pct = shareholder_pct / Decimal("100") if shareholder_pct > Decimal("1") else shareholder_pct

    # Shareholder's share of gross deemed sale items
    gross = CharacterBucket(
        ordinary=gross_ordinary * pct,
        section_1231=gross_section_1231 * pct,
        capital=gross_capital * pct,
    )

    # Determine loss allocation base
    base_ord = loss_alloc_base_ordinary if loss_alloc_base_ordinary is not None else gross_ordinary
    base_1231 = loss_alloc_base_section_1231 if loss_alloc_base_section_1231 is not None else gross_section_1231
    base_cap = loss_alloc_base_capital if loss_alloc_base_capital is not None else gross_capital
    total_loss_base = base_ord + base_1231 + base_cap

    big_tax_share = big_tax * pct

    if total_loss_base > ZERO and big_tax_share > ZERO:
        loss = CharacterBucket(
            ordinary=big_tax_share * base_ord / total_loss_base,
            section_1231=big_tax_share * base_1231 / total_loss_base,
            capital=big_tax_share * base_cap / total_loss_base,
        )
    else:
        loss = CharacterBucket()

    # Net basis adjustment
    net_adjustment = gross.total - loss.total

    # §1367 basis adjustment
    adjusted_basis = shareholder_basis + gross.total - loss.total

    # §331 deemed liquidation gain (capital character)
    liq_proceeds = liquidation_proceeds * pct
    liq_gain = liq_proceeds - adjusted_basis

    return ShareholderPassThrough(
        name=shareholder_name,
        ownership_pct=shareholder_pct,
        gross_income=gross,
        big_tax_loss=loss,
        net_basis_adjustment=net_adjustment,
        original_basis=shareholder_basis,
        adjusted_basis=adjusted_basis,
        liquidation_proceeds=liq_proceeds,
        liquidation_gain=liq_gain,
    )
