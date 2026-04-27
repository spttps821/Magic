"""
Section 6 — Buyer Depreciation & Amortization Projection.

Spec v10.7 Section 6:
  - Bonus depreciation: 100% permanent for ≤20-year tangible (OBBBA §70301)
  - §197 intangibles: 15-year SL, mid-month convention, first-year proration
  - Real property: 27.5/39-year SL, mid-month convention, first-year proration
  - Land/inventory/financials: no depreciation
  - Short year proration for deemed asset sales
  - NPV of total tax shield

Authority: §168, §197; Reg. §1.168(k)-2; OBBBA §70301; Notice 2026-11
"""
from dataclasses import dataclass, field
from decimal import Decimal
from datetime import date
from calendar import monthrange
from typing import Optional

from app.shared.decimal_utils import ZERO, ONE, to_decimal
from app.engine.allocations.residual_1060 import AllocationResult, AssetAllocationDetail


MACRS_RECOVERY = {
    "3_year": 3, "5_year": 5, "7_year": 7, "10_year": 10,
    "15_year": 15, "20_year": 20,
    "27.5_year": Decimal("27.5"), "39_year": 39,
    "197": 15,
}

BONUS_ELIGIBLE_CLASSES = {"3_year", "5_year", "7_year", "10_year", "15_year", "20_year"}


@dataclass
class AssetDASchedule:
    """Per-asset depreciation/amortization schedule."""
    description: str = ""
    asset_class: str = ""
    allocated_basis: Decimal = ZERO
    recovery_method: str = ""
    recovery_period_years: Decimal = ZERO
    annual_deductions: list[Decimal] = field(default_factory=list)
    total_deductions: Decimal = ZERO  # sum of projected schedule, NOT full basis
    remaining_unprojected_basis: Decimal = ZERO  # basis beyond the projection horizon
    bonus_amount: Decimal = ZERO
    regular_first_year: Decimal = ZERO
    first_year_proration: Decimal = ONE
    notes: str = ""


@dataclass
class BuyerDAResult:
    """Complete Section 6 output."""
    asset_schedules: list[AssetDASchedule] = field(default_factory=list)
    year_totals: dict[int, Decimal] = field(default_factory=dict)  # capped at projection_years
    total_deductions: Decimal = ZERO  # full-life total across all assets (= sum of all basis)
    total_remaining_unprojected: Decimal = ZERO  # reserved; ZERO when schedules cover full life
    npv_tax_shield: Decimal = ZERO  # NPV capped at projection_years
    projection_years: int = 15
    warnings: list[str] = field(default_factory=list)


def compute_buyer_da(
    tax_input,
    allocation: AllocationResult,
    projection_years: int = 15,
) -> BuyerDAResult:
    """Compute buyer D&A projection per spec Section 6."""
    warnings = []
    asset_schedules = []
    year_totals: dict[int, Decimal] = {y: ZERO for y in range(1, projection_years + 1)}
    total_deductions = ZERO

    transaction_date = _parse_date(tax_input.transaction_date)

    for detail in allocation.asset_details:
        schedule = _compute_asset_schedule(detail, transaction_date, projection_years)
        asset_schedules.append(schedule)
        total_deductions += schedule.total_deductions
        for i, deduction in enumerate(schedule.annual_deductions):
            year_num = i + 1
            if year_num <= projection_years:
                year_totals[year_num] = year_totals[year_num] + deduction

    total_remaining = sum(s.remaining_unprojected_basis for s in asset_schedules)

    # Check if any asset's schedule extends beyond projection_years
    max_schedule_len = max((len(s.annual_deductions) for s in asset_schedules), default=0)
    beyond_projection = sum(
        sum(s.annual_deductions[projection_years:])
        for s in asset_schedules
        if len(s.annual_deductions) > projection_years
    )

    # Discount-rate fallback aligned to TaxInput.discount_rate default (0.08).
    # Before Package 16, this fallback was 0.10 while TaxInput defaulted to 0.08,
    # so the cataloged fallback never actually bound in practice and appeared as
    # a user_overridden=True entry in the Package 15 sufficiency manifest even
    # for pristine inputs. Aligning to 0.08 eliminates the phantom override and
    # makes the manifest reflect reality. See claude-md-drafting-brief.md §13.3
    # (Package 15) and §13.4 (Package 16) for the full history.
    discount_rate = getattr(tax_input, 'discount_rate', None) or Decimal("0.08")
    corporate_rate = tax_input.federal_corporate_rate or Decimal("0.21")
    npv = _compute_npv_tax_shield(year_totals, corporate_rate, discount_rate, projection_years)

    if beyond_projection > ZERO:
        warnings.append(
            f"NPV and year_totals cover {projection_years} years. "
            f"${beyond_projection} of deductions in Years {projection_years + 1}–{max_schedule_len} "
            f"are in the schedule but excluded from NPV."
        )

    return BuyerDAResult(
        asset_schedules=asset_schedules,
        year_totals=year_totals,
        total_deductions=total_deductions,
        total_remaining_unprojected=total_remaining,
        npv_tax_shield=npv,
        projection_years=projection_years,
        warnings=warnings,
    )


