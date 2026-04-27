"""
Consistency validator — Layers 1 and 3 of the three-layer validation
framework described in decision log §11.5.

Layer 1 (intra-source consistency): does the supplied input tell a coherent
  internal story? E.g., S corp target + no shareholder list.
Layer 3 (plausibility / sanity): is this value reasonable on absolute
  terms, even if internally consistent? E.g., depreciation_taken > tax_basis.

The two layers are merged in this module for implementation simplicity —
they are both "check a TaxInput against rules" with no cross-source
resolution. (Layer 2 — cross-source reconciliation — is Build 4 work.)

Anti-drift rule: this module performs NO tax computation. It reads TaxInput
fields and applies deterministic rules. When a rule would require a tax
calculation to evaluate, that rule belongs in the engine (Section 4), not here.

Severity model (see ConsistencyIssueSeverity):
  ERROR: blocks scenario execution for affected routes — result would be
    garbage. Example: SEC_338H10 + PARTNERSHIP target.
  WARN: does NOT block — scenarios still run, warning is attached to every
    ScenarioComparison for display. Example: implausibly high gain ratio.
"""
from decimal import Decimal

from app.shared.enums import (
    TransactionForm, EntityType, SellerType, ElectionType,
)
from app.shared.models import TaxInput
from app.shared.decimal_utils import ZERO
from app.planning.models import (
    ConsistencyIssue, ConsistencyIssueSeverity,
)


# Thresholds for Layer 3 plausibility rules. These are deliberately wide
# bands — the goal is to catch typos and data-entry errors, not to police
# legitimately unusual deals.
HIGH_GAIN_RATIO = Decimal("20")       # purchase / basis > 20x → flag
LOW_GAIN_RATIO = Decimal("0.5")       # purchase / basis < 0.5 → flag (loss deal)
ZERO_BASIS_SENTINEL = Decimal("0")    # treat zero basis as unknown, not divide-by-zero


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def validate_consistency(ti: TaxInput) -> list[ConsistencyIssue]:
    """
    Run all Layer 1 + Layer 3 consistency rules against ti.

    Returns a list of ConsistencyIssue. Callers (the scenario runner) treat
    ERROR issues as scenario blockers and WARN issues as attachable warnings.
    """
    issues: list[ConsistencyIssue] = []

    # Layer 1 — intra-input consistency (incompatibilities, completeness)
    issues.extend(_check_election_entity_compatibility(ti))
    issues.extend(_check_s_corp_completeness(ti))
    issues.extend(_check_shareholder_percentages(ti))
    issues.extend(_check_percent_acquired_bounds(ti))
    issues.extend(_check_depreciation_vs_basis(ti))

    # Layer 3 — plausibility / sanity
    issues.extend(_check_gain_ratio(ti))
    issues.extend(_check_deal_size_sanity(ti))
    issues.extend(_check_asset_class_fmv_sanity(ti))

    return issues


# ---------------------------------------------------------------------------
# Layer 1 rules — intra-input consistency
# ---------------------------------------------------------------------------

