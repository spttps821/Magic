# Magic-Step — Claude Session Roadmap

**Last updated:** April 24, 2026 (end of Package 18 integration session)
**Repo:** github.com/mmaggiacomo/Magic-Step
**Current HEAD:** Package 18 / Unicus engine contract document — full integration
**Release gates:** 28/28 green
**Test count:** 460 passing + 1 skip (BlueJ Q4(e) deferred)

---

## How to orient in a new session

Before doing anything else in a new session:

1. Pull the repo and confirm HEAD matches the commit above
2. Run `python scripts/release_check.py` — confirm 28/28 green
3. Read `CLAUDE.md` for the current engine behavior contract
4. Read `claude-md-drafting-brief.md` for the full decision log (why every
   major decision was made)
5. Read this file for what comes next and why

The session transcripts at `/mnt/transcripts/` contain detailed integration
history if you need to understand a specific prior decision. The journal at
`/mnt/transcripts/journal.txt` is the index.

---

## What the tool is

A deterministic M&A tax step-up computation engine. Takes a `TaxInput`
dataclass → routes to one of twelve computation paths → produces five
outputs (interactive CLI, memo, workbook, planning comparison, sensitivity
report). Used by Deloitte tax practitioners for Phase 0 directional guidance
on M&A deal structures.

**Architecture invariant:** One forward pipeline, multiple entry points.
All modes (single-scenario, planning comparison, sensitivity) use the same
engine. A given route computed in any mode produces bit-identical numbers.
This must be preserved across all future packages.

**Deployment target:** Deloitte's internal Unicus platform. The engine is
the computation and output layer. Unicus provides document extraction
(TaxInput assembly from CIMs, LOIs, SPAs), UI, session management, and
output delivery. The integration surface is being spec'd as part of Package 15+.

---

## Completed builds (do not re-open)

| Build | What it is | Status |
|---|---|---|
| Build 1 | Core engine + 5 outputs + routing | COMPLETE |
| Build 2 | Deferred compute paths (§4.5A-E, §4.8-4.10) | COMPLETE |
| Build 3 | Planning mode — stock deals | COMPLETE |
| Package 13 | Sensitivity analysis tool | COMPLETE |
| Build 3.5 | `_allocation_total` defect fix | COMPLETE |
| Package 14 | Partnership-interest-sale planning, §743(b) Stage 1 | COMPLETE |
| Package 15 | Pre-run sufficiency layer (Pattern B) | COMPLETE |
| Package 16 | Named defaults surfacing in outputs | COMPLETE |
| Package 17 | Assumption propagation + decision trace | COMPLETE |
| Package 18 | Unicus engine contract document | COMPLETE |

**One open Package 14 item:** `test_bluej_q4e_within_class_pin` in
`tests/test_sec743b_adjustment.py` is annotated as deferred. The BlueJ
Q4(e) pin values (44.35 / 3.48 / 2.17, sum $50) don't match the engine's
computed $60 adjustment for the scenario. The other 8 Stage 1 tests cover
the mechanics. Resolve in the next BlueJ cycle — fix the scenario inputs
so the adjustment resolves to $50, or replace pin values with the correct
$60 decomposition.

---

## The strategic gap this roadmap addresses

The engine is functionally complete for the modeled scope. The gap between
"this works" and "this is deployable in earnest" is:

1. **Silent defaults** — hardcoded rates and constants the user never sees
2. **Missing pre-run gate** — engine runs on whatever it receives; user
   finds out what was assumed by reading the output
3. **No input validation** — malformed input from Unicus extraction produces
   stack traces or silent zeros, not actionable errors
4. **Untested assumption propagation** — `AppliedAssumption` / `AssumptionSource`
   contracts exist but are never populated; output layer has no rendering for them
5. **No decision-trace visibility** — routing decisions, consistency rules,
   review_required reasons not surfaced in outputs

The chosen solution is **Pattern B — pre-run input manifest**. Before the
engine runs, the user sees and confirms every input: extracted fields,
applied assumptions, and named defaults (rates, discount rate, bonus
depreciation, etc.). The engine only runs once the user commits. Nothing
is silent. Everything is audit-traceable.

