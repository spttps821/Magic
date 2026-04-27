"""
Section 4.5C — §734(b) Adjustments on Distributions (R-734b-Adjustment).

Spec v10.7 Section 4.5C computation steps:
  Step 1: INCREASE basis if distributee recognizes gain or distributed property
          basis exceeds basis to distributee.
  Step 2: DECREASE basis if distributee recognizes loss or distributed property
          basis to distributee exceeds basis to partnership.
  Step 3: Allocate adjustment among remaining partnership property under §755.

Authority: IRC §734(a)-(d); Treas. Reg. §1.734-1(a)-(c); Treas. Reg. §1.755-1(c)
"""
from dataclasses import dataclass, field
from decimal import Decimal

from app.shared.decimal_utils import ZERO
from app.shared.models import TaxInput

SUBSTANTIAL_BASIS_REDUCTION = Decimal("250000")


@dataclass
class DistributionDetail:
    """Detail about the triggering distribution."""
    description: str = ""
    distributee_gain_recognized: Decimal = ZERO
    distributee_loss_recognized: Decimal = ZERO
    basis_to_partnership: Decimal = ZERO
    basis_to_distributee: Decimal = ZERO
    basis_excess: Decimal = ZERO  # positive = increase; negative = decrease


@dataclass
class Sec734bResult:
    """Complete Section 4.5C computation output."""
    distribution_detail: DistributionDetail = field(default_factory=DistributionDetail)

    # Adjustment
    adjustment_type: str = ""  # "increase", "decrease", "none"
    adjustment_amount: Decimal = ZERO

    # Mandatory check
    substantial_basis_reduction: bool = False
    mandatory_without_754: bool = False

    warnings: list[str] = field(default_factory=list)
    intermediates: dict = field(default_factory=dict)


def compute_734b_adjustment(
    tax_input: TaxInput,
    distributee_gain: Decimal = ZERO,
    distributee_loss: Decimal = ZERO,
    basis_to_partnership: Decimal = ZERO,
    basis_to_distributee: Decimal = ZERO,
) -> Sec734bResult:
    """
    Run Section 4.5C — §734(b) adjustment on distribution.

    Requires distribution-specific inputs that are not in the standard TaxInput.
    These are passed directly since they come from the distribution event.
    """
    warnings = []
    intermediates = {}

    detail = DistributionDetail(
        distributee_gain_recognized=distributee_gain,
        distributee_loss_recognized=distributee_loss,
        basis_to_partnership=basis_to_partnership,
        basis_to_distributee=basis_to_distributee,
    )

    increase = ZERO
    decrease = ZERO

    # Step 1: INCREASE
    if distributee_gain > ZERO:
        increase += distributee_gain
    basis_excess_increase = basis_to_partnership - basis_to_distributee
    if basis_excess_increase > ZERO:
        increase += basis_excess_increase

    # Step 2: DECREASE
    if distributee_loss > ZERO:
        decrease += distributee_loss
    basis_excess_decrease = basis_to_distributee - basis_to_partnership
    if basis_excess_decrease > ZERO:
        decrease += basis_excess_decrease

    # Net
    if increase > ZERO and decrease == ZERO:
        adjustment_type = "increase"
        adjustment_amount = increase
    elif decrease > ZERO and increase == ZERO:
        adjustment_type = "decrease"
        adjustment_amount = -decrease  # negative
    elif increase > ZERO and decrease > ZERO:
        # Both — net them
        net = increase - decrease
        adjustment_type = "increase" if net > ZERO else "decrease"
        adjustment_amount = net
    else:
        adjustment_type = "none"
        adjustment_amount = ZERO

    detail.basis_excess = increase - decrease
    intermediates["increase"] = str(increase)
    intermediates["decrease"] = str(decrease)
    intermediates["net_adjustment"] = str(adjustment_amount)

    # Mandatory check: substantial basis reduction (>$250K)
    substantial = abs(adjustment_amount) > SUBSTANTIAL_BASIS_REDUCTION and adjustment_amount < ZERO
    mandatory_without_754 = substantial and not (tax_input.section_754_election or False)

    if adjustment_type == "increase":
        warnings.append(
            f"§734(b) INCREASE of ${adjustment_amount} to remaining partnership property. "
            "Allocate under §755."
        )
    elif adjustment_type == "decrease":
        warnings.append(
            f"§734(b) DECREASE of ${abs(adjustment_amount)} to remaining partnership property. "
            "Allocate under §755. Basis cannot go below zero."
        )
    else:
        warnings.append("No §734(b) adjustment — distribution did not trigger increase or decrease.")

    if mandatory_without_754:
        warnings.append(
            "MANDATORY: Substantial basis reduction exceeds $250K. "
            "§734(b) adjustment required even without §754 election."
        )

    return Sec734bResult(
        distribution_detail=detail,
        adjustment_type=adjustment_type,
        adjustment_amount=adjustment_amount,
        substantial_basis_reduction=substantial,
        mandatory_without_754=mandatory_without_754,
        warnings=warnings,
        intermediates=intermediates,
    )
