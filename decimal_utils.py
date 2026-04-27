"""
Pre-run sufficiency layer.

Package 15 — pre-run input manifest (Pattern B).

The `check_sufficiency` function evaluates a TaxInput against the per-route
blocking-field catalog and the engine-wide named-defaults catalog, then
returns a `SufficiencyReport` summarizing:

- Which routes can run from the supplied facts vs. which are blocked and why
- Which named defaults the engine will use, and whether each is the
  cataloged fallback or a user-supplied override
- Any applied assumptions (reserved for Unicus U-1 to populate in Package 17)
- Global blocking issues (e.g., completely empty TaxInput)

This function is PURE: it performs no engine computation, reads nothing
from disk, and does not mutate the TaxInput. It returns a new report object
every call. The two-phase orchestrator entry model is:

    report = check_sufficiency(tax_input)   # pre-run, user reviews
    # ... user confirms / fills gaps ...
    result = run_engine(tax_input)          # existing signature unchanged

The engine is not modified by this module. The only additive change in the
engine is the optional `named_defaults_used` field on EngineResult, which
the orchestrator populates from this report's manifest.
"""
from dataclasses import MISSING
from decimal import Decimal
from typing import Optional

from app.shared.decimal_utils import ZERO
from app.shared.enums import RuleID
from app.shared.models import TaxInput
from app.shared.named_defaults import ENGINE_DEFAULTS, NamedDefault
from app.planning.route_required_fields import (
    ROUTE_REQUIREMENTS,
    RequiredField,
    RouteFieldRequirement,
    get_route_requirement,
)
from app.planning.sufficiency_report import (
    ManifestAssumption,
    ManifestDefault,
    RouteAvailability,
    SufficiencyReport,
)


# Map a NamedDefault.key to the TaxInput attribute whose value binds if
# supplied. For rate-fallback defaults the engine reads the TaxInput field
# first and only falls back to the cataloged constant when the field is None
# or ZERO. Keys not in this map describe structural constants (MACRS tables,
# mid-month convention, projection horizon, bonus rate) that the current
# TaxInput surface cannot override, so effective_value equals the catalog
# value and user_overridden is always False.
_DEFAULT_TO_TAXINPUT_ATTR: dict[str, str] = {
    "federal_corporate_rate_fallback": "federal_corporate_rate",
    "federal_ordinary_rate_fallback": "federal_ordinary_rate",
    "federal_capital_gains_rate_fallback": "federal_capital_gains_rate",
    "niit_rate_fallback": "niit_rate",
    "buyer_da_discount_rate_fallback": "discount_rate",
}


def _is_field_unset(tax_input: TaxInput, attribute: str) -> bool:
    """True if the field value looks like an unset sentinel.

    Sentinels treated as unset:
    - None (for Optional fields)
    - An empty list (for list fields)
    - Decimal ZERO, but only for fields whose declared dataclass default is
      ZERO. Fields with meaningful non-zero defaults (e.g. percent_acquired
      defaulting to 100) are never treated as unset by this function; the
      manifest surfaces them as defaults-in-use rather than blocking gaps.

    Fields not in TaxInput.__dataclass_fields__ return False — an unknown
    attribute is not judged as blocking here. The catalog only references
    attributes that already exist in the model, and the module-load guard
    in route_required_fields.py would have caught any drift.
    """

    dc_field = TaxInput.__dataclass_fields__.get(attribute)
    if dc_field is None:
        return False

    value = getattr(tax_input, attribute, None)

    if value is None:
        return True
    if isinstance(value, list) and len(value) == 0:
        return True
    if isinstance(value, Decimal):
        declared_default = dc_field.default
        if declared_default is not MISSING and declared_default == ZERO and value == ZERO:
            return True
    return False


def _effective_default_value(
    tax_input: TaxInput, named_default: NamedDefault
) -> tuple[Decimal, bool]:
    """Determine the value that will actually bind and whether the user
    overrode the cataloged fallback.

    Returns (effective_value, user_overridden).

    For defaults mapped to a TaxInput rate field, the effective value is
    the TaxInput field's current value when it is truthy and non-zero;
    otherwise the catalog value binds (the engine's `or Decimal(...)`
    fallback pattern). For unmapped structural defaults, the catalog value
    always binds.
    """

    attr = _DEFAULT_TO_TAXINPUT_ATTR.get(named_default.key)
    if attr is None:
        return named_default.current_value, False

    value = getattr(tax_input, attr, None)
    if value is None or (isinstance(value, Decimal) and value == ZERO):
        # Engine falls back to the cataloged default.
        return named_default.current_value, False

    # A non-None, non-zero TaxInput field wins over the fallback.
    effective = value if isinstance(value, Decimal) else Decimal(str(value))
    user_overridden = effective != named_default.current_value
    return effective, user_overridden


