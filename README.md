# M&A Tax Basis Step-Up Computation Engine

A deterministic tax computation engine that takes M&A deal facts, routes to the correct U.S. federal income tax regime, computes basis step-up amounts, projects buyer depreciation/amortization, computes seller tax cost, and generates five deliverables.

**Phase 0 directional guidance — not a tax opinion.** All outputs require human practitioner review before reliance.

## Project Status (April 23, 2026)

| Build | Status |
|---|---|
| Build 1 — Core engine + interactive mode + 5 outputs | ✅ COMPLETE |
| Build 2 — Deferred computation paths (§4.5A-4.5E, §4.8-4.10) | ✅ COMPLETE |
| Build 3 — Planning mode for stock deals (eligibility + scenario runner + outputs) | ✅ COMPLETE |
| Package 13 — Sensitivity analysis tool (modify inputs, re-run, diff) | ✅ COMPLETE |
| Build 3.5 — `_allocation_total` defect fix + regression tests | ✅ COMPLETE |
| Package 14 — Partnership-interest-sale planning (§743(b) Stage 1 + 5-route planning comparison) | ✅ COMPLETE |
| Package 15 — Pre-run sufficiency layer (blocking-field catalog + named defaults manifest + structural validation) | ✅ COMPLETE |
| Package 16 — Named defaults surfacing in outputs (full catalog rendering across memo, client memo, planning memo, workbook Tab 4) | ✅ COMPLETE |
| **Package 17** — Assumption propagation rendering + decision trace (applied-assumptions section for Unicus U-1 + "How This Was Computed" renderer) | ✅ COMPLETE |
| **Package 18** — Unicus engine contract document (formal API spec at `docs/unicus-engine-contract.md`) | ✅ COMPLETE |
| **Unicus workstream** (U-1 forward extraction + U-2 reverse-mapper + U-3 UI) | ⏳ Ready for handoff |

**Test status:** 460 tests passing (1 skipped — BlueJ Q4(e) pending follow-up), 28/28 release gates, ~6s runtime (`python scripts/release_check.py`).

**For Unicus developers:** Start with `docs/unicus-integration-brief.md`. That
document is the interface contract for the remaining platform-integration work
— schema contracts, phase scoping, ownership split, known issues. Three policy
stubs live alongside it (`docs/assumption-policy-brief.md`,
`docs/llm-as-judge-prompt-template.md`, `docs/constraint-priority-brief.md`)
for collaborative completion with Matt.

**For agents (Ace and others):** See `AGENTS.md` for scoped verification tasks,
ground rules, and the anti-pattern register.

**For human contributors / reviewers:** `CLAUDE.md` v2.0 is the app behavior
contract. `claude-md-drafting-brief.md` v5.5 is the decision log —
§5.5 has the Package 13 history, §13.1 has the closed `_allocation_total`
defect, §13.2 has the Package 14 history and technical reference pointer.

**For Package 14 technical detail:** See
`docs/package-14-sec743b-technical-reference.md` (v0.7) for the complete
technical reference: §1.755-1(b)(3) within-class allocation, mixed-character
FMV split gate, §197 anti-churning, contingent consideration policy,
securities-partnership hard stop, and all fail-closed boundaries.

## Quick Start

```bash
git clone https://github.com/mmaggiacomo/Magic-Step.git
cd Magic-Step
pip install openpyxl python-dateutil
python run_deal.py
```

This runs a pre-loaded $150M S corp §338(h)(10) deal and generates 5 outputs in the `outputs/` folder.

## How to Test a Deal

1. Open `run_deal.py` in any text editor
2. Edit the deal facts at the top (every field is commented)
3. Run `python run_deal.py`
4. Check the `outputs/` folder

## Deal Facts You Can Change

### Transaction Type
| Field | Values | What It Controls |
|---|---|---|
| `transaction_form` | `ASSET_SALE`, `STOCK_SALE`, `PARTNERSHIP_INTEREST_SALE`, `SMLLC_INTEREST_SALE` | Legal form of the transaction |
| `target_entity_type` | `C_CORP`, `S_CORP`, `PARTNERSHIP`, `LLC_DRE` | What the target is |
| `buyer_entity_type` | `C_CORP`, `S_CORP`, `PARTNERSHIP`, `INDIVIDUAL` | What the buyer is |
| `seller_type` | `C_CORP`, `S_CORP_SHAREHOLDERS`, `INDIVIDUAL`, `PARTNERSHIP`, `CONSOLIDATED_GROUP` | Who the seller is (controls tax rate) |
| `election_made` | `SEC_338G`, `SEC_338H10`, `SEC_336E`, `NONE` | Tax election |