def _check_election_entity_compatibility(ti: TaxInput) -> list[ConsistencyIssue]:
    """
    Certain (election, target_entity_type) combinations are mutually
    incompatible at the regulatory level. These are ERROR-severity — the
    engine can't produce a meaningful answer.

    Note: these exact checks overlap with the routing engine's behavior
    (which falls back to R_STOCK_NOELECT). This validator catches them
    UPSTREAM of routing so planning-mode output can say "input is
    incompatible" rather than "tool fell back silently."
    """
    issues: list[ConsistencyIssue] = []

    election = ti.election_made
    target = ti.target_entity_type

    # §338(g) / §338(h)(10) / §336(e) require a corporate target
    if election in (ElectionType.SEC_338G, ElectionType.SEC_338H10, ElectionType.SEC_336E):
        if target not in (EntityType.C_CORP, EntityType.S_CORP):
            issues.append(ConsistencyIssue(
                severity=ConsistencyIssueSeverity.ERROR,
                rule_name="election_requires_corp_target",
                message=(
                    f"Election {election.value} requires a corporate target; "
                    f"target_entity_type is {target.value}. No scenario will run "
                    f"for this election."
                ),
                fields_involved=["election_made", "target_entity_type"],
            ))

    # §754 election only meaningful on a partnership target
    if election == ElectionType.SEC_754:
        if target not in (EntityType.PARTNERSHIP, EntityType.LLC_PARTNERSHIP):
            issues.append(ConsistencyIssue(
                severity=ConsistencyIssueSeverity.ERROR,
                rule_name="sec_754_requires_partnership_target",
                message=(
                    f"§754 election applies only to partnership-taxed targets; "
                    f"target_entity_type is {target.value}."
                ),
                fields_involved=["election_made", "target_entity_type"],
            ))

    # §338 elections require a stock acquisition (STOCK_SALE form)
    if election in (ElectionType.SEC_338G, ElectionType.SEC_338H10, ElectionType.SEC_336E):
        if ti.transaction_form != TransactionForm.STOCK_SALE:
            issues.append(ConsistencyIssue(
                severity=ConsistencyIssueSeverity.ERROR,
                rule_name="stock_election_requires_stock_sale",
                message=(
                    f"Election {election.value} applies only to stock acquisitions; "
                    f"transaction_form is {ti.transaction_form.value}."
                ),
                fields_involved=["election_made", "transaction_form"],
            ))

    return issues


def _check_s_corp_completeness(ti: TaxInput) -> list[ConsistencyIssue]:
    """
    S corp target requires shareholder information for several computations
    (pass-through income, §1366 basis adjustments, liquidation gain). Missing
    shareholder_list is a WARN (not ERROR) because some paths — e.g., plain
    stock sale at entity level — may not strictly need it. The engine will
    still produce a directional answer but one worth flagging.
    """
    issues: list[ConsistencyIssue] = []

    if ti.target_entity_type == EntityType.S_CORP:
        if not ti.shareholder_list:
            issues.append(ConsistencyIssue(
                severity=ConsistencyIssueSeverity.WARN,
                rule_name="s_corp_missing_shareholder_list",
                message=(
                    "S corp target supplied without shareholder_list. "
                    "Pass-through computations (§1366) and deemed-liquidation "
                    "gain (§331) will be under-specified. Review required."
                ),
                fields_involved=["target_entity_type", "shareholder_list"],
            ))

        # S corp + §338(h)(10) or §336(e) requires consent. None means
        # "unknown," which is captured in eligibility as CONDITIONAL; here
        # we only flag the affirmative False (known refusal) as a warning.
        if ti.s_corp_all_shareholder_consent is False:
            issues.append(ConsistencyIssue(
                severity=ConsistencyIssueSeverity.WARN,
                rule_name="s_corp_consent_refused",
                message=(
                    "s_corp_all_shareholder_consent = False. Joint-election "
                    "routes (§338(h)(10), §336(e)) are unavailable. §338(g) is "
                    "unilateral (buyer-only election) and remains legally "
                    "available when the buyer is a corporation — though it is "
                    "typically economically dominated on S corp targets. "
                    "Plain stock sale remains available."
                ),
                fields_involved=["s_corp_all_shareholder_consent"],
            ))

    return issues


def _check_shareholder_percentages(ti: TaxInput) -> list[ConsistencyIssue]:
    """If shareholder_list is supplied, percentages should sum to ~100%."""
    issues: list[ConsistencyIssue] = []

    if ti.shareholder_list:
        total = sum((sh.pct for sh in ti.shareholder_list), start=ZERO)
        # Allow small rounding tolerance
        if abs(total - Decimal("100")) > Decimal("0.5"):
            issues.append(ConsistencyIssue(
                severity=ConsistencyIssueSeverity.ERROR,
                rule_name="shareholder_percentages_dont_sum",
                message=(
                    f"shareholder_list percentages sum to {total}%, expected 100%. "
                    f"Pass-through allocations will be wrong."
                ),
                fields_involved=["shareholder_list"],
            ))

    return issues


