"""
Catalog of hardcoded numeric defaults surfaced before engine execution.

Package 15 — pre-run sufficiency layer.

This module is the single source of truth for every hardcoded economic
constant the engine falls back to when a TaxInput field is missing or falsy.
The pre-run sufficiency layer echoes these values back to the user so no
assumption is silent. The output layer (Package 16+) renders them in an
"Assumptions Used" section so every memo and workbook names what the engine
actually used.

Observations from the reviewed engine modules:
- `app/engine/seller_tax/seller_cost.py` does not hardcode a separate
  unrecaptured §1250 rate or a separate §1231 rate; those buckets reuse
  the long-term capital gains rate fallback.
- `app/engine/buyer_recovery/depreciation.py` implements permanent 100%
  bonus depreciation and does not contain a §168(k) phase-down schedule.
- No standalone holding-period assumption appears in the reviewed files.

Notable mismatch surfaced to the user, not fixed:
- `TaxInput.discount_rate` defaults to 0.08, but buyer D&A falls back to
  0.10 when `tax_input.discount_rate` is None or zero. Both values are
  cataloged so the sufficiency manifest shows which one will bind.
"""
from dataclasses import dataclass
from decimal import Decimal


@dataclass
class NamedDefault:
    """One hardcoded numeric default that the pre-run manifest should surface."""

    key: str
    label: str
    current_value: Decimal
    value_type: str
    description: str
    source_note: str
    user_editable: bool