### Economics
| Field | What It Is |
|---|---|
| `purchase_price` | Total stated consideration (cash + FMV of property + notes) |
| `liabilities_assumed` | Liabilities buyer takes on |
| `transaction_costs_buyer` | Buyer's legal/advisory costs |
| `transaction_costs_seller` | Seller's costs |
| `percent_acquired` | Percentage acquired (100 for full, less for partial) |
| `transaction_date` | Closing date as "YYYY-MM-DD" (affects D&A proration + election deadlines) |

### Assets
Each asset needs: `asset_class` (I–VII), `description`, `fmv`, `tax_basis`. Optional: `macrs_class`, `depreciation_taken`.

| Class | What Goes Here |
|---|---|
| I | Cash |
| II | Marketable securities |
| III | Accounts receivable, debt instruments |
| IV | Inventory |
| V | Tangible property (equipment, buildings, vehicles, land) |
| VI | §197 intangibles (customer lists, trade names, covenants, licenses) |
| VII | Goodwill and going concern value (residual — computed automatically) |

For Class V tangible property, also set `macrs_class`: `"5_year"`, `"7_year"`, `"15_year"`, `"20_year"`, `"27.5_year"`, `"39_year"`.

### S Corp BIG Tax Fields (only for S corp targets with §338(h)(10) or §336(e))
| Field | What It Is |
|---|---|
| `s_corp_built_in_gain` | Remaining NUBIG (net unrealized built-in gain) |
| `s_corp_recognition_period_remaining` | `True` if within 5-year recognition period |
| `s_corp_NUBIG_at_election` | Original NUBIG at S election date |
| `s_corp_taxable_income_as_C_corp` | Taxable income limitation |
| `s_corp_cumulative_prior_NRBIG` | Prior year recognized BIG |

### Shareholders
List of `ShareholderDetail(name, pct, stock_basis)` — needed for pass-through computations and stock sale gain.

## Common Deal Patterns

### Direct Asset Sale (simplest)
```python
transaction_form=TransactionForm.ASSET_SALE
target_entity_type=EntityType.C_CORP
election_made=ElectionType.NONE
# Remove shareholder_list and all s_corp_ fields
```

### §338(h)(10) — S Corp (most common PE deal)
```python
transaction_form=TransactionForm.STOCK_SALE
target_entity_type=EntityType.S_CORP
election_made=ElectionType.SEC_338H10
s_corp_all_shareholder_consent=True
# Include s_corp_ BIG tax fields + shareholder_list
```

### §338(g) — C Corp (double tax)
```python
transaction_form=TransactionForm.STOCK_SALE
target_entity_type=EntityType.C_CORP
buyer_entity_type=EntityType.C_CORP  # buyer MUST be a corporation
election_made=ElectionType.SEC_338G
```

### §336(e)
```python
transaction_form=TransactionForm.STOCK_SALE
election_made=ElectionType.SEC_336E
# Add recently_disposed_stock_holders list (see run_deal.py for format)
```

### Plain Stock Sale (no election, no step-up)
```python
transaction_form=TransactionForm.STOCK_SALE
election_made=ElectionType.NONE
```

### 100% SMLLC Sale
```python
transaction_form=TransactionForm.SMLLC_INTEREST_SALE
target_entity_type=EntityType.LLC_DRE
percent_acquired=Decimal("100")
```

### Partial SMLLC (split basis)
```python
transaction_form=TransactionForm.SMLLC_INTEREST_SALE
target_entity_type=EntityType.LLC_DRE
percent_acquired=Decimal("40")  # or whatever %
```

## What You Get

### Build 1 outputs (always produced)

