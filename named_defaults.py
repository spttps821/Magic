"""
Routing engine implementing spec v10.7 Section 1 decision tree.

Takes TaxInput, returns RoutingResult with the selected rule_id,
computation_ref, and any review_required flags.

This module contains ZERO computation logic — only routing decisions.
All computation is in app/engine/section4/.
"""
from decimal import Decimal

from app.shared.enums import (
    TransactionForm, EntityType, SellerType, ElectionType,
    PostAcquisitionAction, PartnershipMergerMethod,
    RuleID, StepUpResult,
)
from app.shared.models import TaxInput, RoutingResult


# Spec Section 1: minimum 80% for QSP/QSD
QSP_THRESHOLD = Decimal("80")


def route(tax_input: TaxInput) -> RoutingResult:
    """
    Main routing entry point. Implements spec Section 1 decision tree.

    Returns RoutingResult with rule_id, computation_ref, and flags.
    """
    form = tax_input.transaction_form

    if form == TransactionForm.ASSET_SALE:
        return _route_asset_sale(tax_input)
    elif form == TransactionForm.STOCK_SALE:
        return _route_stock_sale(tax_input)
    elif form == TransactionForm.SMLLC_INTEREST_SALE:
        return _route_smllc(tax_input)
    elif form == TransactionForm.PARTNERSHIP_INTEREST_SALE:
        return _route_partnership(tax_input)
    elif form == TransactionForm.MERGER:
        return _route_merger(tax_input)
    else:
        return RoutingResult(
            rule_id=RuleID.R_NONSTEPUP_1,
            computation_ref="N/A",
            routing_path=["unknown_form", "no_step_up"],
            step_up_result=StepUpResult.NO_STEP_UP,
            review_required=True,
            review_required_reasons=["Unrecognized transaction form"],
        )


# ---------------------------------------------------------------------------
# Asset sale routing
# ---------------------------------------------------------------------------

def _route_asset_sale(ti: TaxInput) -> RoutingResult:
    """Spec Section 1: Direct Asset Acquisition → R-1060-1."""
    return RoutingResult(
        rule_id=RuleID.R_1060_1,
        computation_ref="Section 4.1",
        routing_path=["asset_sale", "direct_acquisition"],
        step_up_result=StepUpResult.FULL_INSIDE,
    )


# ---------------------------------------------------------------------------
# Stock sale routing
# ---------------------------------------------------------------------------

def _route_stock_sale(ti: TaxInput) -> RoutingResult:
    """
    Spec Section 1: Stock Acquisition routing.
    Sub-routes based on election, buyer/seller type, and percent acquired.
    """
    election = ti.election_made
    path = ["stock_sale"]

    # No election
    if election == ElectionType.NONE:
        return _route_stock_no_election(ti, path)

    # §338(g)
    if election == ElectionType.SEC_338G:
        return _route_338g(ti, path)

    # §338(h)(10)
    if election == ElectionType.SEC_338H10:
        return _route_338h10(ti, path)

    # §336(e)
    if election == ElectionType.SEC_336E:
        return _route_336e(ti, path)

    # Unknown election
    if election == ElectionType.UNKNOWN:
        path.append("election_unknown")
        return RoutingResult(
            rule_id=RuleID.R_STOCK_NOELECT,
            computation_ref="Section 4.7",
            routing_path=path,
            step_up_result=StepUpResult.NO_STEP_UP,
            review_required=True,
            review_required_reasons=["Election type unknown — defaulting to no-election path"],
        )

    # Fallback
    return _route_stock_no_election(ti, path)


