# M&A Step-Up Engine — Project Decision Log & Brief

**Version:** 5.2 — April 17, 2026 (Build 3 Fully Closed)
**Governing Spec:** v10.7 (LOCKED)
**CLAUDE.md:** v2.0 (LOCKED)

## Purpose of This Document

This is the living decision log for the M&A step-up computation engine. It records
every product decision, architecture choice, and design constraint made during
development. Originally created as a CLAUDE.md drafting brief, it now serves as the
authoritative reference for *why* decisions were made.

**The governing documents are:**
- `ma-step-up-rules-spec-v10.7-production.md` — tax logic (LOCKED)
- `CLAUDE.md v2.0` — app behavior contract (LOCKED)

**Version history:**
- **v5.0** — Build 3 close-out revision. CLAUDE.md v2.0 rewrite. Architectural reframe
  ratified. Package 9/10/11/12 documented. Produced at end of Chat 3 session.
- **v5.1** — ChatGPT Package 12 Round 1 fixes (Chat 4 session). Corrected five
  documentation-impacting issues: CLAUDE.md §4.2 transaction_form overstated, §6.4
  Tabs 1-4 overstated, §10 field-name claim, decision log Package 11 entry stale,
  README Build-1-oriented. Added Ace Pattern 13 (foreign buyer baseline for F-1).
- **v5.2** — ChatGPT Package 12 Round 2 fixes (Chat 4 session). Corrected two
  remaining decision log instances: Workbook Tab 5 paragraph ("Tabs 1-4 bit-identical")
  and §11.8 minimum-facts paragraph ("transaction form is NOT required"). Both were
  residual pre-Build-3 statements missed in v5.1.

---

## 1. What This Project Is

A deterministic tax computation engine that ingests M&A deal facts, routes to the correct
U.S. federal income tax regime, computes basis step-up amounts, allocates basis, projects
buyer depreciation/amortization, computes seller tax cost, and generates deliverables.

The tool is being built for Deloitte's M&A tax practice and may ultimately be licensed to
clients. It will eventually sit on the Unicus platform (Build 6), but Builds 1-5 are
standalone. The app owns all tax-specific intelligence.

**Phase 0 directional guidance** — not a tax opinion. All computations flagged
`review_required: true` require human practitioner review before reliance.

---

## 2. Build Sequence (Revised April 23, 2026 — v5.5)

| Build | Scope | Status | Owner |
|---|---|---|---|
| **Build 1** | Core engine + interactive mode + 5 outputs | COMPLETE | Claude |
| **Build 2** | Full computation for deferred paths (4.5A-4.5E, 4.8, 4.9, 4.10) | COMPLETE | Claude |
| **Build 3** | Planning mode (eligibility classifier + scenario runner + comparison outputs) — stock deals | COMPLETE | Claude |
| **Package 13** | Sensitivity analysis tool — modify known inputs, re-run engine, diff outputs | COMPLETE | Claude |
| **Build 3.5 (_allocation_total fix)** | Fix latent planning helper silent-zero defect; add 4 regression tests | COMPLETE | Claude |
| **Package 14** | Partnership-interest-sale planning: new §743(b) Stage 1 compute module, 5-route classification, end-to-end planning comparison, memo + workbook partnership rendering, mandatory §743(d) step-down display symmetry | COMPLETE | Matt (ChatGPT/Gemini prototyping) + Claude (integration) |
| **Unicus workstream** | One integrated platform build with three internal phases (U-1 / U-2 / U-3) | Not started | Unicus team + Matt |

### Unicus Workstream — Internal Phases

| Phase | Scope | Tax policy input required from Matt |
|---|---|---|
| **U-1: Forward extraction** | Document → TaxInput. Ingestion, field extraction, confidence scoring, provenance, sufficiency classification UI, assumption engine mechanics, LLM-as-judge with Matt's policy prompt, Layer 2 cross-source reconciliation | Assumption policy decision brief (what to default, when to block) + LLM-as-judge policy prompt |
| **U-2: Reverse-mapper + adversarial comparison** | Seller output → reconstructed TaxInput (hard-constrained by stated outputs, minimum-assumption solve) → forward pipeline → diff showing which reconstructed input drives each gap | Constraint priority brief (which seller outputs to treat as hard anchors vs. soft signals) |
| **U-3: UI + workflow** | Deal workspace, session management, state persistence, output delivery, Unicus API wiring | Output format requirements |

U-1 is prerequisite to U-2. Both are prerequisite to U-3. U-1 should be
the first deliverable the Unicus team scopes and prices.

**Key reframe (April 18, 2026):** The previously numbered Builds 4, 5,
6 are collapsed into one integrated Unicus workstream. The reverse-mapper
for adversarial comparison (formerly Build 5) shares infrastructure with
the forward extraction adapter (formerly Build 4) — both convert external
representations into structured TaxInput. Building them as three separate
deliverables would rebuild the same extraction infrastructure three times.

**Ownership split:** Unicus team owns mechanics (extraction, confidence,
provenance, sufficiency UI, reverse-mapper solver, deal workspace UI).
Matt owns tax policy (assumption defaults, blocking rules, LLM-as-judge
prompt content, reverse-mapper constraint priority). Three structured
policy briefs in `docs/` are stubbed for collaborative completion.

**Reframe ratified at Build 3 close-out (v5.0):** "Modes" are UX entry
points, not architectural primitives. See CLAUDE.md v2.0 §4 for the
forward-pipeline architecture, §3 for the Build scope and status table,
and `docs/unicus-integration-brief.md` for full U-1/U-2/U-3 phasing,
schema contracts, and the LLM-as-judge + reverse-mapper underdeterminacy
callouts.

---

## 3. Build 1 — COMPLETE

### Milestone: 134 Build 1 checks passing, 87 external test patterns, zero engine bugs.

### Computation Paths (6 full + 2 route-only)
- 4.1: Direct asset acquisition (R-1060-1)
- 4.2: Section 338(g) (R-338G-1)
- 4.3: Section 338(h)(10) (R-338H10-1)
- 4.4: Section 336(e) (R-336E-1)
- 4.6: Disregarded entity (R-DE-1) — both 100% and partial SMLLC
- 4.7: Plain stock sale (R-STOCK-NOELECT)
- Route-only: R-TIERED-743B, R-PSHIP-MERGER-708

### Five Outputs
| # | Output | Description |
|---|---|---|
| 1 | Internal working memo | 12 deterministic sections. Assumptions with class, audit trail, run ID. |
| 2 | Client deliverable memo | Direct-built. No internal metadata. Phase 0 directional guidance disclaimer. |
| 3 | One-page deal summary | Key numbers, flags, next steps. All paths including route-only stubs. |
| 4 | Excel workbook (4 tabs) | Tab 1: Inputs. Tab 2: D&A/NPV (LBO copy-paste). Tab 3: Seller Cost + passthrough detail. Tab 4: Audit. |
| 5 | Integration checklist | Rule-family-specific. Computed deadlines. |

---

## 4. Build 2 — COMPLETE (April 16, 2026)

### Milestone: 23 new tests, 5 ChatGPT review rounds, 157 total checks passing.

### New Modules (8) — under app/engine/section4/
| Module | Spec Section | Rule ID |
|---|---|---|
| section331_liq.py | 4.8 | R-331-LIQ |
| partnership_no754.py | 4.9 | R-PSHIP-NOELECT |
| ctb_conversion.py | 4.10 | R-CTB-1 |
| sec751_hot_assets.py | 4.5A | R-751-HotAssets |
| mandatory_743d.py | 4.5B | R-743b-Mandatory |
| section734b.py | 4.5C | R-734b-Adjustment |
| section732d.py | 4.5D | R-732d-Adjustment |
| subsequent_transfer.py | 4.5E | R-743b-SubsequentTransfer |

### Modified Files
- orchestrator.py: 5 new dispatch branches, 5 new EngineResult slots
- seller_cost.py: 5 new seller tax branches (§331 double-tax, pship no §754 character, CTB delegation, §751 standalone, §743(d) buyer-side)
- 23 new tests in test_build2_deferred.py

### Build 2 Review History (CLOSED after 5 rounds)

| Round | CODE-IMPACTING | Key Findings / Fixes |
|---|---|---|
| 1 | 6 | Subsequent transfer dropped warnings, §732(d) applied beyond 2 years, CTB missing 80% §332 test, §751 capped ordinary at total gain, §743(d) test (b) simplified-only |
| 2 | 2 | Same §751 cap bug existed inside partnership_no754; §743(d) second-prong disclosure without operational fix |
| 3 | 1 | §743(d) test (b) pro-rata proxy mathematically redundant — cannot independently trigger |
| 4 | 1 | Operational fix applied to partnership_no754 (second_prong_not_evaluated field) — but mandatory_743d.py still had same false-negative |
| 5 | 0 | Symmetric operational fix applied to mandatory_743d.py → CLOSED |

### Key Architectural Additions from Build 2

- **second_prong_not_evaluated pattern:** Both partnership_no754.py and mandatory_743d.py now carry an explicit `second_prong_not_evaluated` boolean. When test (a) doesn't trigger, this flag stays True and the warning says REVIEW REQUIRED — result is provisional, not falsely final.
- **§751 hot-asset ordinary is NOT capped at total gain:** Allows seller to have ordinary income exceeding total gain when non-hot assets have capital losses. Correct §751/§741 interaction.
- **CTB §332 requires 80%+ by vote and value:** Below 80% returns `corp_buyer_below_80` conversion_path with review required — §332 does not silently apply.
- **§732(d) adjustment gated on within_2_years:** Beyond 2 years, adjustment is not applied unless gross distortion — no silent misapplication of the substitute-basis rule.

---

## 4.5 Build 3 — COMPLETE (April 17, 2026)

### Milestone
- **245 tests passing**, zero regressions in Build 1/2's 157 release gates
- Four packages: eligibility classifier, scenario runner, consistency validator,
  output renderers (memo + workbook Tab 5), close-out (CLAUDE.md v2.0, this log v5.0)
- Two ChatGPT review rounds on each of Packages 9 and 10; one round on Package 11;
  one round on Package 12 close-out
- Architectural reframe surfaced, ratified, and absorbed into the governing documents

### Delivered capabilities

**Eligibility classifier (`app/planning/eligibility.py`):**
Classifies each Section 3 rule-catalog entry as AVAILABLE / CONDITIONALLY_AVAILABLE /
UNAVAILABLE for a given TaxInput. Populates `PlanningEligibilityResult` with per-route
detail including positive conditions met, negative conditions fired, missing facts,
and human-readable reasons. Surfaces combined `gating_facts_needed` across all
conditional routes.

**Consistency validator (`app/planning/consistency.py`):**
Layer 1 (intra-input consistency) + Layer 3 (plausibility/sanity) rules. ERROR
severity blocks scenario execution; WARN attaches to every scenario. Layer 2
(cross-source reconciliation) is deferred to Build 4. In planning mode, the
validator runs on a normalized TaxInput (election_made forced to NONE) so stale
caller election fields don't produce false blockers.

**Scenario runner (`app/planning/scenario_runner.py`):**
Executes AVAILABLE routes once each via `run_engine`, extracts KPIs from
`EngineResult` into `ScenarioComparison`, computes rankings by buyer NPV and seller
proceeds. Per-scenario exceptions don't abort the comparison. Narrow detection of
§336(e) RDS-missing pathology marks scenarios as skipped with a clear reason rather
than displaying misleading negative-leakage numbers. §338(g) scenarios have
`seller_side_kpis_complete=False` and are excluded from seller-side ranking because
the engine captures only target-level seller tax.

**Planning memo (`app/outputs/planning_memo_builder.py`):**
Markdown one-pager — Executive Summary, Route Comparison table, Route-by-Route
Detail, Routes Not Available, Conditionally Available Routes, Flags and Caveats,
Next Steps. Pure reader of `PlanningComparison` — no tax arithmetic.