| Output | File | What It Is |
|---|---|---|
| Internal memo | `deal-internal-memo.md` | Full analysis with assumptions, routing, D&A, seller tax, audit trail |
| Client memo | `deal-client-memo.md` | Same analysis, filtered for external delivery (no internal metadata) |
| Deal summary | `deal-summary.md` | One-page: structure, key numbers, flags, next steps |
| Checklist | `deal-checklist.md` | Post-close elections, filings, deadlines, action items |
| Workbook | `deal-workbook.xlsx` | 4 tabs: Inputs, Buyer D&A/NPV, Seller Cost, Audit. Gains an optional **Tab 5 (Planning_Comparison)** when planning mode is used (see below). |

### Build 3 planning-mode output (additive)

| Output | File | What It Is |
|---|---|---|
| Planning memo | `deal-planning-comparison.md` | Side-by-side comparison of available tax regimes (routes): eligibility verdict per route, KPIs (buyer NPV, seller proceeds, total leakage, review flags), rankings, gating facts for conditional routes, and flags/caveats. Produced from `PlanningComparison`. |

### Package 13 sensitivity output (additive)

| Output | File | What It Is |
|---|---|---|
| Sensitivity memo | custom filename via `build_sensitivity_memo()` | One-pager diff of two engine runs with modified inputs: input changes table, KPI comparison (buyer NPV, step-up, seller tax, seller eff rate), full year-keyed D&A schedule, route-change detection with structured reason, §338(g) incomplete-KPI disclosure, flag changes. Produced from `SensitivityDiff`. |

## Planning Mode (Build 3)

Planning mode takes a single `TaxInput` and evaluates every route the rule catalog
considers eligible for that deal — rather than requiring the user to preselect an
election. It produces a `PlanningComparison` object that the memo and workbook Tab 5
consume.

```python
from app.planning.eligibility import classify_eligibility
from app.planning.scenario_runner import run_scenarios
from app.outputs.planning_memo_builder import build_planning_memo
from app.outputs.workbook_builder import build_workbook

eligibility = classify_eligibility(ti)
comparison = run_scenarios(ti, eligibility)

memo_md = build_planning_memo(comparison, tax_input=ti)
build_workbook(engine_result, ti, output_path="deal-workbook.xlsx",
               planning_comparison=comparison)
```

Scope: Build 3 planning covers corporate stock deals (`transaction_form = STOCK_SALE`);
other forms return an out-of-scope `PlanningEligibilityResult` that the renderers
surface as a clear scope note rather than a crash. Partnership and SMLLC planning are
tracked for a later build.

## Sensitivity Analysis (Package 13)

Package 13 is a standalone sensitivity tool. Given a known `TaxInput`, modify one
or more fields, re-run the engine, and produce a structured diff of outputs with
route-change detection.

```python
from decimal import Decimal
from app.sensitivity.sensitivity_runner import run_sensitivity
from app.outputs.sensitivity_memo_builder import build_sensitivity_memo

# baseline_ti already has all deal facts populated
diff = run_sensitivity(baseline_ti, {"purchase_price": Decimal("160000000")})
memo = build_sensitivity_memo(diff, title_suffix="Purchase Price +$10M")
```

Or a route-crossing sensitivity (QSP threshold):

```python
diff = run_sensitivity(baseline_ti, {"percent_acquired": Decimal("81")})
# diff.route_changed → True; step-up omitted from KPIs, shown
# labeled side-by-side with baseline/modified rule IDs
```

Key features:
- Full year-keyed D&A schedule (not year-1 aggregate) — critical for
  39-year SL building-heavy deals
- Route-change detection with structured reason strings from a
  routing-determinative field lookup
- §338(g) incomplete-KPI disclosure surfaces even on same-route
  comparisons (where the flag-delta path would cancel out)
- Anti-drift: no tax arithmetic in `app/sensitivity/` — subsystem
  reads from `EngineResult` only

See `app/sensitivity/` for implementation and `tests/test_sensitivity_runner.py`
for the 37-test regression suite (including the 79% → 81% QSP release-gate test).

## Supported Tax Regimes

| Route | What It Is | Step-Up? |
|---|---|---|
| R-1060-1 | Direct asset acquisition | ✅ Full |
| R-338G-1 | §338(g) election | ✅ Full (double tax) |
| R-338H10-1 | §338(h)(10) election | ✅ Full (single level) |
| R-336E-1 | §336(e) election | ✅ Full |
| R-DE-1 | Disregarded entity sale | ✅ Full (100%) or split (partial) |
| R-STOCK-NOELECT | Stock sale, no election | ❌ No step-up |
| R-TIERED-743B | Tiered partnership | ⚠️ Route only (review required) |
| R-PSHIP-MERGER-708 | Partnership merger | ⚠️ Route only (review required) |

