"""
Core data models per spec v10.7 Section 2 and CLAUDE.md Section 5.

TaxInput is the internal normalized input model for the locked v10.7 schema.
External payloads are mapped via app/shared/schema_mapper.py.
RoutingResult: output of the routing engine (Section 1 decision tree).

All numeric fields use Decimal (never float) per spec rounding policy.
"""
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional
from datetime import date

from app.shared.enums import (
    TransactionForm, EntityType, SellerType, ElectionType,
    PostAcquisitionAction, ConsiderationMix, ContingentConsiderationType,
    PartnershipAllocationMethod, PartnershipMergerMethod, ClosingTiming,
    AnalysisMode, RuleID, StepUpResult,
)
from app.shared.decimal_utils import ZERO


# ---------------------------------------------------------------------------
# Asset-level detail
# ---------------------------------------------------------------------------

@dataclass
class AssetDetail:
    """
    One asset class entry per spec Section 2 asset_classes schema.
    Note: spec uses 'class' as key; Python reserves that word, so we use 'asset_class'.
    Serialization/deserialization layers should map 'class' <-> 'asset_class'.
    """
    asset_class: str  # "I" through "VII"
    description: str = ""
    fmv: Decimal = ZERO
    tax_basis: Decimal = ZERO
    macrs_class: Optional[str] = None  # "7_year", "15_year", etc.
    depreciation_taken: Decimal = ZERO
    placed_in_service_date: Optional[date] = None
    depreciation_method: Optional[str] = None  # "MACRS_GDS", "SL", "sec197"


# ---------------------------------------------------------------------------
# Shareholder / partner detail
# ---------------------------------------------------------------------------

@dataclass
class ShareholderDetail:
    """One shareholder/partner entry per spec Section 2 shareholder_list."""
    name: str
    pct: Decimal = ZERO
    stock_basis: Decimal = ZERO


# ---------------------------------------------------------------------------
# §336(e) per-holder objects
# ---------------------------------------------------------------------------

@dataclass
class RDSHolder:
    """Recently disposed stock holder per Reg. §1.336-4."""
    holder_id: str
    pct_rds: Decimal = ZERO
    rds_cost_excl_acq_costs: Decimal = ZERO
    rds_acq_costs: Decimal = ZERO
    related_person_group_id: Optional[str] = None
    is_80_pct_purchaser: bool = False


@dataclass
class NRDSHolder:
    """Nonrecently disposed stock holder per Reg. §1.336-4(c)."""
    holder_id: str
    pct_nrds: Decimal = ZERO
    historic_basis_nrds: Decimal = ZERO
    is_80_pct_purchaser: bool = False
    is_related_to_80_pct_purchaser: bool = False
    gre_made: bool = False
    related_person_group_id: Optional[str] = None
    basis_amount_nrds_override: Optional[Decimal] = None


# ---------------------------------------------------------------------------
# Contingent consideration
# ---------------------------------------------------------------------------

@dataclass
class ContingentConsideration:
    """Per spec Section 2 contingent_consideration object."""
    type: str = "none"  # "earnout", "escrow", "milestone", "none"
    max_amount: Decimal = ZERO
    fmv_ascertainable: bool = False
    estimated_fmv: Decimal = ZERO


# ---------------------------------------------------------------------------
# Main input model
# ---------------------------------------------------------------------------