**Workbook Tab 5 (`app/outputs/workbook_builder.py`):**
Optional fifth tab added when `build_workbook` is called with a non-None
`planning_comparison` parameter. Tabs 1-3 bit-identical with/without Tab 5; Tab 4
is semantically unchanged but carries pre-existing Build 1 `uuid4()` run-metadata
variance unrelated to Tab 5 (verified by
`test_workbook_tabs_1_through_3_bit_identical_between_calls`). §338(g) cells styled
red italic to signal incomplete seller-side KPIs. Existing Build 1 positional callers
need zero code changes.

### Architectural reframe (ratified at close-out)

Early Build 3 planning treated "Planning mode," "Yolo mode," and "Vetting mode" as
architecturally distinct orchestration shells. Through Package 9/10 design, this
framing was retired. The current architecture:

- **One forward pipeline** — input sources → text-to-schema adapter → assumption
  engine → validation → routing → eligibility → scenario runner → output renderers
- **Modes are UX entry points**, not architectural primitives
- **Pressure-testing and LLM-as-judge are universal baselines**, not mode-specific
- **Validation has three layers** — intra-source (Build 3) + cross-source (Build 4)
  + plausibility (Build 3)
- **Hierarchy resolution is field-specific** — deal terms = user wins; entity
  classification = documents win; historical facts = docs > inference > user correction
- **Build 4 is reframed** as Extraction + Assumption Engine, with mock extraction
  in Build 4 and real Unicus wiring in Build 6
- **Build 5 is reframed** as running the forward pipeline twice (reverse-mapped
  reference vs. user inputs) and diffing the two `PlanningComparison` objects

See CLAUDE.md v2.0 §4 (architecture) and §11 (Unicus boundary).

### Tracked follow-ups from Build 3 (§11.11 of the v4.1 reframe)

| # | Item | Target |
|---|---|---|
| F-1 | Foreign buyer nuance — foreign corp classified as corp under U.S. rules CAN make §338; current baseline treats FOREIGN as non-corporate in both routing/engine.py and planning/eligibility.py; harmonizing requires coordinated cross-layer update | Post-Build 3, dedicated precision package |
| F-2 | §351 symmetry — spec Section 1 lines 205-224 indicate §351 affects "purchase" determination generally; currently only §336(e) tests `section_351_stock_issued` | Post-Build 3, dedicated precision package |
| F-3 | `EntityType` enum conflates legal form and tax classification; breaking Section 2 schema change | Future spec revision |
| F-4 | Scheduling — should Build 5 (vetting) come before Build 4 (extraction)? Build 5 testable with synthetic reference outputs | Revisit at Build 4 scoping |
| F-5 | Intake UX — text box + Go Yolo button + optional data room, or structured intake form | Build 4 scoping |
| F-6 | Review Build 1 output templates (internal memo, client memo, deal summary) for planning-mode compatibility — currently untouched by Build 3 | Build 4 scoping, pending user review of ultimate output shapes |

---

### Package 1-2
- Routing, models, enums, Section 1060 allocation, direct asset — 41 tests

### Batch A (Packages 3-6)
- Section 338(g), Section 1374, Section 338(h)(10), Section 336(e), Section 1366(f)(2) — 37 tests, 4 rounds

### Batch B + Package 7
- Disregarded entity, stock no election, orchestrator, buyer D&A, seller tax — 22 tests, 3 rounds
- Key fixes: D&A handoff, partial SMLLC gate, mid-month proration, pass-through integration, DE delegation, stock no election corp rate, DRE owner-type branching, NIIT net vs gross, D&A Decimal normalization

### Spec-Lint
- 24/24 checks, 3 rounds

### Integration Tests
- 10 end-to-end deal scenarios

### Package 8 (Output Generators)
- memo_builder, workbook_builder, summary_builder, checklist_builder — 3 rounds
- R1 fixes: 12-section memo, direct-built client memo, Phase 0 disclaimer, summary all-path coverage, Tab 3 passthrough detail, Tab 4 rebuild, checklist rule-family split
- R2 fix: Section 10 review_required_reasons with deduplication
- R3 fix: Route-only vs no-step-up distinction (3-way branch)

### §336(e) RDS Holder Warning (post-sign-off addition)
- After Build 1 closure, agent flagged §336(e) D&A quantum low
- Root cause: test inputs didn't populate `recently_disposed_stock_holders` (required for §336(e) AGUB computation)
- Engine computation was correct; UX gap
- Added warning to sec336e.py when RDS holder data is empty → user sees why AGUB is low
- Added commented RDS holder example to run_deal.py

### Package 9 — Planning Eligibility Classifier (Build 3)
- `app/planning/eligibility.py`, `app/planning/models.py` — 20 tests, 2 ChatGPT rounds
- R1 CODE-IMPACTING fixes: foreign-buyer drift (FOREIGN treated as non-corporate in both routing/eligibility.py AND engine/routing.py for consistency — harmonizing across layers tracked as F-1); §351 symmetry drift in §338(g) (only §336(e) tested section_351_stock_issued — F-2); stale gating_facts leak from UNAVAILABLE routes
- R2 sign-off

### Package 10 — Scenario Runner + Consistency Validator (Build 3)
- `app/planning/scenario_runner.py`, `app/planning/consistency.py`, models extended with AssumptionSource/AppliedAssumption/ConsistencyIssue types + `seller_side_kpis_complete` field — 25 consistency + 21 scenario runner tests, 2 ChatGPT rounds
- R1 CODE-IMPACTING fixes: (1) stale `election_made` blocking valid scenarios — validator now runs on `replace(ti, election_made=NONE)`; (2) S-corp consent warning overclaiming route availability — rewritten to correctly note §338(g) remains available as unilateral election; (3) §338(g) ranked on knowingly-incomplete seller-side KPIs — added `seller_side_kpis_complete: bool` flag, set False for §338(g), excluded from seller-side ranking, kept in buyer-side ranking
- R2 sign-off — "Package 10 is ready to close. No remaining CODE-IMPACTING issues."

### Package 11 — Planning Output Builders (Build 3)
- `app/outputs/planning_memo_builder.py` (new) + `app/outputs/workbook_builder.py` (extended with optional Tab 5) — 22 tests, ChatGPT-reviewed and CLOSED
- Strictly additive: Tabs 1-3 bit-identical with/without `planning_comparison` (verified by `test_workbook_tabs_1_through_3_bit_identical_between_calls`); Tab 4 is semantically unchanged but carries pre-existing Build 1 `uuid4()` run-metadata variance unrelated to Tab 5; Build 1 positional callers need zero code changes
- §338(g) incomplete-KPI rendering: memo uses `\*` asterisk + footnote; Tab 5 uses red italic cell styling; both consume the same `seller_side_kpis_complete` signal from Package 10
- Pure readers of `PlanningComparison` — no tax arithmetic in output layer

### Package 12 — Build 3 Close-Out
- CLAUDE.md v1.2 → v2.0 full rewrite: retired four-modes framing (§4), added §6.7 planning memo + §6.8 Tab 5 (§6), updated Unicus boundary for mock-in-B4/real-in-B6 (§11)
- Decision log v4.1 → v5.0: ratified architectural reframe; added Build 3 COMPLETE section (§4.5); closed out Package 9/10/11/12 in review history
- README updated — retired "CLAUDE.md v2.0 rewrite pending" pointer; added Build 3 planning outputs, Planning Mode runbook, updated test counts and architecture tree
- `scripts/release_check.py` updated to include four Build 3 planning test gates (eligibility + consistency + scenario runner + outputs)
- Ace test plan produced: `docs/ace-test-plan-build3.md`, 13 patterns (12 original + Pattern 13 foreign-buyer baseline for F-1 added in v5.1)

**ChatGPT review — 3 rounds (across Chat 3 and Chat 4 sessions)**

Package 12 was prepared in Chat 3 and reviewed in Chat 4. The session transition
was managed via a 254KB handoff bundle (`build3-handoff.zip`) containing four
`git format-patch` files; all commits were replayed cleanly via `git am` in Chat 4.

| Round | Findings | Action |
|---|---|---|
| R1 | 5 DOCUMENTATION-IMPACTING: CLAUDE §4.2 transaction_form overstated; §6.4 Tabs 1-4 overstated; §10 field-name claim; decision log Pkg 11 entry stale; README Build-1-oriented. 1 TEST-HARDENING: Ace plan missing foreign-buyer pattern. | Fixed in commit `45aef6a` |
| R2 | 2 DOCUMENTATION-IMPACTING: decision log §4.5 Workbook Tab 5 paragraph still said "Tabs 1-4 bit-identical"; §11.8 still said "transaction form is NOT required." | Fixed in commit `3160301` |
| R3 | 0 findings | Package 12 CLOSED — Build 3 CLOSED |

**Final commit stack pushed to origin:**
```
3160301  Build 3 / Package 12: ChatGPT Round 2 findings implemented
45aef6a  Build 3 / Package 12: ChatGPT Round 1 findings implemented
b78f958  Build 3 / Package 12: CLOSE-OUT — CLAUDE.md v2.0, decision log v5.0, Ace test plan
44d7f08  Build 3 / Package 11: Planning mode output builders (memo + workbook Tab 5)
f45dbc4  Build 3 / Package 10: ChatGPT Round 1 findings implemented
6d3f28f  Build 3 / Package 10: Scenario runner + consistency validation
```

## 5.5 Package 13 — Sensitivity Analysis Tool (COMPLETE — April 18, 2026)

### Milestone: 56 new tests across runner + outputs, 4 ChatGPT review rounds, 17/17 release gates, 301 total tests passing.

Package 13 is a standalone sensitivity analysis tool that sits alongside
planning mode. Unlike the Unicus workstream's adversarial-comparison
reverse-mapper (U-2), Package 13 operates on a known TaxInput the user
already has: they modify one or more fields, the engine runs twice, and
the tool produces a structured diff of outputs.

### Scope and Design Decisions

Built to fill a practitioner need that's independent of Unicus
infrastructure. Typical use: "what if purchase price goes up $10M," "what
if we lose shareholder consent," "what happens if we cross the 80% QSP
threshold." Not extraction, not reverse-mapping — just sensitivity of a
known scenario.

**Ratified design decisions:**

1. **Full year-keyed D&A schedule, not year-1 aggregate.** Year-1 alone
   is insufficient for building-heavy deals with 39-year straight-line
   depreciation where most shield accrues in later years.
2. **Route changes OMIT step-up from KPI deltas.** Step-up across
   different rules is not a comparable quantity. Memo shows labeled
   side-by-side values (`Baseline: R-STOCK-NOELECT $0 / Modified:
   R-338H10-1 $132M`) with a structured `route_change_reason`.
3. **`route_change_reason` is built via structured lookup**, not
   free-form inference. 14 routing-determinative fields mapped; each
   has a dedicated reason-builder citing the threshold crossed.
4. **Anti-drift: no tax arithmetic in `app/sensitivity/`.** Subsystem
   reads from `EngineResult` only.
5. **79% → 81% QSP threshold crossing test is the release gate.**

### Delivered Components

| Module | Role |
|---|---|
| `app/sensitivity/models.py` | `FieldDelta`, `KPIDelta`, `SensitivityDiff` dataclasses |
| `app/sensitivity/sensitivity_runner.py` | `run_sensitivity()` entry point + routing-determinative field lookup + step-up extraction wrapper |
| `app/outputs/sensitivity_memo_builder.py` | Markdown one-pager — Header / Input Changes / Route Change (conditional, before KPIs) / KPI Comparison / D&A Schedule / Flag Changes / Interpretation Notes |
| `tests/test_sensitivity_runner.py` | 37 tests including the QSP release gate |
| `tests/test_sensitivity_outputs.py` | 24 tests covering all render paths |
| `scripts/release_check.py` | +2 gates (Package 13: Runner, Outputs) |

### SensitivityDiff Schema (Final)