def _check_percent_acquired_bounds(ti: TaxInput) -> list[ConsistencyIssue]:
    """percent_acquired must be in (0, 100]."""
    issues: list[ConsistencyIssue] = []

    if ti.percent_acquired <= ZERO:
        issues.append(ConsistencyIssue(
            severity=ConsistencyIssueSeverity.ERROR,
            rule_name="percent_acquired_non_positive",
            message=(
                f"percent_acquired = {ti.percent_acquired}%. Must be positive."
            ),
            fields_involved=["percent_acquired"],
        ))
    elif ti.percent_acquired > Decimal("100"):
        issues.append(ConsistencyIssue(
            severity=ConsistencyIssueSeverity.ERROR,
            rule_name="percent_acquired_above_100",
            message=(
                f"percent_acquired = {ti.percent_acquired}%. Cannot exceed 100%."
            ),
            fields_involved=["percent_acquired"],
        ))

    return issues


def _check_depreciation_vs_basis(ti: TaxInput) -> list[ConsistencyIssue]:
    """Per-asset: depreciation_taken must not exceed tax_basis."""
    issues: list[ConsistencyIssue] = []

    for idx, asset in enumerate(ti.asset_classes or []):
        if asset.depreciation_taken > asset.tax_basis and asset.tax_basis > ZERO:
            issues.append(ConsistencyIssue(
                severity=ConsistencyIssueSeverity.WARN,
                rule_name="depreciation_exceeds_basis",
                message=(
                    f"Asset {idx} ({asset.description or asset.asset_class}): "
                    f"depreciation_taken ({asset.depreciation_taken}) exceeds "
                    f"tax_basis ({asset.tax_basis}). Verify basis is ORIGINAL "
                    f"(pre-depreciation), not adjusted basis."
                ),
                fields_involved=["asset_classes"],
            ))

    return issues


# ---------------------------------------------------------------------------
# Layer 3 rules — plausibility / sanity
# ---------------------------------------------------------------------------

def _check_gain_ratio(ti: TaxInput) -> list[ConsistencyIssue]:
    """
    Purchase price / aggregate tax basis should fall in a reasonable band.
    Very high ratios suggest massive built-in gain (possible but worth
    flagging for data-entry verification). Very low ratios suggest a loss
    transaction or a typo.
    """
    issues: list[ConsistencyIssue] = []

    basis = ti.target_aggregate_tax_basis
    if basis <= ZERO:
        # Can't compute ratio — either legitimately zero basis or unsupplied.
        # No issue raised; downstream engine will handle.
        return issues

    if ti.purchase_price <= ZERO:
        return issues

    ratio = ti.purchase_price / basis

    if ratio > HIGH_GAIN_RATIO:
        issues.append(ConsistencyIssue(
            severity=ConsistencyIssueSeverity.WARN,
            rule_name="gain_ratio_very_high",
            message=(
                f"purchase_price / aggregate_tax_basis = {ratio:.1f}x "
                f"(${ti.purchase_price:,} / ${basis:,}). Very large gain "
                f"implied. Verify purchase_price and target_aggregate_tax_basis "
                f"are correct and internally consistent."
            ),
            fields_involved=["purchase_price", "target_aggregate_tax_basis"],
        ))
    elif ratio < LOW_GAIN_RATIO:
        issues.append(ConsistencyIssue(
            severity=ConsistencyIssueSeverity.WARN,
            rule_name="gain_ratio_very_low",
            message=(
                f"purchase_price / aggregate_tax_basis = {ratio:.2f}x "
                f"(${ti.purchase_price:,} / ${basis:,}). Loss transaction "
                f"indicated. Consider §267(a)(1) / §707(b) related-party loss "
                f"disallowance and §1211 capital loss limits."
            ),
            fields_involved=["purchase_price", "target_aggregate_tax_basis"],
        ))

    return issues