def _compute_asset_schedule(detail, transaction_date, projection_years):
    """Compute D&A schedule for one asset."""
    basis = detail.allocated_basis
    cls = detail.asset_class
    macrs = detail.macrs_class or _infer_macrs_class(cls)

    if basis <= ZERO:
        return AssetDASchedule(description=detail.description, asset_class=cls,
                               allocated_basis=basis, recovery_method="none",
                               notes="Zero or negative basis — no depreciation")

    if cls in ("I", "II", "III") or macrs == "land":
        return AssetDASchedule(description=detail.description, asset_class=cls,
                               allocated_basis=basis, recovery_method="none",
                               notes="Non-depreciable asset (cash/securities/receivables/land)")

    if cls == "IV":
        return AssetDASchedule(description=detail.description, asset_class=cls,
                               allocated_basis=basis, recovery_method="none",
                               notes="Inventory — recovered through COGS when sold")

    if cls in ("VI", "VII"):
        return _schedule_197(detail, basis, transaction_date, projection_years)

    if macrs in BONUS_ELIGIBLE_CLASSES:
        return _schedule_bonus(detail, basis, macrs, projection_years)

    if macrs in ("27.5_year", "39_year"):
        return _schedule_real_property(detail, basis, macrs, transaction_date, projection_years)

    return _schedule_bonus(detail, basis, "7_year", projection_years)


def _schedule_bonus(detail, basis, macrs, projection_years):
    """100% bonus depreciation — entire basis in Year 1."""
    deductions = [basis] + [ZERO] * (projection_years - 1)
    return AssetDASchedule(
        description=detail.description, asset_class=detail.asset_class,
        allocated_basis=basis, recovery_method="bonus_100pct",
        recovery_period_years=Decimal(str(MACRS_RECOVERY.get(macrs, 7))),
        annual_deductions=deductions, total_deductions=basis,
        bonus_amount=basis, regular_first_year=ZERO, first_year_proration=ONE,
        notes=f"100% bonus depreciation (OBBBA §70301). MACRS class: {macrs}",
    )


def _schedule_197(detail, basis, transaction_date, projection_years):
    """§197 intangible — 15-year SL with mid-month first-year proration.
    Schedule extends to full recovery life including stub year when proration < 1."""
    annual = basis / Decimal("15")
    proration = _mid_month_proration(transaction_date)
    first_year = annual * proration
    has_stub = proration < ONE
    # Full life = 15 years + 1 stub year when prorated; schedule covers the longer of
    # projection_years or full life so the stub is never silently dropped.
    full_life_years = 16 if has_stub else 15
    schedule_years = max(projection_years, full_life_years)
    deductions = []
    remaining = basis

    for year in range(1, schedule_years + 1):
        if remaining <= ZERO:
            deductions.append(ZERO)
        elif year == 1:
            amt = min(first_year, remaining)
            deductions.append(amt)
            remaining -= amt
        elif year <= 15:
            amt = min(annual, remaining)
            deductions.append(amt)
            remaining -= amt
        elif year == 16 and remaining > ZERO:
            # Final stub year — recover the prorated shortfall from Year 1
            deductions.append(remaining)
            remaining = ZERO
        else:
            deductions.append(ZERO)

    # Normalize: ensure schedule sums exactly to basis (Decimal repeating-division fix)
    actual_sum = sum(deductions)
    if actual_sum != basis and actual_sum > ZERO:
        for i in range(len(deductions) - 1, -1, -1):
            if deductions[i] > ZERO:
                deductions[i] += (basis - actual_sum)
                break

    return AssetDASchedule(
        description=detail.description, asset_class=detail.asset_class,
        allocated_basis=basis, recovery_method="sl_197",
        recovery_period_years=Decimal("15"),
        annual_deductions=deductions, total_deductions=basis,
        remaining_unprojected_basis=ZERO,
        bonus_amount=ZERO, regular_first_year=first_year,
        first_year_proration=proration,
        notes=f"§197 intangible — 15-year SL. Mid-month proration: {proration:.4f}. NOT eligible for bonus.",
    )


