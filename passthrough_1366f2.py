"""
Section 4.10 — Check-the-Box Election Conversions (R-CTB-1).

Spec v10.7 Section 4.10 — multiple conversion paths:
  Corp → DRE (non-corp buyer): Deemed §331 liquidation. DOUBLE TAX. Step-up.
  Corp → DRE (corp buyer): Deemed §332 liquidation. NO TAX. Carryover basis.
  DRE → Corp: Deemed §351 contribution. Carryover basis.
  Partnership → Corp: Deemed §351 contribution. Carryover basis.
  Corp → Partnership: Deemed liquidation + contribution. Depends on liquidation treatment.

Authority: Reg. §301.7701-3(g)(1)(ii)-(iv); IRC §331, §332, §334, §336, §351
"""
from dataclasses import dataclass, field
from decimal import Decimal

from app.shared.decimal_utils import ZERO
from app.shared.enums import EntityType
from app.shared.models import TaxInput
from app.engine.section4.section331_liq import compute_331_liquidation, Sec331Result
from app.engine.allocations.residual_1060 import AllocationResult


@dataclass
class CTBResult:
    """Complete Section 4.10 computation output."""
    conversion_path: str = ""  # "corp_to_dre_noncorp", "corp_to_dre_corp", "dre_to_corp", etc.

    # For corp→DRE (non-corp buyer): delegates to §331
    sec331_result: Sec331Result | None = None

    # For corp→DRE (corp buyer): §332 carryover
    carryover_basis: bool = False
    carryover_basis_total: Decimal = ZERO

    # For §351 paths
    sec351_applies: bool = False

    # Summary
    step_up_achieved: bool = False
    target_tax: Decimal = ZERO
    buyer_gain_loss: Decimal = ZERO
    total_tax: Decimal = ZERO

    warnings: list[str] = field(default_factory=list)
    intermediates: dict = field(default_factory=dict)


def compute_ctb_conversion(tax_input: TaxInput) -> CTBResult:
    """
    Run Section 4.10 — CTB election conversion.

    Routes to the correct conversion path based on buyer/target entity types.
    """
    ti = tax_input
    warnings = []
    intermediates = {}

    target = ti.target_entity_type
    buyer = ti.buyer_entity_type

    # Determine conversion path
    pct = ti.percent_acquired or Decimal("100")

    if target == EntityType.C_CORP and buyer not in (EntityType.C_CORP, EntityType.S_CORP):
        return _corp_to_dre_noncorp_buyer(ti, warnings, intermediates)
    elif target == EntityType.C_CORP and buyer in (EntityType.C_CORP, EntityType.S_CORP):
        if pct >= Decimal("80"):
            return _corp_to_dre_corp_buyer(ti, warnings, intermediates)
        else:
            # Corporate buyer below 80% — §332 does not apply
            warnings.append(
                f"Corporate buyer owns {pct}% — below 80% threshold for §332. "
                "§332 requires 80%+ by vote and value (§332(b)(1)). "
                "Taxable liquidation treatment may apply instead. Review required."
            )
            return CTBResult(
                conversion_path="corp_buyer_below_80",
                step_up_achieved=False,
                warnings=warnings,
                intermediates=intermediates,
            )
    elif target == EntityType.LLC_DRE:
        return _dre_to_corp(ti, warnings, intermediates)
    elif target == EntityType.PARTNERSHIP:
        return _partnership_to_corp(ti, warnings, intermediates)
    else:
        warnings.append(f"CTB conversion path not recognized: target={target.value}, buyer={buyer.value}")
        return CTBResult(
            conversion_path="unrecognized",
            warnings=warnings,
            intermediates=intermediates,
        )


def _corp_to_dre_noncorp_buyer(ti, warnings, intermediates):
    """
    Corp → DRE, non-corporate buyer.
    Deemed §331 liquidation. Double tax. Step-up to FMV.
    """
    warnings.append(
        "§338 is NOT available — buyer is not a corporation (§338(d)(1)). "
        "CTB election triggers deemed §331 liquidation."
    )

    # Delegate to §331 computation — same economics
    sec331 = compute_331_liquidation(ti)

    warnings.extend(sec331.warnings)
    warnings.append("Compare to §336(e) election — may be available as alternative.")

    return CTBResult(
        conversion_path="corp_to_dre_noncorp",
        sec331_result=sec331,
        step_up_achieved=True,
        target_tax=sec331.target_tax,
        buyer_gain_loss=sec331.buyer_gain_loss,
        total_tax=sec331.total_double_tax,
        warnings=warnings,
        intermediates=intermediates,
    )


def _corp_to_dre_corp_buyer(ti, warnings, intermediates):
    """
    Corp → DRE, corporate buyer with 80%+.
    Deemed §332 liquidation. NO gain/loss. Carryover basis.
    """
    carryover_total = ti.target_aggregate_tax_basis or sum(a.tax_basis for a in ti.asset_classes)

    warnings.append(
        "§332 applies — corporate buyer owns 80%+. NO gain/loss at either level. "
        "Buyer takes CARRYOVER basis under §334(b)(1). NO STEP-UP."
    )
    warnings.append(
        "If step-up is desired, buyer must make §338(h)(10) election BEFORE the CTB election."
    )
    warnings.append("Target's tax attributes (NOLs, credits, E&P) carry over under §381.")

    return CTBResult(
        conversion_path="corp_to_dre_corp",
        carryover_basis=True,
        carryover_basis_total=carryover_total,
        step_up_achieved=False,
        target_tax=ZERO,
        buyer_gain_loss=ZERO,
        total_tax=ZERO,
        warnings=warnings,
        intermediates=intermediates,
    )


def _dre_to_corp(ti, warnings, intermediates):
    """
    DRE → Corp. Deemed §351 contribution. Carryover basis.
    """
    carryover_total = ti.target_aggregate_tax_basis or sum(a.tax_basis for a in ti.asset_classes)

    warnings.append(
        "DRE → Corp treated as deemed §351 contribution. "
        "Carryover basis — no step-up. No gain/loss recognized."
    )

    return CTBResult(
        conversion_path="dre_to_corp",
        sec351_applies=True,
        carryover_basis=True,
        carryover_basis_total=carryover_total,
        step_up_achieved=False,
        target_tax=ZERO,
        buyer_gain_loss=ZERO,
        total_tax=ZERO,
        warnings=warnings,
        intermediates=intermediates,
    )


def _partnership_to_corp(ti, warnings, intermediates):
    """
    Partnership → Corp. Deemed §351 contribution. Carryover basis.
    """
    carryover_total = ti.target_aggregate_tax_basis or sum(a.tax_basis for a in ti.asset_classes)

    warnings.append(
        "Partnership → Corp treated as deemed §351 contribution. "
        "Carryover basis — no step-up. No gain/loss recognized."
    )

    return CTBResult(
        conversion_path="partnership_to_corp",
        sec351_applies=True,
        carryover_basis=True,
        carryover_basis_total=carryover_total,
        step_up_achieved=False,
        target_tax=ZERO,
        buyer_gain_loss=ZERO,
        total_tax=ZERO,
        warnings=warnings,
        intermediates=intermediates,
    )