ENGINE_DEFAULTS: list[NamedDefault] = [
    NamedDefault(
        key="federal_corporate_rate_fallback",
        label="Federal corporate tax rate fallback",
        current_value=Decimal("0.21"),
        value_type="rate",
        description="Used as the fallback federal corporate rate in seller-tax and buyer NPV computations when no rate is supplied on TaxInput.",
        source_note="Appears intended to mirror current-law federal corporate rate; hardcoded fallback in app/engine/seller_tax/seller_cost.py and app/engine/buyer_recovery/depreciation.py.",
        user_editable=True,
    ),
    NamedDefault(
        key="federal_ordinary_rate_fallback",
        label="Federal ordinary income rate fallback",
        current_value=Decimal("0.37"),
        value_type="rate",
        description="Used for ordinary-income seller tax buckets, including recapture and hot-asset ordinary income, when no TaxInput rate is supplied.",
        source_note="Appears intended to mirror current-law top individual ordinary rate; hardcoded fallback in app/engine/seller_tax/seller_cost.py.",
        user_editable=True,
    ),
    NamedDefault(
        key="federal_capital_gains_rate_fallback",
        label="Federal long-term capital gains rate fallback",
        current_value=Decimal("0.20"),
        value_type="rate",
        description="Used for capital-gain-style seller tax buckets and also reused for §1231, liquidation, and buyer-level §331 gain buckets when no TaxInput rate is supplied.",
        source_note="Appears intended to mirror current-law long-term capital gains rate; hardcoded fallback in app/engine/seller_tax/seller_cost.py.",
        user_editable=True,
    ),
    NamedDefault(
        key="niit_rate_fallback",
        label="Net investment income tax rate fallback",
        current_value=Decimal("0.038"),
        value_type="rate",
        description="Applied to NIIT-eligible gain buckets when NIIT is turned on and no explicit TaxInput rate is supplied.",
        source_note="Appears intended to mirror the statutory NIIT rate; hardcoded fallback in app/engine/seller_tax/seller_cost.py.",
        user_editable=True,
    ),
    NamedDefault(
        key="buyer_da_discount_rate_fallback",
        label="Buyer D&A NPV discount rate fallback",
        current_value=Decimal("0.08"),
        value_type="rate",
        description="Used to discount buyer depreciation and amortization tax shields when TaxInput.discount_rate is missing or falsey.",
        source_note="Policy default in app/engine/buyer_recovery/depreciation.py. Aligned to TaxInput.discount_rate default (0.08) in Package 16; prior to Package 16 this fallback was 0.10, creating a phantom override surfaced in the Package 15 sufficiency manifest.",
        user_editable=True,
    ),
    NamedDefault(
        key="buyer_da_projection_horizon_years",
        label="Buyer D&A projection horizon",
        current_value=Decimal("15"),
        value_type="period_years",
        description="Caps the default buyer depreciation/amortization projection and NPV horizon at fifteen years unless a different horizon is passed into compute_buyer_da.",
        source_note="Policy default in BuyerDAResult.projection_years and compute_buyer_da(..., projection_years=15).",
        user_editable=True,
    ),
    NamedDefault(
        key="bonus_depreciation_rate",
        label="Bonus depreciation rate",
        current_value=Decimal("1"),
        value_type="rate",
        description="Causes 100% of eligible bonus property basis to be deducted in Year 1.",
        source_note="Current-law styled default per app/engine/buyer_recovery/depreciation.py module header, which cites OBBBA §70301 and Notice 2026-11.",
        user_editable=True,
    ),
    NamedDefault(
        key="macrs_recovery_3_year_property",
        label="MACRS recovery period for 3-year property",
        current_value=Decimal("3"),
        value_type="period_years",
        description="Sets the recovery life stored in the MACRS_RECOVERY map for 3-year property.",
        source_note="Hardcoded in the MACRS_RECOVERY table in app/engine/buyer_recovery/depreciation.py.",
        user_editable=False,
    ),
    NamedDefault(
        key="macrs_recovery_5_year_property",
        label="MACRS recovery period for 5-year property",
        current_value=Decimal("5"),
        value_type="period_years",
        description="Sets the recovery life stored in the MACRS_RECOVERY map for 5-year property.",
        source_note="Hardcoded in the MACRS_RECOVERY table in app/engine/buyer_recovery/depreciation.py.",
        user_editable=False,
    ),
    NamedDefault(
        key="macrs_recovery_7_year_property",
        label="MACRS recovery period for 7-year property",
        current_value=Decimal("7"),
        value_type="period_years",
        description="Sets the recovery life stored in the MACRS_RECOVERY map for 7-year property.",
        source_note="Hardcoded in the MACRS_RECOVERY table in app/engine/buyer_recovery/depreciation.py.",
        user_editable=False,
    ),
    NamedDefault(
        key="macrs_recovery_10_year_property",
        label="MACRS recovery period for 10-year property",
        current_value=Decimal("10"),
        value_type="period_years",
        description="Sets the recovery life stored in the MACRS_RECOVERY map for 10-year property.",
        source_note="Hardcoded in the MACRS_RECOVERY table in app/engine/buyer_recovery/depreciation.py.",
        user_editable=False,
    ),
    NamedDefault(
        key="macrs_recovery_15_year_property",
        label="MACRS recovery period for 15-year property",
        current_value=Decimal("15"),
        value_type="period_years",
        description="Sets the recovery life stored in the MACRS_RECOVERY map for 15-year property.",
        source_note="Hardcoded in the MACRS_RECOVERY table in app/engine/buyer_recovery/depreciation.py.",
        user_editable=False,
    ),
    NamedDefault(
        key="macrs_recovery_20_year_property",
        label="MACRS recovery period for 20-year property",
        current_value=Decimal("20"),
        value_type="period_years",
        description="Sets the recovery life stored in the MACRS_RECOVERY map for 20-year property.",
        source_note="Hardcoded in the MACRS_RECOVERY table in app/engine/buyer_recovery/depreciation.py.",
        user_editable=False,
    ),
    NamedDefault(
        key="residential_real_property_recovery_period_years",
        label="Residential real property recovery period",
        current_value=Decimal("27.5"),
        value_type="period_years",
        description="Controls straight-line recovery life for assets tagged as 27.5-year real property.",
        source_note="Hardcoded in the MACRS_RECOVERY table in app/engine/buyer_recovery/depreciation.py.",
        user_editable=False,
    ),
    NamedDefault(
        key="nonresidential_real_property_recovery_period_years",
        label="Nonresidential real property recovery period",
        current_value=Decimal("39"),
        value_type="period_years",
        description="Controls straight-line recovery life for assets tagged as 39-year real property.",
        source_note="Hardcoded in the MACRS_RECOVERY table in app/engine/buyer_recovery/depreciation.py.",
        user_editable=False,
    ),
    NamedDefault(
        key="section_197_amortization_period_years",
        label="Section 197 amortization period",
        current_value=Decimal("15"),
        value_type="period_years",
        description="Controls the straight-line amortization life for Class VI and VII §197 intangibles.",
        source_note="Hardcoded both in MACRS_RECOVERY['197'] and directly in _schedule_197 in app/engine/buyer_recovery/depreciation.py.",
        user_editable=False,
    ),
    NamedDefault(
        key="missing_transaction_date_full_year_proration",
        label="Missing transaction date full-year proration assumption",
        current_value=Decimal("1"),
        value_type="proration_fraction",
        description="If the transaction date is missing or cannot be parsed, first-year depreciation and amortization are prorated as a full year rather than a stub year.",
        source_note="Policy fallback in _mid_month_proration() and _parse_date() in app/engine/buyer_recovery/depreciation.py.",
        user_editable=True,
    ),
    NamedDefault(
        key="mid_month_convention_half_month",
        label="Mid-month convention half-month factor",
        current_value=Decimal("0.5"),
        value_type="proration_fraction",
        description="Adds a half month of depreciation or amortization in the placed-in-service month under the module's mid-month convention formula.",
        source_note="Regulatory-style convention hardcoded in _mid_month_proration() in app/engine/buyer_recovery/depreciation.py.",
        user_editable=False,
    ),
    NamedDefault(
        key="mid_month_convention_months_in_year",
        label="Mid-month convention months-per-year denominator",
        current_value=Decimal("12"),
        value_type="period_months",
        description="Divides remaining months plus the half-month factor by twelve to produce the first-year mid-month proration fraction.",
        source_note="Hardcoded denominator in _mid_month_proration() in app/engine/buyer_recovery/depreciation.py.",
        user_editable=False,
    ),
    NamedDefault(
        key="inferred_default_macrs_recovery_period_years",
        label="Fallback inferred MACRS recovery period",
        current_value=Decimal("7"),
        value_type="period_years",
        description="If no specific MACRS class is supplied or inferable beyond the module's basic asset-class rules, the depreciation engine falls back to 7-year property.",
        source_note="Policy fallback in _infer_macrs_class() and the final _schedule_bonus(..., '7_year', ...) branch in app/engine/buyer_recovery/depreciation.py.",
        user_editable=True,
    ),
]


_ENGINE_DEFAULTS_BY_KEY: dict[str, NamedDefault] = {
    default.key: default for default in ENGINE_DEFAULTS
}


def get_default(key: str) -> NamedDefault:
    """Return one named default by key.

    Raises KeyError with a readable message when the key is not present in the
    catalog.
    """

    try:
        return _ENGINE_DEFAULTS_BY_KEY[key]
    except KeyError as exc:
        available = ", ".join(sorted(_ENGINE_DEFAULTS_BY_KEY))
        raise KeyError(f"Unknown default key '{key}'. Available keys: {available}") from exc


__all__ = [
    "NamedDefault",
    "ENGINE_DEFAULTS",
    "get_default",
]