def _route_stock_no_election(ti: TaxInput, path: list[str]) -> RoutingResult:
    """
    Stock sale with no election. Check for post-acquisition actions.
    Spec Section 1: Plain stock sale → R-STOCK-NOELECT, or
    §331 liquidation → R-331-LIQ, or §332 → R-332-1, or CTB → R-CTB-1.
    """
    paa = ti.post_acquisition_action
    path = path + ["no_election"]

    # CTB election post-close
    if paa == PostAcquisitionAction.CTB_ELECTION:
        path.append("ctb_election")
        return RoutingResult(
            rule_id=RuleID.R_CTB_1,
            computation_ref="Section 4.10",
            routing_path=path,
            step_up_result=StepUpResult.DEPENDS,
            review_required=True,
            review_required_reasons=["CTB conversion: direction and buyer type determine result"],
        )

    # §332 liquidation (corporate buyer with 80%+)
    if paa == PostAcquisitionAction.SEC_332_LIQUIDATION:
        path.append("332_liquidation")
        buyer_is_corp = ti.buyer_entity_type in (EntityType.C_CORP, EntityType.S_CORP)
        if not buyer_is_corp or ti.percent_acquired < QSP_THRESHOLD:
            path.append("332_prerequisites_not_met")
            return RoutingResult(
                rule_id=RuleID.R_STOCK_NOELECT,
                computation_ref="Section 4.7",
                routing_path=path,
                step_up_result=StepUpResult.NO_STEP_UP,
                review_required=True,
                review_required_reasons=[
                    "§332 requires corporate buyer with 80%+ ownership. "
                    "May be §331 taxable liquidation instead."
                ],
                warnings=["§332 prerequisites not met — consider §331 path."],
            )
        return RoutingResult(
            rule_id=RuleID.R_332_1,
            computation_ref="N/A",
            routing_path=path,
            step_up_result=StepUpResult.CARRYOVER,
            warnings=["§332 liquidation produces CARRYOVER basis — no step-up"],
        )

    # §331 liquidation (non-corporate buyer)
    if paa == PostAcquisitionAction.SEC_331_LIQUIDATION:
        path.append("331_liquidation")
        buyer_is_corp = ti.buyer_entity_type in (EntityType.C_CORP, EntityType.S_CORP)
        if buyer_is_corp and ti.percent_acquired >= QSP_THRESHOLD:
            path.append("331_blocked_corp_buyer")
            return RoutingResult(
                rule_id=RuleID.R_332_1,
                computation_ref="N/A",
                routing_path=path,
                step_up_result=StepUpResult.CARRYOVER,
                warnings=["Corporate buyer with 80%+ → §332 applies, NOT §331. Carryover basis, no step-up."],
                review_required=True,
                review_required_reasons=["§331 not available — §332 applies to corporate buyer with 80%+"],
            )
        return RoutingResult(
            rule_id=RuleID.R_331_LIQ,
            computation_ref="Section 4.8",
            routing_path=path,
            step_up_result=StepUpResult.FULL_INSIDE,
            review_required=True,
            review_required_reasons=["Section 4.8 computation deferred — route-and-flag only in Build 1"],
            warnings=["DOUBLE TAX: Target §336 gain + Buyer §331 gain/loss"],
        )

    # Plain stock sale — no step-up
    path.append("plain_stock_sale")
    result = RoutingResult(
        rule_id=RuleID.R_STOCK_NOELECT,
        computation_ref="Section 4.7",
        routing_path=path,
        step_up_result=StepUpResult.NO_STEP_UP,
        warnings=["No inside step-up. Consider §338(h)(10), §336(e), or CTB election."],
    )
    return result


def _route_338g(ti: TaxInput, path: list[str]) -> RoutingResult:
    """
    §338(g) routing. Spec Section 1 prerequisites:
    - Buyer must be a corporation
    - 80%+ acquired by purchase within 12 months
    """
    path = path + ["338g"]
    warnings = []
    review_reasons = []

    # Buyer must be corporation
    buyer_is_corp = ti.buyer_entity_type in (EntityType.C_CORP, EntityType.S_CORP)
    if not buyer_is_corp:
        path.append("buyer_not_corp")
        return RoutingResult(
            rule_id=RuleID.R_STOCK_NOELECT,
            computation_ref="Section 4.7",
            routing_path=path,
            step_up_result=StepUpResult.NO_STEP_UP,
            warnings=["§338(g) requires corporate buyer. Buyer is not a corporation."],
            review_required=True,
            review_required_reasons=["§338(g) election invalid — buyer not a corporation"],
        )

    # 80% threshold
    if ti.percent_acquired < QSP_THRESHOLD:
        path.append("below_80pct")
        return RoutingResult(
            rule_id=RuleID.R_STOCK_NOELECT,
            computation_ref="Section 4.7",
            routing_path=path,
            step_up_result=StepUpResult.NO_STEP_UP,
            warnings=[f"§338(g) requires 80%+ QSP. Only {ti.percent_acquired}% acquired."],
            review_required=True,
            review_required_reasons=["§338(g) election invalid — below 80% threshold"],
        )

    path.append("qualified")
    warnings.append("WARNING: §338(g) causes DOUBLE TAX on domestic C corp targets. Consider §338(h)(10) or §336(e).")

    return RoutingResult(
        rule_id=RuleID.R_338G_1,
        computation_ref="Section 4.2",
        routing_path=path,
        step_up_result=StepUpResult.FULL_INSIDE,
        warnings=warnings,
    )


