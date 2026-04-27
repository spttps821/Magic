"""
§1060 Residual Method Allocation Waterfall — spec v10.7 Section 5.

Allocates total consideration among asset Classes I–VII in mandatory order.
Within each class, if consideration remaining < total FMV, allocate pro rata.
Class VII (goodwill) receives all remaining consideration.

Used by: Section 4.1 (direct asset), 4.2 (§338g), 4.3 (§338h10), 4.4 (§336e).

Authority: Reg. §1.338-6(b); Reg. §1.1060-1(c)(2)
"""
from dataclasses import dataclass, field
from decimal import Decimal

from app.shared.decimal_utils import ZERO, to_decimal, divide_or_zero
from app.shared.models import AssetDetail

# Mandatory class order per §1060
CLASS_ORDER = ["I", "II", "III", "IV", "V", "VI", "VII"]


@dataclass
class ClassAllocation:
    """Allocation result for one asset class."""
    asset_class: str
    total_fmv: Decimal = ZERO
    allocated_amount: Decimal = ZERO
    step_up: Decimal = ZERO
    total_basis: Decimal = ZERO
    is_pro_rata: bool = False
    assets: list = field(default_factory=list)


@dataclass
class AssetAllocationDetail:
    """Allocation result for one individual asset within a class."""
    description: str = ""
    asset_class: str = ""
    fmv: Decimal = ZERO
    prior_basis: Decimal = ZERO
    allocated_basis: Decimal = ZERO
    step_up: Decimal = ZERO
    depreciation_taken: Decimal = ZERO
    macrs_class: str | None = None
    depreciation_method: str | None = None


@dataclass
class AllocationResult:
    """Complete §1060 allocation output."""
    total_consideration: Decimal = ZERO
    class_allocations: list[ClassAllocation] = field(default_factory=list)
    asset_details: list[AssetAllocationDetail] = field(default_factory=list)
    is_bargain_purchase: bool = False
    residual_to_goodwill: Decimal = ZERO
    class_i_shortfall_ordinary_income: Decimal = ZERO
    warnings: list[str] = field(default_factory=list)


def allocate_residual(
    total_consideration: Decimal,
    assets: list[AssetDetail],
) -> AllocationResult:
    """
    Run the §1060 residual method waterfall per spec Section 5.

    Args:
        total_consideration: TC (purchase price + liabilities + costs) or AGUB/ADSP
        assets: list of AssetDetail objects with class, fmv, and tax_basis

    Returns:
        AllocationResult with per-class and per-asset allocation details.
    """
    tc = to_decimal(total_consideration)
    remaining = tc
    warnings = []

    # Group assets by class
    class_groups: dict[str, list[AssetDetail]] = {c: [] for c in CLASS_ORDER}
    for asset in assets:
        cls = asset.asset_class
        if cls in class_groups:
            class_groups[cls].append(asset)
        else:
            warnings.append(f"Asset '{asset.description}' has unrecognized class '{cls}' — skipped")

    class_allocations = []
    all_asset_details = []
    is_bargain = False

    for cls in CLASS_ORDER:
        cls_assets = class_groups[cls]
        total_fmv_in_class = sum(a.fmv for a in cls_assets)
        total_basis_in_class = sum(a.tax_basis for a in cls_assets)

        if cls == "VII":
            # Class VII gets ALL remaining consideration (residual)
            allocated = max(remaining, ZERO)
            is_pro_rata = False
        elif remaining >= total_fmv_in_class:
            # Enough consideration to fully allocate at FMV
            allocated = total_fmv_in_class
            is_pro_rata = False
        else:
            # Not enough — pro rata within this class
            allocated = max(remaining, ZERO)
            is_pro_rata = True
            if not is_bargain and total_fmv_in_class > ZERO:
                is_bargain = True

        # Per-asset allocation within this class
        asset_details_in_class = []
        for asset in cls_assets:
            if cls == "VII":
                # All residual to this asset (or pro rata if multiple Class VII assets)
                if total_fmv_in_class > ZERO:
                    share = divide_or_zero(asset.fmv, total_fmv_in_class)
                elif len(cls_assets) > 0:
                    # No FMV info — equal allocation among Class VII assets
                    share = divide_or_zero(Decimal("1"), Decimal(str(len(cls_assets))))
                else:
                    share = ZERO
                asset_allocated = allocated * share
            elif is_pro_rata:
                # Pro rata based on FMV
                share = divide_or_zero(asset.fmv, total_fmv_in_class)
                asset_allocated = allocated * share
            else:
                # Full FMV allocation
                asset_allocated = asset.fmv

            detail = AssetAllocationDetail(
                description=asset.description,
                asset_class=cls,
                fmv=asset.fmv,
                prior_basis=asset.tax_basis,
                allocated_basis=asset_allocated,
                step_up=asset_allocated - asset.tax_basis,
                depreciation_taken=asset.depreciation_taken,
                macrs_class=asset.macrs_class,
                depreciation_method=asset.depreciation_method,
            )
            asset_details_in_class.append(detail)
            all_asset_details.append(detail)

        class_alloc = ClassAllocation(
            asset_class=cls,
            total_fmv=total_fmv_in_class,
            allocated_amount=allocated,
            step_up=allocated - total_basis_in_class,
            total_basis=total_basis_in_class,
            is_pro_rata=is_pro_rata,
            assets=asset_details_in_class,
        )
        class_allocations.append(class_alloc)

        remaining = remaining - allocated

    # Residual tracking
    residual_goodwill = ZERO
    class_i_shortfall = ZERO
    for ca in class_allocations:
        if ca.asset_class == "VII":
            residual_goodwill = ca.allocated_amount
        if ca.asset_class == "I" and ca.allocated_amount < ca.total_fmv:
            class_i_shortfall = ca.total_fmv - ca.allocated_amount
            warnings.append(
                "CLASS I SHORTFALL: consideration did not cover Class I assets. "
                "Spec Section 5 requires ordinary-income recognition for the shortfall."
            )

    if is_bargain:
        warnings.append("BARGAIN PURCHASE: Total consideration < aggregate FMV. Some assets allocated below FMV.")

    if remaining < ZERO:
        warnings.append(f"Allocation overshoot: remaining = {remaining}. Check inputs.")

    return AllocationResult(
        total_consideration=tc,
        class_allocations=class_allocations,
        asset_details=all_asset_details,
        is_bargain_purchase=is_bargain,
        residual_to_goodwill=residual_goodwill,
        class_i_shortfall_ordinary_income=class_i_shortfall,
        warnings=warnings,
    )
