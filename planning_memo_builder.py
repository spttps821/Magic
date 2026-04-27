"""
Section 7 — Seller Tax Cost.

Computes total seller tax cost by entity type and route:
  - C corp: entity-level tax on gain (flat 21%)
  - S corp: §1374 BIG tax + shareholder pass-through by character (from Batch A)
  - Individual/shareholder: character-bucketed (recapture, §1231, capital)
  - §338(g): target-level deemed sale tax only (seller stock tax in Section 7)
  - Stock no election: by seller entity type (corp rate vs LTCG rate)
  - Disregarded entity: character-bucketed from Branch A/B detail

Authority: §1001, §1245, §1250, §291, §1231, §1374, §1366(f)(2), §1411
"""
from dataclasses import dataclass, field
from decimal import Decimal

from app.shared.decimal_utils import ZERO
from app.shared.enums import EntityType, SellerType, RuleID


@dataclass
class CharacterTaxDetail:
    """Tax computation for one character bucket."""
    character: str = ""
    amount: Decimal = ZERO
    rate: Decimal = ZERO
    tax: Decimal = ZERO


@dataclass
class SellerTaxResult:
    """Complete Section 7 output."""
    seller_type: str = ""
    entity_tax: Decimal = ZERO
    shareholder_tax: Decimal = ZERO
    tax_by_character: list[CharacterTaxDetail] = field(default_factory=list)
    niit_amount: Decimal = ZERO
    total_seller_tax: Decimal = ZERO
    total_gain: Decimal = ZERO
    effective_rate: Decimal = ZERO
    warnings: list[str] = field(default_factory=list)


