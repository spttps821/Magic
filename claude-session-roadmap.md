"""
Sensitivity Analysis Runner (Package 13, Stage 2/4)

Public entry point:
    run_sensitivity(baseline_input, field_deltas) -> SensitivityDiff

Given a baseline TaxInput and a dict of field changes, runs the engine
twice (baseline + modified), extracts KPIs, and returns a structured diff.

ANTI-DRIFT:
  This module reads from EngineResult. It does NOT compute tax numbers.
  All computation is in app/engine/ and is already covered by Build 1/2/3
  tests. The only "logic" here is:
    1. Validate caller's field_deltas against the TaxInput schema
    2. Build modified_input via dataclasses.replace()
    3. Call run_engine() twice
    4. Extract a handful of KPIs into structured deltas
    5. Detect route change via a structured lookup against known
       routing-determinative fields
"""
from __future__ import annotations

import dataclasses
from dataclasses import fields
from decimal import Decimal, InvalidOperation
from typing import Any, Optional

from app.shared.decimal_utils import ZERO
from app.shared.enums import RuleID
from app.shared.models import TaxInput
from app.engine.orchestrator import run_engine, EngineResult
from app.planning.scenario_runner import _extract_step_up_amount as _planning_extract_step_up, _allocation_total
from app.sensitivity.models import FieldDelta, KPIDelta, SensitivityDiff


# ---------------------------------------------------------------------------
# Allocation-total helper — local robust version
# ---------------------------------------------------------------------------
# The planning helper's _allocation_total() looks for either a
# `total_allocated` attribute (which is not populated anywhere in the
# current engine) or a dict-shaped `allocation_by_class` (also not the
# standard shape). For a list-of-ClassAllocation (the actual engine
# shape), the planning helper's `sum(by_class.values()...)` raises and
# the except-block silently returns ZERO.
#
# This is a latent defect in the planning helper (Build 3 locked code).
# We don't fix it there — Build 3 is closed, and changing it touches
# ChatGPT-signed-off code. Instead, we use a local robust summation
# helper for the sensitivity layer's CTB path.
#
# Flagged for follow-up on the Build 3 baseline: planning-mode scenarios
# that route through CTB (branch-B DE split basis, etc.) will also
# under-report step-up until the underlying helper is fixed.

def _allocation_total_robust(allocation: object) -> Decimal:
    """
    Sum the total consideration from an AllocationResult, handling any
    of the three shapes the codebase exposes:
      1. `total_allocated` attribute (speculative — never populated in
         the current engine, kept for forward compat)
      2. `allocation_by_class` dict (speculative — never populated)
      3. `class_allocations` list of ClassAllocation (the actual shape)
      4. `total_consideration` top-level attribute (populated by
         allocate_residual at AllocationResult build time)
    """
    # Try the cleanest answer first: top-level total_consideration
    top = getattr(allocation, "total_consideration", None)
    if isinstance(top, Decimal) and top > ZERO:
        return top

    # Speculative forward-compat paths
    total = getattr(allocation, "total_allocated", None)
    if isinstance(total, Decimal):
        return total

    by_class_dict = getattr(allocation, "allocation_by_class", None)
    if isinstance(by_class_dict, dict):
        try:
            return sum(by_class_dict.values(), start=ZERO)
        except Exception:
            pass

    # The actual shape — list of ClassAllocation with allocated_amount
    class_allocations = getattr(allocation, "class_allocations", None)
    if class_allocations:
        try:
            return sum(
                (getattr(ca, "allocated_amount", ZERO) or ZERO for ca in class_allocations),
                start=ZERO,
            )
        except Exception:
            pass

    return ZERO


