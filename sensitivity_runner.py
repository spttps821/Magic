"""TaxInput-level blockers for pre-run route sufficiency checks.

This catalog is intentionally conservative. It marks only top-level TaxInput
attributes that appear necessary to avoid silent zeros or materially misleading
outputs for a given rule.

Important scope notes:
- The sufficiency checker that consumes this file should separately inspect the
  contents of nested objects. For example, an ``asset_classes`` list is only
  truly sufficient when the contained ``AssetDetail`` rows have the FMV, basis,
  and other fields the downstream computation expects.
- Several RuleID members are not standalone computation routes in the locked
  repo. Those entries are still included for completeness, but their
  ``required_fields`` lists may be empty and their notes explain why.
"""
from dataclasses import dataclass, field

from app.shared.enums import RuleID


@dataclass
class RequiredField:
    """One TaxInput attribute whose absence should block a route."""

    attribute: str
    label: str
    reason: str


@dataclass
class RouteFieldRequirement:
    """Blocking-field catalog entry for one RuleID."""

    rule_id: RuleID
    display_name: str
    required_fields: list[RequiredField] = field(default_factory=list)
    notes: str = ""


ROUTE_REQUIREMENTS: list[RouteFieldRequirement] = [
    RouteFieldRequirement(
        rule_id=RuleID.R_1060_1,
        display_name="Direct asset acquisition (§1060)",
        required_fields=[
            RequiredField(
                attribute="purchase_price",
                label="Purchase price",
                reason="Residual method allocation and seller gain math need an actual purchase-price anchor, and the current TaxInput default of zero would materially understate the deal.",
            ),
            RequiredField(
                attribute="liabilities_assumed",
                label="Liabilities assumed",
                reason="Assumed liabilities are part of total consideration for allocation and seller-gain purposes, so an implicit zero would understate the economics.",
            ),
            RequiredField(
                attribute="asset_classes",
                label="Asset class detail",
                reason="The §1060 route allocates across assets and computes seller character by asset, so an empty or placeholder asset_classes list would silently collapse basis and gain to zero.",
            ),
        ],
        notes="`asset_classes` should contain populated FMV and tax-basis detail, not just class labels. transaction_date affects only downstream D&A proration and has a safe full-year fallback.",
    ),
    RouteFieldRequirement(
        rule_id=RuleID.R_338G_1,
        display_name="§338(g)",
        required_fields=[
            RequiredField(
                attribute="purchase_price",
                label="Purchase price",
                reason="AGUB and deemed-sale economics require actual consideration, and a zero default would materially understate the transaction.",
            ),
            RequiredField(
                attribute="liabilities_assumed",
                label="Liabilities assumed",
                reason="Liabilities assumed are part of the grossed-up acquisition price and cannot safely default to zero for a §338(g) computation.",
            ),
            RequiredField(
                attribute="percent_acquired",
                label="Percent acquired",
                reason="The §338(g) gross-up math depends on the purchased percentage, so silently assuming 100% can materially distort AGUB when the QSP is below 100%.",
            ),
            RequiredField(
                attribute="asset_classes",
                label="Asset class detail",
                reason="The deemed asset sale and AGUB allocation need asset-level FMV and basis detail; otherwise basis step-up and seller-gain outputs become misleading zeros.",
            ),
        ],
        notes="This route still has a known seller-side limitation: locked-repo_seller_cost.py warns that seller stock-level tax is not computed without stock-basis inputs.",
    ),
    RouteFieldRequirement(
        rule_id=RuleID.R_338H10_1,
        display_name="§338(h)(10)",
        required_fields=[
            RequiredField(
                attribute="purchase_price",
                label="Purchase price",
                reason="AGUB and deemed-sale computations need an actual purchase-price anchor, and zero silently understates the transaction.",
            ),
            RequiredField(
                attribute="liabilities_assumed",
                label="Liabilities assumed",
                reason="Assumed liabilities feed total consideration and AGUB, so an implicit zero would make the deemed sale materially wrong.",
            ),
            RequiredField(
                attribute="percent_acquired",
                label="Percent acquired",
                reason="When less than 100% of the target is purchased, percent_acquired is part of the §338 gross-up math and cannot safely be assumed away.",
            ),
            RequiredField(
                attribute="asset_classes",
                label="Asset class detail",
                reason="The route needs asset-level FMV and basis detail to compute the deemed asset sale and allocate AGUB across the target's assets.",
            ),
            RequiredField(
                attribute="shareholder_list",
                label="Shareholder list",
                reason="For S corporation targets, shareholder_list is the only shared-model location for per-owner percentages and stock basis, so missing it leaves pass-through and liquidation outputs under-specified.",
            ),
        ],
        notes="shareholder_list is genuinely blocking for S corporation targets and generally not needed for consolidated-group C corporation cases. The S corp BIG-tax fields in TaxInput may still matter economically, but the locked files do not prove that missing values are silently coerced to zero, so they are not marked as universal blockers here.",
    ),
    RouteFieldRequirement(
        rule_id=RuleID.R_336E_1,
        display_name="§336(e)",
        required_fields=[
            RequiredField(
                attribute="purchase_price",
                label="Purchase price",
                reason="ADADP and deemed-sale calculations need actual consideration, and a zero default would materially understate the route.",
            ),
            RequiredField(
                attribute="liabilities_assumed",
                label="Liabilities assumed",
                reason="Liabilities assumed are part of the economic purchase price used by the route, so silently using zero can materially distort ADADP.",
            ),
            RequiredField(
                attribute="asset_classes",
                label="Asset class detail",
                reason="The route allocates deemed-sale value across target assets and needs asset-level FMV and basis detail to avoid zeroed or misleading outputs.",
            ),
            RequiredField(
                attribute="target_aggregate_tax_basis",
                label="Target aggregate tax basis",
                reason="locked-repo_seller_cost.py directly subtracts target_aggregate_tax_basis when computing §336(e) seller tax, so a silent zero would materially overstate gain.",
            ),
            RequiredField(
                attribute="percent_recently_disposed_stock",
                label="Percent recently disposed stock",
                reason="The §336(e) model distinguishes recently disposed stock from nonrecently disposed stock, and missing this percentage leaves the core ADADP mechanics under-specified.",
            ),
            RequiredField(
                attribute="percent_nonrecently_disposed_stock",
                label="Percent nonrecently disposed stock",
                reason="Nonrecently disposed stock is a separate computational bucket in the shared model, so omitting it risks silently zeroing a material portion of the §336(e) computation.",
            ),
            RequiredField(
                attribute="basis_nonrecently_disposed_stock",
                label="Basis of nonrecently disposed stock",
                reason="The shared model exposes a dedicated basis input for nonrecently disposed stock, and leaving it absent would materially understate or overstate the non-RDS portion of the route.",
            ),
            RequiredField(
                attribute="shareholder_list",
                label="Shareholder list",
                reason="For S corporation targets, shareholder_list is needed to produce defensible per-owner pass-through and liquidation outputs rather than an undifferentiated or zeroed result.",
            ),
        ],
        notes="The reviewed files strongly suggest that aggregate RDS/NRDS percentages and basis are blocking. Holder-level RDS/NRDS objects may also be needed for related-party and 80% purchaser nuance, but they are not marked as universal blockers in this conservative catalog.",
    ),
    RouteFieldRequirement(
        rule_id=RuleID.R_754_ELECTION,
        display_name="§754 election",
        required_fields=[],
        notes="This RuleID is an election marker in the enum, not a standalone computation route in locked-repo_engine_orchestrator.py.",
    ),
    RouteFieldRequirement(
        rule_id=RuleID.R_743B_ADJUSTMENT,
        display_name="§743(b) adjustment",
        required_fields=[
            RequiredField(
                attribute="purchase_price",
                label="Purchase price",
                reason="The buyer-specific basis adjustment starts from the economics of the partnership-interest purchase, so a defaulted zero purchase price would distort the entire adjustment.",
            ),
            RequiredField(
                attribute="partnership_inside_basis_share",
                label="Buyer share of partnership inside basis",
                reason="The route exists to compare outside economics with the buyer's share of inside basis, and a missing inside-basis-share input would silently turn that comparison into purchase price minus zero.",
            ),
            RequiredField(
                attribute="asset_classes",
                label="Partnership asset detail",
                reason="A defensible §743(b) output needs partnership asset FMV and basis detail for the buyer-specific §755 allocation, not just a net adjustment amount.",
            ),
        ],
        notes="partnership_allocation_method and 704(c) detail can materially change the exact §755 allocation, but the locked files do not prove that they default silently rather than triggering review, so they are not marked as universal blockers.",
    ),
    RouteFieldRequirement(
        rule_id=RuleID.R_755_ALLOCATION,
        display_name="§755 allocation",
        required_fields=[
            RequiredField(
                attribute="asset_classes",
                label="Partnership asset detail",
                reason="§755 allocation is asset-by-asset, so an empty asset_classes list leaves nothing to allocate the adjustment across.",
            ),
            RequiredField(
                attribute="partnership_allocation_method",
                label="Partnership allocation method",
                reason="The shared model carries partnership_allocation_method precisely because the allocation mechanics change depending on the method used, so omitting it leaves the allocation under-specified.",
            ),
        ],
        notes="Not currently dispatched directly by locked-repo_engine_orchestrator.py; included for completeness because it is a named RuleID and helper regime.",
    ),
    RouteFieldRequirement(
        rule_id=RuleID.R_751_HOT_ASSETS,
        display_name="§751 hot assets",
        required_fields=[
            RequiredField(
                attribute="purchase_price",
                label="Purchase price",
                reason="The standalone §751 path starts from total seller gain on the partnership-interest sale, and a zero purchase price would make that anchor meaningless.",
            ),
            RequiredField(
                attribute="partnership_inside_basis_share",
                label="Buyer share of partnership inside basis",
                reason="locked-repo_engine_orchestrator.py computes standalone seller gain as purchase_price minus partnership_inside_basis_share, so a missing inside-basis-share input would silently overstate total gain.",
            ),
            RequiredField(
                attribute="asset_classes",
                label="Partnership asset detail",
                reason="Hot-asset ordinary income versus §741 capital gain depends on the character of the partnership's underlying assets, so asset detail is blocking.",
            ),
        ],
        notes="This route is usually invoked within a broader partnership path, but it is also dispatched directly in locked-repo_engine_orchestrator.py.",
    ),
    RouteFieldRequirement(
        rule_id=RuleID.R_743B_MANDATORY,
        display_name="Mandatory §743(d) adjustment",
        required_fields=[
            RequiredField(
                attribute="purchase_price",
                label="Purchase price",
                reason="The mandatory buyer-side adjustment still compares the economics of the transferred interest against basis, so zero purchase price would distort the adjustment amount.",
            ),
            RequiredField(
                attribute="partnership_inside_basis_share",
                label="Buyer share of partnership inside basis",
                reason="The adjustment amount depends on the difference between transferred-interest economics and inside basis share, so this cannot safely be left null.",
            ),
            RequiredField(
                attribute="asset_classes",
                label="Partnership asset detail",
                reason="locked-repo_routing_engine.py already measures substantial built-in loss from asset-level FMV and basis, and the exact mandatory adjustment likewise needs that same asset detail.",
            ),
        ],
        notes="The routing engine currently checks only the aggregate built-in-loss prong directly; the hypothetical-loss prong still requires review per the route's own warning text.",
    ),
    RouteFieldRequirement(
        rule_id=RuleID.R_734B_ADJUSTMENT,
        display_name="§734(b) adjustment",
        required_fields=[],
        notes="The current TaxInput model does not expose dedicated distribution-side facts needed for a standalone §734(b) computation, so this RuleID is not presently computable from the attached shared model alone.",
    ),
    RouteFieldRequirement(
        rule_id=RuleID.R_732D_ADJUSTMENT,
        display_name="§732(d) adjustment",
        required_fields=[],
        notes="The current TaxInput model does not expose dedicated distributed-property facts needed for a standalone §732(d) computation, so this RuleID is not presently computable from the attached shared model alone.",
    ),
    RouteFieldRequirement(
        rule_id=RuleID.R_743B_SUBSEQUENT,
        display_name="Subsequent §743(b) transfer",
        required_fields=[],
        notes="A subsequent-transfer computation would need prior transferee-adjustment state that the current TaxInput model does not carry, so this RuleID cannot be fully specified from the attached shared model alone.",
    ),
    RouteFieldRequirement(
        rule_id=RuleID.R_DE_1,
        display_name="Disregarded entity / SMLLC interest sale",
        required_fields=[
            RequiredField(
                attribute="purchase_price",
                label="Purchase price",
                reason="The DRE route is still valued off actual consideration, and a defaulted zero purchase price would materially understate the sale.",
            ),
            RequiredField(
                attribute="liabilities_assumed",
                label="Liabilities assumed",
                reason="Liabilities assumed are part of the asset-sale economics for a disregarded entity and cannot safely be treated as zero when unknown.",
            ),
            RequiredField(
                attribute="percent_acquired",
                label="Percent acquired",
                reason="locked-repo_routing_engine.py uses percent_acquired to distinguish full versus partial DRE sales, and the partial-sale branch produces split-basis economics that are wrong if 100% is assumed by default.",
            ),
            RequiredField(
                attribute="asset_classes",
                label="Asset class detail",
                reason="The DRE route computes asset-level seller character and buyer basis allocations, so populated asset detail is blocking.",
            ),
            RequiredField(
                attribute="seller_type",
                label="Seller / owner type",
                reason="locked-repo_seller_cost.py taxes DRE sellers at either corporate or pass-through rates based on seller_type, and a missing seller_type silently falls into the pass-through branch.",
            ),
        ],
        notes="transaction_date only affects downstream depreciation proration and has a safe full-year fallback in the reviewed D&A module.",
    ),
    RouteFieldRequirement(
        rule_id=RuleID.R_CTB_1,
        display_name="Check-the-box conversion",
        required_fields=[],
        notes="This route is primarily path-driven. When the conversion resolves to the taxable corp_to_dre_noncorp branch, it should inherit the same economic blockers as R_331_LIQ; non-taxable CTB branches do not require those Section 4 asset-sale inputs.",
    ),
    RouteFieldRequirement(
        rule_id=RuleID.R_332_1,
        display_name="§332 liquidation",
        required_fields=[],
        notes="Route-and-flag only in the locked orchestrator. The route itself produces carryover basis and no standalone computation module is dispatched.",
    ),
    RouteFieldRequirement(
        rule_id=RuleID.R_NONSTEPUP_1,
        display_name="Non-step-up / carryover route",
        required_fields=[],
        notes="This RuleID is route-only in the locked orchestrator and does not dispatch to a standalone Section 4 computation module.",
    ),
    RouteFieldRequirement(
        rule_id=RuleID.R_STOCK_NOELECT,
        display_name="Plain stock sale (no election)",
        required_fields=[
            RequiredField(
                attribute="purchase_price",
                label="Purchase price",
                reason="Seller gain on a plain stock sale starts from the actual stock-sale proceeds, and a zero purchase price would make the result meaningless.",
            ),
            RequiredField(
                attribute="seller_type",
                label="Seller type",
                reason="locked-repo_seller_cost.py applies either corporate or shareholder capital-gain rates based on seller_type, and a missing seller_type silently drops into the shareholder branch.",
            ),
            RequiredField(
                attribute="shareholder_list",
                label="Shareholder list",
                reason="In the current shared model, shareholder_list is the only place where per-holder stock basis is carried, so omitting it leaves plain stock-sale gain under-specified and invites an implicit zero-basis result.",
            ),
        ],
        notes="shareholder_list is most clearly blocking when seller stock basis is modeled per owner; the current shared model does not expose a separate aggregate stock-basis field.",
    ),
    RouteFieldRequirement(
        rule_id=RuleID.R_331_LIQ,
        display_name="§331 taxable liquidation",
        required_fields=[
            RequiredField(
                attribute="purchase_price",
                label="Purchase price",
                reason="The §331 path measures the buyer's stock-basis economics off the acquisition price, so a zero purchase price would distort buyer gain or loss.",
            ),
            RequiredField(
                attribute="liabilities_assumed",
                label="Liabilities assumed",
                reason="The route allocates a stepped-up basis to target assets under §334(a), so the economic anchor must include assumed liabilities rather than defaulting them to zero.",
            ),
            RequiredField(
                attribute="asset_classes",
                label="Asset class detail",
                reason="The §331 liquidation path needs asset-level FMV and basis detail to compute target gain and the buyer's §334(a) basis allocation.",
            ),
            RequiredField(
                attribute="shareholder_list",
                label="Shareholder list",
                reason="For S corporation targets, locked-repo_planning_consistency.py explicitly warns that §331 liquidation gain is under-specified without shareholder_list.",
            ),
        ],
        notes="shareholder_list is genuinely blocking for S corporation targets; it is less central for straight C corporation liquidations where the route is entity-level double-tax math.",
    ),
    RouteFieldRequirement(
        rule_id=RuleID.R_PSHIP_NOELECT,
        display_name="Partnership sale with no §754 election",
        required_fields=[
            RequiredField(
                attribute="purchase_price",
                label="Purchase price",
                reason="The seller's partnership-interest gain starts from actual sale proceeds, and a zero default would materially understate the sale.",
            ),
            RequiredField(
                attribute="partnership_inside_basis_share",
                label="Seller share of partnership inside basis",
                reason="The shared model provides partnership_inside_basis_share as the core partnership basis input, and omitting it invites silent zero-basis gain math.",
            ),
            RequiredField(
                attribute="asset_classes",
                label="Partnership asset detail",
                reason="The no-election partnership route still needs asset-level detail to separate ordinary §751 income from residual capital gain and to evaluate mandatory §743(d) risk.",
            ),
        ],
        notes="If mandatory §743(d) is triggered, the route should also satisfy the R_743B_MANDATORY blockers. The second hypothetical-loss prong remains a review item per locked-repo_routing_engine.py.",
    ),
    RouteFieldRequirement(
        rule_id=RuleID.R_FREORG_1,
        display_name="F reorganization",
        required_fields=[],
        notes="This RuleID is present in the enum but is not routed or dispatched in the attached files. The current TaxInput model also lacks dedicated reorganization continuity and control facts.",
    ),
    RouteFieldRequirement(
        rule_id=RuleID.R_338_CONSISTENCY,
        display_name="§338 consistency rule",
        required_fields=[],
        notes="This appears to be a rule-catalog / validation concept rather than a standalone computation route in the attached codebase.",
    ),
    RouteFieldRequirement(
        rule_id=RuleID.R_TIERED_743B,
        display_name="Tiered partnership §743(b)",
        required_fields=[
            RequiredField(
                attribute="purchase_price",
                label="Purchase price",
                reason="Any tiered §743(b) analysis still starts from the economics of the transferred upper-tier interest, so zero purchase price would invalidate the comparison.",
            ),
            RequiredField(
                attribute="partnership_inside_basis_share",
                label="Upper-tier inside basis share",
                reason="Buyer-specific tiered adjustments compare the transfer economics against inside basis share, so this cannot be left absent.",
            ),
            RequiredField(
                attribute="asset_classes",
                label="Upper-tier asset detail",
                reason="A tiered analysis needs upper-tier basis and FMV detail to determine how much of the adjustment sits above the lower-tier interest.",
            ),
            RequiredField(
                attribute="lower_tier_asset_classes",
                label="Lower-tier asset detail",
                reason="The route exists because the target holds a partnership interest, so lower-tier FMV and basis detail is required to trace any buyer-specific adjustment through the lower tier.",
            ),
            RequiredField(
                attribute="lower_tier_section_754_election",
                label="Lower-tier §754 election status",
                reason="Whether the lower tier has its own §754 election changes whether a lower-tier inside adjustment can arise at all, so omitting this fact makes the route materially indeterminate.",
            ),
            RequiredField(
                attribute="upper_tier_share_of_lower_tier_liabilities",
                label="Upper-tier share of lower-tier liabilities",
                reason="The shared model carries this field because lower-tier liability share affects the upper-tier economics, and leaving it blank can distort the tiered adjustment.",
            ),
        ],
        notes="This remains a route-only expert-judgment path in the locked orchestrator. lower_tier_704c_layers may also matter for exact economics, but the reviewed files do not prove that a missing list defaults silently rather than remaining a review item.",
    ),
    RouteFieldRequirement(
        rule_id=RuleID.R_PSHIP_MERGER_708,
        display_name="Partnership merger (§708)",
        required_fields=[],
        notes="This is a route-only expert-judgment path in the attached codebase. The current TaxInput model does not carry fully bilateral merger-side basis, FMV, and distribution facts, so an exact computation cannot be specified from present fields alone.",
    ),
]