def compute_seller_tax(tax_input, engine_result) -> SellerTaxResult:
    """Compute seller tax cost per spec Section 7."""
    ti = tax_input
    result = SellerTaxResult()
    warnings = []

    target_type = ti.target_entity_type
    rule_id = engine_result.routing.rule_id if engine_result.routing else None

    corp_rate = ti.federal_corporate_rate or Decimal("0.21")
    ordinary_rate = ti.federal_ordinary_rate or Decimal("0.37")
    cap_gains_rate = ti.federal_capital_gains_rate or Decimal("0.20")
    niit_rate = ti.niit_rate or Decimal("0.038")
    niit_applicable = getattr(ti, 'niit_applicable', False)

    # --- Direct asset sale (Section 7.1) ---
    if rule_id == RuleID.R_1060_1 and engine_result.direct_asset:
        comp = engine_result.direct_asset
        result.seller_type = target_type.value
        result.total_gain = comp.seller_total_gain

        if target_type == EntityType.C_CORP:
            result = _tax_from_character_buckets_c_corp(comp.seller_asset_results, corp_rate)
        elif target_type == EntityType.S_CORP:
            result = _tax_from_character_buckets_passthrough(comp.seller_asset_results, ordinary_rate, cap_gains_rate, niit_applicable, niit_rate)
            result.seller_type = "s_corp"
        else:
            result = _tax_from_character_buckets_passthrough(comp.seller_asset_results, ordinary_rate, cap_gains_rate, niit_applicable, niit_rate)
            result.seller_type = "individual"
        result.total_gain = comp.seller_total_gain

    # --- §338(g) — target-level tax only ---
    elif rule_id == RuleID.R_338G_1 and engine_result.sec338g:
        comp = engine_result.sec338g
        result.seller_type = "c_corp_double_tax"
        result.entity_tax = comp.target_level_tax
        result.total_gain = comp.target_deemed_sale_gain
        result.total_seller_tax = result.entity_tax
        warnings.append("§338(g) DOUBLE TAX: entity-level deemed sale tax computed. "
                        "Seller stock-level tax requires seller stock basis input (Section 7).")

    # --- §338(h)(10) — consume Batch A shareholder pass-throughs ---
    elif rule_id == RuleID.R_338H10_1 and engine_result.sec338h10:
        comp = engine_result.sec338h10
        result.entity_tax = comp.big_tax_amount
        result.total_gain = comp.deemed_sale_gain

        if comp.shareholder_passthroughs:
            result = _tax_from_shareholder_passthroughs(
                comp.shareholder_passthroughs, comp.big_tax_amount,
                comp.deemed_sale_gain, ordinary_rate, cap_gains_rate,
                niit_applicable, niit_rate,
            )
        else:
            # C corp consolidated — flat rate on deemed sale gain
            result.seller_type = "c_corp_consolidated"
            result.entity_tax = comp.big_tax_amount
            result.total_gain = comp.deemed_sale_gain
            result.total_seller_tax = result.entity_tax

    # --- §336(e) — consume Batch A shareholder pass-throughs ---
    elif rule_id == RuleID.R_336E_1 and engine_result.sec336e:
        comp = engine_result.sec336e
        result.total_gain = comp.adadp - (ti.target_aggregate_tax_basis or ZERO)

        if target_type == EntityType.S_CORP and comp.shareholder_passthroughs:
            result = _tax_from_shareholder_passthroughs(
                comp.shareholder_passthroughs, comp.big_tax_amount,
                result.total_gain, ordinary_rate, cap_gains_rate,
                niit_applicable, niit_rate,
            )
        elif target_type == EntityType.C_CORP:
            result.seller_type = "c_corp"
            result.total_gain = comp.adadp - (ti.target_aggregate_tax_basis or ZERO)
            result.entity_tax = max(ZERO, result.total_gain) * corp_rate
            result.total_seller_tax = result.entity_tax
            result.tax_by_character = [
                CharacterTaxDetail("deemed_sale_gain", result.total_gain, corp_rate, result.entity_tax),
            ]
        else:
            warnings.append("§336(e) seller tax: entity type not fully supported in Build 1.")

    # --- Stock no election — by seller entity type ---
    elif rule_id == RuleID.R_STOCK_NOELECT and engine_result.stock_no_election:
        comp = engine_result.stock_no_election
        result.total_gain = comp.total_seller_gain

        if ti.seller_type in (SellerType.C_CORP, SellerType.CONSOLIDATED_GROUP):
            result.seller_type = "c_corp_stock_seller"
            result.entity_tax = comp.total_seller_gain * corp_rate
            result.total_seller_tax = result.entity_tax
            result.tax_by_character = [
                CharacterTaxDetail("capital_gain", comp.total_seller_gain, corp_rate, result.entity_tax),
            ]
        else:
            result.seller_type = "shareholder_stock_seller"
            result.shareholder_tax = comp.total_seller_gain * cap_gains_rate
            if niit_applicable:
                result.niit_amount = comp.total_seller_gain * niit_rate
            result.total_seller_tax = result.shareholder_tax + result.niit_amount
            result.tax_by_character = [
                CharacterTaxDetail("capital_gain", comp.total_seller_gain, cap_gains_rate, result.shareholder_tax),
            ]

    # --- Disregarded entity — owner is the taxpayer ---
    # A DRE is disregarded for federal tax. The OWNER's entity type controls
    # the rate: C corp owners pay 21% flat (no preferential cap gains rate);
    # pass-through / individual owners pay character-specific rates.
    elif rule_id == RuleID.R_DE_1 and engine_result.disregarded_entity:
        comp = engine_result.disregarded_entity
        result.total_gain = comp.seller_total_gain

        total_ordinary = comp.seller_ordinary_total
        total_1231 = comp.seller_1231_total
        total_capital = comp.seller_capital_total

        if ti.seller_type in (SellerType.C_CORP, SellerType.CONSOLIDATED_GROUP):
            # C corp owner — flat rate on all income regardless of character
            result.seller_type = "c_corp_dre_owner"
            taxable = total_ordinary + total_1231 + total_capital
            result.entity_tax = max(ZERO, taxable) * corp_rate
            result.total_seller_tax = result.entity_tax
            result.tax_by_character = [
                CharacterTaxDetail("ordinary", total_ordinary, corp_rate, total_ordinary * corp_rate),
                CharacterTaxDetail("section_1231", total_1231, corp_rate, total_1231 * corp_rate),
                CharacterTaxDetail("capital", total_capital, corp_rate, total_capital * corp_rate),
            ]
        else:
            # Individual / pass-through owner — character-specific rates
            result.seller_type = "passthrough_dre_owner"
            ord_tax = total_ordinary * ordinary_rate
            s1231_tax = total_1231 * cap_gains_rate
            cap_tax = total_capital * cap_gains_rate
            result.shareholder_tax = ord_tax + s1231_tax + cap_tax
            result.total_seller_tax = result.shareholder_tax
            if niit_applicable:
                niit_base = max(ZERO, total_1231) + max(ZERO, total_capital)
                result.niit_amount = niit_base * niit_rate
                result.total_seller_tax += result.niit_amount
            result.tax_by_character = [
                CharacterTaxDetail("ordinary_recapture", total_ordinary, ordinary_rate, ord_tax),
                CharacterTaxDetail("section_1231", total_1231, cap_gains_rate, s1231_tax),
                CharacterTaxDetail("capital", total_capital, cap_gains_rate, cap_tax),
            ]

    # --- §331 liquidation — double tax (target + buyer-level) ---
    elif rule_id == RuleID.R_331_LIQ and engine_result.sec331_liq:
        comp = engine_result.sec331_liq
        result.seller_type = "sec331_double_tax"
        result.entity_tax = comp.target_tax
        result.total_gain = comp.target_total_gain + comp.buyer_gain_loss

        target_tax_detail = CharacterTaxDetail(
            "target_336a_gain", comp.target_total_gain, corp_rate, comp.target_tax,
        )
        buyer_tax = max(ZERO, comp.buyer_gain_loss) * cap_gains_rate
        buyer_tax_detail = CharacterTaxDetail(
            "buyer_331_gain", comp.buyer_gain_loss, cap_gains_rate, buyer_tax,
        )

        result.shareholder_tax = buyer_tax
        result.total_seller_tax = comp.target_tax + buyer_tax
        result.tax_by_character = [target_tax_detail, buyer_tax_detail]

    # --- Partnership no §754 — seller character (§741/§751) ---
    elif rule_id == RuleID.R_PSHIP_NOELECT and engine_result.partnership_no_elect:
        comp = engine_result.partnership_no_elect
        result.seller_type = "partnership_seller"
        result.total_gain = comp.seller_total_gain

        ord_tax = comp.hot_asset_ordinary_income * ordinary_rate
        cap_tax = max(ZERO, comp.capital_gain) * cap_gains_rate
        result.shareholder_tax = ord_tax + cap_tax
        result.total_seller_tax = result.shareholder_tax

        if niit_applicable:
            niit_base = max(ZERO, comp.capital_gain)
            result.niit_amount = niit_base * niit_rate
            result.total_seller_tax += result.niit_amount

        result.tax_by_character = [
            CharacterTaxDetail("hot_asset_ordinary", comp.hot_asset_ordinary_income, ordinary_rate, ord_tax),
            CharacterTaxDetail("capital_gain_741", comp.capital_gain, cap_gains_rate, cap_tax),
        ]

    # --- CTB conversion — delegates based on path ---
    elif rule_id == RuleID.R_CTB_1 and engine_result.ctb:
        comp = engine_result.ctb
        if comp.conversion_path == "corp_to_dre_noncorp" and comp.sec331_result:
            s331 = comp.sec331_result
            result.seller_type = "ctb_double_tax"
            result.entity_tax = s331.target_tax
            buyer_tax = max(ZERO, s331.buyer_gain_loss) * cap_gains_rate
            result.shareholder_tax = buyer_tax
            result.total_gain = s331.target_total_gain + s331.buyer_gain_loss
            result.total_seller_tax = s331.target_tax + buyer_tax
            result.tax_by_character = [
                CharacterTaxDetail("target_336a_gain", s331.target_total_gain, corp_rate, s331.target_tax),
                CharacterTaxDetail("buyer_331_gain", s331.buyer_gain_loss, cap_gains_rate, buyer_tax),
            ]
        elif comp.conversion_path in ("corp_to_dre_corp", "dre_to_corp", "partnership_to_corp", "corp_buyer_below_80"):
            result.seller_type = f"ctb_{comp.conversion_path}"
            result.total_seller_tax = ZERO
            warnings.append(f"CTB conversion path '{comp.conversion_path}': no taxable event at entity level.")
        else:
            warnings.append(f"CTB seller tax: unrecognized path '{comp.conversion_path}'.")

    # --- §751 hot assets (standalone) ---
    elif rule_id == RuleID.R_751_HOT_ASSETS and engine_result.sec751:
        comp = engine_result.sec751
        result.seller_type = "partnership_hot_assets"
        result.total_gain = comp.sellers_total_gain

        ord_tax = comp.sellers_hot_asset_ordinary * ordinary_rate
        cap_tax = max(ZERO, comp.sellers_capital_gain) * cap_gains_rate
        result.shareholder_tax = ord_tax + cap_tax
        result.total_seller_tax = result.shareholder_tax

        result.tax_by_character = [
            CharacterTaxDetail("hot_asset_ordinary", comp.sellers_hot_asset_ordinary, ordinary_rate, ord_tax),
            CharacterTaxDetail("capital_gain_741", comp.sellers_capital_gain, cap_gains_rate, cap_tax),
        ]

    # --- Mandatory §743(d) — buyer-side adjustment, no direct seller tax ---
    elif rule_id == RuleID.R_743B_MANDATORY and engine_result.mandatory_743d:
        result.seller_type = "mandatory_743d"
        result.total_seller_tax = ZERO
        warnings.append(
            "§743(d) mandatory adjustment is a BUYER-side basis adjustment. "
            "No direct seller tax impact at the adjustment level."
        )

    else:
        warnings.append("Seller tax computation not available for this route.")

    if result.total_gain > ZERO:
        result.effective_rate = result.total_seller_tax / result.total_gain

    result.warnings = warnings
    return result