This also collapses the document-to-TaxInput gap into a clean integration
contract for Unicus: Unicus provides extracted fields + applied assumptions;
the engine provides the sufficiency check + manifest; the user bridges the
two in a structured pre-run review screen.

---

## Package sequence going forward

### Package 15 — Pre-run sufficiency layer (COMPLETE)

**Status:** CLOSED. Full decision log in
`claude-md-drafting-brief.md` §13.3.

Delivered: five new modules (`app/shared/named_defaults.py`,
`app/shared/input_validation.py`, `app/planning/route_required_fields.py`,
`app/planning/sufficiency_report.py`, `app/planning/sufficiency.py`),
one additive field on `EngineResult` (`named_defaults_used`), two new
test files (51 tests), and two new release gates. `run_engine` signature
unchanged. Zero existing compute modules modified. Pattern B contract
`validate_and_normalize → check_sufficiency → run_engine` is the
documented two-phase entry pattern; see CLAUDE.md §5.6 for the
`SufficiencyReport` shape.

**Carried-forward items for later packages:**
- Package 16 populates `named_defaults_used` in outputs.
- Package 17 populates `manifest_assumptions` (Unicus U-1 + fake
  assumption producer).
- Package 19 handles the R_CTB_1 conditional-blocker pattern (taxable
  `corp_to_dre_noncorp` branch inheriting R_331_LIQ blockers).
- 10%/8% discount-rate mismatch (`TaxInput.discount_rate=0.08` vs
  `buyer_da_discount_rate_fallback=0.10`) is surfaced in the manifest
  but not reconciled — tax-policy decision for Matt.

---

### Package 16 — Named defaults surfacing in outputs (COMPLETE)

**Status:** CLOSED. Full decision log in
`claude-md-drafting-brief.md` §13.4.

Delivered: shared rendering helper `app/outputs/assumptions_renderer.py`
with `render_assumptions_markdown` and `render_assumptions_rows`. Full
20-entry catalog rendered in internal memo Section 4, client memo
Section 3, planning memo (both stock-deal and partnership paths), and
workbook Tab 4 "Assumptions Used" subsection. Source labels distinguish
Engine default / User-supplied / Regulatory-structural. Two-group
layout: tax rates and policy values first, regulatory-structural
constants second. 18 new tests passing, release gates expanded from
25 to 26.

**Prerequisite fix shipped with the package:** buyer D&A discount-rate
fallback aligned from 0.10 to 0.08 to match `TaxInput.discount_rate`
default. The Package 15 mismatch test was converted to an alignment
test pinning the new contract.

**No new workbook tab.** Existing Tab 4 subsection extended rather than
adding a sixth tab.

**Public API additions:**
- `app.planning.sufficiency.build_manifest_defaults(tax_input)`
  (promoted from private in Package 15)
- `app.outputs.assumptions_renderer.render_assumptions_markdown`
- `app.outputs.assumptions_renderer.render_assumptions_rows`

**Carried-forward items for later packages:**
- Package 17 populates `manifest_assumptions` (Unicus U-1 + fake
  assumption producer); renderer already accepts the passthrough path.
- Package 19 handles the R_CTB_1 conditional-blocker pattern.
- BlueJ Q4(e) pin test still deferred from Package 14.

---

### Package 17 — Assumption propagation rendering + decision trace (COMPLETE)

**Status:** CLOSED. Full decision log in
`claude-md-drafting-brief.md` §13.5.

Delivered: shared decision-trace renderer
`app/outputs/decision_trace_renderer.py` exposing
`render_decision_trace_markdown` and `render_decision_trace_rows`
with a `DecisionTraceRow` dataclass. Shared assumptions renderer
extended with `applied_assumptions` parameter accepting both
`ManifestAssumption` (Package 15 shape) and `AppliedAssumption`
(Build 3 shape) via duck-typed `_applied_assumption_rows` helper.
Fake assumption producer at `tests/utils/fake_assumption_producer.py`
with five canonical patterns (extracted_high, extracted_low,
defaulted, inferred, user_confirmed) as factories for both shapes.

