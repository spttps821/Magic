"""
Section 4.5D — §732(d) Substitute Basis Adjustment (R-732d-Adjustment).

Spec v10.7 Section 4.5D computation steps:
  Step 1: Determine what the §743(b) adjustment WOULD have been at the time
          of the original transfer.
  Step 2: Apply that hypothetical adjustment to the distributed property's basis.
  Step 3: ELECTIVE if distribution occurs within 2 years of transfer.
  Step 4: Beyond 2 years: MANDATORY only in gross-distortion cases per
          Reg. §1.732-1(d)(4).

NOTE: This is a SUBSTITUTE for §743(b), not an addition — applies only when
§754 was NOT in effect at the time of the transfer.

Authority: IRC §732(d); Treas. Reg. §1.732-1(d)
"""
from dataclasses import dataclass, field
from decimal import Decimal
from datetime import date

from app.shared.decimal_utils import ZERO
from app.shared.models import TaxInput


@dataclass
class Sec732dResult:
    """Complete Section 4.5D computation output."""
    # Hypothetical §743(b) reconstruction
    hypothetical_outside_basis: Decimal = ZERO
    hypothetical_inside_share: Decimal = ZERO
    hypothetical_743b_adjustment: Decimal = ZERO

    # Timing
    transfer_date: date | None = None
    distribution_date: date | None = None
    within_2_years: bool = True
    is_elective: bool = True  # True if within 2 years; mandatory only in distortion

    # Applied adjustment
    distributed_property_basis_before: Decimal = ZERO
    distributed_property_basis_after: Decimal = ZERO
    adjustment_applied: Decimal = ZERO

    warnings: list[str] = field(default_factory=list)
    intermediates: dict = field(default_factory=dict)


def compute_732d_adjustment(
    tax_input: TaxInput,
    distribution_date: date | None = None,
    distributed_property_basis: Decimal = ZERO,
) -> Sec732dResult:
    """
    Run Section 4.5D — §732(d) substitute basis adjustment.

    Reconstructs the hypothetical §743(b) that WOULD have applied at the
    time of the original transfer, and applies it to the distributed property.
    """
    ti = tax_input
    warnings = []
    intermediates = {}

    # Step 1: Reconstruct hypothetical §743(b)
    pct = (ti.percent_acquired or Decimal("100")) / Decimal("100")
    buyer_share_of_liabilities = ti.liabilities_assumed or ZERO
    hypothetical_outside = ti.purchase_price + buyer_share_of_liabilities + ti.transaction_costs_buyer

    total_basis = sum(a.tax_basis for a in ti.asset_classes)
    hypothetical_inside = ti.partnership_inside_basis_share or (total_basis * pct)

    hypothetical_743b = hypothetical_outside - hypothetical_inside

    intermediates["hypothetical_outside"] = str(hypothetical_outside)
    intermediates["hypothetical_inside"] = str(hypothetical_inside)
    intermediates["hypothetical_743b"] = str(hypothetical_743b)

    # Step 3-4: Timing test
    transfer_date = ti.transaction_date
    if isinstance(transfer_date, str):
        try:
            transfer_date = date.fromisoformat(transfer_date)
        except (ValueError, TypeError):
            transfer_date = None

    within_2_years = True
    is_elective = True
    if transfer_date and distribution_date:
        days = (distribution_date - transfer_date).days
        within_2_years = days <= 730  # ~2 years
        is_elective = within_2_years
        intermediates["days_since_transfer"] = str(days)

    # Step 2: Apply adjustment to distributed property basis
    # Only apply if within 2 years (elective) or if gross distortion (mandatory beyond 2 years)
    # Build 2 does not have a gross_distortion input — flag review instead
    if within_2_years:
        basis_after = distributed_property_basis + hypothetical_743b
        basis_after = max(ZERO, basis_after)
        adjustment_applied = basis_after - distributed_property_basis
    else:
        # Beyond 2 years: do NOT apply adjustment unless gross distortion confirmed
        basis_after = distributed_property_basis
        adjustment_applied = ZERO

    intermediates["basis_before"] = str(distributed_property_basis)
    intermediates["basis_after"] = str(basis_after)

    if is_elective:
        warnings.append(
            "§732(d) is ELECTIVE (distribution within 2 years of transfer). "
            "Partner may choose to apply the substitute basis adjustment."
        )
    else:
        warnings.append(
            "§732(d) beyond 2 years: MANDATORY only if IRS determines gross distortion "
            "exists under Reg. §1.732-1(d)(4). review_required."
        )

    warnings.append(
        "§732(d) is a SUBSTITUTE for §743(b), not an addition. "
        "Applies only when §754 was NOT in effect at the time of transfer."
    )

    return Sec732dResult(
        hypothetical_outside_basis=hypothetical_outside,
        hypothetical_inside_share=hypothetical_inside,
        hypothetical_743b_adjustment=hypothetical_743b,
        transfer_date=transfer_date,
        distribution_date=distribution_date,
        within_2_years=within_2_years,
        is_elective=is_elective,
        distributed_property_basis_before=distributed_property_basis,
        distributed_property_basis_after=basis_after,
        adjustment_applied=adjustment_applied,
        warnings=warnings,
        intermediates=intermediates,
    )
