"""Data structures for the pre-run sufficiency report.

Package 15 — pre-run sufficiency layer.

This module defines the manifest object returned by the pre-run sufficiency
layer. It intentionally contains data structures and lightweight helpers only;
actual sufficiency-check logic lives in `app/planning/sufficiency.py`.
"""
from dataclasses import dataclass, field
from decimal import Decimal

from app.shared.enums import RuleID
from app.shared.named_defaults import NamedDefault
from app.planning.route_required_fields import RequiredField


@dataclass
class RouteAvailability:
    """Execution readiness for one rule after sufficiency review.

    Each entry tells the UI whether the route can run immediately, which fields
    are still blocking if it cannot, and which optional-but-meaningful gaps are
    present even though the route remains executable.
    """

    rule_id: RuleID
    display_name: str
    can_run: bool
    blocking_missing_fields: list[RequiredField] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class ManifestDefault:
    """A named default surfaced to the user for pre-run review.

    The sufficiency layer compares the engine's cataloged default with the
    effective value that will be used for this specific run so the UI can show
    whether the user accepted the engine default or overrode it.
    """

    named_default: NamedDefault
    effective_value: Decimal
    user_overridden: bool = False
    override_reason: str = ""


@dataclass
class ManifestAssumption:
    """One applied assumption shown to the user before execution.

    Assumptions can come from extraction, user input, or later inference layers.
    The pre-run manifest keeps them explicit and editable so route selection and
    engine outputs remain audit-defensible.
    """

    field_attribute: str
    label: str
    assumed_value: str
    source: str
    confidence: str
    editable: bool


@dataclass
class SufficiencyReport:
    """Full pre-run sufficiency manifest returned to the UI.

    The report combines route-by-route availability with the defaults and
    assumptions the engine intends to use. It is designed to be easy to render
    in a UI, easy to serialize for API transport, and easy to summarize in a
    CLI or header panel.
    """

    route_availability: list[RouteAvailability] = field(default_factory=list)
    manifest_defaults: list[ManifestDefault] = field(default_factory=list)
    manifest_assumptions: list[ManifestAssumption] = field(default_factory=list)
    any_route_can_run: bool = False
    global_blocking_issues: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        """Serialize the report into a JSON-compatible dictionary.

        Decimal values are converted to strings to preserve precision for the
        UI layer, RuleID values are emitted as their canonical string values,
        and nested dataclasses are recursively expanded into plain dict/list
        structures.
        """

        def serialize(value):
            if isinstance(value, Decimal):
                return str(value)
            if isinstance(value, RuleID):
                return value.value
            if isinstance(value, list):
                return [serialize(item) for item in value]
            if isinstance(value, dict):
                return {str(key): serialize(item) for key, item in value.items()}
            if hasattr(value, "__dataclass_fields__"):
                return {
                    name: serialize(getattr(value, name))
                    for name in value.__dataclass_fields__
                }
            return value

        return serialize(self)

    def routes_that_can_run(self) -> list[RouteAvailability]:
        """Return only the route entries that are currently runnable."""

        return [route for route in self.route_availability if route.can_run]

    def routes_blocked(self) -> list[RouteAvailability]:
        """Return only the route entries that are currently blocked."""

        return [route for route in self.route_availability if not route.can_run]

    def summary_for_display(self) -> str:
        """Build a one-paragraph summary suitable for a header or CLI banner.

        The summary is intentionally concise: it reports how many routes can run,
        how many are blocked, how many defaults and assumptions are being
        surfaced for review, and whether any issues block every route.
        """

        total_routes = len(self.route_availability)
        runnable_routes = len(self.routes_that_can_run())
        blocked_routes = len(self.routes_blocked())
        default_count = len(self.manifest_defaults)
        assumption_count = len(self.manifest_assumptions)

        if total_routes == 0:
            summary = "No routes were evaluated for sufficiency."
        else:
            summary = (
                f"{runnable_routes} of {total_routes} routes can run from the current manifest, "
                f"and {blocked_routes} are blocked pending additional input."
            )

        summary += (
            f" The manifest surfaces {default_count} named defaults and "
            f"{assumption_count} applied assumptions for user review before the engine runs."
        )

        if self.global_blocking_issues:
            summary += (
                " Global blocking issues: "
                + "; ".join(self.global_blocking_issues)
                + "."
            )
        elif not self.any_route_can_run and total_routes > 0:
            summary += " No evaluated route is currently runnable."

        return summary


__all__ = [
    "RouteAvailability",
    "ManifestDefault",
    "ManifestAssumption",
    "SufficiencyReport",
]
