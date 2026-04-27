"""
Input validation and normalization.

Package 15 — pre-run sufficiency layer.

This module is the structural gate that runs BEFORE sufficiency checking.
It takes a raw dict (or an already-assembled TaxInput) and produces:

    (normalized_tax_input, errors)

where `errors` is a structured list of type/range/structural problems the
caller surface to the user. Typical flow in a Unicus-hosted session:

    ti, errors = validate_and_normalize(raw_payload)
    if any(e.severity == "error" for e in errors):
        # render errors, abort run
    report = check_sufficiency(ti)
    # render report, user confirms
    result = run_engine(ti)

Scope and non-goals:
- This module validates SHAPE and RANGE, not tax-law consistency. Logical
  inconsistencies between otherwise-valid inputs (e.g. §338(h)(10) on a
  partnership target) are caught by `app/planning/consistency.py`, which is
  unchanged.
- This module does not perform external↔internal field-name translation.
  That remains the sole responsibility of `app/shared/schema_mapper.py`.
  Callers that receive Section 2 canonical payloads should run them through
  schema_mapper first.

The function is pure and fail-soft: an invalid scalar becomes a structured
error rather than an exception, and the returned TaxInput is a best-effort
normalization that lets downstream callers report every problem at once.
"""
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Any, Optional

from app.shared.decimal_utils import ZERO
from app.shared.enums import (
    ClosingTiming,
    ConsiderationMix,
    ContingentConsiderationType,
    ElectionType,
    EntityType,
    PartnershipAllocationMethod,
    PartnershipMergerMethod,
    PostAcquisitionAction,
    SellerType,
    TransactionForm,
)
from app.shared.models import AssetDetail, ShareholderDetail, TaxInput


# ---------------------------------------------------------------------------
# Error model
# ---------------------------------------------------------------------------

@dataclass
class ValidationError:
    """One structural or range problem identified during normalization.

    severity "error" signals the value could not be safely used as supplied;
    the returned TaxInput may have fallen back to a default for that field.
    severity "warning" signals a value that is technically coercible but
    suspect — callers should surface these before running the engine.
    """

    attribute: str
    severity: str  # "error" | "warning"
    code: str
    message: str
    supplied_value: str


_ERROR = "error"
_WARNING = "warning"


# ---------------------------------------------------------------------------
# Enum coercion tables
# ---------------------------------------------------------------------------

_ENUM_FIELDS: dict[str, type[Enum]] = {
    "transaction_form": TransactionForm,
    "target_entity_type": EntityType,
    "buyer_entity_type": EntityType,
    "seller_type": SellerType,
    "election_made": ElectionType,
    "post_acquisition_action": PostAcquisitionAction,
    "consideration_mix": ConsiderationMix,
    "contingent_consideration_type": ContingentConsiderationType,
    "partnership_allocation_method": PartnershipAllocationMethod,
    "partnership_merger_method": PartnershipMergerMethod,
    "closing_timing": ClosingTiming,
}


# Range rules. Values below are closed intervals.
_PERCENT_0_100_FIELDS = (
    "percent_acquired",
    "percent_recently_purchased_stock",
    "percent_nonrecently_purchased_stock",
    "percent_recently_disposed_stock",
    "percent_nonrecently_disposed_stock",
    "partnership_profits_interest_pct",
    "seller_rollover_pct",
    "seller_buyer_cross_ownership",
)

_RATE_0_1_FIELDS = (
    "discount_rate",
    "federal_corporate_rate",
    "federal_capital_gains_rate",
    "federal_ordinary_rate",
    "niit_rate",
)

_NONNEG_DECIMAL_FIELDS = (
    "purchase_price",
    "liabilities_assumed",
    "liabilities_recourse",
    "liabilities_nonrecourse",
    "transaction_costs_buyer",
    "transaction_costs_seller",
    "target_aggregate_tax_basis",
    "basis_nonrecently_purchased_stock",
    "basis_nonrecently_disposed_stock",
    "partnership_inside_basis_share",
    "partnership_capital_account",
    "section_382_limitation",
    "section_382_NUBIG",
    "target_nols",
    "C_corp_NOL_carryforward",
    "C_corp_CL_carryforward",
    "C_corp_credit_carryforward",
    "s_corp_built_in_gain",
    "s_corp_taxable_income_as_C_corp",
    "s_corp_NUBIG_at_election",
    "s_corp_cumulative_prior_NRBIG",
    "prior_year_RBIG_carryover",
    "prior_year_RBIG_carryover_ordinary",
    "prior_year_RBIG_carryover_capital",
    "upper_tier_share_of_lower_tier_liabilities",
    "ELA_amount",
    "deferred_intercompany_gain",
    "seller_guarantee_on_debt",
)

