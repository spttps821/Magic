"""
Canonical enums for the M&A step-up engine.

These enums are derived from spec v10.7 Section 2 field definitions.
These enums are internal engine values. External payloads must be mapped from
the locked v10.7 Section 2 canonical schema before routing/computation.
See app/shared/schema_mapper.py for the mapping layer.
"""
from enum import Enum


class TransactionForm(str, Enum):
    ASSET_SALE = "asset_sale"
    STOCK_SALE = "stock_sale"
    PARTNERSHIP_INTEREST_SALE = "partnership_interest_sale"
    MERGER = "merger"
    SMLLC_INTEREST_SALE = "smllc_interest_sale"
    OTHER = "other"


class EntityType(str, Enum):
    C_CORP = "c_corp"
    S_CORP = "s_corp"
    PARTNERSHIP = "partnership"
    LLC_PARTNERSHIP = "llc_partnership"
    LLC_DRE = "llc_dre"
    SOLE_PROP = "sole_prop"
    INDIVIDUAL = "individual"
    PE_FUND = "pe_fund"  # internal extension; mapped to canonical Section 2 value via schema_mapper
    TRUST = "trust"
    ESTATE = "estate"
    TAX_EXEMPT = "tax_exempt"
    FOREIGN = "foreign"


class ClosingTiming(str, Enum):
    SIMULTANEOUS = "simultaneous"
    DEFERRED = "deferred"
    SIGN_THEN_CLOSE = "sign_then_close"


class SellerType(str, Enum):
    C_CORP = "c_corp"
    S_CORP_SHAREHOLDERS = "s_corp_shareholders"
    INDIVIDUAL = "individual"
    PARTNERSHIP = "partnership"
    CONSOLIDATED_GROUP = "consolidated_group"
    AFFILIATE = "affiliate"
    FOREIGN_CORP = "foreign_corp"


class ElectionType(str, Enum):
    SEC_338G = "338g"
    SEC_338H10 = "338h10"
    SEC_336E = "336e"
    SEC_754 = "754"
    NONE = "none"
    UNKNOWN = "unknown"


class PostAcquisitionAction(str, Enum):
    SEC_332_LIQUIDATION = "section_332_liquidation"
    SEC_331_LIQUIDATION = "section_331_liquidation"
    CTB_ELECTION = "ctb_election"
    MERGER = "merger"
    NONE = "none"


class ConsiderationMix(str, Enum):
    ALL_CASH = "all_cash"
    CASH_PLUS_NOTE = "cash_plus_note"
    CASH_PLUS_EARNOUT = "cash_plus_earnout"
    CASH_NOTE_EARNOUT = "cash_note_earnout"
    STOCK_PLUS_CASH = "stock_plus_cash"


class ContingentConsiderationType(str, Enum):
    STATED_MAX_PRICE = "stated_max_price"
    FIXED_PERIOD = "fixed_period"
    NEITHER = "neither"
    NONE = "none"


class PartnershipAllocationMethod(str, Enum):
    PRO_RATA = "pro_rata"
    SPECIAL_ALLOCATIONS = "special_allocations"
    WATERFALL = "waterfall"


class PartnershipMergerMethod(str, Enum):
    ASSETS_OVER = "assets_over"
    ASSETS_UP = "assets_up"


class AssetClass(str, Enum):
    """§1060 asset classes for residual method allocation."""
    CLASS_I = "I"
    CLASS_II = "II"
    CLASS_III = "III"
    CLASS_IV = "IV"
    CLASS_V = "V"
    CLASS_VI = "VI"
    CLASS_VII = "VII"


class RecoveryMethod(str, Enum):
    MACRS_GDS = "MACRS_GDS"
    MACRS_ADS = "MACRS_ADS"
    STRAIGHT_LINE = "SL"
    SEC_197 = "sec197"


class AnalysisMode(str, Enum):
    INTERACTIVE = "interactive"
    YOLO = "yolo"
    PLANNING = "planning"


class AssumptionClass(str, Enum):
    EXTRACTED = "extracted"
    INFERRED = "inferred"
    DEFAULTED = "defaulted"
    USER_CONFIRMED = "user_confirmed"


class ReadinessState(str, Enum):
    SUFFICIENT = "sufficient"
    CONDITIONALLY_SUFFICIENT = "conditionally_sufficient"
    INSUFFICIENT = "insufficient"


class StepUpResult(str, Enum):
    FULL_INSIDE = "full_inside_step_up"
    BUYER_SPECIFIC = "buyer_specific_inside_step_up"
    SPLIT_BASIS = "split_basis"
    NO_STEP_UP = "no_step_up"
    CARRYOVER = "carryover_basis"
    DEPENDS = "depends_on_facts"


# Canonical rule IDs — must match spec Section 3 exactly
class RuleID(str, Enum):
    R_1060_1 = "R-1060-1"
    R_338G_1 = "R-338G-1"
    R_338H10_1 = "R-338H10-1"
    R_336E_1 = "R-336E-1"
    R_754_ELECTION = "R-754-Election"
    R_743B_ADJUSTMENT = "R-743b-Adjustment"
    R_755_ALLOCATION = "R-755-Allocation"
    R_751_HOT_ASSETS = "R-751-HotAssets"
    R_743B_MANDATORY = "R-743b-Mandatory"
    R_734B_ADJUSTMENT = "R-734b-Adjustment"
    R_732D_ADJUSTMENT = "R-732d-Adjustment"
    R_743B_SUBSEQUENT = "R-743b-SubsequentTransfer"
    R_DE_1 = "R-DE-1"
    R_CTB_1 = "R-CTB-1"
    R_332_1 = "R-332-1"
    R_NONSTEPUP_1 = "R-NONSTEPUP-1"
    R_STOCK_NOELECT = "R-STOCK-NOELECT"
    R_331_LIQ = "R-331-LIQ"
    R_PSHIP_NOELECT = "R-PSHIP-NOELECT"
    R_FREORG_1 = "R-FREORG-1"
    R_338_CONSISTENCY = "R-338-CONSISTENCY"
    R_TIERED_743B = "R-TIERED-743B"
    R_PSHIP_MERGER_708 = "R-PSHIP-MERGER-708"