def _evaluate_route(
    tax_input: TaxInput, requirement: RouteFieldRequirement
) -> RouteAvailability:
    """Check a single route's blocking-field catalog against the TaxInput."""

    blockers: list[RequiredField] = [
        rf for rf in requirement.required_fields if _is_field_unset(tax_input, rf.attribute)
    ]
    return RouteAvailability(
        rule_id=requirement.rule_id,
        display_name=requirement.display_name,
        can_run=not blockers,
        blocking_missing_fields=blockers,
        warnings=[],
    )


def build_manifest_defaults(tax_input: TaxInput) -> list[ManifestDefault]:
    """Build the full list of named defaults with their effective values.

    Every cataloged default appears in the manifest so the user sees the
    complete surface of hardcoded constants before committing to a run.
    Rate-fallback defaults compute their effective value from the TaxInput;
    structural constants echo the catalog value.

    Public since Package 16 — output builders (memo, planning memo, workbook)
    call this to render an "Assumptions Used" section without re-running the
    full sufficiency check.
    """

    manifest: list[ManifestDefault] = []
    for named_default in ENGINE_DEFAULTS:
        effective_value, user_overridden = _effective_default_value(tax_input, named_default)
        override_reason = ""
        if user_overridden:
            attr = _DEFAULT_TO_TAXINPUT_ATTR.get(named_default.key, "")
            override_reason = (
                f"TaxInput.{attr} supplies {effective_value}; cataloged fallback "
                f"({named_default.current_value}) does not bind."
            )
        manifest.append(
            ManifestDefault(
                named_default=named_default,
                effective_value=effective_value,
                user_overridden=user_overridden,
                override_reason=override_reason,
            )
        )
    return manifest


def _detect_global_blocking_issues(tax_input: TaxInput) -> list[str]:
    """Return any conditions that make no route runnable regardless of which
    route the engine would pick.

    Currently flags a purchase price of zero, which universally distorts
    route selection and downstream arithmetic. Additional global checks can
    be added here without changing the SufficiencyReport contract.
    """

    issues: list[str] = []
    if tax_input.purchase_price == ZERO:
        issues.append(
            "purchase_price is zero; every downstream computation depends on a "
            "non-zero purchase-price anchor."
        )
    return issues


def check_sufficiency(
    tax_input: TaxInput,
    intended_routes: Optional[list[RuleID]] = None,
    applied_assumptions: Optional[list[ManifestAssumption]] = None,
) -> SufficiencyReport:
    """Evaluate a TaxInput against the route and default catalogs.

    Args:
        tax_input: The normalized TaxInput that will be passed to run_engine.
        intended_routes: Optional list of RuleIDs to evaluate. When None (the
            default), every route in the catalog is evaluated. Pass a subset
            when the caller already knows which routes are in play (for
            example, a planning-mode caller that has already run eligibility
            classification).
        applied_assumptions: Optional list of assumptions the caller wants
            surfaced in the manifest. Reserved for Unicus U-1 and the
            Package 17 fake assumption producer; pass None for Package 15.

    Returns:
        A SufficiencyReport with route availability, manifest defaults,
        manifest assumptions, and any global blocking issues.
    """

    if intended_routes is None:
        requirements = list(ROUTE_REQUIREMENTS)
    else:
        requirements = [get_route_requirement(rule_id) for rule_id in intended_routes]

    route_availability = [_evaluate_route(tax_input, req) for req in requirements]
    manifest_defaults = build_manifest_defaults(tax_input)
    manifest_assumptions = list(applied_assumptions) if applied_assumptions else []
    global_blocking_issues = _detect_global_blocking_issues(tax_input)
    any_route_can_run = any(r.can_run for r in route_availability)

    return SufficiencyReport(
        route_availability=route_availability,
        manifest_defaults=manifest_defaults,
        manifest_assumptions=manifest_assumptions,
        any_route_can_run=any_route_can_run,
        global_blocking_issues=global_blocking_issues,
    )


__all__ = ["check_sufficiency", "build_manifest_defaults"]