# Explicit list of bool-shaped fields. Preferred over type-inspection because
# many of these are Optional[bool] (default None) and cannot be detected from
# the declared default alone.
_BOOL_FIELDS = (
    "related_party_status",
    "trade_or_business_flag",
    "consolidated_group_status",
    "s_corp_all_shareholder_consent",
    "s_corp_recognition_period_remaining",
    "section_754_election",
    "section_382_applies",
    "partnership_has_704c_property",
    "partnership_merger_flag",
    "target_holds_partnership_interest",
    "lower_tier_section_754_election",
    "target_has_subsidiaries",
    "section_351_stock_issued",
    "pre_closing_distribution",
    "qsbs_eligible",
    "buyer_nol_carryforwards",
    "target_has_qsub",
    "niit_applicable",
    "include_npv",
    "include_seller_cost",
)


# ---------------------------------------------------------------------------
# Scalar coercion helpers
# ---------------------------------------------------------------------------

def _coerce_decimal(
    attribute: str, value: Any, errors: list[ValidationError]
) -> Optional[Decimal]:
    """Coerce a raw scalar to Decimal, accumulating a structured error on
    failure. Returns None on failure so the caller can fall back to a field
    default; returns Decimal on success (including for '0' inputs)."""

    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        # bool is a subclass of int; reject explicitly so True/False never
        # silently become Decimal('1')/Decimal('0').
        errors.append(
            ValidationError(
                attribute=attribute,
                severity=_ERROR,
                code="type_coercion_failed",
                message=f"Expected a numeric value for {attribute}; got a boolean.",
                supplied_value=repr(value),
            )
        )
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        errors.append(
            ValidationError(
                attribute=attribute,
                severity=_ERROR,
                code="type_coercion_failed",
                message=f"Could not coerce {attribute}={value!r} to Decimal.",
                supplied_value=repr(value),
            )
        )
        return None


def _coerce_enum(
    attribute: str,
    value: Any,
    enum_cls: type[Enum],
    errors: list[ValidationError],
) -> Optional[Enum]:
    """Coerce a raw scalar to one of the target enum's members. Accepts an
    enum instance, the enum value string, or the enum member name."""

    if value is None:
        return None
    if isinstance(value, enum_cls):
        return value
    try:
        return enum_cls(value)
    except (ValueError, TypeError):
        pass
    if isinstance(value, str):
        # Fall back to name-based lookup (e.g. "C_CORP" → EntityType.C_CORP)
        try:
            return enum_cls[value]
        except KeyError:
            pass
    errors.append(
        ValidationError(
            attribute=attribute,
            severity=_ERROR,
            code="invalid_enum_value",
            message=(
                f"{attribute}={value!r} is not a valid {enum_cls.__name__}. "
                f"Accepted values: {[m.value for m in enum_cls]}."
            ),
            supplied_value=repr(value),
        )
    )
    return None


def _coerce_bool(
    attribute: str, value: Any, errors: list[ValidationError]
) -> Optional[bool]:
    """Coerce common truthy/falsy representations to bool. Keeps None as None
    so Optional[bool] fields can remain unset."""

    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "yes", "y", "1"):
            return True
        if lowered in ("false", "no", "n", "0"):
            return False
    errors.append(
        ValidationError(
            attribute=attribute,
            severity=_ERROR,
            code="invalid_bool_value",
            message=f"Could not coerce {attribute}={value!r} to bool.",
            supplied_value=repr(value),
        )
    )
    return None


def _coerce_date(
    attribute: str, value: Any, errors: list[ValidationError]
) -> Optional[date]:
    """Coerce an ISO date string or date object; leave None as None."""

    if value is None:
        return None
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    errors.append(
        ValidationError(
            attribute=attribute,
            severity=_ERROR,
            code="invalid_date_value",
            message=(
                f"{attribute}={value!r} is not an ISO-8601 date string or a date object."
            ),
            supplied_value=repr(value),
        )
    )
    return None


# ---------------------------------------------------------------------------
# Dict → TaxInput normalization
# ---------------------------------------------------------------------------