def _route_338h10(ti: TaxInput, path: list[str]) -> RoutingResult:
    """
    §338(h)(10) routing. Spec Section 1 prerequisites:
    - Buyer must be a corporation
    - Target must be C corp or S corp
    - Seller must be consolidated group, affiliate, or S corp shareholders
    - 80%+ acquired by purchase
    - Joint election + all S corp shareholders consent
    """
    path = path + ["338h10"]

    # Buyer must be corporation
    buyer_is_corp = ti.buyer_entity_type in (EntityType.C_CORP, EntityType.S_CORP)
    if not buyer_is_corp:
        path.append("buyer_not_corp")
        return RoutingResult(
            rule_id=RuleID.R_STOCK_NOELECT,
            computation_ref="Section 4.7",
            routing_path=path,
            step_up_result=StepUpResult.NO_STEP_UP,
            warnings=["§338(h)(10) requires corporate buyer."],
            review_required=True,
            review_required_reasons=["§338(h)(10) election invalid — buyer not a corporation"],
        )

    # Target must be C corp or S corp
    if ti.target_entity_type not in (EntityType.C_CORP, EntityType.S_CORP):
        path.append("target_not_corp")
        return RoutingResult(
            rule_id=RuleID.R_STOCK_NOELECT,
            computation_ref="Section 4.7",
            routing_path=path,
            step_up_result=StepUpResult.NO_STEP_UP,
            warnings=["§338(h)(10) requires C corp or S corp target."],
            review_required=True,
            review_required_reasons=["§338(h)(10) election invalid — target not a corporation"],
        )

    # Seller must qualify — and must be present
    qualifying_sellers = {
        SellerType.CONSOLIDATED_GROUP, SellerType.AFFILIATE,
        SellerType.S_CORP_SHAREHOLDERS,
    }
    if ti.seller_type is None:
        path.append("seller_type_missing")
        return RoutingResult(
            rule_id=RuleID.R_STOCK_NOELECT,
            computation_ref="Section 4.7",
            routing_path=path,
            step_up_result=StepUpResult.NO_STEP_UP,
            review_required=True,
            review_required_reasons=["§338(h)(10) requires qualifying seller type — seller type not provided"],
            warnings=["Seller type is required to determine §338(h)(10) eligibility."],
        )

    if ti.seller_type not in qualifying_sellers:
        path.append("seller_not_qualifying")
        return RoutingResult(
            rule_id=RuleID.R_STOCK_NOELECT,
            computation_ref="Section 4.7",
            routing_path=path,
            step_up_result=StepUpResult.NO_STEP_UP,
            warnings=["§338(h)(10) requires seller to be consolidated group, affiliate, or S corp shareholders."],
            review_required=True,
            review_required_reasons=["§338(h)(10) election invalid — seller does not qualify"],
        )

    # 80% threshold
    if ti.percent_acquired < QSP_THRESHOLD:
        path.append("below_80pct")
        return RoutingResult(
            rule_id=RuleID.R_STOCK_NOELECT,
            computation_ref="Section 4.7",
            routing_path=path,
            step_up_result=StepUpResult.NO_STEP_UP,
            warnings=["§338(h)(10) requires 80%+ QSP."],
            review_required=True,
            review_required_reasons=["§338(h)(10) election invalid — below 80% threshold"],
        )

    # S corp consent check
    if ti.target_entity_type == EntityType.S_CORP:
        if ti.s_corp_all_shareholder_consent is False:
            path.append("s_corp_no_consent")
            return RoutingResult(
                rule_id=RuleID.R_STOCK_NOELECT,
                computation_ref="Section 4.7",
                routing_path=path,
                step_up_result=StepUpResult.NO_STEP_UP,
                warnings=["§338(h)(10) for S corp requires ALL shareholders to consent."],
                review_required=True,
                review_required_reasons=["§338(h)(10) election invalid — not all S corp shareholders consent"],
            )

    path.append("qualified")
    return RoutingResult(
        rule_id=RuleID.R_338H10_1,
        computation_ref="Section 4.3",
        routing_path=path,
        step_up_result=StepUpResult.FULL_INSIDE,
    )