@dataclass
class TaxInput:
    """
    Internal normalized input model per spec v10.7 Section 2.
    External payloads are mapped via schema_mapper.py.
    Required fields for all paths
    are marked as non-optional. Path-specific fields are Optional.
    """

    # --- Routing / Gating (Q1-Q8) ---
    transaction_form: TransactionForm = TransactionForm.ASSET_SALE
    target_entity_type: EntityType = EntityType.C_CORP
    buyer_entity_type: EntityType = EntityType.C_CORP
    seller_type: Optional[SellerType] = None
    percent_acquired: Decimal = Decimal("100")
    election_made: ElectionType = ElectionType.NONE
    section_754_election: Optional[bool] = None
    post_acquisition_action: PostAcquisitionAction = PostAcquisitionAction.NONE
    related_party_status: bool = False
    consolidated_group_status: Optional[bool] = None
    s_corp_all_shareholder_consent: Optional[bool] = None

    # --- Computational (Q9-Q12) ---
    purchase_price: Decimal = ZERO
    liabilities_assumed: Decimal = ZERO
    liabilities_recourse: Optional[Decimal] = None
    liabilities_nonrecourse: Optional[Decimal] = None
    transaction_costs_buyer: Decimal = ZERO
    transaction_costs_seller: Decimal = ZERO
    transaction_date: Optional[date] = None
    transaction_year: int = 2026
    consideration_mix: ConsiderationMix = ConsiderationMix.ALL_CASH
    contingent_consideration: Optional[ContingentConsideration] = None
    contingent_consideration_type: ContingentConsiderationType = ContingentConsiderationType.NONE

    # --- Asset-level ---
    asset_classes: list[AssetDetail] = field(default_factory=list)
    target_aggregate_tax_basis: Decimal = ZERO
    trade_or_business_flag: bool = True

    # --- Stock acquisition ---
    percent_recently_purchased_stock: Optional[Decimal] = None
    percent_nonrecently_purchased_stock: Optional[Decimal] = None
    basis_nonrecently_purchased_stock: Optional[Decimal] = None

    # --- Seller-specific ---
    shareholder_list: Optional[list[ShareholderDetail]] = None
    s_corp_built_in_gain: Optional[Decimal] = None
    s_corp_recognition_period_remaining: Optional[bool] = None
    s_corp_taxable_income_as_C_corp: Optional[Decimal] = None
    s_corp_NUBIG_at_election: Optional[Decimal] = None
    s_corp_cumulative_prior_NRBIG: Optional[Decimal] = None
    prior_year_RBIG_carryover: Optional[Decimal] = None
    prior_year_RBIG_carryover_ordinary: Optional[Decimal] = None
    prior_year_RBIG_carryover_capital: Optional[Decimal] = None
    C_corp_NOL_carryforward: Optional[Decimal] = None
    C_corp_CL_carryforward: Optional[Decimal] = None
    C_corp_credit_carryforward: Optional[Decimal] = None
    section_382_applies: Optional[bool] = None
    section_382_limitation: Optional[Decimal] = None
    section_382_NUBIG: Optional[Decimal] = None
    target_nols: Optional[Decimal] = None

    # --- Partnership-specific ---
    partnership_inside_basis_share: Optional[Decimal] = None
    partnership_allocation_method: Optional[PartnershipAllocationMethod] = None
    partnership_capital_account: Optional[Decimal] = None
    partnership_profits_interest_pct: Optional[Decimal] = None
    partnership_has_704c_property: Optional[bool] = None
    partnership_merger_flag: Optional[bool] = None
    partnership_merger_method: Optional[PartnershipMergerMethod] = None
    target_holds_partnership_interest: Optional[bool] = None
    lower_tier_section_754_election: Optional[bool] = None
    lower_tier_asset_classes: Optional[list[AssetDetail]] = None
    upper_tier_share_of_lower_tier_liabilities: Optional[Decimal] = None
    lower_tier_704c_layers: Optional[list] = None

    # --- §336(e) per-holder ---
    recently_disposed_stock_holders: Optional[list[RDSHolder]] = None
    nonrecently_disposed_stock_holders: Optional[list[NRDSHolder]] = None
    percent_recently_disposed_stock: Optional[Decimal] = None
    percent_nonrecently_disposed_stock: Optional[Decimal] = None
    basis_nonrecently_disposed_stock: Optional[Decimal] = None

    # --- Toggle / Assumption ---
    discount_rate: Decimal = Decimal("0.08")
    include_npv: bool = True
    include_seller_cost: bool = True
    federal_corporate_rate: Decimal = Decimal("0.21")
    federal_capital_gains_rate: Decimal = Decimal("0.20")
    federal_ordinary_rate: Decimal = Decimal("0.37")
    niit_rate: Decimal = Decimal("0.038")
    niit_applicable: bool = False

    # --- Misc ---
    target_has_subsidiaries: Optional[bool] = None
    seller_rollover_pct: Optional[Decimal] = None
    section_351_stock_issued: Optional[bool] = None
    pre_closing_distribution: Optional[bool] = None
    qsbs_eligible: Optional[bool] = None
    buyer_nol_carryforwards: Optional[bool] = None
    ELA_amount: Optional[Decimal] = None
    deferred_intercompany_gain: Optional[Decimal] = None
    target_has_qsub: Optional[bool] = None
    seller_guarantee_on_debt: Optional[Decimal] = None
    closing_timing: Optional[ClosingTiming] = None
    seller_buyer_cross_ownership: Optional[Decimal] = None


# ---------------------------------------------------------------------------
# Routing result
# ---------------------------------------------------------------------------

@dataclass
class RoutingResult:
    """Output of the Section 1 decision tree routing engine."""
    rule_id: RuleID
    computation_ref: str  # e.g. "Section 4.3"
    routing_path: list[str] = field(default_factory=list)
    step_up_result: StepUpResult = StepUpResult.NO_STEP_UP
    review_required: bool = False
    review_required_reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