def _tax_from_shareholder_passthroughs(
    passthroughs, big_tax, total_gain, ordinary_rate, cap_gains_rate,
    niit_applicable, niit_rate,
) -> SellerTaxResult:
    """Compute seller tax from Batch A §1366(f)(2) shareholder pass-through data."""
    result = SellerTaxResult()
    result.seller_type = "s_corp"
    result.entity_tax = big_tax
    result.total_gain = total_gain

    total_sh_tax = ZERO
    tax_details = []

    for pt in passthroughs:
        # Net pass-through = gross income - BIG tax loss (by character)
        ord_net = pt.gross_income.ordinary - pt.big_tax_loss.ordinary
        s1231_net = pt.gross_income.section_1231 - pt.big_tax_loss.section_1231
        cap_net = pt.gross_income.capital - pt.big_tax_loss.capital

        ord_tax = ord_net * ordinary_rate
        s1231_tax = s1231_net * cap_gains_rate
        cap_tax = cap_net * cap_gains_rate
        liq_tax = max(ZERO, pt.liquidation_gain) * cap_gains_rate

        sh_tax = ord_tax + s1231_tax + cap_tax + liq_tax
        total_sh_tax += sh_tax

        tax_details.extend([
            CharacterTaxDetail(f"{pt.name}_ordinary", ord_net, ordinary_rate, ord_tax),
            CharacterTaxDetail(f"{pt.name}_section_1231", s1231_net, cap_gains_rate, s1231_tax),
            CharacterTaxDetail(f"{pt.name}_capital", cap_net, cap_gains_rate, cap_tax),
            CharacterTaxDetail(f"{pt.name}_liquidation", pt.liquidation_gain, cap_gains_rate, liq_tax),
        ])

    result.shareholder_tax = total_sh_tax
    result.tax_by_character = tax_details
    result.total_seller_tax = result.entity_tax + result.shareholder_tax

    if niit_applicable:
        for pt in passthroughs:
            # NIIT applies to NET investment income after §1366(f)(2) BIG-tax loss,
            # not gross. Each bucket is floored at zero — a negative net in one
            # character cannot offset NIIT on another.
            s1231_net = pt.gross_income.section_1231 - pt.big_tax_loss.section_1231
            cap_net = pt.gross_income.capital - pt.big_tax_loss.capital
            niit_base = max(ZERO, s1231_net) + max(ZERO, cap_net) + max(ZERO, pt.liquidation_gain)
            result.niit_amount += niit_base * niit_rate
        result.total_seller_tax += result.niit_amount

    return result