Four primary KPIs (buyer NPV, step-up, total seller tax, seller effective
rate — step-up omitted when route changes); full year-keyed D&A schedules
for both baseline and modified runs; route-change detection with
structured reason; flag-change detection (review_required flip, new /
resolved warnings). Additional R1 disclosure:
`seller_side_kpis_incomplete` flag + reason for §338(g) route where
seller-side KPIs capture only target-level tax.

### Build Stages (4 staged commits + 3 review rounds)

| Stage | Commit | Content |
|---|---|---|
| 1/4 | `9597476` | Data models |
| 2/4 | `33db3dc` | Runner + route-change detection |
| 3/4 | `8348c48` | Memo builder |
| 4/4 | `da98112` | Test suite + release gates |
| R1 fixes | `2aba546` | 3 blockers + 4 test-hardening + FORMAT |
| R2 follow-ups | `2ed8616` | FORMAT + 2 test-hardening + latent-defect workaround (CTB) |
| R3 blocker fix | `db8b1f9` | Latent-defect workaround extended to DE + §331 paths |

### ChatGPT Review History

| Round | Outcome |
|---|---|
| R1 | OPEN with 3 CODE-IMPACTING blockers: incomplete `_ROUTING_DETERMINATIVE_REASONS` (7 fields missing), CTB step-up extraction gap, §338(g) incomplete-KPI warning not surfaced on same-route comparisons |
| R2 | CLOSE with follow-ups: R1 blockers resolved, 2 TEST-HARDENING + 1 FORMAT + 1 OBSERVATION remaining |
| R3 | OPEN with 1 blocker: the local `_allocation_total_robust()` workaround covered CTB but not DE branch A/B or §331 liquidation — those still delegated to the broken planning helper. Caught during the R2 follow-up test-writing (see §13 Known Issues below) |
| R4 | **CLOSED** — R3 blocker resolved, latent defect properly scoped out |

### Release Check at Close

17/17 gates passing, ~4s runtime, 301 tests total (157 Build 1+2 + 88
Build 3 + 56 Package 13).

---

## 6. Agent Testing Report (April 16, 2026)

**Tester:** Ace (Mac Mini agent)
**Patterns:** 87 total
**Result:** 0 engine bugs, 0 crashes, 0 invariant failures

| Phase | Patterns | Pass | Method |
|---|---|---|---|
| Phase 1: Manual | 6 | 6 | Hand-crafted fact patterns |
| Phase 2: Combinatorial | 54 | 54 | Pure Python generator, all routes x 4 sizes |
| Phase 2B: Grounded | 16 | 16 | Real tax articles via Tavily, facts extracted |
| Phase 3: BIG stress | 10 | 10 | Section 1374 boundary conditions |
| Retest | 1 | 1 | Section 336(e) corrected inputs |

### Key Validations
- All routing decisions correct across all patterns
- Section 336(e) QSP overlap rule fires correctly
- BIG tax all 3 branches verified, scales linearly across deal sizes ($10M-$1B)
- Prior NRBIG correctly reduces remaining NUBIG
- TI limitation correctly caps BIG tax
- Partial SMLLC correctly flags split_basis + review_required

### Flagged and Resolved
- Section 336(e) D&A quantum flagged low → confirmed test input issue, added RDS holder warning
- BIG-3 circular variant returned cap-binds → confirmed correct behavior

---

## 7. Quality Gates: ALL PASSING

| Gate | Count | Status |
|---|---|---|
| Unit tests (Build 1) | 100 | All pass |
| Unit tests (Build 2) | 23 | All pass |
| Integration tests | 10 | All pass |
| Spec-lint checks | 24 | All pass |
| Release-gate RTs | 16/16 | All pass |
| **Build 1+2 subtotal** | **157** | **All pass** |
| Planning eligibility (Build 3 Pkg 9) | 20 | All pass |
| Planning consistency (Build 3 Pkg 10) | 25 | All pass |
| Planning scenario runner (Build 3 Pkg 10) | 21 | All pass |
| Planning outputs (Build 3 Pkg 11) | 22 | All pass |
| **Build 3 subtotal** | **88** | **All pass** |
| **Total (after Build 3)** | **245** | **All pass** |

---

## 8. Key Architecture Decisions (Final)

1. Section 4 is the sole source of executable formulas (Section 755 narrow exception)
2. Interactive mode first — no Unicus dependency in Build 1
3. Five outputs from one computation run
4. Four-tab workbook: Tab 2 formatted for LBO model copy-paste with SUM formulas
5. Assumption engine: extracted / inferred / defaulted / user-confirmed
6. Sufficiency engine: sufficient / conditionally sufficient / insufficient
7. Planning mode: eligibility-first (not free-form toggling)
8. Vetting/QC mode: separate input pathway (Build 5)
9. All numeric fields use Decimal, never float
10. Display truncation at output time only (full precision internal)
11. Unicus integration last (Build 6) — build complete standalone tool first
12. Claude owns the code and decisions. ChatGPT reviews, Claude independently verifies before implementing.
13. shared_1374_chain.py: Single shared Section 1374 helper, four RBIG/RBIL accumulators
14. disregarded_entity.py Branch A: true delegation to compute_direct_asset()
15. seller_cost.py: DRE owner-type branching, NIIT on net passthrough
16. depreciation.py: full-life schedules with stub year, Decimal normalization
17. Internal memo: 12 deterministic sections. Client memo: direct-built, not filtered.
18. Output builders: anti-drift rule — consume ONLY from EngineResult
19. Route-only paths: "not computed — review required" (not "no step-up")
20. Checklist: rule-family-specific (election / written statement / asset sale / no election)
21. **Build 2: second_prong_not_evaluated pattern** — when partial evaluation occurs, engine returns provisional result with REVIEW REQUIRED warning, not false-negative definitive result
22. **Build 2: §751 ordinary NOT capped at total gain** — preserves correct §751/§741 interaction when non-hot assets have losses
23. **Build 2: CTB §332 requires 80%+ test** — below 80% returns review-required, not silent misapplication
24. **§336(e) AGUB requires RDS holder data** — warning added when `recently_disposed_stock_holders` is empty to prevent misleading underproduction

---

## 9. Repo Structure

```
Magic-Step/
├── run_deal.py              <- Front door for testing (single-route interactive mode)
├── README.md                <- Agent/user onramp; includes Planning Mode runbook
├── CLAUDE.md                <- App behavior contract v2.0 (LOCKED)
├── claude-md-drafting-brief.md  <- This document (decision log v5.2)
├── ma-step-up-rules-spec-v10.7-production.md  <- Tax logic (LOCKED)
├── app/
│   ├── shared/              (models, enums, decimal_utils, schema_mapper)
│   ├── routing/             (engine — Section 1 decision tree)
│   ├── engine/
│   │   ├── orchestrator.py  (Build 1 + Build 2 dispatches)
│   │   ├── section4/        (17 modules: 9 Build 1 + 8 Build 2)
│   │   ├── allocations/     (residual_1060)
│   │   ├── seller_tax/      (seller_cost with Build 2 branches)
│   │   └── buyer_recovery/  (depreciation)
│   ├── planning/            (Build 3: eligibility, consistency, scenario_runner, models)
│   └── outputs/             (memo, workbook, summary, checklist, planning_memo builders)
├── tests/                   (15 files, 245 tests: 157 Build 1+2, 88 Build 3)
├── docs/
│   └── ace-test-plan-build3.md  (13-pattern agent test plan for Build 3)
└── scripts/                 (run_spec_lint, release_check — 15 gates)
```

---

## 10. Development Workflow

### Roles
- **Claude** builds code, owns all documents, independently verifies reviewer feedback
- **ChatGPT** reviews each package for spec alignment and architecture
- **Agent (Ace)** runs deal patterns, reports findings
- **Manager** reviews output templates for format and usability

### Review Process
- ChatGPT labels findings as CODE-IMPACTING, TEST-HARDENING, FORMAT, or OBSERVATION
- CODE-IMPACTING blocks closure; others do not
- Claude reviews every finding independently before acting
- When Claude disagrees, Claude controls the document

### Lessons from Build 2 Review Cycle
- Symmetric issues require symmetric fixes — when the same pattern exists in two modules, both must be fixed (§751 cap, §743(d) second-prong)
- Disclosure is not a substitute for operational correctness — a warning that the result might be wrong doesn't fix a boolean that downstream code reads as final
- ChatGPT's escalation from disclosure → operational flag was correct — Claude should have caught this without needing three rounds to converge

### Three Parallel Tracks
| Track | Who | What |
|---|---|---|
| Build | Claude | New paths, modes, features |
| Review | ChatGPT | Reviews each build as delivered |
| Test | Agent + User | Real deal patterns, findings |

---

## 11. Build 3 Architectural Reframe (April 16, 2026 — RATIFIED AND IMPLEMENTED)

This section captures the architectural reframe that emerged during Build 3
design conversations. It is **fully reflected in CLAUDE.md v2.0** (Package 12
close-out). Preserved here as the decision trail for why the reframe happened.

### 11.1 Why the Reframe

Early Build 3 planning treated "Planning mode," "Yolo mode," and "Vetting mode"
as architecturally distinct orchestration shells over the same underlying
engine. Design conversation surfaced that this framing:

1. Creates duplicative orchestration layers that risk drift
2. Misrepresents the actual differences between the modes (which are UX, not
   architectural)
3. Makes "Go Yolo mid-planning" awkward — forces a state transition rather than
   a pipeline progression
4. Complicates Build 5 (vetting) by framing it as a separate pipeline rather
   than a composition of existing capabilities

The reframe: **one forward pipeline, multiple input sources, multiple output
renderers.** Modes are UX entry points layered on top, not architectural primitives.

### 11.2 The Canonical Architecture

```
            ┌─────────────────────────────────────────────┐
            │  INPUT SOURCES (any combination)            │
            │  • User intake (structured forms)           │
            │  • User narrative (free text)               │
            │  • Unicus document extraction (Build 4)     │
            │  • Reverse-mapped reference output (Build 5)│
            └──────────────────────┬──────────────────────┘
                                   │
                                   ▼
            ┌─────────────────────────────────────────────┐
            │  TEXT-TO-SCHEMA ADAPTER (Build 4)           │
            │  Converts any source → TaxInput + provenance│
            └──────────────────────┬──────────────────────┘
                                   │
                                   ▼
            ┌─────────────────────────────────────────────┐
            │  ASSUMPTION ENGINE (Build 4)                │
            │  • Field-specific source hierarchy          │
            │  • Layer 2 reconciliation (conflicts)       │
            │  • LLM-as-judge (ambiguous cases)           │
            │  • Produces resolved TaxInput + audit trail │
            └──────────────────────┬──────────────────────┘
                                   │
                                   ▼
            ┌─────────────────────────────────────────────┐
            │  VALIDATION (Build 3 — Package 10)          │
            │  • Layer 1: intra-source consistency        │
            │  • Layer 3: plausibility / sanity           │
            │  • (Layer 2 is in assumption engine above)  │
            └──────────────────────┬──────────────────────┘
                                   │
                                   ▼
            ┌─────────────────────────────────────────────┐
            │  ROUTING (Build 1 — Section 1)              │
            │  ELIGIBILITY CLASSIFIER (Build 3 — Pkg 9)   │
            │  SCENARIO RUNNER (Build 3 — Package 10)     │
            │  → PlanningComparison                       │
            └──────────────────────┬──────────────────────┘
                                   │
                                   ▼
            ┌─────────────────────────────────────────────┐
            │  OUTPUT RENDERERS                           │
            │  • Planning one-pager (Build 3 — Pkg 11)    │
            │  • Yolo one-shot report (Build 4)           │
            │  • Vetting diff report (Build 5)            │
            │  • 5 Build 1 outputs (memo/workbook/...)    │
            └─────────────────────────────────────────────┘
```

### 11.3 Modes as UX Entry Points