# ---------------------------------------------------------------------------
# Step-up extraction wrapper — covers Build 2 deferred-path results
# ---------------------------------------------------------------------------
# The planning scenario runner's _extract_step_up_amount() covers all Build 1
# paths and the Build 2 §331 liquidation path, but does NOT handle:
#   - engine_result.ctb                (R-CTB-1)
#   - engine_result.sec751             (R-751-HOT_ASSETS)
#   - engine_result.mandatory_743d     (R-743B-MANDATORY)
#   - engine_result.partnership_no_elect (R-PSHIP-NOELECT — step-up is zero
#                                         by design, but we make it explicit)
#
# Sensitivity analysis can cross into these routes (e.g. toggling
# post_acquisition_action to CTB_ELECTION), so we need complete coverage.
#
# Rather than modifying the planning helper (locked Build 3 code, under
# ChatGPT-signed-off review), we wrap it and add the missing paths here.
# Fix for ChatGPT Package 13 Round 1 Finding #2.

def _extract_step_up_amount(engine_result: EngineResult, pre_deal_basis: Decimal) -> Decimal:
    """
    Sensitivity-layer step-up extraction. Delegates to the planning helper
    for Build 1 + §331 paths; adds local handling for the four Build 2
    deferred-path result slots that the planning helper predates.

    All inspection is read-only against EngineResult — no tax arithmetic
    beyond reading basis values that the engine has already computed.
    """
    # CTB conversion (§4.10 / R-CTB-1)
    if engine_result.ctb is not None:
        ctb = engine_result.ctb
        # corp→DRE with non-corporate buyer: delegates to §331 path;
        # allocation has been populated on the nested sec331_result.
        if ctb.sec331_result is not None and ctb.sec331_result.allocation is not None:
            return _allocation_total_robust(ctb.sec331_result.allocation) - pre_deal_basis
        # Carryover-basis CTB paths (corp→DRE with corp buyer under §332):
        # basis carries over — no step-up by definition.
        if ctb.carryover_basis:
            return ZERO
        # Fallback — the CTB result is present but produces no step-up.
        # step_up_achieved=False covers this.
        return ZERO

    # ── Additional allocation-total-dependent routes ──────────────────────
    # The three route families below also feed through _allocation_total()
    # in the planning helper, and therefore ALSO hit the latent defect
    # documented above. Per ChatGPT Package 13 Round 3 finding: intercept
    # them locally with _allocation_total_robust rather than delegating to
    # the broken planning helper. Same logic as the planning helper's
    # extraction for these paths — only the allocation-summing call is
    # substituted.

    # Disregarded Entity (§4.6 / R-DE-1) — branch A full sale + branch B partial
    if engine_result.disregarded_entity is not None:
        de = engine_result.disregarded_entity
        if de.branch == "branch_a_full" and de.full_sale_allocation is not None:
            return _allocation_total_robust(de.full_sale_allocation) - pre_deal_basis
        if de.branch == "branch_b_partial" and de.sold_fraction_allocation is not None:
            # Branch B step-up is only the sold fraction (no pre_deal_basis subtraction)
            return _allocation_total_robust(de.sold_fraction_allocation)

    # §331 taxable liquidation (§4.8 / R-331-LIQ) — target stepped up at §334(a) FMV
    if engine_result.sec331_liq is not None:
        if engine_result.sec331_liq.allocation is not None:
            return _allocation_total_robust(engine_result.sec331_liq.allocation)

    # §751 hot assets (§4.5A / R-751-HOT_ASSETS) — route-only partial
    # computation; step-up isn't produced at this layer in the current
    # engine. Return zero and rely on the memo's review_required flag
    # to signal this.
    if engine_result.sec751 is not None:
        return ZERO

    # Mandatory §743(d) (§4.5B / R-743B-MANDATORY) — inside-basis
    # adjustment rather than a step-up amount in the AGUB/TC sense.
    # Return zero; the route-only flag carries the analytical signal.
    if engine_result.mandatory_743d is not None:
        return ZERO

    # Partnership no-election (§4.9 / R-PSHIP-NOELECT) — no §754, no
    # inside-basis step-up. Zero by definition.
    if engine_result.partnership_no_elect is not None:
        return ZERO

    # Fall through to the planning helper for Build 1 + §331 paths
    return _planning_extract_step_up(engine_result, pre_deal_basis)