def _schedule_real_property(detail, basis, macrs, transaction_date, projection_years):
    """Real property — SL over 27.5 or 39 years, mid-month first-year proration.
    Schedule extends to full recovery life including stub year."""
    period = MACRS_RECOVERY[macrs]
    annual = basis / Decimal(str(period))
    proration = _mid_month_proration(transaction_date)
    first_year = annual * proration
    full_years = int(period)
    has_stub = proration < ONE
    full_life_years = full_years + 1 if has_stub else full_years
    schedule_years = max(projection_years, full_life_years)
    deductions = []
    remaining = basis

    for year in range(1, schedule_years + 1):
        if remaining <= ZERO:
            deductions.append(ZERO)
        elif year == 1:
            amt = min(first_year, remaining)
            deductions.append(amt)
            remaining -= amt
        elif year <= full_years:
            amt = min(annual, remaining)
            deductions.append(amt)
            remaining -= amt
        elif year == full_years + 1 and remaining > ZERO:
            # Final stub year
            deductions.append(remaining)
            remaining = ZERO
        else:
            deductions.append(ZERO)

    # Normalize: ensure schedule sums exactly to basis (Decimal repeating-division fix)
    actual_sum = sum(deductions)
    if actual_sum != basis and actual_sum > ZERO:
        for i in range(len(deductions) - 1, -1, -1):
            if deductions[i] > ZERO:
                deductions[i] += (basis - actual_sum)
                break

    return AssetDASchedule(
        description=detail.description, asset_class=detail.asset_class,
        allocated_basis=basis, recovery_method="sl_macrs",
        recovery_period_years=Decimal(str(period)),
        annual_deductions=deductions, total_deductions=basis,
        remaining_unprojected_basis=ZERO,
        bonus_amount=ZERO, regular_first_year=first_year,
        first_year_proration=proration,
        notes=f"Real property — {period}-year SL, mid-month. Proration: {proration:.4f}. NOT eligible for bonus.",
    )


def _mid_month_proration(transaction_date) -> Decimal:
    """
    Mid-month convention first-year proration factor.

    Property placed in service mid-month gets half the month of placement
    plus all remaining months in the year, divided by 12.

    Example: Sept 15 placement → 0.5 months (Sept) + 3 months (Oct-Dec) = 3.5/12
    """
    if transaction_date is None:
        return ONE  # No date → assume full year

    if isinstance(transaction_date, str):
        try:
            transaction_date = date.fromisoformat(transaction_date)
        except (ValueError, TypeError):
            return ONE

    month = transaction_date.month
    months_remaining = Decimal(str(12 - month))
    half_month = Decimal("0.5")
    return (months_remaining + half_month) / Decimal("12")


def _infer_macrs_class(asset_class: str) -> str:
    if asset_class in ("VI", "VII"):
        return "197"
    elif asset_class == "V":
        return "7_year"
    return "7_year"


def _parse_date(d):
    if d is None:
        return None
    if isinstance(d, date):
        return d
    if isinstance(d, str):
        try:
            return date.fromisoformat(d)
        except (ValueError, TypeError):
            return None
    return None


def _compute_npv_tax_shield(year_totals, corporate_rate, discount_rate, projection_years):
    npv = ZERO
    for year in range(1, projection_years + 1):
        deduction = year_totals.get(year, ZERO)
        tax_saving = deduction * corporate_rate
        discount_factor = ONE / (ONE + discount_rate) ** year
        npv += tax_saving * discount_factor
    return npv