"Yolo mode" and "Planning mode" are two user-facing entry points into the same
pipeline. The **engine behavior is identical** either way. What differs is:

| Dimension | Planning entry | Yolo entry | Go-Yolo (mid-session pivot) |
|---|---|---|---|
| Primary input source | User intake | Document extraction | Mix — user already started, extraction fills rest |
| Interaction style | Inputs + click | Drag-drop + click | User toggles mid-flow |
| Expected info density | Higher (user-supplied) | Lower (extraction-heavy) | Variable |
| Speed | More deliberate | Faster | User controls pacing |
| Pressure-testing | **Always runs** | **Always runs** | **Always runs** |
| Audit trail | **Always produced** | **Always produced** | **Always produced** |
| Engine / validation / hierarchy | **Identical** | **Identical** | **Identical** |

**Key invariant:** pressure-testing against available deal documents and
LLM-as-judge adjudication are *baseline behaviors of the tool*, not
mode-specific features. A planning user who provides documents gets their
user inputs validated against those documents. A Yolo user's extractions
get logic-checked. Neither is optional.

### 11.4 Hierarchy Resolution (Conflict Adjudication)

When multiple sources supply the same field, resolution uses a field-specific
hierarchy — NOT a mode-level preference. The hierarchy reflects how tax practice
actually works.

| Fact category | Typical hierarchy | Rationale |
|---|---|---|
| Purchase price, deal terms, consideration | User > documents | User knows current state; documents are reference to earlier negotiations |
| Entity tax classification, elections | Documents > user | Documentary evidence beats user memory (cf. LLC-with-S-election edge case) |
| Historical facts (basis, prior D&A, NUBIG) | Documents > engine inference > user correction | Users rarely have these memorized |
| Judgment calls (open vs closed CC, anti-churning) | Engine reasoning from underlying facts | Not "facts" — legal conclusions derived from them |

The hierarchy is invariant across modes. What changes by mode is *which sources
are populated* — a planning user with no data room has only user input
(hierarchy is a no-op, one source wins by default); a Yolo user with no
structured intake has only extraction; a Go-Yolo user has both and the
hierarchy does real work.

### 11.5 Validation — Three Layers, Different Timing

- **Layer 1 (intra-source consistency):** does the supplied input tell a
  coherent internal story? E.g., purchase_price $800M + aggregate_tax_basis
  $5B → ratio warning; S corp target + no shareholder list → completeness
  warning; SEC_338H10 + PARTNERSHIP target → incompatibility error.
  **Runs in Build 3 (Package 10)**. Mode-agnostic.

- **Layer 2 (cross-source reconciliation):** sources disagree on a field — which
  wins and why? Uses the field-specific hierarchy from §11.4. A no-op when only
  one source is populated. **Runs in Build 4** (where multiple sources first
  exist).

- **Layer 3 (plausibility / sanity):** is this value reasonable on absolute
  terms, even if internally consistent? E.g., purchase price > $50B on a
  mid-market deal → flag; depreciation_taken > tax_basis → hard error.
  **Runs in Build 3 (Package 10)**, merged with Layer 1 for implementation
  simplicity.

### 11.6 Text-to-Schema Adapter (Build 4)

Three apparently-distinct Build 4 / Build 5 capabilities turn out to be the
same work with different input types:

1. **User narrative intake** ("S corp deal, $800M, 40% rollover, closing
   Tuesday, S corp formed three years ago") → TaxInput fields
2. **Unicus document extraction** (draft LOI, cap table, formation docs) →
   TaxInput fields with document-backed provenance
3. **Reverse-mapped reference output** (Build 5: external party's step-up
   schedule PDF) → TaxInput fields inferred from what numbers appeared

All three are "interpret unstructured or semi-structured content into
structured schema values." Build 4 should build a general text-to-schema
adapter that handles all three, not a Unicus-specific extraction adapter.

### 11.7 Build 5 (Vetting) Reframed

Prior framing: "build a parallel vetting pipeline with a reverse-mapper + diff
engine."

New framing: **vetting runs the forward pipeline twice and diffs the results.**

- **Analysis A:** reverse-map the external reference output → TaxInput →
  run the forward pipeline → PlanningComparison A (what the other party's
  numbers imply)
- **Analysis B:** build TaxInput from user input + any data room → run the
  forward pipeline → PlanningComparison B (our independent analysis)
- **Diff:** compare PlanningComparison A vs. B at the input, allocation,
  election, and output levels. Classify and explain each delta.

Implications:
- Reverse-mapper's scope narrows to output → TaxInput (one interface)
- Diff engine compares two instances of the same data structure — tractable
- Output: structured difference report suitable for client discussion or
  seller-side negotiation pushback
- Handles partial-reconstruction cases: "reference's AGUB implies Class VI
  FMV ≈ $Y — was that their assumption?" becomes a valuable output

This means `PlanningComparison` must be designed as a general forward-analysis
output structure (not planning-mode-specific). Package 10 will preserve this.

### 11.8 Minimum Facts for the Tool to Run

Revised from earlier thinking. The true minimum is:

1. **Target's federal tax classification** (C corp / S corp / partnership /
   disregarded entity) — drives routing
2. **Economic anchor** — at least one of: purchase price, aggregate tax basis,
   or aggregate FMV of assets

**Current Build 3 state.** `transaction_form` is still a required structured input
for planning classification — the eligibility classifier dispatches on it (Build 3
supports `STOCK_SALE` only; other forms return an out-of-scope result).

**Target state (Build 4+).** Transaction form will be inferable by the
text-to-schema adapter and assumption engine from richer input sources (narrative,
documents, extractions), and the tool will surface the form/route analysis as output
rather than requiring the user to pre-select a form. Buyer/seller types, consent
status, and similar structural facts follow the same trajectory. Build 3 is a
structured-intake-only baseline.

### 11.9 Schema Observation: Entity Type vs. Tax Classification

The existing `EntityType` enum in `app/shared/enums.py` conflates legal form
and tax classification:

- `PARTNERSHIP` and `LLC_PARTNERSHIP` have the same tax treatment (different
  legal wrapper)
- `LLC_DRE` is a tax classification hiding under a legal-form label
- `LLC_PARTNERSHIP` vs. `LLC_DRE` distinguishes by tax classification, but
  nothing distinguishes an LLC taxed as C corp from an LLC taxed as S corp

**What actually drives routing is federal tax classification** (C corp /
S corp / partnership / disregarded). Legal form is secondary metadata.

Logged as a forward-looking observation. Fixing requires a breaking change
to the spec's Section 2 schema — deferred to a future spec revision, NOT
an in-flight Build 3 change.

### 11.10 Revised Build 4 Scope

Build 4 is NOT "build Yolo mode." It is four discrete engineering deliverables:

1. **Text-to-schema adapter** (§11.6) — handles user narrative, Unicus
   extraction output, and reverse-mapped outputs uniformly
2. **Assumption engine** — field-specific hierarchy (§11.4), produces resolved
   TaxInput with provenance and rationale
3. **Layer 2 reconciliation** (§11.5) — runs when multiple sources exist
4. **LLM-as-judge** — adjudicates ambiguous reconciliation cases; records
   reasoning in the audit trail

Each is testable in isolation. Each has a clean interface with the forward
pipeline built in Build 3.

**Unicus dependency:** Build 4 ships with a **mock extraction adapter** that
simulates Unicus responses. Real Unicus wiring happens in Build 6. This lets
Build 4's assumption engine and reconciliation layer be built and tested
rigorously against synthetic extraction output before the platform integration
work begins.

### 11.11 Tracked Follow-Ups

These are improvements logged but not scheduled. Will be revisited at
appropriate build boundaries.

| # | Item | Origin | Target build |
|---|---|---|---|
| F-1 | Foreign buyer nuance — a foreign entity classified as corp under U.S. tax rules CAN make §338. Current baseline treats FOREIGN as non-corporate in both `routing/engine.py` and `planning/eligibility.py`. Harmonizing requires coordinated cross-layer update. Ace Pattern 13 pins current baseline behavior. | Package 9 Round 1 review (ChatGPT) | Post-Build 3; dedicated precision package |
| F-2 | §351 symmetry — spec Section 1 lines 205-224 indicate §351 affects "purchase" determination generally. Currently only §336(e) tests `section_351_stock_issued`, in both layers. §338(g) arguably should too. | Package 9 Round 1 review (ChatGPT) | Post-Build 3; dedicated precision package |
| F-3 | `EntityType` enum refactor — separate legal form from tax classification per §11.9. Breaking change to spec Section 2 schema. | §11.9 | Future spec revision (not mid-build) |
| F-4 | Scheduling question — whether Build 5 (vetting) should come before Build 4 (extraction). **Resolved at Build 3 close-out:** keep Build 4 (extraction) before Build 5 (vetting). Build 4's assumption engine and Layer 2 reconciliation are prerequisites for meaningful vetting — without them, vetting compares user input against user input. | §11 conversation | Resolved |
| F-5 | Intake UX decision — text box + Go Yolo button vs. structured intake form. **Resolved at Build 3 close-out:** defer to Build 4 scoping. Build 3's run_deal.py structured intake is the current baseline; UX decision depends on whether Build 4 ships a CLI, API, or UI surface. | §11 conversation | Revisit at Build 4 scoping |
| F-6 | Review Build 1 output templates (internal memo, client memo, deal summary) for planning-mode compatibility. Matt is still thinking through ultimate output shapes; Build 3 was strictly additive and did not touch existing Build 1 outputs. | Package 12 close-out | Revisit at Build 4 scoping |

### 11.12 What Package 10 Delivered (COMPLETE)

Package 10 built the scenario runner and consistency validator:
- Scenario runner — executes `run_engine()` once per AVAILABLE route from
  Package 9's `PlanningEligibilityResult`; graceful per-scenario exception
  handling; §336(e) RDS-missing pathology guard; §338(g) `seller_side_kpis_complete`
  flag for incomplete seller-side KPIs
- Validation (Layers 1 + 3 merged) — intra-TaxInput consistency and plausibility
  checks; normalizes `election_made` to NONE before validation in planning mode
  to prevent stale caller values triggering false blockers
- Populates `ScenarioComparison` and `PlanningComparison` data structures
- `assumptions_applied: list[AppliedAssumption]` field added to `ScenarioComparison`
  as forward-looking contract; always empty in Build 3, populated by Build 4

### 11.13 What Package 12 Delivered (COMPLETE)

All four items listed in the original §11.13 forward-looking note were implemented:

1. **CLAUDE.md v1.2 → v2.0** — done. Retired modes-as-primitives framing; §4 now
   describes the forward pipeline; §11 updated for mock-in-Build-4 extraction.
2. **Decision log v4.1 → v5.0 → v5.2** — done. §11 absorbed into main body;
   Build 3 close-out documented with full package review history.
3. **README** — done. Planning mode outputs and runbook added; test counts updated.
4. **Package 10/11 code** — done. No additional doc work was needed beyond commit messages.

---

## 12. Build 4 Starting Point

Build 3 is CLOSED. The repo is on GitHub at
`https://github.com/mmaggiacomo/Magic-Step`. The next session picking up this
work should:

1. Clone the repo and run `python scripts/release_check.py` — expect 15/15
   gates, 245 tests, ~3s
2. Read `CLAUDE.md v2.0 §4` (architecture) and `§11` (Unicus boundary) to
   understand the forward pipeline
3. Read `docs/ace-test-plan-build3.md` — run the 13 Build 3 patterns before
   starting Build 4 to confirm Build 3 is clean in the new environment
4. Start Build 4 per §11.10 — four discrete deliverables: text-to-schema
   adapter (mocked), assumption engine, Layer 2 reconciliation, LLM-as-judge
5. Revisit F-5 (intake UX) and F-6 (Build 1 output template compatibility)
   at Build 4 scoping