# ---------------------------------------------------------------------------
# Display labels for the KPIs and input fields
# ---------------------------------------------------------------------------

_FIELD_DISPLAY_LABELS: dict[str, str] = {
    "transaction_form": "Transaction Form",
    "target_entity_type": "Target Entity Type",
    "buyer_entity_type": "Buyer Entity Type",
    "seller_type": "Seller Type",
    "percent_acquired": "Percent Acquired (%)",
    "election_made": "Election Made",
    "s_corp_all_shareholder_consent": "S Corp Shareholder Consent",
    "purchase_price": "Purchase Price",
    "liabilities_assumed": "Liabilities Assumed",
    "transaction_costs_buyer": "Buyer Transaction Costs",
    "transaction_costs_seller": "Seller Transaction Costs",
    "target_aggregate_tax_basis": "Target Aggregate Tax Basis",
    "transaction_date": "Transaction Date",
    "discount_rate": "Discount Rate",
    "federal_corporate_rate": "Federal Corporate Rate",
    "federal_ordinary_rate": "Federal Ordinary Rate",
    "federal_capital_gains_rate": "Federal Capital Gains Rate",
}


# ---------------------------------------------------------------------------
# Routing-determinative field lookup
# ---------------------------------------------------------------------------
# Maps TaxInput field names to a callable that builds a human-readable
# reason string given the baseline and modified values. Lookup is driven
# by the actual logic in app/routing/engine.py — any field that appears
# in a routing branch must be represented here.
#
# The callable returns a string describing *what boundary was crossed*
# by the delta, not just "X changed from A to B". For example, if
# percent_acquired went 79 → 81, the reason is "percent_acquired crossed
# 80% QSP threshold", not "percent_acquired 79 → 81". That's the whole
# point of the lookup.

QSP_THRESHOLD = Decimal("80")   # matches app/routing/engine.py:21
SMLLC_PARTIAL_THRESHOLD = Decimal("100")   # matches app/routing/engine.py:490


def _reason_for_percent_acquired(old: Any, new: Any) -> str:
    try:
        old_d = Decimal(str(old)) if old is not None else None
        new_d = Decimal(str(new)) if new is not None else None
    except (InvalidOperation, TypeError, ValueError):
        return f"percent_acquired changed from {old} to {new}"
    if old_d is None or new_d is None:
        return f"percent_acquired changed from {old} to {new}"
    # QSP boundary crossed?
    if (old_d < QSP_THRESHOLD <= new_d) or (new_d < QSP_THRESHOLD <= old_d):
        return (
            f"percent_acquired crossed 80% QSP threshold "
            f"({old_d}% → {new_d}%); §338/§336(e) eligibility flipped"
        )
    # SMLLC 100% boundary crossed?
    if (old_d < SMLLC_PARTIAL_THRESHOLD <= new_d) or (new_d < SMLLC_PARTIAL_THRESHOLD <= old_d):
        return (
            f"percent_acquired crossed 100% SMLLC threshold "
            f"({old_d}% → {new_d}%); split-basis branch flipped"
        )
    return f"percent_acquired changed from {old_d}% to {new_d}% (no known threshold crossed)"


def _reason_for_transaction_form(old: Any, new: Any) -> str:
    old_v = getattr(old, "value", str(old))
    new_v = getattr(new, "value", str(new))
    return f"transaction_form changed from {old_v} to {new_v}; routing dispatch changed"


def _reason_for_target_entity(old: Any, new: Any) -> str:
    old_v = getattr(old, "value", str(old))
    new_v = getattr(new, "value", str(new))
    return (
        f"target_entity_type changed from {old_v} to {new_v}; "
        f"routing eligibility depends on target federal tax classification"
    )


def _reason_for_buyer_entity(old: Any, new: Any) -> str:
    old_v = getattr(old, "value", str(old))
    new_v = getattr(new, "value", str(new))
    return (
        f"buyer_entity_type changed from {old_v} to {new_v}; "
        f"§338 routes require a corporate buyer"
    )