_ROUTE_REQUIREMENTS_BY_RULE_ID: dict[RuleID, RouteFieldRequirement] = {
    requirement.rule_id: requirement for requirement in ROUTE_REQUIREMENTS
}


def get_route_requirement(rule_id: RuleID) -> RouteFieldRequirement:
    """Return the blocking-field catalog entry for one RuleID."""

    try:
        return _ROUTE_REQUIREMENTS_BY_RULE_ID[rule_id]
    except KeyError as exc:
        available = ", ".join(sorted(rid.value for rid in _ROUTE_REQUIREMENTS_BY_RULE_ID))
        raise KeyError(f"Unknown RuleID {rule_id!r}. Available rule IDs: {available}") from exc


_defined_rule_ids = list(_ROUTE_REQUIREMENTS_BY_RULE_ID)
_missing_rule_ids = [rule_id for rule_id in RuleID if rule_id not in _ROUTE_REQUIREMENTS_BY_RULE_ID]
if _missing_rule_ids:
    missing_values = ", ".join(rule_id.value for rule_id in _missing_rule_ids)
    raise ValueError(f"ROUTE_REQUIREMENTS is missing entries for: {missing_values}")

if len(_defined_rule_ids) != len(ROUTE_REQUIREMENTS):
    seen: set[RuleID] = set()
    duplicates: list[str] = []
    for requirement in ROUTE_REQUIREMENTS:
        if requirement.rule_id in seen:
            duplicates.append(requirement.rule_id.value)
        seen.add(requirement.rule_id)
    duplicate_values = ", ".join(duplicates)
    raise ValueError(f"ROUTE_REQUIREMENTS has duplicate entries for: {duplicate_values}")


__all__ = [
    "RequiredField",
    "RouteFieldRequirement",
    "ROUTE_REQUIREMENTS",
    "get_route_requirement",
]