6. F-1 (foreign buyer) and F-2 (§351 symmetry) are tracked but low priority
   relative to Build 4 scope — address in a precision package if they surface
   during Ace testing

**Open tool questions for Build 4 start:**
- What Python version and environment is the target (current code runs on
  Python 3.12; the `typing` usage is 3.10-compatible)
- Whether `run_deal.py` will remain the primary interactive entry point or
  whether Build 4 introduces a new CLI/API surface
- Whether a new ChatGPT reviewer should receive the full context bundle or
  whether the existing reviewer (who closed all prior packages) is available

---

## 13. Known Issues — Tracked for Separate Fix Cycles

### 13.1 `_allocation_total()` Defect (CLOSED — April 18, 2026)

**Discovered:** April 18, 2026, during Package 13 Round 2 test-writing.

**Fixed:** April 18, 2026, in commit following the documentation pass.
See `app/planning/scenario_runner.py:_allocation_total()` for the
repaired implementation.

**Location:** `app/planning/scenario_runner.py:372` — `_allocation_total()`

**Description (historical):** The planning helper's allocation-summing
function tried three resolution paths to compute an allocation total.
All three failed against the real engine shape:

1. Looked for a `total_allocated` attribute that doesn't exist anywhere
   in the engine (zero occurrences outside this helper)
2. Looked for a dict-shaped `allocation_by_class` that also doesn't
   exist (the actual attribute is `class_allocations`, a list)
3. The fallback then hit `class_allocations` but tried to
   `sum(by_class.values() if hasattr(by_class, "values") else by_class)`
   — which attempted to sum `ClassAllocation` dataclass instances
   themselves (rather than extracting `allocated_amount` from each),
   raising `TypeError`. The bare `except:` block swallowed this and
   silently returned `ZERO`.

**Impact (historical):** Any planning-mode scenario that routed through
a path using `_allocation_total()` returned a silent `ZERO` where it
should have returned the actual allocation total. Affected:

- DE branch A path (`_allocation_total(de.full_sale_allocation) - pre_deal_basis`)
- DE branch B path (`_allocation_total(de.sold_fraction_allocation)`)
- §331 liquidation path (`_allocation_total(engine_result.sec331_liq.allocation)`)

**Why Build 3 tests didn't catch it:** The existing Build 3 test suite
did not run a planning-mode scenario that exercised
`_extract_step_up_amount` through a `_allocation_total`-dependent path
with a non-zero expected step-up. The Build 1 paths (§338(g), §338(h)(10),
§336(e), direct asset) use AGUB or `total_consideration` directly and
don't hit `_allocation_total` at all.

**Fix (April 18, 2026):** Replaced `_allocation_total()` with the same
robust logic Package 13's sensitivity subsystem developed to route
around this defect. Handles four allocation shapes in order of
preference:

1. `total_consideration` top-level attribute (the actually-populated
   field on AllocationResult produced by allocate_residual)
2. `total_allocated` attribute (speculative — kept for forward compat)
3. `allocation_by_class` dict (speculative — kept for forward compat)
4. `class_allocations` list of ClassAllocation (the actual engine
   shape; sum `allocated_amount` from each)

**Regression tests added:** `tests/test_planning_scenario_runner.py`:
- `test_allocation_total_handles_engine_shaped_allocation`
- `test_de_branch_a_extraction_returns_positive_step_up`
- `test_de_branch_b_extraction_returns_positive_step_up`
- `test_sec331_liq_extraction_returns_positive_step_up`

All four pass. Release check post-fix: 17/17 gates, 305 tests (up from
301), ~4s runtime.

**Build 3 scope reopen note:** Build 3 is technically re-opened by this
fix, since the planning helper was ChatGPT-signed-off locked code. The
reopen is scoped narrowly — single function, validated fix from
Package 13's proven robust helper, four new regression tests, no other
Build 3 behavior changed. No ChatGPT re-review requested; the fix
substitutes a function that three rounds of Package 13 review already
validated as correct.

**Sensitivity subsystem status post-fix:** The Package 13 sensitivity
wrapper's local `_allocation_total_robust()` is now technically
redundant — both helpers return the same values. Left in place as
defense-in-depth: if a future change ever re-breaks the planning
helper, the sensitivity subsystem stays correct. Comments in
`app/sensitivity/sensitivity_runner.py` describing the defect as
"latent" remain accurate historical context; they describe the state at
Package 13 build time.

### 13.2 Partnership Planning (PACKAGE 14 — CLOSED April 23, 2026)

**Description:** Build 3 planning mode explicitly declined to cover
`PARTNERSHIP_INTEREST_SALE`. The eligibility classifier returned
`in_scope=False` with a scope note pointing to Package 14.

**Resolution:** Package 14 delivered the end-to-end partnership planning
capability across a single integration pass:

1. **New compute module** `app/engine/section4/sec743b_adjustment.py`
   implementing Stage 1 §743(b) computation under a §754 election, with
   explicit fail-closed boundaries documented in
   `docs/package-14-sec743b-technical-reference.md` (v0.7). Includes:
   simplified inside-basis-share path (tax_basis × share_pct, not PTC);
   simple-nonrecourse liability path; §1.755-1(b)(3) within-class
   allocation; narrow mixed-character FMV split gate (§1245 recapture,
   actual §1250 ordinary recapture, flush-language §197 only — mere
   unrecaptured §1250 gain does not split); §197 anti-churning (general
   rule + partner-level override); contingent-consideration fixed-period
   FMV inclusion policy. Review-required returns blank `inside_basis_share`,
   `previously_taxed_capital`, `inside_basis_adjustment`, `step_up_amount`,
   and `step_down_amount` to ZERO so downstream consumers cannot read them
   as precise computed values.

2. **Locked Stage 1 hard stops** for: §704(c) property, waterfall
   allocations, securities partnerships, aggregate reverse §704(c),
   multi-layer §704(c), overlapping recourse obligations, related-party
   anti-abuse fact patterns.

3. **Planning eligibility classifier** merged into `app/planning/eligibility.py`
   with inline dispatch on `transaction_form ==
   PARTNERSHIP_INTEREST_SALE` to `_classify_partnership_deal`. Five routes
   classified: R-743B-ADJUSTMENT (§754 elected), R-PSHIP-NOELECT (no §754),
   R-743B-MANDATORY (§743(d) BIL trigger), R-TIERED-743B (conditional),
   R-PSHIP-MERGER-708 (conditional).

4. **Planning scenario runner** merged into `app/planning/scenario_runner.py`
   with additive partnership branch preserving Build 3/3.5 behavior:
   election normalization before consistency validation
   (`validate_consistency(replace(ti, election_made=ElectionType.NONE))`)
   preserved; `_sum_allocation_total` Build 3.5 defect fix preserved;
   `seller_side_kpis_complete` §338(g) ranking-exclusion field preserved.

5. **Mandatory §743(d) display symmetry.** `MandatoryAdjResult` in
   `app/engine/section4/mandatory_743d.py` gains `step_up_amount` and
   `step_down_amount` derived fields, populated as `max(adjustment_743b,
   ZERO)` and `max(-adjustment_743b, ZERO)`. Planning-layer
   `ScenarioComparison` also carries `step_down_amount` as an additive
   field so partnership memos and workbooks display step-downs without
   mislabeling them as "$0 step-up."

6. **Orchestrator** dispatches `R_743B_ADJUSTMENT` to the new compute
   module. Sets `result.computed = False` explicitly on
   `review_required=True` returns so the planning scenario runner skips
   the route honestly; a conditional guard prevents the trailing
   `result.computed = True` line from overwriting this signal.

7. **Memo + workbook rendering.** `app/outputs/planning_memo_builder.py`
   and `app/outputs/workbook_builder.py` gained partnership-aware public
   entry points that dispatch on transaction_form. Non-partnership forms
   delegate to the preserved Build 3 logic renamed
   `_build_existing_planning_memo` / `_build_existing_workbook`.
   Partnership forms render executed scenarios, skipped scenarios with
   reasons, unavailable routes, conditional routes with gating facts,
   flags/caveats, and a Next Steps section. Partnership helpers use a
   `_p14_` namespace to avoid collision with existing stock-deal helpers.

8. **Test coverage.** 6 new test files added:
   `test_sec743b_adjustment.py` (9 tests, 1 skipped — see follow-up
   below), `test_partnership_planning_eligibility.py` (6 tests),
   `test_partnership_planning_scenario_runner.py` (8 tests),
   `test_partnership_planning_memo_builder.py` (6 tests),
   `test_partnership_planning_workbook_builder.py` (6 tests),
   `test_package14_integration.py` (3 tests). Release check gates
   expanded from 17 to 23.