def _reason_for_seller_type(old: Any, new: Any) -> str:
    old_v = getattr(old, "value", str(old)) if old is not None else "None"
    new_v = getattr(new, "value", str(new)) if new is not None else "None"
    return (
        f"seller_type changed from {old_v} to {new_v}; "
        f"§338(h)(10) / §336(e) require qualifying seller"
    )


def _reason_for_election(old: Any, new: Any) -> str:
    old_v = getattr(old, "value", str(old))
    new_v = getattr(new, "value", str(new))
    return f"election_made changed from {old_v} to {new_v}"


def _reason_for_consent(old: Any, new: Any) -> str:
    return (
        f"s_corp_all_shareholder_consent changed from {old} to {new}; "
        f"§338(h)(10) / §336(e) on S corp target require unanimous consent"
    )


def _reason_for_post_acquisition(old: Any, new: Any) -> str:
    old_v = getattr(old, "value", str(old))
    new_v = getattr(new, "value", str(new))
    return (
        f"post_acquisition_action changed from {old_v} to {new_v}; "
        f"routes into §331 liquidation / CTB conversion / integrated-transaction paths"
    )


def _reason_for_section_351(old: Any, new: Any) -> str:
    return (
        f"section_351_stock_issued changed from {old} to {new}; "
        f"§336(e) treats §351 overlap differently than standard QSD"
    )


def _reason_for_section_754(old: Any, new: Any) -> str:
    return (
        f"section_754_election changed from {old} to {new}; "
        f"partnership interest sale with §754 routes to §743(b) adjustment"
    )


def _reason_for_target_holds_partnership(old: Any, new: Any) -> str:
    return (
        f"target_holds_partnership_interest changed from {old} to {new}; "
        f"tiered-partnership routing (R-TIERED-743B) depends on this flag"
    )


def _reason_for_partnership_merger_flag(old: Any, new: Any) -> str:
    return (
        f"partnership_merger_flag changed from {old} to {new}; "
        f"routes into §708 partnership merger path (R-PSHIP-MERGER-708)"
    )


def _reason_for_partnership_merger_method(old: Any, new: Any) -> str:
    old_v = getattr(old, "value", str(old)) if old is not None else "None"
    new_v = getattr(new, "value", str(new)) if new is not None else "None"
    return (
        f"partnership_merger_method changed from {old_v} to {new_v}; "
        f"assets-over vs assets-up merger methods produce different tax consequences"
    )


def _reason_for_asset_classes(old: Any, new: Any) -> str:
    # Asset-list deltas are coarse — surface that the composition changed
    # and flag the known routing implication. This path triggers the
    # mandatory §743(d) substantial-built-in-loss route when applicable.
    old_n = len(old) if hasattr(old, '__len__') else '?'
    new_n = len(new) if hasattr(new, '__len__') else '?'
    return (
        f"asset_classes composition changed ({old_n} → {new_n} asset rows); "
        f"may trigger mandatory §743(d) route if aggregate built-in loss "
        f"exceeds threshold"
    )