**Integrations:**
- Stock-deals planning memo: applied assumptions aggregated across
  scenarios (deduplicated by field_name), decision trace appended
  as final reference section with per-scenario and skipped-scenarios
  tables.
- Partnership planning memo: same treatment for both additions.
- Internal memo Section 12 ("Audit Trail Summary") rebuilt on the
  decision-trace renderer with preserved run metadata footer.
- Workbook Tab 4: no change (already had hand-rolled equivalent
  coverage and the assumptions renderer picks up applied assumptions
  automatically when populated).

**Test coverage:** 34 new tests (16 decision trace + 18 assumption
propagation). Release gates expanded from 26 to 28.

**Public API additions:**
- `app.outputs.decision_trace_renderer.render_decision_trace_markdown`
- `app.outputs.decision_trace_renderer.render_decision_trace_rows`
- `app.outputs.decision_trace_renderer.DecisionTraceRow`
- `app.outputs.assumptions_renderer.render_assumptions_markdown`
  (extended with `applied_assumptions` parameter)
- `app.outputs.assumptions_renderer.render_assumptions_rows`
  (extended with `applied_assumptions` parameter)
- `tests.utils.fake_assumption_producer.*` (testing aid, not production)

**Carried-forward items for later packages:**
- Package 18: documents the `applied_assumptions` hooks in
  `docs/unicus-engine-contract.md` so Unicus U-1 builds against a
  stable interface.
- Package 19: R_CTB_1 conditional-blocker pattern.
- BlueJ Q4(e) pin test still deferred from Package 14.

---

### Package 18 — Unicus handoff contract document (COMPLETE)

**Status:** CLOSED. Full decision log in
`claude-md-drafting-brief.md` §13.6.

Delivered: `docs/unicus-engine-contract.md` — a 12-section formal API
specification (~800 lines) for the Unicus U-1/U-2/U-3 team to build
against. Distinct from the existing narrative
`docs/unicus-integration-brief.md`; this document is the interface
contract (signatures, schemas, error codes, call protocol, stability
guarantees).

Documentation-only package. No code changes, no tests, no release
gates. ChatGPT review round found 4 Blockers + 2 Highs + 3 Mediums +
2 Lows — all accepted and fixed pre-commit because the alternative
was a Unicus team building against wrong assumptions (wrong error
codes, wrong StepUpResult values, wrong ScenarioComparison field
names, overstated `run_engine` exception contract).

**Key additions to the contract:**
- Accepted dict shape + numeric format examples (strip `$` and `,`
  upstream, nested fields that must be dataclass-shaped)
- Complete error-codes table matching the validator source
- Authoritative StepUpResult values table
- Exception-handling contract for `run_engine` (Layer 2 raises,
  Layer 3/4 caught)
- Complete 20-entry named-defaults catalog + 5-entry override mapping
- Side-by-side ManifestAssumption vs AppliedAssumption contract
- Stability guarantees distinguishing stable / additive / not-stable

**Carried-forward items for later packages:**
- Package 19: Tier 1 missing-field detection layer (R_CTB_1 conditional
  blockers).
- BlueJ Q4(e) pin test still deferred from Package 14.

---

### Package 19 — Tier 1 missing-field detection layer (NEXT)

**Depends on:** Package 15 (sufficiency framework)

**What it does:** Builds a detection layer for deal features that are
present in most real PE deals but not fully modeled by the engine. Rather
than silently producing incomplete computations, the engine detects these
features and fires explicit out-of-scope flags.

**Tier 1 features to detect (not model — detect and flag):**
- Rollover equity / §351 / §721 components in the deal structure
- F-reorganization pre-transaction restructuring (S-corp-to-PE)
- Multiple-entity structures (target has subsidiaries)
- Installment method elections
- QSub elections or terminations
- Earnout structures beyond a single fixed-period FMV scalar