def _route_336e(ti: TaxInput, path: list[str]) -> RoutingResult:
    """
    §336(e) routing. Spec Section 1 prerequisites:
    - Seller must be domestic corp or S corp shareholders
    - Target must be C corp or S corp
    - 80%+ disposed in 12 months (QSD)
    - Joint election by seller and target
    - All S corp shareholders consent

    OVERLAP RULE (Reg. §1.336-1(b)(6)):
    If transaction also qualifies as QSP under §338, §338 governs and §336(e) is unavailable.
    BUT: partnership buyers CANNOT make QSP, so overlap rule does NOT apply.
    AND: §351 exchanges are NOT "purchases" — if §351 applies, no QSP, no overlap block.
    """
    path = path + ["336e"]

    # Target must be C corp or S corp
    if ti.target_entity_type not in (EntityType.C_CORP, EntityType.S_CORP):
        path.append("target_not_corp")
        return RoutingResult(
            rule_id=RuleID.R_STOCK_NOELECT,
            computation_ref="Section 4.7",
            routing_path=path,
            step_up_result=StepUpResult.NO_STEP_UP,
            warnings=["§336(e) requires C corp or S corp target."],
            review_required=True,
            review_required_reasons=["§336(e) election invalid — target not a corporation"],
        )

    # Seller must qualify
    qualifying_sellers_336e = {
        SellerType.C_CORP, SellerType.S_CORP_SHAREHOLDERS,
        SellerType.CONSOLIDATED_GROUP, SellerType.AFFILIATE,
    }
    if ti.seller_type is None:
        path.append("seller_type_missing")
        return RoutingResult(
            rule_id=RuleID.R_STOCK_NOELECT,
            computation_ref="Section 4.7",
            routing_path=path,
            step_up_result=StepUpResult.NO_STEP_UP,
            review_required=True,
            review_required_reasons=["§336(e) requires qualifying seller — seller type not provided"],
        )

    if ti.seller_type not in qualifying_sellers_336e:
        path.append("seller_not_qualifying")
        return RoutingResult(
            rule_id=RuleID.R_STOCK_NOELECT,
            computation_ref="Section 4.7",
            routing_path=path,
            step_up_result=StepUpResult.NO_STEP_UP,
            warnings=["§336(e) requires seller to be domestic corp or S corp shareholders."],
            review_required=True,
            review_required_reasons=["§336(e) election invalid — seller does not qualify"],
        )

    # Overlap check: QSP requires corporate buyer + 80%+
    # If buyer stock was issued, §351 may apply — but Build 1 cannot determine
    # if §351 control test is satisfied. Flag review instead of assuming.
    buyer_is_corp = ti.buyer_entity_type in (EntityType.C_CORP, EntityType.S_CORP)
    if buyer_is_corp and ti.percent_acquired >= QSP_THRESHOLD:
        if ti.section_351_stock_issued:
            # §351 stock issued — need control determination to know if QSP exists
            path.append("possible_351_exchange")
            return RoutingResult(
                rule_id=RuleID.R_STOCK_NOELECT,
                computation_ref="Section 4.7",
                routing_path=path,
                step_up_result=StepUpResult.NO_STEP_UP,
                review_required=True,
                review_required_reasons=[
                    "Need §351 control determination to evaluate whether QSP overlap blocks §336(e)."
                ],
                warnings=[
                    "Buyer stock/equity was issued to seller(s).",
                    "If §351 control is satisfied, no QSP exists and §336(e) may be available.",
                    "If busted §351, QSP overlap may block §336(e).",
                    "Build 1 cannot determine the §351 control test from current inputs.",
                ],
            )

        # No stock issued — definite QSP, overlap blocks §336(e)
        path.append("overlap_qsp_blocks_336e")
        return RoutingResult(
            rule_id=RuleID.R_STOCK_NOELECT,
            computation_ref="Section 4.7",
            routing_path=path,
            step_up_result=StepUpResult.NO_STEP_UP,
            warnings=[
                "OVERLAP: Transaction qualifies as QSP under §338. §336(e) is unavailable per Reg. §1.336-1(b)(6).",
                "Consider §338(h)(10) or §338(g) instead.",
            ],
            review_required=True,
            review_required_reasons=["§336(e) blocked by QSP overlap rule — route to §338"],
        )

    # 80% threshold
    if ti.percent_acquired < QSP_THRESHOLD:
        path.append("below_80pct")
        return RoutingResult(
            rule_id=RuleID.R_STOCK_NOELECT,
            computation_ref="Section 4.7",
            routing_path=path,
            step_up_result=StepUpResult.NO_STEP_UP,
            warnings=["§336(e) requires 80%+ disposed in 12 months."],
            review_required=True,
            review_required_reasons=["§336(e) election invalid — below 80% threshold"],
        )

    # S corp consent check
    if ti.target_entity_type == EntityType.S_CORP:
        if ti.s_corp_all_shareholder_consent is False:
            path.append("s_corp_no_consent")
            return RoutingResult(
                rule_id=RuleID.R_STOCK_NOELECT,
                computation_ref="Section 4.7",
                routing_path=path,
                step_up_result=StepUpResult.NO_STEP_UP,
                warnings=["§336(e) for S corp requires ALL shareholders to consent (including non-selling)."],
                review_required=True,
                review_required_reasons=["§336(e) election invalid — not all S corp shareholders consent"],
            )

    path.append("qualified")
    return RoutingResult(
        rule_id=RuleID.R_336E_1,
        computation_ref="Section 4.4",
        routing_path=path,
        step_up_result=StepUpResult.FULL_INSIDE,
    )


