# Package 14 — Partnership Interest Sale Planning: Build Instructions

**Audience:** Matt + ChatGPT/Gemini during collaborative prototyping.
Claude integrates and verifies the final result.

**Status:** Scoped and ready to build. No code written yet.

**Prerequisite:** `_allocation_total` defect fix (Build 3.5) must be on
main before Package 14 build begins. As of the commit containing this
document, the fix is landed.

---

## 1. What Package 14 Is

Partnership interest sale planning — the analogue of Build 3 stock-sale
planning, but for deals where `transaction_form=PARTNERSHIP_INTEREST_SALE`.
Takes a single `TaxInput` describing a partnership interest acquisition
and produces a `PlanningComparison` showing the practitioner their
options across §754 election state and §743(d) mandatory triggers.

### The practitioner-facing decision

Unlike stock planning where the BUYER chooses the election, partnership
planning is more nuanced:

- §754 election is made by the **partnership**, not the buyer. Once made,
  it's in effect for that year and all future years until revoked (with
  Commissioner consent).
- §743(d) mandatory adjustment is **not an election** — it's automatic
  when substantial built-in loss (>$250K) exists.
- §751 hot assets trigger character consequences for the seller
  regardless of election state.

So the practitioner's planning question is usually: *"Should we push
the partnership to make a §754 election before my client buys in, or
at least confirm one is in effect?"* Package 14 surfaces the answer
by showing the computed step-up (and downstream KPIs) side-by-side for
both states.

### Scenarios to compare

- **Scenario A: §754 in effect** → §743(b) adjustment gives the buyer
  a positive inside-basis step-up. Computed via the new engine module
  Package 14 will add (see §4 below).
- **Scenario B: No §754** → buyer gets no inside-basis step-up.
  Computed via the existing `R-PSHIP-NOELECT` path
  (`app/engine/section4/partnership_no754.py`).

### Overlays (flags, not independent scenarios)

- **Mandatory §743(d) triggered?** If aggregate built-in loss exceeds
  $250K, the §743(b) adjustment is required even without §754. In that
  case Scenario A is effectively forced. Surface as a flag on both
  scenarios, not as a third scenario.
- **§751 hot assets present?** Affects seller character, not buyer
  step-up. Surface as a character-split flag on both scenarios.

### Edge-case routes (route-only in current engine; keep that way)

- **Tiered partnership (`R-TIERED-743B`)** — target itself holds a
  partnership interest; the tiered adjustment requires expert
  judgment. Package 14 should classify eligibility here as
  `CONDITIONALLY_AVAILABLE` with gating-fact flag, not attempt
  computation.
- **Partnership merger (`R-PSHIP-MERGER-708`)** — §708 merger
  mechanics. Same treatment: `CONDITIONALLY_AVAILABLE` with gating
  fact, no computation.

### Explicit NON-scope

