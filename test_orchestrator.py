# Unicus Integration Brief

**Audience:** Unicus platform developers picking up Magic-Step for integration.

**Status:** Packages 1-18 complete on `main`. This document is the
narrative context for the Unicus workstream — what each phase does,
why it's shaped the way it is, and where the bodies are buried.

**The formal API contract is in a different document:**
`docs/unicus-engine-contract.md` — function signatures, schemas, error
codes, call protocols, stability guarantees. A Unicus developer should
read that document to build; read this one to understand the context.

**Reading order for a Unicus developer picking up fresh:**

1. This document (narrative context, workstream phases, known issues)
2. `docs/unicus-engine-contract.md` (formal API spec — what to build against)
3. `CLAUDE.md` §5 (how each layer works internally)
4. `tests/utils/fake_assumption_producer.py` (reference implementation for U-1 assumption objects)

---

## 1. What Magic-Step Is Today

A deterministic Python engine that produces audit-ready M&A tax step-up
computations from a structured `TaxInput` dataclass. The engine handles:

- §338(g), §338(h)(10), §336(e) stock-and-elect paths
- §1060 direct asset allocation
- §331 taxable liquidation, CTB conversion, partnership interest
  sales (with and without §754)
- §751 hot assets, mandatory §743(d), §1374 BIG tax, §1366(f)(2)
  pass-through character, §382 interaction
- Buyer D&A projection, seller tax cost by character bucket
- Planning-mode eligibility classification across all available routes
  (including partnership interest sales, Package 14)
- Sensitivity analysis — modify inputs, re-run, structured diff
- Pre-run sufficiency layer — surfaces every missing blocking field,
  named engine default, and applied assumption before the engine runs
  (Package 15)
- Named defaults rendering in all outputs — every hardcoded constant
  visible in memos and workbook (Package 16)
- Assumption propagation rendering + decision trace — Unicus U-1
  hook for extracted assumptions + "How This Was Computed" section
  in every output (Package 17)
- Formal API contract document for Unicus integration (Package 18)

What it does NOT do today:

- Accept unstructured inputs (CIMs, LOIs, SPAs, draft memos)
- Extract facts from documents
- Reconcile across multiple source documents
- Infer or default missing facts beyond the 20 cataloged engine defaults
- Reverse-map external reference outputs (e.g. seller's stated AGUB) to
  reconstruct a TaxInput
- Render any UI — all interaction is via `run_deal.py` or direct
  Python API

Everything Unicus builds is upstream or downstream of the current
engine. **No engine changes are needed for U-1, U-2, or U-3.** The
existing pipeline runs unchanged once a clean `TaxInput` is produced.

---

## 2. Workstream Phases

One integrated workstream, three internal phases. U-1 is prerequisite
to U-2. Both are prerequisite to U-3.

### U-1: Forward Extraction

**Input:** A collection of deal documents (CIM, LOI, draft SPA,
financial model, etc.) plus any structured facts the user can provide
directly.

**Output:** A validated `TaxInput` ready to run through the engine,
plus a provenance trail showing which field came from which source.

**Components:**

1. **Document ingestion** — accept PDFs, Word docs, spreadsheets, text.
   Unicus likely already has this infrastructure from other workflows.

2. **Field extraction** — LLM-driven extraction of `TaxInput` fields
   from document text. Schema is fixed (`app/shared/models.py`).

3. **Confidence scoring** — each extracted field gets a numeric
   confidence (0.0–1.0) and a classification (DEFINITE / LIKELY /
   GUESSED / MISSING). Specifics of the scoring method are Unicus's
   call, but the downstream engine needs the classification tag.

4. **Provenance tracking** — for each field, record the source document
   and text span it was extracted from. Users must be able to trace any
   number in the final memo back to the source.

5. **Sufficiency classification UI** — before running the engine, show
   the user: which fields are confirmed, which are guessed, which are
   missing. User can confirm, correct, or supply missing values.

6. **Assumption engine** — when fields are missing, apply defaults per
   Matt's assumption policy (see `docs/assumption-policy-brief.md`).
   Some missing fields are "blocking" (engine will not run without
   them); others can be defaulted with a clear warning.

7. **Layer 2 cross-source reconciliation** — when two documents state
   different values for the same field (e.g. LOI and SPA give different
   purchase prices), reconcile per policy. Usually defers to the most
   recent / most authoritative source.

8. **LLM-as-judge** — for ambiguous reconciliation cases (e.g. "is this
   consideration a contingent earnout or an escrow?"), use an LLM with
   a tax-policy prompt to classify. **The prompt is Matt's deliverable,
   not the developers' — see `docs/llm-as-judge-prompt-template.md`.**

**Deliverables:**

- Ingestion + extraction + confidence + provenance layer
- Sufficiency classification UI
- Assumption engine mechanics (policy content from Matt)
- LLM-as-judge adjudicator (policy prompt from Matt)

### U-2: Reverse-Mapper + Adversarial Comparison

**Input:** A seller's stated analysis — their AGUB, their D&A schedule,
their stated seller tax cost, which election they applied.

**Output:** A reconstructed `TaxInput` that produces the seller's
outputs when run forward, plus a diff showing where Magic-Step's
computation agrees or disagrees, plus a specific attribution showing
which reconstructed input drives each gap.

**Components:**

1. **Reverse-mapper solver** — given the seller's outputs as hard
   constraints, solve for the minimum set of `TaxInput` fields that
   produce them. This is an underdetermined problem — a $183M AGUB is
   consistent with many different asset FMV distributions. The solver
   must anchor on seller's stated outputs as hard constraints and flag
   which inputs it had to assume vs. which it could derive uniquely.

2. **Constraint priority layer** — Matt's policy (see
   `docs/constraint-priority-brief.md`) for which seller-stated
   outputs to treat as hard anchors vs. soft signals. AGUB and election
   are usually hard; asset-class FMV distribution is usually soft.

3. **Forward pipeline run** — take the reconstructed `TaxInput`, run
   the existing engine on it. This is the exact same pipeline as U-1;
   no engine changes.

4. **Diff layer** — compare Magic-Step's outputs against the seller's
   stated outputs. Where they agree: confirm. Where they diverge:
   attribute each gap to a specific reconstructed input assumption.

**Key design requirement — underdeterminacy:** The reverse-mapping
problem is *underdetermined* — multiple distinct `TaxInput`s can produce
the same seller output. This is fundamentally different from U-1's
*overdetermined* forward extraction problem (where multiple documents
constrain the same field and the assumption engine picks a winner).
U-2's solver cannot produce a unique `TaxInput`; it must produce a
minimum-assumption reconstruction and clearly flag which inputs were
free parameters.

**Why U-2 shares infrastructure with U-1:** Forward extraction converts
an external representation (document) into a `TaxInput`. Reverse-mapping
converts a different external representation (seller's output) into a
`TaxInput`. The confidence scoring, provenance tracking, LLM-as-judge,
and sufficiency UI are all reusable. Build them once in U-1, extend
them in U-2.

**Deliverables:**

- Reverse-mapper solver with underdeterminacy constraint handling
- Constraint priority integration (policy content from Matt)
- Adversarial comparison diff with per-input gap attribution

### U-3: UI + Workflow

**Input:** Completed U-1 and U-2 capabilities.

**Output:** A production-ready web experience where tax professionals
can run deals end-to-end, iterate on inputs, compare against seller
analyses, and export finalized memos.

**Components:**

1. **Deal workspace** — persistent state per deal, supporting multiple
   scenarios per deal, iteration history
2. **Session management** — user auth, deal ownership, collaboration
3. **State persistence** — saved analyses, audit trails, version history
4. **Output delivery** — the existing 5 Build 1 output types (internal
   memo, client memo, summary, checklist, workbook) plus the Build 3
   planning comparison memo and the Package 13 sensitivity memo. All
   are already produced as Markdown / XLSX files by the existing code;
   Unicus wraps them in UI.
5. **Unicus API wiring** — integration with platform auth, storage,
   notifications, billing, and whatever else the platform provides

**Deliverables:**

- Deal workspace UI
- State persistence layer
- Platform integration (auth, storage, notifications)

---

## 3. Ownership Split

| Category | Owner | Examples |
|---|---|---|
| Mechanics | Unicus developers | Extraction LLM calls, confidence scoring algorithm, provenance data model, solver algorithm, UI components |
| Tax policy | Matt | Assumption defaults, blocking-field rules, LLM-as-judge prompt content, constraint priority for reverse-mapper |

**Critical callout — LLM-as-judge:** The mechanics of running the
adjudication are engineering (prompt the model, parse the response,
integrate with the assumption engine). The content of the prompt that
tells the LLM which source wins for which field category is tax policy
and is Matt's deliverable. If Unicus builds LLM-as-judge without Matt's
policy prompt, they will make implicit tax policy calls that should be
Matt's. See `docs/llm-as-judge-prompt-template.md` for the structure;
the content fills in collaboratively.

---

## 4. Schema Contracts

**The authoritative schema reference has moved.** `docs/unicus-engine-contract.md`
(Package 18) is the complete, accurate schema specification — signed
off against the source code. The section below is a summary for
orientation only. Use the contract doc when building.

### `TaxInput` (engine input)

See `app/shared/models.py` and `docs/unicus-engine-contract.md` §2.
This is the fixed schema U-1 extracts into and U-2 reverse-maps into.
Unicus must NOT extend or modify this schema; field additions require
a coordinated engine+spec change.

Key field families:

- **Transaction form & parties:** `transaction_form`, `target_entity_type`,
  `buyer_entity_type`, `seller_type`
- **Deal economics:** `purchase_price`, `liabilities_assumed`,
  `transaction_costs_buyer`, `transaction_costs_seller`,
  `percent_acquired`, `transaction_date`
- **Election & post-acquisition:** `election_made`,
  `s_corp_all_shareholder_consent`, `post_acquisition_action`
- **Tax rates:** `federal_corporate_rate`, `federal_ordinary_rate`,
  `federal_capital_gains_rate`, `niit_rate`, `discount_rate`
- **S corp BIG tax:** `s_corp_built_in_gain`,
  `s_corp_recognition_period_remaining`, `s_corp_NUBIG_at_election`, ...
- **Asset detail:** `asset_classes: list[AssetDetail]` (classes I–VII)
- **Shareholder detail:** `shareholder_list: list[ShareholderDetail]`
- **§336(e) per-holder inputs:** `recently_disposed_stock_holders: list[RDSHolder]`

### `EngineResult` (engine output)

See `app/engine/orchestrator.py` and `docs/unicus-engine-contract.md` §4.
One of the Layer 2 slots (`sec338g`, `sec338h10`, `sec336e`,
`direct_asset`, etc.) is populated based on the routing decision;
`buyer_da` and `seller_tax` are populated on every successful run.

### `PlanningComparison` (Build 3 + Package 14 output)

See `app/planning/models.py` and `docs/unicus-engine-contract.md` §5.
Covers both stock-deal and partnership-interest-sale planning paths.

### `SufficiencyReport` (Package 15 output)

See `app/planning/sufficiency_report.py` and
`docs/unicus-engine-contract.md` §3. The pre-run manifest: which routes
can run, which defaults will bind, and what assumptions U-1 applied.

### `SensitivityDiff` (Package 13 output)

See `app/sensitivity/models.py`. Same pattern — Unicus UI can render
directly, or use the memo builder at
`app/outputs/sensitivity_memo_builder.py`.

---

## 5. Integration Points

**Full call protocol with schemas is in `docs/unicus-engine-contract.md` §1.**
This section shows the entry points; the contract doc shows what to
pass and what comes back.

### Validation entry point (Package 15 — run first, always)

```python
from app.shared.input_validation import validate_and_normalize

tax_input, errors = validate_and_normalize(raw_dict_from_u1)
# Check for severity == "error" before proceeding
```

### Pre-run sufficiency (Package 15 — run after validation)

```python
from app.planning.sufficiency import check_sufficiency
from app.planning.sufficiency_report import ManifestAssumption

report = check_sufficiency(
    tax_input,
    applied_assumptions=u1_manifest_assumptions,  # list[ManifestAssumption]
)
# Surface report to UI for user confirmation before engine runs
```

### Engine entry point

```python
from app.engine.orchestrator import run_engine
result = run_engine(tax_input)   # returns EngineResult
```

### Planning mode entry point

```python
from app.planning.eligibility import classify_eligibility
from app.planning.scenario_runner import run_scenarios

eligibility = classify_eligibility(tax_input)
comparison = run_scenarios(tax_input, eligibility)
```

### Sensitivity mode entry point

```python
from app.sensitivity.sensitivity_runner import run_sensitivity
diff = run_sensitivity(baseline_input, field_deltas)
```

### Output builders

All builders take their respective result object and return a Markdown
string (or write an XLSX file for the workbook builder). No external
dependencies beyond `openpyxl` for the workbook. The assumptions
renderer and decision-trace renderer (Packages 16-17) are called
automatically by the memo and workbook builders — Unicus does not need
to call them directly unless building a custom rendering surface.

---

## 6. Repository Orientation for Developers

```
app/
  engine/          Tax computation — DO NOT MODIFY without a spec change
  planning/        Build 3 + Package 14 planning mode
                   + Package 15 sufficiency layer
  sensitivity/     Package 13 sensitivity tool
  outputs/         Memo / workbook / summary builders
                   + assumptions_renderer.py (Package 16)
                   + decision_trace_renderer.py (Package 17)
  routing/         Decision tree for which rule applies
  shared/          Models, enums, utilities
                   + input_validation.py (Package 15 structural gate)
                   + named_defaults.py (Package 15 catalog)
docs/
  unicus-integration-brief.md      This file — narrative context
  unicus-engine-contract.md        Formal API spec for Unicus (Package 18)
  assumption-policy-brief.md       (stub — Matt owns)
  llm-as-judge-prompt-template.md  (stub — Matt owns)
  constraint-priority-brief.md     (stub — Matt owns)
  ace-test-plan-build3.md          Build 3 test reference
scripts/
  release_check.py                 28/28 gates — run before any commit
tests/                             460 tests total (+ 1 BlueJ skip)
  utils/                           fake_assumption_producer.py (Package 17)
CLAUDE.md                          Architecture + anti-drift contract (READ FIRST)
ma-step-up-rules-spec-v10.7-production.md   Spec — sole source of tax logic
claude-md-drafting-brief.md        Decision log v6.0 — full project history
run_deal.py                        Interactive engine driver
```

**Anti-drift rule (from CLAUDE.md §2):** Tax formulas, routing logic,
field names, and rule metadata live in the spec. Nothing else
restates them. If Unicus code implements tax logic, that's drift —
the engine should be running instead.

---

## 7. Known Issues / Things to Be Aware Of

### 7.1 ~~Latent `_allocation_total()` defect in planning helper~~ — FIXED April 18, 2026

Fixed at the source in `app/planning/scenario_runner.py`. See decision
log §13.1. **No action required from the Unicus team.**

### 7.2 ~~Partnership planning not yet covered~~ — SHIPPED Package 14 April 23, 2026

Partnership interest sales now have full planning-mode eligibility
classification and scenario comparison via `run_scenarios`. Both the
planning memo and workbook cover partnership paths. **No action
required from the Unicus team.**

### 7.3 Foreign buyer treatment

`routing/engine.py` and `planning/eligibility.py` treat `FOREIGN` as
non-corporate for §338 eligibility. Tax reality: a foreign corporation
classified as a corporation under U.S. rules CAN make §338(g). Fixing
this requires a coordinated cross-layer update. Low priority for
U-1/U-2; it's a known-gap that produces a conservative false negative,
not a wrong answer.

### 7.4 §351 symmetry across election routes

Spec Section 1 lines 205-224 indicate §351 affects "purchase"
determination generally, but only §336(e) currently tests
`section_351_stock_issued`. Tracked as F-2. Same low-priority note.

### 7.5 Known-incomplete §338(g) seller-side KPIs

`SellerTaxResult` for §338(g) captures only target-level deemed-sale tax.
Stock-level seller gain tax is not computed. The `seller_side_kpis_incomplete`
flag and a memo disclosure surface this. U-1/U-2 UI should respect the
disclosure pattern; do not hide it.

### 7.6 R_CTB_1 conditional blockers (Package 19 — pending)

The `check_sufficiency` catalog shows R_CTB_1 (check-the-box) as having
no blocking required-fields, but the taxable branch of the CTB route
should inherit the R_331_LIQ blocking requirements when the target is
converting to a disregarded entity. This means Unicus may see CTB
appearing as "can_run" from the sufficiency report even when the facts
would block the taxable-branch computation. Package 19 addresses this.

**Unicus workaround until Package 19:** treat `R_CTB_1` routes where
`review_required=True` in the RoutingResult as requiring human review
before presenting as a clean planning option.

### 7.7 Named defaults `user_editable` vs actual TaxInput override path

Five of the 20 `NamedDefault` entries in `ENGINE_DEFAULTS` are truly
overridable from `TaxInput` (the five rate-fallback fields). The
remaining `user_editable=True` entries are "conceptually editable"
policy values, but changing them via Unicus UI has no effect on
engine behavior today. See `docs/unicus-engine-contract.md` §6 for
the complete mapping.

### 7.8 BlueJ Q4(e) deferred pin test

One integration test from Package 14 (BlueJ Q4(e) scenario) is skipped
pending a follow-up spec clarification. Does not affect Unicus
integration.

---

## 8. What Matt Delivers Next

Three structured policy documents, stubbed in `docs/`, to be completed
collaboratively with the Unicus team as U-1 and U-2 design decisions
are made:

1. **`assumption-policy-brief.md`** — per-field defaulting policy. For
   each `TaxInput` field: is it blocking or defaultable? If defaultable,
   what default? If blocking, what's the user-facing message?

2. **`llm-as-judge-prompt-template.md`** — prompt structure and content
   policy for the adjudicator that resolves cross-source conflicts.

3. **`constraint-priority-brief.md`** — for U-2 reverse-mapper: which
   seller-stated outputs are hard anchors vs. soft signals? How does the
   solver handle conflicts between two equally-hard anchors?

These are headings-and-decision-prompts stubs, not blank documents.
They need Matt + Unicus team collaboration to complete. **They are NOT
prerequisites to starting U-1 — initial scoping and infrastructure work
can proceed in parallel.** But U-1 cannot ship without the assumption
policy and the LLM-as-judge prompt; U-2 cannot ship without the
constraint priority brief.

---

## 9. How to Run What's Already Built

```bash
# Unit + integration tests (run before any commit)
python scripts/release_check.py
# Expected: 28/28 gates passing, ~7s

# Interactive deal run
python run_deal.py
# Edit the deal dict at the top of the file, run, see outputs in outputs/

# Specific test subsystem
python tests/test_sufficiency.py
python tests/test_planning_outputs.py
python tests/test_assumptions_renderer.py
```

The test suite is the fastest way to understand what the engine does —
each test name describes a specific deal scenario and expected behavior.

---

## 10. Questions

**Start here:**

1. `docs/unicus-engine-contract.md` — formal API spec (signatures,
   schemas, error codes). Build against this.
2. CLAUDE.md §5 — how each layer works internally (sufficiency, named
   defaults, assumption propagation, decision trace).
3. This document — narrative context and known issues.
4. `claude-md-drafting-brief.md` — why every major decision was made.

For tax logic questions: the spec
(`ma-step-up-rules-spec-v10.7-production.md`) is the sole source of
truth. No CLAUDE.md section, no code comment, no this-document
paragraph overrides it.

For Build 1-3 + Packages 13-18 code questions: every module has a
module-level docstring explaining its role, its anti-drift contract,
and its relationship to the spec.

For extraction / policy / UI questions that aren't yet decided: those
are the collaborative-completion items in `docs/assumption-policy-brief.md`,
`docs/llm-as-judge-prompt-template.md`, and
`docs/constraint-priority-brief.md`. Flag them to Matt and the Unicus
lead.