def _check_deal_size_sanity(ti: TaxInput) -> list[ConsistencyIssue]:
    """Catch obvious typos in economic fields."""
    issues: list[ConsistencyIssue] = []

    if ti.purchase_price < ZERO:
        issues.append(ConsistencyIssue(
            severity=ConsistencyIssueSeverity.ERROR,
            rule_name="negative_purchase_price",
            message=f"purchase_price is negative (${ti.purchase_price:,}).",
            fields_involved=["purchase_price"],
        ))

    if ti.liabilities_assumed < ZERO:
        issues.append(ConsistencyIssue(
            severity=ConsistencyIssueSeverity.ERROR,
            rule_name="negative_liabilities",
            message=f"liabilities_assumed is negative (${ti.liabilities_assumed:,}).",
            fields_involved=["liabilities_assumed"],
        ))

    # Transaction costs exceeding purchase price is almost certainly a typo
    if (ti.transaction_costs_buyer > ti.purchase_price and ti.purchase_price > ZERO):
        issues.append(ConsistencyIssue(
            severity=ConsistencyIssueSeverity.WARN,
            rule_name="buyer_costs_exceed_price",
            message=(
                f"transaction_costs_buyer (${ti.transaction_costs_buyer:,}) exceed "
                f"purchase_price (${ti.purchase_price:,}). Likely data-entry error."
            ),
            fields_involved=["transaction_costs_buyer", "purchase_price"],
        ))

    return issues


def _check_asset_class_fmv_sanity(ti: TaxInput) -> list[ConsistencyIssue]:
    """
    If asset_classes are provided, their FMVs should roughly match the
    economic anchor (purchase_price + liabilities_assumed) within a wide
    band. Wide band because transaction costs, contingent consideration,
    and classification differences make precise matching unreliable.
    """
    issues: list[ConsistencyIssue] = []

    if not ti.asset_classes:
        return issues

    total_fmv = sum((a.fmv for a in ti.asset_classes), start=ZERO)
    anchor = ti.purchase_price + ti.liabilities_assumed

    if anchor <= ZERO:
        return issues

    ratio = total_fmv / anchor

    # Allow 50% band — only flag egregious mismatches
    if ratio > Decimal("1.5"):
        issues.append(ConsistencyIssue(
            severity=ConsistencyIssueSeverity.WARN,
            rule_name="asset_fmv_greatly_exceeds_anchor",
            message=(
                f"Sum of asset FMVs (${total_fmv:,}) is {ratio:.2f}x the economic "
                f"anchor of purchase_price + liabilities_assumed (${anchor:,}). "
                f"Asset FMVs may be overstated or economic anchor understated."
            ),
            fields_involved=["asset_classes", "purchase_price", "liabilities_assumed"],
        ))
    elif ratio < Decimal("0.5"):
        issues.append(ConsistencyIssue(
            severity=ConsistencyIssueSeverity.WARN,
            rule_name="asset_fmv_greatly_below_anchor",
            message=(
                f"Sum of asset FMVs (${total_fmv:,}) is {ratio:.2f}x the economic "
                f"anchor of purchase_price + liabilities_assumed (${anchor:,}). "
                f"Asset FMVs may be understated — missing assets? Residual Class VII "
                f"(goodwill) will be very large in §1060 allocation."
            ),
            fields_involved=["asset_classes", "purchase_price", "liabilities_assumed"],
        ))

    return issues


# ---------------------------------------------------------------------------
# Convenience helpers
# ---------------------------------------------------------------------------

def has_errors(issues: list[ConsistencyIssue]) -> bool:
    """True if any issue is ERROR-severity."""
    return any(i.severity == ConsistencyIssueSeverity.ERROR for i in issues)


def issues_as_warnings(issues: list[ConsistencyIssue]) -> list[str]:
    """Flatten WARN-severity issues into human-readable strings for attachment."""
    return [
        f"[{i.rule_name}] {i.message}"
        for i in issues
        if i.severity == ConsistencyIssueSeverity.WARN
    ]