def _normalize_asset_classes(
    raw: Any, errors: list[ValidationError]
) -> Optional[list[AssetDetail]]:
    """Coerce a list of asset dicts or AssetDetail objects into AssetDetail.
    Returns None so the caller preserves the field's default factory when
    the raw value is absent."""

    if raw is None:
        return None
    if not isinstance(raw, list):
        errors.append(
            ValidationError(
                attribute="asset_classes",
                severity=_ERROR,
                code="invalid_structure",
                message="asset_classes must be a list.",
                supplied_value=repr(type(raw).__name__),
            )
        )
        return []

    out: list[AssetDetail] = []
    for i, item in enumerate(raw):
        if isinstance(item, AssetDetail):
            out.append(item)
            continue
        if not isinstance(item, dict):
            errors.append(
                ValidationError(
                    attribute=f"asset_classes[{i}]",
                    severity=_ERROR,
                    code="invalid_structure",
                    message="Each asset class entry must be a dict or AssetDetail.",
                    supplied_value=repr(type(item).__name__),
                )
            )
            continue
        fmv = _coerce_decimal(f"asset_classes[{i}].fmv", item.get("fmv", 0), errors)
        tax_basis = _coerce_decimal(
            f"asset_classes[{i}].tax_basis", item.get("tax_basis", 0), errors
        )
        depreciation_taken = _coerce_decimal(
            f"asset_classes[{i}].depreciation_taken",
            item.get("depreciation_taken", 0),
            errors,
        )
        pis = _coerce_date(
            f"asset_classes[{i}].placed_in_service_date",
            item.get("placed_in_service_date"),
            errors,
        )
        out.append(
            AssetDetail(
                asset_class=str(item.get("class", item.get("asset_class", ""))),
                description=str(item.get("description", "")),
                fmv=fmv if fmv is not None else ZERO,
                tax_basis=tax_basis if tax_basis is not None else ZERO,
                macrs_class=item.get("macrs_class"),
                depreciation_taken=(
                    depreciation_taken if depreciation_taken is not None else ZERO
                ),
                placed_in_service_date=pis,
                depreciation_method=item.get("depreciation_method"),
            )
        )
    return out


def _normalize_shareholder_list(
    raw: Any, errors: list[ValidationError]
) -> Optional[list[ShareholderDetail]]:
    """Coerce a list of shareholder dicts into ShareholderDetail."""

    if raw is None:
        return None
    if not isinstance(raw, list):
        errors.append(
            ValidationError(
                attribute="shareholder_list",
                severity=_ERROR,
                code="invalid_structure",
                message="shareholder_list must be a list.",
                supplied_value=repr(type(raw).__name__),
            )
        )
        return None

    out: list[ShareholderDetail] = []
    for i, item in enumerate(raw):
        if isinstance(item, ShareholderDetail):
            out.append(item)
            continue
        if not isinstance(item, dict):
            errors.append(
                ValidationError(
                    attribute=f"shareholder_list[{i}]",
                    severity=_ERROR,
                    code="invalid_structure",
                    message="Each shareholder entry must be a dict or ShareholderDetail.",
                    supplied_value=repr(type(item).__name__),
                )
            )
            continue
        pct = _coerce_decimal(
            f"shareholder_list[{i}].pct", item.get("pct", 0), errors
        )
        stock_basis = _coerce_decimal(
            f"shareholder_list[{i}].stock_basis", item.get("stock_basis", 0), errors
        )
        out.append(
            ShareholderDetail(
                name=str(item.get("name", f"holder_{i}")),
                pct=pct if pct is not None else ZERO,
                stock_basis=stock_basis if stock_basis is not None else ZERO,
            )
        )
    return out


def _dict_to_taxinput(raw: dict, errors: list[ValidationError]) -> TaxInput:
    """Build a TaxInput from a raw dict, recording coercion errors."""

    model_fields = TaxInput.__dataclass_fields__
    kwargs: dict[str, Any] = {}

    for attr, raw_value in raw.items():
        if attr not in model_fields:
            errors.append(
                ValidationError(
                    attribute=attr,
                    severity=_WARNING,
                    code="unknown_field",
                    message=f"{attr} is not a TaxInput attribute; ignored.",
                    supplied_value=repr(raw_value),
                )
            )
            continue

        if attr == "asset_classes":
            coerced = _normalize_asset_classes(raw_value, errors)
            if coerced is not None:
                kwargs[attr] = coerced
            continue

        if attr in ("shareholder_list",):
            coerced_list = _normalize_shareholder_list(raw_value, errors)
            if coerced_list is not None:
                kwargs[attr] = coerced_list
            continue

        if attr in _ENUM_FIELDS:
            coerced = _coerce_enum(attr, raw_value, _ENUM_FIELDS[attr], errors)
            if coerced is not None:
                kwargs[attr] = coerced
            continue

        if attr == "transaction_date":
            coerced_date = _coerce_date(attr, raw_value, errors)
            if coerced_date is not None:
                kwargs[attr] = coerced_date
            continue

        # Inspect the declared type to pick the right coercion. Rather than
        # using typing.get_type_hints (heavier), check the field default's
        # runtime type and the attribute's presence in curated lists.
        if attr in _PERCENT_0_100_FIELDS or attr in _RATE_0_1_FIELDS or attr in _NONNEG_DECIMAL_FIELDS:
            coerced_dec = _coerce_decimal(attr, raw_value, errors)
            if coerced_dec is not None:
                kwargs[attr] = coerced_dec
            continue

        # Bool-shaped fields — explicit list covers Optional[bool] cases
        # that a default-value inspection would miss.
        if attr in _BOOL_FIELDS:
            coerced_bool = _coerce_bool(attr, raw_value, errors)
            if coerced_bool is not None:
                kwargs[attr] = coerced_bool
            continue

        # Integer-shaped fields (transaction_year).
        if attr == "transaction_year":
            try:
                kwargs[attr] = int(raw_value)
            except (TypeError, ValueError):
                errors.append(
                    ValidationError(
                        attribute=attr,
                        severity=_ERROR,
                        code="type_coercion_failed",
                        message=f"transaction_year must be an integer; got {raw_value!r}.",
                        supplied_value=repr(raw_value),
                    )
                )
            continue

        # Fallback: assign the raw value as-is. The engine will surface
        # further issues downstream if the type is truly wrong.
        kwargs[attr] = raw_value

    try:
        return TaxInput(**kwargs)
    except TypeError as exc:
        errors.append(
            ValidationError(
                attribute="<taxinput>",
                severity=_ERROR,
                code="taxinput_construction_failed",
                message=f"Could not construct TaxInput from normalized kwargs: {exc}",
                supplied_value="",
            )
        )
        return TaxInput()