_ROUTING_DETERMINATIVE_REASONS: dict[str, Any] = {
    "percent_acquired": _reason_for_percent_acquired,
    "transaction_form": _reason_for_transaction_form,
    "target_entity_type": _reason_for_target_entity,
    "buyer_entity_type": _reason_for_buyer_entity,
    "seller_type": _reason_for_seller_type,
    "election_made": _reason_for_election,
    "s_corp_all_shareholder_consent": _reason_for_consent,
    # Additional routing-determinative fields per routing/engine.py audit
    # (added in response to ChatGPT Package 13 Round 1 Finding #1):
    "post_acquisition_action": _reason_for_post_acquisition,
    "section_351_stock_issued": _reason_for_section_351,
    "section_754_election": _reason_for_section_754,
    "target_holds_partnership_interest": _reason_for_target_holds_partnership,
    "partnership_merger_flag": _reason_for_partnership_merger_flag,
    "partnership_merger_method": _reason_for_partnership_merger_method,
    "asset_classes": _reason_for_asset_classes,
}


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def run_sensitivity(
    baseline_input: TaxInput,
    field_deltas: dict[str, Any],
) -> SensitivityDiff:
    """
    Run a sensitivity analysis.

    Parameters
    ----------
    baseline_input : TaxInput
        The original deal facts. Treated as immutable — the runner never
        mutates this object.
    field_deltas : dict[str, Any]
        Field changes to apply to the baseline. Keys are TaxInput attribute
        names (e.g. "purchase_price"); values are the new values to use.
        Empty dict is allowed — the result is a zero-delta sanity-check diff.

    Returns
    -------
    SensitivityDiff
        Structured comparison of baseline vs modified engine runs.

    Raises
    ------
    ValueError
        If field_deltas contains a key that is not a TaxInput attribute.
        Fail fast — silently dropping unknown fields would hide caller bugs.
    """
    # ─── Step 1: Validate caller's field_deltas ────────────────────────────
    valid_field_names = {f.name for f in fields(baseline_input)}
    for field_name in field_deltas:
        if field_name not in valid_field_names:
            raise ValueError(
                f"Unknown TaxInput field: '{field_name}'. "
                f"Valid fields: {sorted(valid_field_names)[:5]}..."
            )

    # ─── Step 2: Build modified_input (immutability preserved) ─────────────
    modified_input = dataclasses.replace(baseline_input, **field_deltas) if field_deltas else dataclasses.replace(baseline_input)

    # ─── Step 3: Capture structured input deltas ───────────────────────────
    input_deltas: list[FieldDelta] = []
    for field_name, new_value in field_deltas.items():
        old_value = getattr(baseline_input, field_name)
        # Skip no-op deltas (caller sent the same value)
        if old_value == new_value:
            continue
        input_deltas.append(FieldDelta(
            field_name=field_name,
            old_value=old_value,
            new_value=new_value,
            display_label=_FIELD_DISPLAY_LABELS.get(field_name, field_name),
        ))

    # ─── Step 4: Run the engine twice ──────────────────────────────────────
    baseline_result = run_engine(baseline_input)
    modified_result = run_engine(modified_input)

    # ─── Step 5: Route-change detection + reason ──────────────────────────
    baseline_rule = _rule_id_str(baseline_result)
    modified_rule = _rule_id_str(modified_result)
    route_changed = baseline_rule != modified_rule
    route_change_reason: Optional[str] = None
    if route_changed:
        route_change_reason = _build_route_change_reason(input_deltas)

    step_up_comparable = not route_changed

    # ─── Step 6: KPI deltas ────────────────────────────────────────────────
    kpi_deltas = _compute_kpi_deltas(
        baseline_input, baseline_result,
        modified_input, modified_result,
        step_up_comparable,
    )

    # ─── Step 7: D&A full year-totals ──────────────────────────────────────
    da_baseline = _year_totals(baseline_result)
    da_modified = _year_totals(modified_result)

    # ─── Step 8: Flag changes ──────────────────────────────────────────────
    rr_baseline = _review_required(baseline_result)
    rr_modified = _review_required(modified_result)
    rr_changed = rr_baseline != rr_modified

    baseline_warns = set(_all_warnings(baseline_result))
    modified_warns = set(_all_warnings(modified_result))
    new_warnings = sorted(modified_warns - baseline_warns)
    resolved_warnings = sorted(baseline_warns - modified_warns)

    # ─── Step 8b: Persistent-KPI-incompleteness disclosure ─────────────────
    # Detect routes with known incomplete seller-side KPIs. §338(g) captures
    # only target-level deemed-sale tax — seller stock-level gain tax is not
    # computed by the engine. When EITHER side is §338(g), the seller-side
    # KPI deltas are structurally flawed even if both sides agree, so the
    # flag-change path (new_warnings / resolved_warnings) alone won't surface
    # this on same-route comparisons.
    seller_incomplete = False
    seller_incomplete_reason = ""
    r_338g = RuleID.R_338G_1.value
    sides_338g = []
    if baseline_rule == r_338g:
        sides_338g.append("baseline")
    if modified_rule == r_338g:
        sides_338g.append("modified")
    if sides_338g:
        seller_incomplete = True
        if len(sides_338g) == 2:
            seller_incomplete_reason = (
                "Both baseline and modified use §338(g). Seller-side KPIs "
                "(total seller tax, seller effective rate) capture only "
                "target-level deemed-sale tax — the seller stock-level gain "
                "tax is NOT included. Treat seller-side deltas as incomplete."
            )
        else:
            which = sides_338g[0]
            seller_incomplete_reason = (
                f"The {which} scenario uses §338(g), whose seller-side KPIs "
                f"capture only target-level deemed-sale tax. The seller "
                f"stock-level gain tax is NOT included. Treat seller-side "
                f"deltas as incomplete on the §338(g) side."
            )

    # ─── Step 9: Assemble and return ───────────────────────────────────────
    return SensitivityDiff(
        baseline_input=baseline_input,
        modified_input=modified_input,
        input_deltas=input_deltas,
        baseline_result=baseline_result,
        modified_result=modified_result,
        kpi_deltas=kpi_deltas,
        da_year_totals_baseline=da_baseline,
        da_year_totals_modified=da_modified,
        route_changed=route_changed,
        baseline_rule_id=baseline_rule,
        modified_rule_id=modified_rule,
        route_change_reason=route_change_reason,
        step_up_delta_comparable=step_up_comparable,
        seller_side_kpis_incomplete=seller_incomplete,
        seller_side_incomplete_reason=seller_incomplete_reason,
        review_required_changed=rr_changed,
        review_required_baseline=rr_baseline,
        review_required_modified=rr_modified,
        new_warnings=new_warnings,
        resolved_warnings=resolved_warnings,
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _rule_id_str(result: EngineResult) -> str:
    if result.routing is None:
        return ""
    rid = result.routing.rule_id
    return rid.value if hasattr(rid, "value") else str(rid)


def _build_route_change_reason(input_deltas: list[FieldDelta]) -> str:
    """
    Construct the route_change_reason by matching input_deltas against
    the routing-determinative field lookup. Multiple routing-determinative
    fields in the delta list → concatenated reasons.

    If NO routing-determinative field was modified but the route still
    changed, we return a generic explanation — this can happen if
    indirect state (e.g. transaction_date affecting §1374 recognition
    period or anti-churning clock) crosses a boundary.
    """
    reasons = []
    for delta in input_deltas:
        builder = _ROUTING_DETERMINATIVE_REASONS.get(delta.field_name)
        if builder is not None:
            reasons.append(builder(delta.old_value, delta.new_value))
    if reasons:
        return " | ".join(reasons)
    # Fallback: route changed but no obvious routing-determinative field
    # in the delta list. Surface the delta fields for investigation.
    changed_fields = ", ".join(d.field_name for d in input_deltas) or "(none — suspicious)"
    return (
        f"Route changed but no routing-determinative field modified. "
        f"Changed fields: {changed_fields}. Investigate indirect effects "
        f"(e.g. date-dependent BIG recognition period, anti-churning lookback)."
    )


def _compute_kpi_deltas(
    baseline_input: TaxInput,
    baseline_result: EngineResult,
    modified_input: TaxInput,
    modified_result: EngineResult,
    step_up_comparable: bool,
) -> list[KPIDelta]:
    """
    Produce the KPI delta list. Four entries when step-up is comparable,
    three when it is not (step-up omitted because cross-route comparison
    is not meaningful — renderer shows baseline and modified values
    side-by-side using da_year_totals_baseline/modified and the rule_ids).
    """
    deltas: list[KPIDelta] = []

    # 1. Buyer NPV tax shield
    base_npv = _buyer_npv(baseline_result)
    mod_npv = _buyer_npv(modified_result)
    deltas.append(_kpi("buyer_npv_tax_shield", "Buyer NPV Tax Shield", base_npv, mod_npv))

    # 2. Step-up (only when comparable)
    if step_up_comparable:
        base_basis = baseline_input.target_aggregate_tax_basis or ZERO
        mod_basis = modified_input.target_aggregate_tax_basis or ZERO
        base_stepup = _extract_step_up_amount(baseline_result, base_basis)
        mod_stepup = _extract_step_up_amount(modified_result, mod_basis)
        deltas.append(_kpi("step_up_amount", "Step-Up Amount", base_stepup, mod_stepup))

    # 3. Total seller tax
    base_seller = _total_seller_tax(baseline_result)
    mod_seller = _total_seller_tax(modified_result)
    deltas.append(_kpi("total_seller_tax", "Total Seller Tax", base_seller, mod_seller))

    # 4. Seller effective rate
    base_rate = _seller_effective_rate(baseline_input, baseline_result)
    mod_rate = _seller_effective_rate(modified_input, modified_result)
    deltas.append(_kpi(
        "seller_effective_rate", "Seller Effective Rate",
        base_rate, mod_rate,
    ))

    return deltas


def _kpi(
    metric_name: str,
    display_label: str,
    baseline: Decimal,
    modified: Decimal,
) -> KPIDelta:
    absolute = modified - baseline
    pct: Optional[Decimal] = None
    if baseline != ZERO:
        pct = (absolute / baseline).quantize(Decimal("0.0001"))
    return KPIDelta(
        metric_name=metric_name,
        display_label=display_label,
        baseline_value=baseline,
        modified_value=modified,
        absolute_change=absolute,
        pct_change=pct,
    )


def _buyer_npv(result: EngineResult) -> Decimal:
    if result.buyer_da is None:
        return ZERO
    return result.buyer_da.npv_tax_shield or ZERO


def _total_seller_tax(result: EngineResult) -> Decimal:
    if result.seller_tax is None:
        return ZERO
    return result.seller_tax.total_seller_tax or ZERO


def _seller_effective_rate(ti: TaxInput, result: EngineResult) -> Decimal:
    """
    Effective rate = total_seller_tax / purchase_price.

    NOTE: we read SellerTaxResult.effective_rate when it's populated, but
    fall back to computing from purchase_price when it's not. Some routes
    (e.g. plain stock sale, some DE branches) don't populate effective_rate.
    The division is NOT new tax logic — it's a simple ratio the engine
    itself does in seller_cost.py when it populates effective_rate.
    """
    if result.seller_tax is None:
        return ZERO
    if result.seller_tax.effective_rate and result.seller_tax.effective_rate != ZERO:
        return result.seller_tax.effective_rate
    # Fallback: derive from the two scalars the engine already produced.
    # This is NOT recomputing tax — it's dividing one number (that the
    # engine produced) by another number (that the user supplied).
    if ti.purchase_price and ti.purchase_price != ZERO:
        return (result.seller_tax.total_seller_tax / ti.purchase_price).quantize(Decimal("0.0001"))
    return ZERO


def _year_totals(result: EngineResult) -> dict[int, Decimal]:
    if result.buyer_da is None:
        return {}
    # Copy so downstream mutations don't bleed through
    return dict(result.buyer_da.year_totals)


def _review_required(result: EngineResult) -> bool:
    if result.routing is None:
        return False
    return bool(result.routing.review_required)


def _all_warnings(result: EngineResult) -> list[str]:
    """
    Aggregate warnings across all EngineResult layers. The set difference
    on the runner side uses these to compute new_warnings / resolved_warnings.
    """
    warnings: list[str] = []
    # Engine-level warnings
    warnings.extend(result.warnings or [])
    # Routing warnings
    if result.routing is not None:
        warnings.extend(result.routing.warnings or [])
    # Buyer D&A warnings
    if result.buyer_da is not None:
        warnings.extend(result.buyer_da.warnings or [])
    # Seller tax warnings
    if result.seller_tax is not None:
        warnings.extend(result.seller_tax.warnings or [])
    return warnings