# ---------------------------------------------------------------------------
# SMLLC / Disregarded entity routing
# ---------------------------------------------------------------------------

def _route_smllc(ti: TaxInput) -> RoutingResult:
    """Spec Section 1: Disregarded Entity (SMLLC) transactions → R-DE-1."""
    path = ["smllc_interest_sale"]
    review_required = False
    review_reasons = []

    if ti.percent_acquired < Decimal("100"):
        path.append("partial_sale")
        review_required = True
        review_reasons.append("Partial SMLLC sale (<100%) — split basis requires judgment")
        step_up = StepUpResult.SPLIT_BASIS
    else:
        path.append("full_100pct_sale")
        step_up = StepUpResult.FULL_INSIDE

    return RoutingResult(
        rule_id=RuleID.R_DE_1,
        computation_ref="Section 4.6",
        routing_path=path,
        step_up_result=step_up,
        review_required=review_required,
        review_required_reasons=review_reasons,
    )


# ---------------------------------------------------------------------------
# Partnership routing
# ---------------------------------------------------------------------------

def _route_partnership(ti: TaxInput) -> RoutingResult:
    """
    Spec Section 1: Partnership / LLC taxed as partnership.
    Sub-routes: §754 in effect, no §754, tiered, merger.
    """
    path = ["partnership_interest_sale"]

    # Check for tiered partnership first (RT-15)
    if ti.target_holds_partnership_interest:
        path.append("tiered_partnership")
        return RoutingResult(
            rule_id=RuleID.R_TIERED_743B,
            computation_ref="N/A — route-only in Build 1",
            routing_path=path,
            step_up_result=StepUpResult.BUYER_SPECIFIC,
            review_required=True,
            review_required_reasons=["ALWAYS — tiered structures require expert judgment."],
        )

    # Check for partnership merger (RT-16)
    if ti.partnership_merger_flag:
        path.append("partnership_merger")
        method = ti.partnership_merger_method
        if method:
            path.append(method.value)
        return RoutingResult(
            rule_id=RuleID.R_PSHIP_MERGER_708,
            computation_ref="N/A — route-only in Build 1",
            routing_path=path,
            step_up_result=StepUpResult.DEPENDS,
            review_required=True,
            review_required_reasons=["ALWAYS — merger mechanics require expert judgment."],
        )

    # §754 election in effect
    if ti.section_754_election:
        path.append("754_in_effect")
        return RoutingResult(
            rule_id=RuleID.R_743B_ADJUSTMENT,
            computation_ref="Section 4.5",
            routing_path=path,
            step_up_result=StepUpResult.BUYER_SPECIFIC,
        )

    # No §754 — check for mandatory adjustment (substantial built-in loss)
    path.append("no_754")

    # §743(d) mandatory fork: if substantial built-in loss exists (>$250K),
    # adjustment is required even without §754 election.
    # Check from asset_classes if available.
    if ti.asset_classes:
        total_basis = sum(a.tax_basis for a in ti.asset_classes)
        total_fmv = sum(a.fmv for a in ti.asset_classes)
        built_in_loss = total_basis - total_fmv
        if built_in_loss > Decimal("250000"):
            path.append("mandatory_743d_triggered")
            return RoutingResult(
                rule_id=RuleID.R_743B_MANDATORY,
                computation_ref="Section 4.5B",
                routing_path=path,
                step_up_result=StepUpResult.BUYER_SPECIFIC,
                review_required=True,
                review_required_reasons=[
                    "Mandatory §743(d) adjustment: substantial built-in loss >$250K "
                    "detected even without §754 election."
                ],
            )

    return RoutingResult(
        rule_id=RuleID.R_PSHIP_NOELECT,
        computation_ref="Section 4.9",
        routing_path=path,
        step_up_result=StepUpResult.NO_STEP_UP,
        review_required=True,
        review_required_reasons=[
            "Section 4.9 computation deferred — route-and-flag only in Build 1",
            "Second §743(d) threshold prong (transferee hypothetical loss test) not fully evaluated in Build 1",
        ],
        warnings=[
            "No §754 election — no inside step-up unless mandatory §743(d) adjustment applies.",
            "Aggregate built-in loss test checked; transferee hypothetical-loss prong may still require review.",
        ],
    )