# ---------------------------------------------------------------------------
# Range checks
# ---------------------------------------------------------------------------

def _check_ranges(tax_input: TaxInput, errors: list[ValidationError]) -> None:
    """Accumulate range errors against an assembled TaxInput."""

    for attr in _PERCENT_0_100_FIELDS:
        value = getattr(tax_input, attr, None)
        if value is None:
            continue
        if value < ZERO or value > Decimal("100"):
            errors.append(
                ValidationError(
                    attribute=attr,
                    severity=_ERROR,
                    code="out_of_range",
                    message=f"{attr}={value} is outside the valid 0–100 percent range.",
                    supplied_value=str(value),
                )
            )

    for attr in _RATE_0_1_FIELDS:
        value = getattr(tax_input, attr, None)
        if value is None:
            continue
        if value < ZERO or value > Decimal("1"):
            errors.append(
                ValidationError(
                    attribute=attr,
                    severity=_ERROR,
                    code="out_of_range",
                    message=(
                        f"{attr}={value} is outside the valid 0.0–1.0 rate range. "
                        f"Supply rates as decimals (0.21 for 21%), not as percentages."
                    ),
                    supplied_value=str(value),
                )
            )

    for attr in _NONNEG_DECIMAL_FIELDS:
        value = getattr(tax_input, attr, None)
        if value is None:
            continue
        if value < ZERO:
            errors.append(
                ValidationError(
                    attribute=attr,
                    severity=_ERROR,
                    code="out_of_range",
                    message=f"{attr}={value} must be non-negative.",
                    supplied_value=str(value),
                )
            )

    if tax_input.purchase_price is not None and tax_input.purchase_price == ZERO:
        errors.append(
            ValidationError(
                attribute="purchase_price",
                severity=_WARNING,
                code="zero_value_suspicious",
                message=(
                    "purchase_price is zero. The engine will run but every downstream "
                    "numeric output depends on a non-zero purchase-price anchor."
                ),
                supplied_value="0",
            )
        )


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def validate_and_normalize(
    raw_input: Any,
) -> tuple[TaxInput, list[ValidationError]]:
    """Structurally validate and normalize a raw payload into a TaxInput.

    Accepts either a TaxInput (range checks only) or a dict (type coercion
    plus range checks). Returns the normalized TaxInput along with a list of
    structured errors. Callers should check for any `severity == "error"`
    entries before passing the TaxInput to check_sufficiency() or run_engine().

    This function does not perform tax-law consistency checks. Use
    `app/planning/consistency.py` for cross-field regime validation.
    """

    errors: list[ValidationError] = []

    if isinstance(raw_input, TaxInput):
        # Defensive copy so range checks on the caller's object do not
        # accidentally tie lifetime; replace() on a dataclass returns a
        # new instance with the same field values.
        tax_input = replace(raw_input)
    elif isinstance(raw_input, dict):
        tax_input = _dict_to_taxinput(raw_input, errors)
    else:
        errors.append(
            ValidationError(
                attribute="<raw_input>",
                severity=_ERROR,
                code="invalid_input_type",
                message=(
                    f"validate_and_normalize expects a TaxInput or dict; got "
                    f"{type(raw_input).__name__}."
                ),
                supplied_value=repr(type(raw_input).__name__),
            )
        )
        return TaxInput(), errors

    _check_ranges(tax_input, errors)
    return tax_input, errors


def has_errors(errors: list[ValidationError]) -> bool:
    """True when at least one entry has severity 'error'. Callers use this to
    decide whether to block before proceeding to sufficiency or engine run."""

    return any(e.severity == _ERROR for e in errors)


__all__ = [
    "ValidationError",
    "validate_and_normalize",
    "has_errors",
]
