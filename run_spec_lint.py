"""
Schema Mapper — External ↔ Internal model translation.

Maps between the locked v10.7 Section 2 canonical field names/values
and the internal engine models. External payloads (Unicus extraction,
JSON intake, workbook serializer) use Section 2 names; the engine
uses richer internal types.

This is the ONLY place where external-vs-internal translation happens.
"""
from decimal import Decimal
from typing import Optional

from app.shared.enums import EntityType, TransactionForm, SellerType, ElectionType
from app.shared.models import TaxInput, AssetDetail
from app.shared.decimal_utils import ZERO


# ---------------------------------------------------------------------------
# Entity type mapping (Section 2 canonical → internal)
# ---------------------------------------------------------------------------

SPEC_TO_INTERNAL_ENTITY: dict[str, EntityType] = {
    "c_corp": EntityType.C_CORP,
    "s_corp": EntityType.S_CORP,
    "partnership": EntityType.PARTNERSHIP,
    "llc_partnership": EntityType.LLC_PARTNERSHIP,
    "llc_dre": EntityType.LLC_DRE,
    "disregarded_entity": EntityType.LLC_DRE,  # alias
    "individual": EntityType.INDIVIDUAL,
    "pe_fund": EntityType.PE_FUND,
}

INTERNAL_TO_SPEC_ENTITY: dict[EntityType, str] = {
    EntityType.C_CORP: "c_corp",
    EntityType.S_CORP: "s_corp",
    EntityType.PARTNERSHIP: "partnership",
    EntityType.LLC_PARTNERSHIP: "partnership",
    EntityType.LLC_DRE: "disregarded_entity",
    EntityType.INDIVIDUAL: "individual",
    EntityType.PE_FUND: "partnership",
    EntityType.SOLE_PROP: "individual",
    EntityType.TRUST: "other",
    EntityType.ESTATE: "other",
    EntityType.TAX_EXEMPT: "other",
    EntityType.FOREIGN: "other",
}


# ---------------------------------------------------------------------------
# Asset detail mapping (Section 2 uses "class", Python uses "asset_class")
# ---------------------------------------------------------------------------

def asset_detail_from_spec_dict(data: dict) -> AssetDetail:
    """Convert a Section 2 canonical asset dict to internal AssetDetail."""
    return AssetDetail(
        asset_class=data.get("class", data.get("asset_class", "")),
        description=data.get("description", ""),
        fmv=Decimal(str(data.get("fmv", 0))),
        tax_basis=Decimal(str(data.get("tax_basis", 0))),
        macrs_class=data.get("macrs_class"),
        depreciation_taken=Decimal(str(data.get("depreciation_taken", 0))),
        placed_in_service_date=data.get("placed_in_service_date"),
        depreciation_method=data.get("depreciation_method"),
    )


def asset_detail_to_spec_dict(asset: AssetDetail) -> dict:
    """Convert internal AssetDetail to Section 2 canonical dict."""
    return {
        "class": asset.asset_class,
        "description": asset.description,
        "fmv": str(asset.fmv),
        "tax_basis": str(asset.tax_basis),
        "macrs_class": asset.macrs_class,
        "depreciation_taken": str(asset.depreciation_taken),
        "placed_in_service_date": str(asset.placed_in_service_date) if asset.placed_in_service_date else None,
        "depreciation_method": asset.depreciation_method,
    }


# ---------------------------------------------------------------------------
# Full TaxInput mapping (Build 2+ — Unicus extraction layer)
# ---------------------------------------------------------------------------

def entity_type_from_spec(value: str) -> Optional[EntityType]:
    """Map a Section 2 canonical entity string to internal EntityType."""
    return SPEC_TO_INTERNAL_ENTITY.get(value)


def entity_type_to_spec(value: EntityType) -> str:
    """Map internal EntityType to Section 2 canonical string."""
    return INTERNAL_TO_SPEC_ENTITY.get(value, "other")