# ---------------------------------------------------------------------------
# Merger routing
# ---------------------------------------------------------------------------

def _route_merger(ti: TaxInput) -> RoutingResult:
    """
    Spec Section 1: Merger transactions.
    Partnership mergers route to R-PSHIP-MERGER-708.
    Corporate mergers route to non-step-up or taxable depending on qualification.
    """
    path = ["merger"]

    # Partnership merger
    target_is_pship = ti.target_entity_type in (
        EntityType.PARTNERSHIP, EntityType.LLC_PARTNERSHIP,
    )
    if target_is_pship or ti.partnership_merger_flag:
        path.append("partnership_merger")
        method = ti.partnership_merger_method
        if method:
            path.append(method.value)
        return RoutingResult(
            rule_id=RuleID.R_PSHIP_MERGER_708,
            computation_ref="N/A — route-only in Build 1",
            routing_path=path,
            step_up_result=StepUpResult.DEPENDS,
            review_required=True,
            review_required_reasons=["ALWAYS — merger mechanics require expert judgment."],
        )

    # Corporate merger — generally non-step-up (§368 reorganization)
    # But Build 1 cannot distinguish qualifying from non-qualifying mergers
    path.append("corporate_merger")
    return RoutingResult(
        rule_id=RuleID.R_NONSTEPUP_1,
        computation_ref="N/A",
        routing_path=path,
        step_up_result=StepUpResult.CARRYOVER,
        review_required=True,
        review_required_reasons=["Corporate merger subtype not fully classified in Build 1"],
        warnings=[
            "Assumed qualifying corporate merger (carryover basis).",
            "Non-qualifying reverse merger or F reorg may produce different result — requires review.",
        ],
    )