def _tax_from_character_buckets_c_corp(seller_asset_results, corp_rate) -> SellerTaxResult:
    """C corp seller — flat rate on all income regardless of character."""
    result = SellerTaxResult()
    result.seller_type = "c_corp"

    total_ordinary = sum(ar.ordinary_component for ar in seller_asset_results)
    total_1231 = sum(ar.section_1231_component for ar in seller_asset_results)
    total_capital = sum(ar.capital_component for ar in seller_asset_results)

    taxable = total_ordinary + total_1231 + total_capital
    result.entity_tax = taxable * corp_rate
    result.total_seller_tax = result.entity_tax
    result.tax_by_character = [
        CharacterTaxDetail("ordinary", total_ordinary, corp_rate, total_ordinary * corp_rate),
        CharacterTaxDetail("section_1231", total_1231, corp_rate, total_1231 * corp_rate),
        CharacterTaxDetail("capital", total_capital, corp_rate, total_capital * corp_rate),
    ]
    return result


def _tax_from_character_buckets_passthrough(
    seller_asset_results, ordinary_rate, cap_gains_rate, niit_applicable, niit_rate,
) -> SellerTaxResult:
    """Pass-through seller (S corp or individual) — character-specific rates."""
    result = SellerTaxResult()

    total_ordinary = sum(ar.ordinary_component for ar in seller_asset_results)
    total_1231 = sum(ar.section_1231_component for ar in seller_asset_results)
    total_capital = sum(ar.capital_component for ar in seller_asset_results)

    ord_tax = total_ordinary * ordinary_rate
    s1231_tax = total_1231 * cap_gains_rate
    cap_tax = total_capital * cap_gains_rate

    result.shareholder_tax = ord_tax + s1231_tax + cap_tax
    result.total_seller_tax = result.shareholder_tax

    if niit_applicable:
        niit_base = total_1231 + total_capital
        result.niit_amount = niit_base * niit_rate
        result.total_seller_tax += result.niit_amount

    result.tax_by_character = [
        CharacterTaxDetail("ordinary_recapture", total_ordinary, ordinary_rate, ord_tax),
        CharacterTaxDetail("section_1231", total_1231, cap_gains_rate, s1231_tax),
        CharacterTaxDetail("capital", total_capital, cap_gains_rate, cap_tax),
    ]
    return result