- Tiered partnership computation (stays `ROUTE_ONLY`)
- Partnership merger computation (stays `ROUTE_ONLY`)
- `LLC_DRE` treated as partnership (this should already route to
  `R-DE-1` not the partnership rules; verify but don't fix here)
- Foreign partnership interest sales (separate follow-up)
- Partner-level outside-basis basis tracking for the selling partner
  (outside-basis gain is seller-side; compute only what's needed for
  the buyer's planning comparison)

---

## 2. Critical Engine Gap — Must Resolve Before Package 14 Ships

### The gap

`R-743b-Adjustment` (the §754-elected case) is the rule ID for
partnership purchases where §754 is in effect. The routing engine
correctly returns it — but:

- It is **NOT** in `COMPUTATION_DISPATCH` at `app/engine/orchestrator.py:73-87`
- It is **NOT** in `ROUTE_ONLY` at `app/engine/orchestrator.py:90-95`
- **There is no `app/engine/section4/sec754_743b_adjustment.py` or
  equivalent module**

Consequence: when the orchestrator hits `R-743b-Adjustment`, it falls
through to the "unknown rule" branch at line 121-125, setting
`result.computed = False` with reason *"No computation module for rule
R-743b-Adjustment"*. The engine produces a routing decision but no
computed step-up.

### Two options for resolving

**Option 1 (RECOMMENDED): Build the §743(b) computation first, then
Package 14.**

Add `app/engine/section4/sec754_743b_adjustment.py` implementing spec
Section 4.5. Hook it into `COMPUTATION_DISPATCH`. Verify the existing
§743(b) spec math. Add tests. Only then start Package 14.

Rationale: Package 14's whole value is the buyer-inside-basis-step-up
comparison between §754-elected and no-§754 states. Without §743(b)
computation, Scenario A returns zero, which makes the comparison
meaningless.

Scope of the §743(b) build:
- Compute partner's share of inside basis increase per Reg. §1.743-1
- Hook into existing §755 allocation mechanics (Section 4.5 Step 6;
  spec section 3 catalog entry `R-755-Allocation` is already canonical)
- Produce `Sec743bResult` dataclass with `step_up_amount`,
  `inside_basis_adjustment`, `class_allocations`, `buyer_specific=True`
- Add to `EngineResult` as `sec743b: Sec743bResult | None = None`
- Test suite: positive step-up cases, edge cases (negative adjustment,
  zero adjustment), §755 allocation correctness

**Option 2 (NOT RECOMMENDED): Scope Package 14 to work from
`R-PSHIP-NOELECT` + `R-743B-MANDATORY` only, with §754-elected flagged
as "route-only, step-up computation not yet available."**

This ships faster but produces a planning comparison that doesn't
actually help the practitioner decide — because the most important
scenario (§754-elected) has no numbers.

**Matt's decision needed here before building begins.**

If Option 1: the first sub-package is "Package 14A — §743(b) engine
computation" (modeled on the Build 2 deferred-path packages).
Package 14B is the planning-mode layer.

If Option 2: Package 14 is a single package with known-limited value.

My recommendation based on proportionality: Option 1. The engine gap
is Build 2 scope that was missed, not Package 14 scope creep. Fix it
at the right layer.

---

## 3. Architecture — Mirror Build 3 Stock Planning

Build 3 stock planning is the template. Copy the pattern; don't
innovate on architecture.

### Module layout

```
app/planning/
  eligibility.py         # extend with partnership classifier
  scenario_runner.py     # extend (or add partnership_scenario_runner.py)
  consistency.py         # extend if partnership adds consistency rules
  models.py              # extend PlanningComparison or add new shape
```

### Design principles (non-negotiable, carry from Build 3)

- **Eligibility-first, then compute.** Never run a scenario that isn't
  AVAILABLE. Surface CONDITIONAL routes with their gating facts.
- **Anti-drift: no tax arithmetic in `app/planning/`.** The planning
  layer reads from `EngineResult`; it does not compute tax. Any new
  arithmetic goes in `app/engine/section4/` under a dedicated module.
- **Pure readers for outputs.** The memo builder and workbook-tab
  builder don't compute anything; they format.
- **Seller-side KPIs** follow the same disclosure discipline as Build
  3's §338(g) handling. If §751 hot assets split character, flag the
  character split clearly; do not hide it.

### Output contract

The existing `PlanningComparison` shape (see `app/planning/models.py`)
should extend or be reused with partnership-specific rule IDs. Decision
point for the builder:

- **Option A: Reuse `PlanningComparison`** — add partnership rule IDs
  to the existing `PlanningScenario` structure. Simpler, but the KPI
  set may need to be extended (partnership step-up is inside-basis
  adjustment, not AGUB-style step-up).
- **Option B: New `PartnershipPlanningComparison`** — parallel shape
  for partnership-specific semantics. Cleaner separation, more work.

Recommendation: **Option A** with a discriminator flag on scenarios
(`scenario_type = "stock_election" | "partnership_election"`). The
downstream renderers branch on it. Saves most of the work, keeps the
schema consistent.

---

## 4. File-by-File Deliverables

Parallel to Build 3 Packages 9 + 10 + 11:

### 4.1 `app/planning/eligibility.py` — extend

Add `_classify_partnership_deal(ti: TaxInput)` that parallels
`_classify_stock_deal`. Dispatch on the existing top-level form switch
when `form == TransactionForm.PARTNERSHIP_INTEREST_SALE`.

The classifier returns a `PlanningEligibilityResult` with:

- `scenarios`: list of `RouteAvailability` entries, one per considered
  scenario:
  - Scenario §754-elected → `R-743b-Adjustment` classified as
    `AVAILABLE` (if §743(b) engine module exists) or
    `CONDITIONALLY_AVAILABLE` with gating fact
    `section_754_election` set to True
  - Scenario no §754 → `R-PSHIP-NOELECT` always `AVAILABLE`
  - Overlay §743(d) mandatory → added to both scenarios' flag set when
    `_substantial_built_in_loss_detected(ti)`
  - Tiered/merger edge cases → `CONDITIONALLY_AVAILABLE` with the
    relevant gating fact

- `in_scope=True`
- `scope_note=None` (scope is covered now)

Use the existing `RouteAvailability` enum and gating-fact machinery.

### 4.2 `app/planning/scenario_runner.py` — extend

Add a partnership dispatch branch. Given `scenario.rule_id`, run the
right engine path:

- `R-743b-Adjustment` → construct a modified `TaxInput` with
  `section_754_election=True`, run `run_engine()`, extract step-up
  from the new `sec743b` result field
- `R-PSHIP-NOELECT` → construct a modified `TaxInput` with
  `section_754_election=False`, run `run_engine()`, extract zero step-
  up (with §743(d) mandatory overlay check)
- Flag overlays: add §751 hot-asset character-split flag, §743(d)
  mandatory-adjustment flag

Reuse the existing `_extract_step_up_amount()` helper — the
`_allocation_total` fix already in place handles allocation shapes
correctly for all paths.

### 4.3 `app/planning/models.py` — extend

Add either:
- new `scenario_type` discriminator field to `PlanningScenario`, OR
- new `PartnershipScenarioKPIs` with partnership-specific KPI set

The KPI set should include:
- `buyer_inside_basis_step_up` (new for partnership)
- `buyer_npv_tax_shield` (existing, reused)
- `seller_ordinary_income_from_hot_assets` (new for §751 character split)
- `seller_capital_gain` (new — seller outside basis gain)
- `seller_total_tax` (existing)
- `review_required_flags` (existing)

### 4.4 `app/outputs/planning_memo_builder.py` — extend

Partnership scenarios need a different section header structure:

- "Election state comparison" (not "Election comparison")
- "§754 in effect" vs. "No §754 election"
- Subsection for mandatory §743(d) flag when applicable
- Subsection for §751 character split when applicable

The existing memo builder can be extended with a partnership branch,
or split into `build_stock_planning_memo` / `build_partnership_planning_memo`
with a common dispatcher. Builder's call.

### 4.5 `app/outputs/workbook_builder.py` — extend (Tab 5)

Tab 5 (Planning_Comparison) needs to handle partnership scenarios.
Same pattern — extend the existing tab or add conditional rendering.

### 4.6 Tests

New test files or extensions:

- `tests/test_planning_eligibility.py` — new tests for partnership
  classifier (~10-15 tests covering §754 in/out, §743(d) trigger,
  tiered, merger, edge cases)
- `tests/test_planning_scenario_runner.py` — new tests for partnership
  scenario execution (~10-15 tests)
- `tests/test_planning_outputs.py` — new tests for partnership memo
  and workbook rendering (~5-8 tests)

Release gate additions in `scripts/release_check.py`:
- Partnership planning eligibility test
- Partnership planning scenario runner test
- End-to-end partnership planning integration test

---

## 5. Schema Contracts

### `TaxInput` fields already present (no extension needed)

From `app/shared/models.py`:

- `transaction_form = TransactionForm.PARTNERSHIP_INTEREST_SALE`
- `target_entity_type = EntityType.PARTNERSHIP` (or `LLC_DRE` when
  taxed as partnership — though that routes differently; verify)
- `section_754_election: bool` — the election state
- `target_holds_partnership_interest: bool` — tiered partnership flag
- `partnership_merger_flag: bool` — merger edge case
- `partnership_merger_method: str | None` — merger method
- `asset_classes: list[AssetDetail]` — for §743(d) BIL threshold check
- `partnership_inside_basis: Decimal | None` (verify this exists or
  add via schema change — needed for §743(b) inside-basis delta)
- `partner_outside_basis: Decimal | None` (for seller-side gain)

### New `EngineResult` field

Add (if building §743(b) engine module per §2 Option 1):

```python
sec743b: Sec743bResult | None = None
```

Where `Sec743bResult` has:

```python
@dataclass
class Sec743bResult:
    step_up_amount: Decimal = ZERO
    inside_basis_adjustment: Decimal = ZERO
    class_allocations: list[ClassAllocation] = field(default_factory=list)
    buyer_specific: bool = True
    mandatory: bool = False   # True if triggered by §743(d)
    warnings: list[str] = field(default_factory=list)
```

### `PlanningComparison` extension

See §4.3 above.

---

## 6. Engine-Path Reconnaissance (Already Verified)

This section is the engine truth as of the commit containing this
document. The Package 14 builder does NOT need to re-verify these;
they are current as of handoff.

| Rule ID | Status | Where |
|---|---|---|
| `R-743b-Adjustment` (§754-elected) | **NOT COMPUTED** — needs new module | orchestrator.py line 73-95 (missing from both dispatch sets) |
| `R-PSHIP-NOELECT` (no §754) | COMPUTED | `app/engine/section4/partnership_no754.py` |
| `R-743b-Mandatory` (§743(d) BIL>250K) | COMPUTED | `app/engine/section4/mandatory_743d.py` |
| `R-751-HotAssets` (§751 character) | COMPUTED | `app/engine/section4/sec751_hot_assets.py` |
| `R-TIERED-743B` | ROUTE_ONLY | orchestrator.py line 90-95 |
| `R-PSHIP-MERGER-708` | ROUTE_ONLY | orchestrator.py line 90-95 |

Routing logic for partnership interest sale is at
`app/routing/engine.py:515-595` — the decision tree is:

1. Tiered? → `R-TIERED-743B` (ROUTE_ONLY)
2. Merger? → `R-PSHIP-MERGER-708` (ROUTE_ONLY)
3. §754 in effect? → `R-743b-Adjustment` ← **engine gap**
4. Else check BIL >$250K? → `R-743b-Mandatory`
5. Else → `R-PSHIP-NOELECT`

---

## 7. Test Requirements

### Per-scenario correctness tests

For each partnership scenario:
- positive step-up case (§754 elected, positive built-in gain)
- zero step-up case (no §754, no BIL trigger)
- mandatory adjustment case (no §754, BIL > $250K)
- §751 character split test (hot assets present)

### Eligibility classifier tests

- §754-elected → AVAILABLE
- No §754, no BIL → AVAILABLE (no-election scenario only)
- No §754, BIL triggered → R-PSHIP-NOELECT excluded, R-743b-Mandatory
  AVAILABLE
- Tiered → CONDITIONALLY_AVAILABLE
- Merger → CONDITIONALLY_AVAILABLE

### Anti-drift tests

Mirror Build 3: assert no tax arithmetic in `app/planning/*.py`
partnership additions. Grep-based test in release_check.

### Release gate

Add a partnership end-to-end integration test to `scripts/release_check.py`.
Target: a full deal — $50M partnership interest purchase, §754 elected,
positive BIG — produces expected §743(b) step-up, zero seller ordinary
income (no hot assets), correct KPI set.

---

## 8. ChatGPT Review Pattern

Mirror Package 13 pattern:

1. **Stage the build in 3-4 commits** — data models / engine module /
   planning layer / tests+release gates
2. **Run release check green** before each commit
3. **ChatGPT R1** — full-scope review, expect CODE-IMPACTING + TEST-
   HARDENING findings
4. **Fix and commit** — "Package 14: ChatGPT Round 1 findings implemented"
5. **ChatGPT R2** — closure verification
6. **Continue rounds until CLOSED**

Use the same classification scheme: CODE-IMPACTING / TEST-HARDENING /
FORMAT / OBSERVATION. Use the same review-prompt structure as
`magic-step-package13-review-r1.md` (available in prior session zips).

---

## 9. Integration Handoff to Claude

When Matt has a working prototype from ChatGPT/Gemini, the handoff to
Claude should include:

1. **All new/modified code** — ideally as a zip bundle or a feature
   branch on the repo
2. **Test output** — `python scripts/release_check.py` result and any
   new test file outputs
3. **Design decisions made** — especially on any of the "builder's call"
   choices above (Option A vs B on schema, split memo vs. unified, etc.)
4. **Any deviations** from this build instructions document — Matt
   may have refined scope during prototyping; Claude needs to know
5. **Any open questions or unresolved edge cases** from the prototype

Claude's integration work:
- Verify tests pass against main
- Verify release_check green
- Run ChatGPT R1 review and iterate to closure
- Update governing docs (drafting brief §5.6 or similar, CLAUDE.md §3
  build status table, Unicus integration brief §7.2 to close as
  FIXED)
- Commit with standard commit-message structure
- Push

---

## 10. Estimated Scope

- If Option 1 in §2 (engine + planning): ~6-10 developer sessions
  depending on ChatGPT review rounds
- If Option 2 in §2 (planning only, §754 route-only): ~3-5 sessions

For reference: Build 3 stock planning took Packages 9 + 10 + 11 + 12
which was roughly 8-10 sessions total with 3-5 ChatGPT rounds per
package. Partnership planning is smaller in scope (fewer scenarios)
but introduces the §743(b) engine module which is net-new math not
previously exercised.

---

## 11. Open Design Questions for Matt

These do not block the build but should be settled before building
begins:

1. **Option 1 vs. Option 2 on §743(b) engine gap** (§2 above) — my
   recommendation is Option 1
2. **Schema: extend `PlanningComparison` vs. new `PartnershipPlanningComparison`** —
   my recommendation is extend with discriminator
3. **Memo structure: unified vs. split builder** — builder's call; pick
   whichever makes tests cleaner
4. **§751 hot asset character split treatment in planning mode** — show
   as a flag on both scenarios, or as a separate KPI line in each?
5. **Scenario count at UI level** — 2 scenarios with overlays as I've
   described, or 3+ scenarios with §743(d)-triggered as its own row?
   (My take: 2 scenarios + overlays is cleaner and matches how
   practitioners think about the decision.)

---

*End of Package 14 build instructions. Questions to
decision-log §13.2 or to Matt directly.*