Each detected feature produces a structured `OutOfScopeFlag` on EngineResult:
feature name, description of what the engine didn't model, and practitioner
guidance on how to handle it manually. These render in the memo and workbook
in a dedicated "Items Requiring Manual Attention" section.

Detection is pattern-matching on TaxInput fields and combinations — not
tax computation. A deal with `rollover_equity_pct > 0` gets a flag; the
engine still runs the non-rollover portion of the deal correctly.

---

### Package 20 — BlueJ Q4(e) pin resolution + fixture library foundation

**What it does:** Two things:

**BlueJ Q4(e) resolution:** Take the deferred test back to BlueJ. Either
(a) correct the scenario inputs so the §743(b) adjustment resolves to $50
and the pin values are a valid §1.755-1(b)(3) decomposition, or (b) replace
the pin values with the correct decomposition of the $60 adjustment the
engine currently produces. Re-enable the test.

**Fixture library foundation:** Build the first 20 fixtures using the
BlueJ / Ace / public-domain pattern (no client data — public SEC filings,
Tax Court cases, Reg. examples, internally constructed hypotheticals
representing your deal archetypes). Each fixture is:
- A TaxInput JSON file representing a complete deal
- An expected routing outcome
- Key expected output assertions (step-up amount, buyer NPV, top-ranked route)
- Annotated with the deal archetype and the regulatory source

Add a fixture runner to `scripts/` and a release gate for it.

This is the package where Ace is most useful as a parallel contributor —
Ace can generate fixtures from public examples and BlueJ can validate them.

---

## Architectural decisions locked — do not re-open

- **One pipeline, multiple entry points.** Modes are not separate code paths.
- **Fail-closed on uncertainty.** review_required returns blank derived
  numerics to ZERO. The engine never produces numbers it can't defend.
- **Additive only on existing modules.** New features extend existing files
  or live in new files. Existing compute modules are not re-architected.
- **Pattern B for pre-run interaction.** User sees and confirms all inputs
  before the engine runs. This is the governing UX design decision.
- **No client data in fixtures.** BlueJ / public examples / internal
  hypotheticals only.
- **Document-to-TaxInput is Unicus scope.** The engine provides the
  sufficiency API; Unicus provides the extraction. The bridge is the
  Unicus handoff contract (Package 18).
- **State and local tax, international, ASC 740 are out of scope.**
  Detect and flag if relevant features are present; do not model.

---

## Collaboration model

**Matt** — product decisions, tax policy, BlueJ regulatory consults,
deal structure judgment calls, scope decisions

**ChatGPT** — new standalone modules with no existing-code dependencies,
regulatory research compilation, fixture drafting

**Claude** — integration of all ChatGPT output (verify → fix regressions →
implement wiring → tests → governing docs → commit + push). Any package
that touches existing files is Claude-only.

**Ace** — fixture generation from public examples, spec-lint verification,
output validation against expected patterns

**BlueJ** — regulatory ground-truth for specific tax law questions,
worked-example validation for numeric pin tests

**The regression pattern to watch:** ChatGPT has consistently dropped
Build 3/3.5 behaviors when delivering replacement files for existing modules
(seller_side_kpis_complete, election normalization, _sum_allocation_total).
Claude must always verify ChatGPT output against the locked repo before
integration. If ChatGPT delivers a file that modifies existing behavior,
send a targeted correction memo with line-level references to locked-repo
files before proceeding.

---

## Token spend discipline

Each major package gets a fresh Claude session. Do not attempt multiple
packages in one session — context accumulation inflates per-turn cost.

Approximate budget per package: $3-5. Total remaining roadmap (Packages
15-20): ~$25. Stay disciplined about session boundaries.

At the start of each new Claude session: pull repo, confirm HEAD, run
release check, read this file, then proceed to the specific package.

---

## The one-line test for whether a change is safe to ship

> Does the existing 28/28 release check stay green, and does the change
> produce outputs a senior associate would sign off on for a real deal?

If both are yes, ship it. If either is no, fix it first.
