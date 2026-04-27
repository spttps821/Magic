"""
Sensitivity Analysis Data Models (Package 13)

Defines the three dataclasses for sensitivity analysis:
  - FieldDelta: one changed input field (old → new)
  - KPIDelta: one changed output KPI with absolute and % change
  - SensitivityDiff: the full comparison object

These are pure data containers. No tax logic, no computation. See
__init__.py for the anti-drift contract.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Optional

from app.shared.models import TaxInput
from app.engine.orchestrator import EngineResult


# ---------------------------------------------------------------------------
# FieldDelta — one changed input field
# ---------------------------------------------------------------------------

@dataclass
class FieldDelta:
    """
    One changed input field between baseline and modified TaxInput.

    Populated by the runner when it diffs baseline_input vs modified_input.
    Preserved on the SensitivityDiff so the output renderer can display
    "what changed" without re-computing.
    """
    field_name: str           # canonical TaxInput attribute name, e.g. "purchase_price"
    old_value: Any            # baseline value (pre-change)
    new_value: Any            # modified value (post-change)
    display_label: str        # human-readable, e.g. "Purchase Price"


# ---------------------------------------------------------------------------
# KPIDelta — one changed output KPI
# ---------------------------------------------------------------------------

@dataclass
class KPIDelta:
    """
    One changed output KPI (numeric).

    absolute_change = modified - baseline (signed: negative = decreased).
    pct_change is None when baseline_value is zero (division undefined).
    """
    metric_name: str          # machine name, e.g. "buyer_npv_tax_shield"
    display_label: str        # human-readable, e.g. "Buyer NPV Tax Shield"
    baseline_value: Decimal
    modified_value: Decimal
    absolute_change: Decimal
    pct_change: Optional[Decimal] = None   # None when baseline is zero


# ---------------------------------------------------------------------------
# SensitivityDiff — full comparison object
# ---------------------------------------------------------------------------

@dataclass
class SensitivityDiff:
    """
    Complete sensitivity analysis output.

    Contains:
      - The two TaxInputs (baseline and modified) for audit
      - The structured input deltas (what fields changed)
      - Both full EngineResults preserved for renderer access to anything
        not captured in the KPI summary (e.g. full asset-level D&A schedule,
        warnings, route path)
      - The four primary KPI deltas (step-up only when comparable)
      - Full year-keyed D&A schedule for both runs (per user direction:
        year-1 alone is insufficient for building-heavy deals with 39-year
        straight-line depreciation)
      - Route-change detection with a structured reason string
      - Flag changes (review_required flip, new/resolved warnings)
    """
    # ─── Inputs ────────────────────────────────────────────────────────────
    baseline_input: TaxInput
    modified_input: TaxInput
    input_deltas: list[FieldDelta] = field(default_factory=list)

    # ─── Raw results (both preserved for audit / full renderer access) ─────
    baseline_result: EngineResult = field(default_factory=EngineResult)
    modified_result: EngineResult = field(default_factory=EngineResult)

    # ─── Numeric KPI deltas ────────────────────────────────────────────────
    # Four KPIs: buyer NPV, step-up (ONLY when step_up_delta_comparable),
    # total seller tax, seller effective rate. Year-1 D&A is captured in
    # full schedule below, not as a single KPI (per user direction).
    kpi_deltas: list[KPIDelta] = field(default_factory=list)

    # ─── Full D&A schedule delta (year-keyed) ──────────────────────────────
    # Both dicts are year_number (1-indexed) → total annual D&A for that
    # year across all assets. Projection window matches the engine's
    # (default 15 years). Renderer computes the per-year delta on demand
    # or shows both schedules side-by-side.
    da_year_totals_baseline: dict[int, Decimal] = field(default_factory=dict)
    da_year_totals_modified: dict[int, Decimal] = field(default_factory=dict)

    # ─── Route change handling ─────────────────────────────────────────────
    route_changed: bool = False
    baseline_rule_id: str = ""
    modified_rule_id: str = ""
    route_change_reason: Optional[str] = None   # e.g. "percent_acquired crossed 80% QSP threshold"
    step_up_delta_comparable: bool = True       # False when route_changed

    # ─── Incomplete-KPI disclosure ─────────────────────────────────────────
    # True when EITHER the baseline or modified scenario uses a route whose
    # seller-side KPI is known-incomplete in the current engine (currently:
    # §338(g) captures only target-level deemed-sale tax — seller stock-level
    # gain tax is not included). This flag surfaces the incompleteness even
    # when both sides share the same flawed route and the flag-delta path
    # would otherwise report zero new/resolved warnings.
    #
    # Rendered in the memo as an explicit note alongside any seller-side
    # KPI table (total_seller_tax, seller_effective_rate).
    #
    # Added for ChatGPT Package 13 Round 1 Finding #3.
    seller_side_kpis_incomplete: bool = False
    seller_side_incomplete_reason: str = ""     # short human-readable reason

    # ─── Qualitative flag changes ──────────────────────────────────────────
    review_required_changed: bool = False
    review_required_baseline: bool = False
    review_required_modified: bool = False
    new_warnings: list[str] = field(default_factory=list)        # appeared in modified only
    resolved_warnings: list[str] = field(default_factory=list)   # present in baseline only