## Running Tests

```bash
# Build 1/2 unit tests
python tests/test_routing.py
python tests/test_allocation_and_direct_asset.py
python tests/test_sec338g.py
python tests/test_big_tax_1374.py
python tests/test_sec338h10.py
python tests/test_sec336e.py
python tests/test_passthrough_1366f2.py
python tests/test_de_and_stock.py
python tests/test_orchestrator.py
python tests/test_build2_deferred.py

# Build 3 planning tests
python tests/test_planning_eligibility.py
python tests/test_planning_consistency.py
python tests/test_planning_scenario_runner.py
python tests/test_planning_outputs.py

# Package 13 sensitivity tests
python tests/test_sensitivity_runner.py
python tests/test_sensitivity_outputs.py

# Integration tests (10 end-to-end deal scenarios)
python tests/test_integration.py

# Spec-lint validation (24 checks)
python scripts/run_spec_lint.py --spec ma-step-up-rules-spec-v10.7-production.md

# Everything (28 release gates, 460 tests + 1 skip, ~6s)
python scripts/release_check.py
```

## Architecture

```
Magic-Step/
├── run_deal.py              ← EDIT THIS to test deals
├── app/
│   ├── shared/              ← Data models, enums, utilities
│   │                          + named_defaults.py (Package 15: ENGINE_DEFAULTS)
│   │                          + input_validation.py (Package 15: structural gate)
│   ├── routing/             ← Decision tree (20 transaction routes)
│   ├── engine/
│   │   ├── orchestrator.py  ← End-to-end pipeline
│   │   ├── section4/        ← One module per tax regime
│   │   ├── allocations/     ← §1060 residual method
│   │   ├── seller_tax/      ← Seller tax cost
│   │   └── buyer_recovery/  ← Depreciation & amortization
│   ├── planning/            ← Build 3: eligibility, consistency, scenario runner
│   │                          + Package 15: sufficiency, route_required_fields, sufficiency_report
│   ├── sensitivity/         ← Package 13: sensitivity runner + models
│   └── outputs/             ← Memo/workbook/summary/checklist builders
│                              + planning memo builder + sensitivity memo builder
│                              + Package 16: assumptions_renderer (shared)
│                              + Package 17: decision_trace_renderer (shared)
├── tests/                   ← 461 tests total (460 pass + 1 skip)
│                              + tests/utils/ (fake_assumption_producer)
├── docs/                    ← Unicus integration brief, policy stubs, Ace test plan
└── scripts/                 ← Spec-lint, release gate
```

## Governing Documents

| Document | Role |
|---|---|
| `ma-step-up-rules-spec-v10.7-production.md` | Tax logic — all formulas, all rules |
| `CLAUDE.md` (v2.0) | App behavior contract — what the engine does and doesn't do |
| `claude-md-drafting-brief.md` (v6.0) | Project decision log — why decisions were made |
| `docs/unicus-integration-brief.md` | Narrative integration context for the Unicus workstream |
| `docs/unicus-engine-contract.md` | Formal API specification for Unicus developers (Package 18) |

> **Status:** Builds 1, 2, 3, Package 13, Build 3.5, Package 14, Package 15,
> Package 16, Package 17, and Package 18 are complete (460 tests passing
> + 1 skipped, 28/28 release gates). CLAUDE.md v2.0 reflects the current
> architecture: one forward pipeline, multiple input sources, multiple
> output renderers; "modes" are UX entry points, not architectural
> primitives. See CLAUDE.md §3 for the build status, §4 for the pipeline
> architecture, and decision log §5.5 for the Package 13 history, §13.2
> for the Package 14 history, §13.3 for the Package 15 history, §13.4
> for the Package 16 history, §13.5 for the Package 17 history, and
> §13.6 for the Package 18 history.
> The Unicus workstream (U-1/U-2/U-3) is ready for developer handoff —
> see `docs/unicus-integration-brief.md`.
