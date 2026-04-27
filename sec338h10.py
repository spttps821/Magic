"""
Section 4.5B — Mandatory §743(d) Basis Adjustment Trigger (R-743b-Mandatory).

Spec v10.7 Section 4.5B:
  TRIGGER TEST: Substantial built-in loss exists if EITHER:
    (a) Partnership's adjusted basis in property exceeds FMV by MORE than $250,000, OR
    (b) Transferee would be allocated a loss of MORE than $250,000 if all assets were sold at FMV

  If trigger is met: same computation as Section 4.5 (R-743b-Adjustment),
  forced even without §754 election.

Authority: IRC §743(d); Treas. Reg. §1.743-1(a), (d)
"""
from dataclasses import dataclass, field
from decimal import Decimal

from app.shared.decimal_utils import ZERO
from app.shared.models import TaxInput

SUBSTANTIAL_LOSS_THRESHOLD = Decimal("250000")


@dataclass
class MandatoryAdjResult:
    """Complete Section 4.5B computation output."""
    # Trigger test
    test_a_amount: Decimal = ZERO  # aggregate basis - aggregate FMV
    test_a_triggered: bool = False
    test_b_amount: Decimal = ZERO  # transferee's allocated loss
    test_b_triggered: bool = False
    mandatory_triggered: bool = False
    second_prong_not_evaluated: bool = True  # True until full transferee-loss test is implemented

    # If triggered: §743(b) adjustment (same as Section 4.5)
    buyer_outside_basis: Decimal = ZERO
    inside_basis_share: Decimal = ZERO
    adjustment_743b: Decimal = ZERO  # will be negative (step-down)

    # Package 14 additive display fields — matches Sec743bResult contract so
    # planning/output layers can read step_up_amount / step_down_amount
    # symmetrically without having to reinterpret adjustment_743b. Mandatory
    # §743(d) is step-DOWN by definition; step_up_amount stays ZERO.
    step_up_amount: Decimal = ZERO
    step_down_amount: Decimal = ZERO

    warnings: list[str] = field(default_factory=list)
    intermediates: dict = field(default_factory=dict)


def compute_mandatory_743d(tax_input: TaxInput) -> MandatoryAdjResult:
    """
    Run Section 4.5B — Mandatory §743(d) trigger test and adjustment.

    This applies when there is NO §754 election but a substantial built-in loss
    exists. The adjustment is forced regardless of election status.
    """
    ti = tax_input
    warnings = []
    intermediates = {}

    pct = (ti.percent_acquired or Decimal("100")) / Decimal("100")

    # Test (a): aggregate partnership basis > aggregate FMV by > $250K
    total_basis = sum(a.tax_basis for a in ti.asset_classes)
    total_fmv = sum(a.fmv for a in ti.asset_classes)
    test_a_amount = total_basis - total_fmv  # positive = built-in loss
    test_a_triggered = test_a_amount > SUBSTANTIAL_LOSS_THRESHOLD

    intermediates["total_basis"] = str(total_basis)
    intermediates["total_fmv"] = str(total_fmv)
    intermediates["test_a_amount"] = str(test_a_amount)

    # Test (b): transferee would be allocated > $250K loss on hypothetical sale
    # BUILD 2 LIMITATION: Using pro-rata share of aggregate built-in loss as proxy.
    # When pct <= 1, test_b_amount <= test_a_amount, so this can never independently
    # trigger when test (a) doesn't. Full test (b) requires partnership agreement
    # allocation terms (special allocations, §704(c) layers) not in current inputs.
    # This proxy is retained for documentation; real second-prong evaluation
    # requires practitioner review.
    test_b_amount = test_a_amount * pct  # pro-rata proxy — cannot independently trigger
    test_b_triggered = test_b_amount > SUBSTANTIAL_LOSS_THRESHOLD

    intermediates["test_b_amount"] = str(test_b_amount)
    intermediates["test_b_note"] = (
        "Pro-rata proxy only — cannot independently trigger when test (a) does not. "
        "Full transferee-loss allocation requires partnership agreement terms."
    )

    mandatory_triggered = test_a_triggered or test_b_triggered

    # If triggered: compute §743(b) adjustment
    buyer_outside_basis = ZERO
    inside_basis_share = ZERO
    adjustment_743b = ZERO

    if mandatory_triggered:
        # §743(b) = outside basis - inside basis share
        buyer_share_of_liabilities = ti.liabilities_assumed or ZERO
        buyer_outside_basis = ti.purchase_price + buyer_share_of_liabilities + ti.transaction_costs_buyer
        inside_basis_share = ti.partnership_inside_basis_share or (total_basis * pct)
        adjustment_743b = buyer_outside_basis - inside_basis_share

        intermediates["buyer_outside_basis"] = str(buyer_outside_basis)
        intermediates["inside_basis_share"] = str(inside_basis_share)
        intermediates["adjustment_743b"] = str(adjustment_743b)

        warnings.append(
            f"MANDATORY §743(d) adjustment: ${adjustment_743b}. "
            "Applies even without §754 election because substantial built-in loss "
            f"exceeds $250,000 threshold."
        )
        if test_a_triggered:
            warnings.append(
                f"Test (a): partnership basis exceeds FMV by ${test_a_amount} (> $250K)."
            )
        if test_b_triggered:
            warnings.append(
                f"Test (b): transferee allocated loss of ${test_b_amount} (> $250K). "
                "NOTE: This uses simplified pro-rata allocation. If the partnership has "
                "special allocations or §704(c) layers, the actual transferee loss may differ."
            )
        warnings.append(
            "This is typically a step-DOWN (basis decrease), not a step-up. "
            "Allocate under §755."
        )
    else:
        # Test (a) did not trigger — but test (b) has NOT been meaningfully evaluated.
        # The "no mandatory adjustment" conclusion is PROVISIONAL, not final.
        warnings.append(
            f"§743(d) test (a) not triggered: aggregate built-in loss ${test_a_amount} "
            f"does not exceed $250,000 threshold. However, test (b) (transferee "
            "hypothetical-loss allocation) has not been fully evaluated — mandatory "
            "adjustment may still apply if the transferee would be allocated >$250K "
            "loss under the partnership agreement. REVIEW REQUIRED."
        )

    return MandatoryAdjResult(
        test_a_amount=test_a_amount,
        test_a_triggered=test_a_triggered,
        test_b_amount=test_b_amount,
        test_b_triggered=test_b_triggered,
        mandatory_triggered=mandatory_triggered,
        second_prong_not_evaluated=not mandatory_triggered,  # resolved if test (a) triggered
        buyer_outside_basis=buyer_outside_basis,
        inside_basis_share=inside_basis_share,
        adjustment_743b=adjustment_743b,
        step_up_amount=max(adjustment_743b, ZERO),
        step_down_amount=max(-adjustment_743b, ZERO),
        warnings=warnings,
        intermediates=intermediates,
    )
