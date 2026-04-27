"""
Section 4.5E — Subsequent Transfer Rules for §743(b) (R-743b-SubsequentTransfer).

Spec v10.7 Section 4.5E:
  - New transferee's §743(b) adjustment is determined FRESH — prior transferee's
    adjustment is ignored (Reg. §1.743-1(f))
  - For gifts: donee receives the donor's §743(b) adjustment (no new computation)
  - For death: estate/beneficiary gets a NEW §743(b) based on date-of-death FMV
  - Partial transfers: §743(b) allocated proportionally to transferred portion

Authority: Treas. Reg. §1.743-1(f) (subsequent transfers); §1.743-1(g) (death)
"""
from dataclasses import dataclass, field
from decimal import Decimal

from app.shared.decimal_utils import ZERO
from app.shared.models import TaxInput


@dataclass
class SubsequentTransferResult:
    """Complete Section 4.5E computation output."""
    transfer_type: str = ""  # "sale", "gift", "death", "partial"

    # For sale: fresh §743(b) computation
    new_outside_basis: Decimal = ZERO
    new_inside_share: Decimal = ZERO
    new_743b_adjustment: Decimal = ZERO

    # For gift: inherited adjustment
    donor_adjustment_carried: Decimal = ZERO

    # For death: fresh adjustment at DOD FMV
    dod_fmv_basis: Decimal = ZERO
    dod_743b_adjustment: Decimal = ZERO

    # For partial: proportional allocation
    transfer_fraction: Decimal = ZERO
    allocated_adjustment: Decimal = ZERO

    warnings: list[str] = field(default_factory=list)
    intermediates: dict = field(default_factory=dict)


def compute_subsequent_transfer(
    tax_input: TaxInput,
    transfer_type: str = "sale",
    prior_743b_adjustment: Decimal = ZERO,
    transfer_fraction: Decimal = ZERO,
    dod_fmv: Decimal = ZERO,
) -> SubsequentTransferResult:
    """
    Run Section 4.5E — subsequent transfer rules.

    Determines how the §743(b) adjustment is treated on a subsequent transfer
    of the partnership interest.
    """
    ti = tax_input
    warnings = []
    intermediates = {}

    result = SubsequentTransferResult(transfer_type=transfer_type)

    if transfer_type == "sale":
        # Fresh computation — ignore prior transferee's adjustment
        pct = (ti.percent_acquired or Decimal("100")) / Decimal("100")
        buyer_share_of_liabilities = ti.liabilities_assumed or ZERO
        new_outside = ti.purchase_price + buyer_share_of_liabilities + ti.transaction_costs_buyer

        total_basis = sum(a.tax_basis for a in ti.asset_classes)
        new_inside = ti.partnership_inside_basis_share or (total_basis * pct)

        new_743b = new_outside - new_inside

        result.new_outside_basis = new_outside
        result.new_inside_share = new_inside
        result.new_743b_adjustment = new_743b

        intermediates["new_outside_basis"] = str(new_outside)
        intermediates["new_inside_share"] = str(new_inside)
        intermediates["new_743b"] = str(new_743b)

        warnings.append(
            "New transferee's §743(b) is computed FRESH. "
            f"Prior transferee's adjustment of ${prior_743b_adjustment} is ignored "
            "(Reg. §1.743-1(f))."
        )

    elif transfer_type == "gift":
        # Donee inherits donor's §743(b) adjustment
        result.donor_adjustment_carried = prior_743b_adjustment
        intermediates["donor_adjustment_carried"] = str(prior_743b_adjustment)

        warnings.append(
            f"Gift transfer: donee inherits donor's §743(b) adjustment of "
            f"${prior_743b_adjustment}. No new computation (Reg. §1.743-1(f))."
        )

    elif transfer_type == "death":
        # Fresh §743(b) based on date-of-death FMV
        total_basis = sum(a.tax_basis for a in ti.asset_classes)
        pct = (ti.percent_acquired or Decimal("100")) / Decimal("100")
        new_inside = ti.partnership_inside_basis_share or (total_basis * pct)

        dod_743b = dod_fmv - new_inside

        result.dod_fmv_basis = dod_fmv
        result.dod_743b_adjustment = dod_743b

        intermediates["dod_fmv"] = str(dod_fmv)
        intermediates["dod_743b"] = str(dod_743b)

        warnings.append(
            f"Death transfer: fresh §743(b) adjustment of ${dod_743b} "
            f"based on date-of-death FMV of ${dod_fmv} (Reg. §1.743-1(g))."
        )

    elif transfer_type == "partial":
        # Proportional allocation to transferred portion
        allocated = prior_743b_adjustment * transfer_fraction

        result.transfer_fraction = transfer_fraction
        result.allocated_adjustment = allocated

        intermediates["transfer_fraction"] = str(transfer_fraction)
        intermediates["allocated_adjustment"] = str(allocated)

        warnings.append(
            f"Partial transfer: ${allocated} of prior §743(b) adjustment "
            f"(${prior_743b_adjustment} × {transfer_fraction}) allocated to "
            "transferred portion."
        )

    result.warnings = warnings
    result.intermediates = intermediates
    return result