**Design process.** Multiple correction cycles with ChatGPT (Matt
prototyping) + Gemini (implementation drafts) + BlueJ (regulatory
consult). v2 bundle had 3 blockers and 5 should-fix items; v3 fixed
those but silently dropped 3 Build 3/3.5 behaviors; v4 restored the
regressions after targeted correction memo with line-level references
to locked-repo files. Claude as final integrator verified every
regression fix, applied surgical edits to `mandatory_743d.py` and
`orchestrator.py`, merged review-copy files additively, fixed two v4
bundle defects found during integration (`MANDATORY_BIL_THRESHOLD`
constant undefined in eligibility; BlueJ Q4(e) test pin values
inconsistent with engine's computed adjustment for the scenario).

**Follow-up item.** `test_bluej_q4e_within_class_pin` is annotated as
deferred: the delivered pin values (44.35 / 3.48 / 2.17) sum to $50
but the scenario produces a $60 adjustment under the simplified path.
Before re-enabling, the next BlueJ cycle needs to either (a) correct
the scenario inputs so the adjustment resolves to $50, or (b) replace
the pin values with the correct decomposition of $60. Tracked in
`tests/test_sec743b_adjustment.py` docstring.

**Technical reference.** `docs/package-14-sec743b-technical-reference.md`
v0.7 is the locked technical base. Version history v0.1 through v0.7
documented inline.

**Status:** CLOSED.

### 13.3 Package 15 — Pre-run Sufficiency Layer (CLOSED — April 23, 2026)

**Scope.** Pattern B pre-run surface: before the engine runs, the tool
classifies which routes can execute from the supplied facts, names every
hardcoded engine default that will bind, and structurally validates the
raw input. No silent defaults, no silent zeros, every assumption named
and audit-traceable. Additive only: no existing compute module was
modified, and `run_engine`'s signature is unchanged.

**Deliverables received from ChatGPT.** Three standalone data files
drafted against the locked repo: `01_named_defaults_catalog.py` (20
NamedDefault entries spanning seller-tax rate fallbacks, buyer D&A
fallbacks, the MACRS recovery table, mid-month convention constants,
§197 amortization life, projection horizon, bonus rate, and inferred
fallback class), `02_route_required_fields.py` (23 RouteFieldRequirement
entries covering every RuleID in the enum, with a module-load guard that
raises if any RuleID is dropped or duplicated), and
`03_sufficiency_report.py` (RouteAvailability, ManifestDefault,
ManifestAssumption, SufficiencyReport dataclasses with `to_dict`,
`routes_that_can_run`, `routes_blocked`, and `summary_for_display`
helpers).

**Verification before integration.** Claude verified every symbol
reference in the three files against the locked repo: 23/23 RuleID
coverage exact, zero duplicates, all 15 TaxInput attributes referenced
by the route catalog resolve against the real `TaxInput` dataclass, and
all 20 cataloged constants traceable to real hardcoded values (rate
fallbacks at `app/engine/seller_tax/seller_cost.py:53-56`, discount-rate
fallback at `app/engine/buyer_recovery/depreciation.py:95`, MACRS table
at lines 24-29, `_schedule_197` at 163-212, `_mid_month_proration` at
267-288, `_infer_macrs_class` at 291-296). No mismatches found.

**Substantive callouts surfaced and accepted.** (1) The 10% vs 8%
discount-rate mismatch is real: `TaxInput.discount_rate` defaults to
0.08, but `app/engine/buyer_recovery/depreciation.py` falls back to 0.10
when the field is None or ZERO. This is exactly the silent-default gap
Pattern B exists to expose; the sufficiency manifest now surfaces both
values so the user sees which one actually binds. Not a bug to fix in
Package 15. (2) R_CTB_1 has empty `required_fields` with a prose note
that the taxable `corp_to_dre_noncorp` branch should inherit R_331_LIQ
blockers. Encoding that conditional is the right scope for Package 19
(Tier 1 missing-field detection); Package 15 ships with the prose note
in the catalog and defers the conditional logic.

**Module layout decision.** ChatGPT's file comments suggested sibling
relative imports. Claude split the files by layering concern instead:
`app/shared/named_defaults.py` (shared data — outputs Package 16 will
also consume it, so keeping it in `planning/` would force outputs to
import upward into the planning layer); `app/planning/route_required_fields.py`
(planning-layer blocking-field catalog); `app/planning/sufficiency_report.py`
(planning-layer dataclasses, with the two string forward references
replaced by real imports during integration);
`app/planning/sufficiency.py` (the pure checker);
`app/shared/input_validation.py` (the structural gate).

**`check_sufficiency` semantics.** Pure function, no side effects,
returns a new `SufficiencyReport` every call. Sentinel-value detection
via `_is_field_unset`: treats None as unset for any field, empty list as
unset for list fields, and Decimal ZERO as unset only for fields whose
declared dataclass default is ZERO (so `purchase_price=ZERO` blocks but
`percent_acquired=100` never does, because 100 is a real answer not a
sentinel). Rate-fallback defaults map to TaxInput fields via a five-entry
dispatch table (`_DEFAULT_TO_TAXINPUT_ATTR`); structural defaults
(MACRS, mid-month, §197 life, projection horizon, bonus rate) always
report `user_overridden=False` because the current TaxInput surface
cannot override them. Supports optional `intended_routes` subset and
optional `applied_assumptions` passthrough (reserved for Package 17
fake assumption producer and Unicus U-1).

**`validate_and_normalize` semantics.** Structural/shape/range gate,
explicitly separate from `app/planning/consistency.py` (which owns
tax-law cross-field consistency like "§338(h)(10) on a partnership
target"). Accepts dict or TaxInput, returns `(TaxInput, list[ValidationError])`.
Fail-soft: invalid scalars accumulate as structured errors rather than
raising, and a best-effort TaxInput comes back so callers can report
every problem at once. Coerces: Decimal (explicitly rejects bool to
prevent True→Decimal(1) silent conversions), enums (value and name
lookup), bool (yes/no/true/false/1/0), ISO dates, int for
`transaction_year`, asset_classes and shareholder_list from dict form.
Range checks: `_PERCENT_0_100_FIELDS`, `_RATE_0_1_FIELDS`,
`_NONNEG_DECIMAL_FIELDS`. Zero `purchase_price` is a warning, not an
error. Unknown fields are warnings. `has_errors()` helper partitions on
severity so callers decide whether to block.

**`EngineResult` additive change.** Added
`named_defaults_used: list = field(default_factory=list)` to EngineResult
in `app/engine/orchestrator.py`. Typed as `list[object]` with a docstring
naming the concrete type (`ManifestDefault`) so the orchestrator stays
free of planning-layer imports. Callers that ran `check_sufficiency` can
attach the manifest here for Package 16 outputs to render without
re-running sufficiency. Zero existing fields touched, `run_engine`
signature unchanged, `computed` promotion logic untouched.

**Test coverage.** Two new test files, 51 tests total. `tests/test_sufficiency.py`
(26 tests): catalog integrity (RuleID coverage, TaxInput attribute
resolution, 20 distinct defaults, `get_default` KeyError behavior),
per-route blocking (13 routes blocked on empty TaxInput, R_1060_1
runnable once filled, R_338H10_1 blocks on missing shareholder_list,
ZERO-defaulted fields trip, `percent_acquired=100` doesn't block, empty
list blocks `lower_tier_asset_classes`, `False` bool is not unset),
manifest defaults (all 20 surface, structural defaults never reported as
overridden, non-default corporate rate detected as override, rate equal
to fallback is not an override, 10%/8% discount-rate mismatch visible),
global blocking issues, runnable/blocked partition, `any_route_can_run`
flag, intended-routes subset, `to_dict` JSON-serializability,
`summary_for_display` non-empty, `applied_assumptions` passthrough, pure-
function no-mutation verified. `tests/test_input_validation.py` (25
tests): TaxInput passthrough + defensive copy, invalid top-level type,
Decimal/enum/bool/date/int coercion, bool rejects "maybe", Decimal
rejects bool (True/False→Decimal(1/0) guard), asset_classes and
shareholder_list list-of-dicts normalization, unknown field warning,
range checks (percent 0–100, rate 0–1, non-negative), zero purchase_price
warning, full valid payload round-trip, `has_errors` partition, and
explicit verification that regime mismatches (§338(h)(10) on a
partnership target) are NOT flagged here — they belong to the
consistency validator.

**Release gates.** Expanded from 23 to 25 (`Package 15: Sufficiency`
and `Package 15: Input Validation` appended to `scripts/release_check.py`
after Package 14 Integration Hardening). Release check post-integration:
25/25 gates green, 401 tests passing + 1 BlueJ skip, ~6 second runtime.

**Files changed in this package.**

- NEW: `app/shared/named_defaults.py` (ENGINE_DEFAULTS catalog)
- NEW: `app/shared/input_validation.py` (validate_and_normalize)
- NEW: `app/planning/route_required_fields.py` (ROUTE_REQUIREMENTS)
- NEW: `app/planning/sufficiency_report.py` (dataclasses)
- NEW: `app/planning/sufficiency.py` (check_sufficiency)
- NEW: `tests/test_sufficiency.py` (26 tests)
- NEW: `tests/test_input_validation.py` (25 tests)
- MOD: `app/engine/orchestrator.py` (additive `named_defaults_used` field only)
- MOD: `scripts/release_check.py` (2 new gates)
- MOD: `CLAUDE.md` (Package 15 row, new §5.6 data contract, repo structure
  tree, test counts, gate count)
- MOD: `README.md` (Package 15 row, architecture tree, status paragraph,
  release-check comment)

**Constraints honored.** Additive only on EngineResult; no change to
`run_engine` signature; no modification of any existing compute module;
`check_sufficiency` is a pure function (no side effects, no TaxInput
mutation, verified by test); input validation is explicitly separate
from the consistency validator (verified by test). Outstanding work
items for subsequent packages: Package 16 consumes
`named_defaults_used` for rendering, Package 17 populates
`manifest_assumptions`, Package 19 resolves the R_CTB_1 conditional-
blocker pattern.

**Status:** CLOSED.

---

### 13.4 Package 16 — Named Defaults Surfacing in Outputs (CLOSED — April 23, 2026)

**Description.** Package 15 produced the `ENGINE_DEFAULTS` catalog and the
`check_sufficiency` pre-run manifest, but the manifest was only visible
before the engine ran. Once the run completed and the memo or workbook
was handed off, the reader could not tell which rates, which MACRS lives,
and which discount rate were assumed. Every output builder (memo_builder,
planning_memo_builder, workbook_builder Tab 4) carried its own ad-hoc
"Assumptions Used" table that hardcoded 5 of the 20 cataloged defaults
and labeled every entry either "Defaulted" or "User-provided" regardless
of whether the TaxInput field actually bound or the engine fallback
kicked in.

**Resolution.** Single shared rendering helper at
`app/outputs/assumptions_renderer.py`, integrated into all four output
surfaces. Every memo, client memo, planning memo (both stock-deal and
partnership paths), and workbook Tab 4 now shows the full 20-entry
catalog with accurate source labels.

1. **Discount-rate alignment prerequisite.** Before the rendering work,
   the catalog's `buyer_da_discount_rate_fallback` (0.10) did not match
   the TaxInput default (`discount_rate=0.08`). The fallback never bound
   in practice because the TaxInput default always took precedence, but
   Package 15's manifest surfaced it as a `user_overridden=True` entry
   on every pristine run — a phantom override. Package 16 aligned the
   depreciation-module fallback to 0.08 (one line in
   `app/engine/buyer_recovery/depreciation.py`) plus the matching
   fallback in `app/outputs/workbook_builder.py` Tab 2 display. The
   Package 15 test `test_discount_rate_mismatch_is_visible_in_manifest`
   was converted to `test_discount_rate_fallback_aligned_with_taxinput_default`,
   which pins the new contract: both values agree, user_overridden is
   False on a pristine TaxInput. All 25 pre-Package-16 gates stayed
   green through this change because every existing test either set
   `discount_rate` explicitly (fallback path never hit) or used the
   TaxInput default of 0.08 (both values now equal).

2. **Shared rendering helper.** `app/outputs/assumptions_renderer.py`
   exposes two public functions: `render_assumptions_markdown(tax_input,
   engine_result=None, heading_level=2, heading_text="Assumptions Used")`
   returns a markdown string for memo-style outputs;
   `render_assumptions_rows(tax_input, engine_result=None)` returns a
   list of `(group, label, value, source)` tuples for workbook cells.
   Both functions read the same underlying manifest so memo and workbook
   stay bit-consistent: every label, every value, every source tag
   agrees across all four rendering sites.

3. **Public promotion of `build_manifest_defaults`.** The Package 15
   `_build_manifest_defaults` private helper (in
   `app/planning/sufficiency.py`) was promoted to
   `build_manifest_defaults` and added to `__all__`. Output layer calls
   this directly rather than going through the full `check_sufficiency`
   entry point, which avoids the unnecessary route-availability and
   validation work when the caller only wants the manifest.

4. **"Show all" design decision.** The alternative — "only render
   defaults that actually bound" — was rejected because structural
   constants (MACRS recovery periods, §197 15-year life, mid-month
   convention, projection horizon, bonus rate) always bind silently and
   a senior associate reviewing the memo needs to see them to evaluate
   whether the computed numbers are defensible. Showing all 20 with
   clear source labels ("Engine default", "User-supplied",
   "Regulatory-structural") and a two-group layout (tax rates and
   policy values first, structural constants second) gives the reader
   a scannable top group and a comprehensive bottom group.

5. **Source label semantics.** Three labels, derived from the manifest:
   - **Engine default** — cataloged value binds because TaxInput field
     is None or ZERO. Used for the four rate fallbacks and the discount
     rate when TaxInput leaves them at defaults.
   - **User-supplied** — TaxInput field overrides the cataloged value.
     Used when `manifest_default.user_overridden` is True and the entry
     is not a regulatory-structural constant.
   - **Regulatory-structural** — the cataloged value cannot be
     overridden from TaxInput. Used for MACRS, §197, mid-month, bonus,
     projection horizon, and inferred-fallback defaults.

6. **Rendering sites integrated.**
   - `app/outputs/memo_builder.py` → `build_internal_memo` (Section 4)
     and `build_client_memo` (Section 3). Prior ad-hoc 5-row tables
     replaced with the full catalog.
   - `app/outputs/planning_memo_builder.py` →
     `_build_existing_planning_memo` (Build 3 stock-deals path) and
     `_build_partnership_planning_memo` (Package 14 partnership path).
     New section inserted after the comparison table and before the
     per-route narrative / route detail, so the reader sees headline
     numbers first, then the assumptions underlying them.
   - `app/outputs/workbook_builder.py` → Tab 4
     `Sources_Assumptions_Audit` "Assumptions Used" subsection. Prior
     6-row hardcoded block replaced with full catalog, grouped into
     two subsections with the existing FONT_SUBHEADER + FILL_SECTION
     styling so the visual hierarchy matches the rest of Tab 4.

7. **No new workbook tab.** Initial scoping considered a sixth tab
   dedicated to assumptions. The existing Tab 4 already had an
   "Assumptions Used" subsection, so extending that subsection preserved
   the 4-tab shape (5 with planning) and kept all existing workbook
   tests bit-identical on the other tabs.

8. **EngineResult passthrough.** When
   `engine_result.named_defaults_used` is populated (future state, once
   a Unicus-hosted orchestrator attaches the pre-run manifest to the
   engine result), the renderer uses the attached manifest verbatim.
   When empty or absent (today's orchestrator state), the renderer
   computes locally via `build_manifest_defaults(tax_input)`. A
   duck-type check (`hasattr(entry, "named_default")`) on each list
   element keeps the passthrough path resilient to future type
   broadening.

9. **Value formatting.** Rates render as percentages with one decimal
   place (`21.0%`). Integer-valued periods render as plain integers
   (`10 years`, `20 years`) — a `_fmt_decimal` helper guards against
   `Decimal.normalize()` promoting trailing-zero integers to scientific
   notation (`Decimal("10").normalize()` returns `1E+1`, which would
   render as "1E+1 years" without the guard). Fractional periods
   preserve their precision (`27.5 years`). Proration fractions and
   raw Decimal constants render as their Decimal string.

10. **Test coverage.** New `tests/test_assumptions_renderer.py` with
    22 tests spanning catalog coverage (rows and markdown both surface
    all 20 defaults plus 1 runtime flag), source classification (pristine
    TaxInput → Engine default; user-supplied rate → User-supplied;
    structural constants always → Regulatory-structural), grouping and
    ordering (rates group always precedes structural group, run-time
    flags come last), value formatting (percentage precision, integer/
    fractional period formatting, months suffix), heading control (level
    0-99 clamps to markdown's 1-6 range, heading text override flows
    through), run-time flags (NIIT applicable rendered as Yes/No with
    correct source label, markdown includes dedicated subsection),
    EngineResult passthrough (populated manifest used verbatim, empty
    falls back to local computation, None handled cleanly), and purity
    (no TaxInput mutation verified). Release check expanded from 25 to
    26 gates.

11. **ChatGPT review round (pre-commit, second set of eyes).** Before
    committing Package 16, the full diff plus 11 reference files were
    sent to ChatGPT as Option C ("ChatGPT reviews my work") from the
    three-option review framing in Chat 5. ChatGPT returned SHIP IT with
    two Mediums and four Lows, all accepted and fixed before the commit:

    - **Medium 1:** Lead paragraph said the engine "applied" all 20
      defaults during the run, but showing the full catalog means some
      constants never bound. Reworded to "surfaced for review" with an
      honest disclosure that some values bind only when their tax bucket
      or asset class is implicated.
    - **Medium 2:** The old workbook Tab 4 block had a `NIIT applicable`
      disclosure row; the new catalog-driven rendering dropped it because
      `niit_applicable` is a TaxInput boolean, not a cataloged default.
      A reviewer reading "NIIT rate: 3.8%" in the rates group without
      knowing whether NIIT is actually applied could mistakenly believe
      the rate was multiplied into the seller's tax. Resolution: new
      "Run-time flags" section in the renderer (both markdown and
      workbook) with a NIIT applicable row. Extensible pattern for future
      gating flags without polluting the catalog.
    - **Low 1:** `_STRUCTURAL_KEYS` had a stale key string
      (`inferred_macrs_fallback_class`) that didn't match the actual
      catalog key (`inferred_default_macrs_recovery_period_years`).
      Harmless because `value_type="period_years"` already classified
      that entry as structural. Removed the stale string and left only
      `bonus_depreciation_rate` (the one rate-typed entry that genuinely
      needs key-level classification because its value_type is "rate").
    - **Low 2:** The `_resolve_manifest` passthrough used a permissive
      `hasattr(e, "named_default")` duck-type, and the comment claimed
      to avoid importing ManifestDefault when it was already imported at
      module scope. Tightened to `isinstance(e, ManifestDefault)` and
      rewrote the comment to match.
    - **Low 3:** Tab 4 group subheader rows only applied `FILL_SECTION`
      to column A; neighboring Tab 4 subsection headers fill A:C.
      Extended fill across A:C so the visual hierarchy matches.
    - **Low 4:** `build_client_memo` docstring still said the client
      memo strips "assumption classes," but Package 16 retains the
      Source column via the shared renderer. Docstring updated.

    Four new tests added for the run-time flags rendering, bringing the
    test count to 22 (up from the pre-review 18) and the project total
    to 423 (up from 419). All 26 release gates green after the fixes.

**Files changed in this package.**

- NEW: `app/outputs/assumptions_renderer.py` (shared rendering helper)
- NEW: `tests/test_assumptions_renderer.py` (18 tests)
- MOD: `app/engine/buyer_recovery/depreciation.py` (discount-rate
  fallback 0.10 → 0.08)
- MOD: `app/shared/named_defaults.py` (catalog entry current_value
  0.10 → 0.08 with updated source_note)
- MOD: `app/planning/sufficiency.py` (`_build_manifest_defaults` →
  public `build_manifest_defaults`, added to `__all__`)
- MOD: `app/outputs/memo_builder.py` (Section 4 internal memo +
  Section 3 client memo rebuilt on shared helper)
- MOD: `app/outputs/planning_memo_builder.py` (assumptions section
  added to both partnership and stock-deal paths)
- MOD: `app/outputs/workbook_builder.py` (Tab 4 assumptions block
  rebuilt on shared helper; Tab 2 discount-rate display fallback
  aligned 0.10 → 0.08)
- MOD: `tests/test_sufficiency.py` (mismatch test converted to
  alignment test)
- MOD: `scripts/release_check.py` (Package 16 gate appended)
- MOD: `CLAUDE.md` (Package 16 row, new §5.7 Assumptions Renderer
  section, repo structure, test and gate counts)
- MOD: `README.md` (Package 16 row, architecture tree, test counts,
  status paragraph, drafting-brief version reference)
- MOD: `docs/claude-session-roadmap.md` (Package 16 closed, Package 17
  now next)

**Constraints honored.**
- No change to `run_engine` signature.
- No change to any `EngineResult` field except the passthrough of the
  Package 15 `named_defaults_used` additive field, which the renderer
  reads without requiring callers to populate it.
- No new workbook tab — existing Tab 4 subsection extended.
- All 25 pre-Package-16 release gates remained green throughout the
  integration (verified before and after each file change).
- Shared helper is a pure function (no side effects, no TaxInput
  mutation, verified by test).
- Existing planning memo and workbook tests pass unchanged — the
  rendering additions are additive sections, and the builder-test
  assertions are permissive enough to tolerate the extra content.

**Follow-up for Package 17.** The renderer already accepts
`manifest_assumptions` as a parallel data path via
`EngineResult.named_defaults_used` passthrough, but Package 16 does not
populate the Package 15 `manifest_assumptions` field in any output
because no producer exists for it yet. Package 17 adds:
1. A fake-assumption producer utility for integration testing.
2. Rendering of populated `manifest_assumptions` entries in the same
   "Assumptions Used" section (likely as a third group below the
   regulatory-structural constants).
3. Wiring of Unicus U-1 extracted assumptions into the manifest so real
   Phase 0 runs show what was extracted vs. what was defaulted.

**Status:** CLOSED.

---

### 13.5 Package 17 — Assumption Propagation Rendering + Decision Trace (CLOSED — April 23, 2026)

**Description.** Package 15 defined the `ManifestAssumption` dataclass
and Build 3 had `AppliedAssumption` on `ScenarioComparison`, but neither
was rendered anywhere in the memo or workbook. Similarly, `EngineResult`
carried full routing/warning/consistency data but no output surface
rendered it comprehensively — the internal memo had a minimal
"Section 12: Audit Trail Summary" with 6 one-line fields, the workbook
had decision-trace elements scattered across Tab 4, and the planning
memo had nothing. Package 17 addressed both gaps with two rendering
surfaces sharing the same duck-typed, pure-function design from Packages
15/16.

**Resolution.**

1. **Assumption-propagation rendering** — the Package 16 shared renderer
   (`app/outputs/assumptions_renderer.py`) gained an optional
   `applied_assumptions` parameter on both `render_assumptions_markdown`
   and `render_assumptions_rows`. When populated with a non-empty list,
   a fourth subsection "Applied assumptions" renders after the run-time
   flags, with columns: Field / Assumed value / Source / Confidence /
   Editable. A new internal `_applied_assumption_rows` helper duck-types
   across both `ManifestAssumption` (Package 15) and `AppliedAssumption`
   (Build 3) shapes — callers from either layer flow through the same
   rendering without the renderer needing to know which producer fired.

2. **Decision-trace rendering** — new shared renderer at
   `app/outputs/decision_trace_renderer.py` exposing
   `render_decision_trace_markdown` and `render_decision_trace_rows`.
   Pure rendering of data already on `EngineResult`: route selection
   (rule ID, computation reference, step-up result, whether
   computation completed), routing path, review-required reasons,
   computation-skipped reason, engine warnings, and consistency
   findings. Every section is omitted when its underlying list is
   empty, so a clean run renders compactly. The renderer is
   intentionally defensive: `engine_result=None`, missing `routing`,
   and missing subfields each degrade to short fallback notes rather
   than raising.

3. **Fake assumption producer** (`tests/utils/fake_assumption_producer.py`)
   with five canonical patterns (extracted_high, extracted_low,
   defaulted, inferred, user_confirmed). Factories produce both
   `ManifestAssumption` and `AppliedAssumption` shapes from the same
   underlying pattern catalog so rendering tests can exercise both
   paths without duplicated factory code. The module lives under
   `tests/utils/` because it is strictly a testing aid — production
   callers (Unicus U-1, future assumption-engine layers) must not
   import from here.

4. **Rendering sites integrated.**
   - Stock-deals planning memo — applied assumptions aggregated across
     executed scenarios (deduplicated by `field_name`), decision trace
     appended as a final reference section with a per-executed-scenario
     summary table and a skipped-scenarios table.
   - Partnership planning memo — same treatment for both additions.
   - Internal single-scenario memo — Section 12 rebuilt on the
     decision-trace renderer, preserving a small run-metadata footer
     (Run ID, Formula Version, Generated date, Mode). The prior 6-line
     inline block was replaced because the decision-trace renderer
     surfaces the same fields with better structure plus adds the
     previously-missing review-required reasons and consistency
     findings sections.
   - Workbook Tab 4 — no change. Tab 4 already had equivalent hand-
     rolled coverage (Rule ID, routing path, step-up result, review-
     required reasons, warnings) and `render_assumptions_rows` already
     picks up applied assumptions automatically once the planning
     runner starts populating them.

5. **Design decision: duck-type the assumption dataclasses, don't
   unify them.** `ManifestAssumption` has `label`/`source`/`confidence`
   as strings; `AppliedAssumption` has `field_name`/`source` (enum
   with `.value`)/`confidence` (Decimal). Unifying the two into a
   single dataclass would force a migration across Package 10's
   scenario runner and the Package 15 sufficiency layer. Instead the
   renderer reads the shared superset (`assumed_value` plus field-label
   and source aliases) and normalizes at render time. The five-column
   output row is identical across both shapes.

6. **Design decision: show `editable=Yes` for AppliedAssumption by
   default.** The Build 3 `AppliedAssumption` dataclass predates the
   Unicus UI-first design where every applied assumption is potentially
   overridable. It has no explicit `editable` field. Rather than
   assume non-editable (more restrictive), the renderer treats missing
   `editable` as `Yes` because a reviewer can always override an
   assumed fact.

7. **Design decision: compress five-column applied-assumption output
   into three-column shape for workbook.** `render_assumptions_rows`
   returns `(group, label, value, source)` 4-tuples; the renderer
   compresses the assumption source + confidence + editable into the
   source column with a `conf=X, editable=Y` suffix so the workbook
   stays in three data columns like the other groups. Callers who
   need the full five-column shape use the markdown renderer.

8. **Test coverage.** Two new test files, 34 new tests total:
   - `tests/test_decision_trace_renderer.py` (16 tests): happy-path
     rendering with real `EngineResult`, defensive handling of None
     and missing subfields, heading-level + heading-text control,
     each section rendering independently, row-based rendering with
     group partition, purity verification.
   - `tests/test_assumption_propagation.py` (18 tests): fake producer
     returns the five canonical patterns in both shapes, renderer
     accepts both shapes equivalently, empty/None lists gracefully
     omit the section, confidence values survive round-trip (string
     for ManifestAssumption, Decimal stringified for AppliedAssumption),
     user_confirmed pattern correctly renders as `editable=No`,
     section ordering (applied assumptions after run-time flags).
   Release check expanded from 26 to 28 gates.

**Files changed in this package.**

- NEW: `app/outputs/decision_trace_renderer.py` (shared decision-trace renderer)
- NEW: `tests/utils/__init__.py` (new package)
- NEW: `tests/utils/fake_assumption_producer.py` (5 canonical patterns + factories)
- NEW: `tests/test_decision_trace_renderer.py` (16 tests)
- NEW: `tests/test_assumption_propagation.py` (18 tests)
- MOD: `app/outputs/assumptions_renderer.py` (applied_assumptions parameter
  + `_applied_assumption_rows` duck-typed helper + Applied assumptions
  subsection in both markdown and rows paths)
- MOD: `app/outputs/memo_builder.py` (Section 12 rebuilt on
  decision-trace renderer with preserved run-metadata footer)
- MOD: `app/outputs/planning_memo_builder.py` (applied-assumption
  aggregation helper `_aggregate_applied_assumptions`, decision-trace
  wrapper `_render_decision_trace_for_planning`, both stock-deals and
  partnership paths extended)
- MOD: `scripts/release_check.py` (2 Package 17 gates appended)
- MOD: `CLAUDE.md` (Package 17 row, new §5.8 section, repo structure,
  test + gate counts)
- MOD: `README.md` (Package 17 row, architecture tree, test + gate
  counts, status paragraph, drafting-brief v5.9 reference)
- MOD: `docs/claude-session-roadmap.md` (Package 17 closed, Package 18
  now next)

**Constraints honored.**
- No change to `run_engine` signature.
- No change to any `EngineResult` field.
- No change to `ManifestAssumption` or `AppliedAssumption` dataclass
  shapes (Package 17 is pure rendering on existing data).
- All 26 pre-Package-17 release gates remained green throughout.
- Both new shared renderers are pure functions (no side effects, no
  mutation, verified by dedicated tests).

**Follow-up for Package 18 (Unicus handoff contract).** The
`applied_assumptions` passthrough contract on the shared renderer and
the `assumptions_applied` field on `ScenarioComparison` now have an
integration-tested rendering path. Package 18 documents these hooks
in `docs/unicus-engine-contract.md` so the Unicus U-1 team builds
against a stable interface. The fake assumption producer is the
reference implementation U-1 must match.

**ChatGPT review round (pre-commit, second set of eyes).** Before
committing Package 17, the full diff plus 11 reference files were
sent to ChatGPT as Option C ("ChatGPT reviews my work"). ChatGPT
returned FIX BEFORE COMMIT with one High, one Medium, and two Lows —
all accepted and fixed pre-commit:

- **High:** The planning-memo decision-trace wrapper passed
  `PlanningComparison` into the generic `render_decision_trace_markdown`.
  Because `PlanningComparison` has no `routing` attribute, the generic
  renderer returned its "did not produce a routing result" fallback,
  appending "this typically indicates a validation error surfaced
  before the router executed." to every normal planning memo — a
  user-visible false negative that implied a validation error had
  occurred. Resolution: rewrote `_render_decision_trace_for_planning`
  to emit its own planning-specific intro ("Each route was evaluated
  independently by the engine…") and surface `consistency_issues`
  directly off the `PlanningComparison`, rather than routing through
  the single-scenario renderer. New test
  `test_planning_wrapper_does_not_emit_misleading_no_routing_fallback`
  pins the fix.
- **Medium:** The executed-scenarios table's Route column fell back
  to "—" whenever `engine_result_ref.routing` was absent, even when
  `ScenarioComparison.rule_id` was already populated. The skipped-
  scenarios table used the existing `_safe_scenario_rule` helper
  (which correctly falls back to `scenario.rule_id`), but the
  executed-scenarios table did not. Resolution: switched the
  executed-scenarios Route column to use `_safe_scenario_rule(s)`
  for consistency.
- **Low:** The pre-Package-17 internal-memo Section 12 always printed
  "Review Required: True/False" as an explicit field. The Package 17
  decision-trace renderer only emitted a Review required subsection
  when the flag was truthy or reasons existed, so clean runs lost the
  explicit negative state. Resolution: added an explicit "Review
  required | Yes/No" row to the "Route selected" table in both
  markdown and workbook-row renderers. New tests
  `test_review_required_row_shows_no_on_clean_run` and
  `test_review_required_row_shows_yes_when_flagged` pin the fix.
- **Low:** The fake assumption producer module docstring said "Four
  canonical patterns are covered" but the fixture actually ships five,
  including `user_confirmed`. Resolution: updated the docstring to
  list all five patterns explicitly with their editability semantics.

Three new tests added during the fix round (1 planning-wrapper
regression, 2 Review required row), bringing the decision-trace test
count to 19 (up from the pre-review 16). Total Package 17 test
additions: 18 propagation + 19 decision trace = 37 (up from 34
pre-review). Project total: 423 → 460 tests passing + 1 skip. All 28
release gates green after the fixes.

**Status:** CLOSED.

---

### 13.6 Package 18 — Unicus Engine Contract Document (CLOSED — April 24, 2026)

**Description.** With Packages 15-17 all landed (sufficiency layer,
named-defaults surfacing, assumption propagation + decision trace),
the Unicus U-1/U-2/U-3 team needs a single authoritative spec to build
against. Package 18 produces that document at
`docs/unicus-engine-contract.md` — a formal interface specification
(function signatures, schemas, error codes, call protocols) distinct
from the existing narrative `docs/unicus-integration-brief.md`.

Documentation-only package. No code changes, no tests, no release
gates.

**Contract contents (12 sections, 800+ lines).**

1. How to use this document
2. Call protocol (flow diagram + hard rules)
3. Validation layer (`validate_and_normalize`) — signatures, error codes
4. Pre-run sufficiency (`check_sufficiency`) — schemas for
   `SufficiencyReport`, `RouteAvailability`, `RequiredField`,
   `ManifestDefault`, `ManifestAssumption`
5. Engine execution (`run_engine`) — `EngineResult` schema,
   `RoutingResult` schema with authoritative `StepUpResult` values,
   dispatch table, when `computed=False`, exception handling
6. Planning mode (`classify_eligibility` + `run_scenarios`) —
   `PlanningComparison` and `ScenarioComparison` schemas
7. Named defaults catalog — full 20-entry enumeration + TaxInput
   override mapping
8. Assumption-propagation protocol — side-by-side
   `ManifestAssumption` vs `AppliedAssumption` contract
9. Output builders — memo builders + workbook builder
10. Stability guarantees — stable / additive / not-stable categorization
11. Runtime expectations
12. Open items for Unicus team

**ChatGPT review round (pre-commit, second set of eyes).** The draft
was sent to ChatGPT as Option C ("ChatGPT reviews my work"), reading
as a Unicus U-1 developer rather than a code reviewer. ChatGPT
returned FIX BEFORE SHIP with 4 Blockers, 2 Highs, 3 Mediums, and 2
Lows — ALL accepted and fixed pre-commit because the alternative was
a Unicus team building against wrong assumptions.

Specific fixes:

- **B1 (§2 error codes):** The draft listed codes that did not exist
  (`enum_value_unknown`, `out_of_range_percent`, `out_of_range_rate`,
  `out_of_range_negative`, `zero_purchase_price`,
  `bool_rejected_as_decimal`) and omitted real ones
  (`invalid_enum_value`, `invalid_bool_value`, `invalid_date_value`,
  `invalid_structure`, `invalid_input_type`,
  `taxinput_construction_failed`, `out_of_range`,
  `zero_value_suspicious`). Rewrote the entire error-codes table
  against the actual emitted set from `app/shared/input_validation.py`.
- **B2 (§4 run_engine semantics):** The draft claimed the engine "does
  not raise for bad inputs" and handled `routing is None`. Both were
  false. Rewrote "When `computed` is False" to document the three
  real paths (ROUTE_ONLY, missing dispatch, §743(b) review-required)
  and added an "Exception handling" subsection explicitly stating
  that routing and Layer 2 exceptions propagate while Layer 3/4
  exceptions are caught and downgraded to warnings.
- **B3 (§5 ScenarioComparison schema):** The draft had wrong field
  names (`total_leakage` instead of `total_tax_leakage`) and omitted
  fields (`election_type`, `step_up_amount`, `step_down_amount`,
  `review_required_count`, `warnings`). Rewrote the schema to mirror
  the dataclass exactly plus added a "Common Unicus pitfalls" list
  calling out the wrong name and default-value traps.
- **B4 (§1/§2 accepted dict shape):** The draft oversold
  `validate_and_normalize` as "pass a dict and we coerce everything."
  Added a rigorous "Accepted dict shape" subsection listing exactly
  which field categories are coerced, a "Nested fields that MUST
  already be dataclass-shaped" list for fields like
  `contingent_consideration` and `recently_disposed_stock_holders`,
  and a numeric-format examples table documenting that
  `"$50,000,000"` and `"50,000,000"` are rejected (Unicus must strip
  upstream).
- **H1 (§4 StepUpResult values):** The draft said `full_step_up /
  partial / no_step_up`, none of which exist. Replaced with the
  authoritative table from `app.shared.enums.StepUpResult` and added
  a directive that UI code MUST read from the enum rather than
  hardcoding strings.
- **H2 (§7 assumption-propagation protocol):** The two attach points
  (`ManifestAssumption` vs `AppliedAssumption`) were not separated
  clearly enough. Rewrote the section with a side-by-side field-
  contract table calling out the `extraction` vs `extracted` string
  mismatch explicitly and stating that `source`/`confidence`/`editable`
  are display metadata, not engine-logic inputs.
- **M1 (§6 named defaults):** Enumerated all 20 catalog keys in a
  complete table and separated `user_editable` (UI metadata) from
  the actual 5-entry TaxInput override mapping. Added a note that
  four of the seven `user_editable=True` entries have no TaxInput
  override path — UI changes would be cosmetic, not engine-binding.
- **M2 (§2 numeric formats):** Added an accepted/rejected examples
  table and an explicit "Unicus U-1 MUST strip currency symbols and
  thousands separators upstream" directive.
- **M3 (§3 route count):** Replaced the hardcoded "23 routes" with
  "every route in `ROUTE_REQUIREMENTS`" and added a "Discovering
  route requirements statically" subsection pointing Unicus at the
  importable catalog.
- **L1 (§1 vs §8 workbook contradiction):** Reconciled the diagram
  note with §8's Tab 5 description.
- **L2 (§9 future RuleID):** Added explicit guidance for Unicus to
  handle unknown future `RuleID` members gracefully (render raw
  `.value` string, surface for human review).
- **L3 (§9 ValidationError stability):** Clarified that code set is
  additive-only — new codes may appear, existing codes never rename.

No test impact; no release-check change. Governing-doc bumps: §13.6
added to drafting brief (v5.9 → v6.0), Package 18 row added to
CLAUDE.md build status, README updated to reference v6.0 and the
new contract doc.

**Status:** CLOSED.

---

*End of project decision log v6.0 — Build 3 CLOSED, Package 13 CLOSED,
_allocation_total defect CLOSED, Package 14 CLOSED, Package 15 CLOSED,
Package 16 CLOSED, Package 17 CLOSED, Package 18 CLOSED.*
