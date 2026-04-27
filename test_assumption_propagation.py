# Ace Test Plan — Build 3 Planning Mode

**Version:** 1.0 — April 17, 2026 (Build 3 Close-Out)
**Purpose:** Independent agent-driven validation of Planning mode across 12 curated
fact patterns. Complements the 88 automated tests in `tests/test_planning_*.py`.

## How to run

Each pattern is a Python fixture. Ace should:

1. Build the fixture in a script similar to `run_deal.py`
2. Call `classify_eligibility(ti)` to get `PlanningEligibilityResult`
3. Call `run_scenarios(ti, eligibility)` to get `PlanningComparison`
4. Generate both outputs: `build_planning_memo(comparison, tax_input=ti)` and
   `build_workbook(er, ti, path, planning_comparison=comparison)`
5. Compare to the **Expected** block in each pattern

For each expectation that fires correctly → record PASS. For each that doesn't →
record the actual output and flag for engineering review.

## Scoring

Ace does NOT look for exact-number matches on computed KPIs (buyer NPV, leakage) —
those are engine outputs that can vary with valid computation changes. Ace verifies:

- **Structural correctness:** which routes appear as AVAILABLE vs CONDITIONAL vs
  UNAVAILABLE (these are determinate, from Section 3 rule catalog)
- **Flag correctness:** does `seller_side_kpis_complete=False` fire on §338(g)?
  Does the §336(e) RDS-missing guard trigger?
- **Ranking correctness:** does §338(g) appear in buyer-NPV ranking but NOT in
  seller-proceeds ranking?
- **Output completeness:** does the memo render all expected sections? Does Tab 5
  appear with the right content?
- **Order-of-magnitude sniff test:** buyer NPV between $0 and purchase_price/2 is
  plausible; seller leakage between $0 and purchase_price is plausible. Values
  outside these bands get flagged for review.

## The 13 patterns

### Pattern 1 — S-corp-to-PE canonical

The Package 10 / Package 11 smoke-test fixture.

| Field | Value |
|---|---|
| target_entity_type | S_CORP |
| buyer_entity_type | PARTNERSHIP (PE fund) |
| percent_acquired | 100% |
| purchase_price | $150,000,000 |
| liabilities_assumed | $20,000,000 |
| target_aggregate_tax_basis | $40,000,000 |
| s_corp_all_shareholder_consent | True |
| shareholder_list | 2 shareholders (60/40) |
| recently_disposed_stock_holders | populated |

**Expected:**
- AVAILABLE: §336(e), Plain stock
- UNAVAILABLE: §338(g) (partnership buyer), §338(h)(10) (partnership buyer)
- Both AVAILABLE routes executed; no skipped scenarios
- §336(e) ranks first by buyer NPV
- Plain stock ranks first by seller proceeds
- No `seller_side_kpis_complete=False` scenarios
- Memo contains all 8 sections (exec summary through next steps)
- Workbook Tab 5 exists; Tabs 1-4 also present

### Pattern 2 — S-corp + corporate buyer + consent (§338(h)(10) canonical)

| Field | Value |
|---|---|
| target_entity_type | S_CORP |
| buyer_entity_type | C_CORP |
| percent_acquired | 100% |
| s_corp_all_shareholder_consent | True |
| purchase_price | $150,000,000 |
| target_aggregate_tax_basis | $40,000,000 |

**Expected:**
- AVAILABLE: §338(h)(10), §338(g), Plain stock
- UNAVAILABLE: §336(e) (QSP overlap — corp buyer + 100%)
- All three AVAILABLE routes execute
- §338(g) has `seller_side_kpis_complete=False` and is EXCLUDED from
  `ranking_by_seller_proceeds` but INCLUDED in `ranking_by_buyer_npv`
- §338(g) warning in memo: "target-level tax only"; Tab 5 styles §338(g) seller
  cells in red italic

### Pattern 3 — S-corp + corporate buyer + CONSENT REFUSED

Same as Pattern 2 but `s_corp_all_shareholder_consent = False`.

**Expected:**
- AVAILABLE: §338(g), Plain stock (§338(g) remains unilateral)
- UNAVAILABLE: §338(h)(10), §336(e) (both require consent — joint-election routes)
- Consistency warning `s_corp_consent_refused` fires with corrected text — must
  NOT say "only plain stock is viable"; must affirmatively mention §338(g)
  remains available for corp buyer

### Pattern 4 — S-corp + corporate buyer + CONSENT UNKNOWN

Same as Pattern 2 but `s_corp_all_shareholder_consent = None`.

**Expected:**
- AVAILABLE: §338(g), Plain stock
- CONDITIONALLY_AVAILABLE: §338(h)(10), §336(e) (pending consent fact)
- UNAVAILABLE: (none or routes blocked by other facts)
- `eligibility.gating_facts_needed` includes `s_corp_all_shareholder_consent`
- Only AVAILABLE routes execute — conditional routes NOT executed (Build 4 work)
- Memo renders "Conditionally Available Routes" section with gating facts list

### Pattern 5 — §336(e) WITH RDS holder data (complete)

Same as Pattern 1 with RDS holder data populated.

**Expected:**
- §336(e) executes cleanly, produces positive buyer NPV and positive seller leakage
- No `structurally_unreliable` skip
- Step-up amount ≈ purchase_price + liabilities - pre-deal basis = $170M - $40M = $130M
- Buyer NPV between $0 and purchase_price * 0.15

### Pattern 6 — §336(e) WITHOUT RDS holder data (pathology test)

Same as Pattern 1 but `recently_disposed_stock_holders = None`.

**Expected:**
- §336(e) scenario executes but is marked `executed=False` with
  `skip_reason` containing "structurally unreliable"
- KPIs zeroed on the skipped §336(e) scenario (no negative numbers displayed)
- Plain stock still runs normally
- Memo per-route detail shows §336(e) as "Not executed" with the reason
- Workbook Tab 5 shows §336(e) in the Skipped Scenarios section

### Pattern 7 — C-corp consolidated sub to corporate buyer

| Field | Value |
|---|---|
| target_entity_type | C_CORP |
| seller_type | CONSOLIDATED_GROUP |
| consolidated_group_status | True |
| buyer_entity_type | C_CORP |
| percent_acquired | 100% |
| purchase_price | $100,000,000 |

**Expected:**
- AVAILABLE: §338(h)(10) (C-corp consolidated-sub variant), §338(g), Plain stock
- UNAVAILABLE: §336(e) (QSP overlap)
- §338(g) seller-side flag = False; excluded from seller ranking

### Pattern 8 — Partnership interest sale (out of scope for Build 3)

| Field | Value |
|---|---|
| target_entity_type | PARTNERSHIP |
| transaction_form | PARTNERSHIP_INTEREST_SALE |

**Expected:**
- `eligibility.in_scope = False`
- `eligibility.scope_note` populated
- `comparison.scenarios = []`
- Rankings empty
- Memo shows "Planning Mode Not Applicable" section, no comparison table
- Workbook Tab 5 contains scope note only

### Pattern 9 — Stale election_made regression test

Take Pattern 1, set `election_made = SEC_754`.

**Expected:**
- Eligibility unaffected — same routes as Pattern 1
- Scenario runner EXECUTES both AVAILABLE routes (no blocking)
- No consistency ERRORs about election/entity mismatch
- Consistency validator runs against normalized input (`election_made=NONE`)

### Pattern 10 — Consistency ERROR blocks all scenarios

Take Pattern 1, set `percent_acquired = 150`.

**Expected:**
- Consistency issues include an ERROR rule `percent_acquired_above_100`
- ALL scenarios marked `executed=False` with skip_reason citing consistency errors
- KPIs zeroed across all scenarios
- Memo Flags section shows the ERROR prominently

### Pattern 11 — High gain-ratio WARN (plausibility)

Take Pattern 1, set `target_aggregate_tax_basis = $1,000,000` (→ 150x ratio).

**Expected:**
- Consistency issues include WARN rule `gain_ratio_very_high`
- Scenarios still execute (WARN doesn't block)
- Warning attached to every executed scenario
- Memo Flags section includes the warning

### Pattern 12 — Direct asset sale (corporate seller)

| Field | Value |
|---|---|
| target_entity_type | C_CORP |
| transaction_form | ASSET_SALE |
| percent_acquired | 100% |

**Expected:**
- `eligibility.in_scope = False` (planning mode covers stock deals only in Build 3)
- Scope note explains deferral
- Memo and Tab 5 show the scope note

### Pattern 13 — Foreign buyer (baseline pin for F-1)

Pins current shipped behavior for foreign buyers. This pattern is explicitly a
baseline guardrail for tracked follow-up **F-1** (decision log §4.5): a foreign
entity classified as a corporation under U.S. tax rules *can* be a §338 purchaser,
but Build 3 routing/engine.py and planning/eligibility.py both treat
`EntityType.FOREIGN` as non-corporate. When F-1 is eventually implemented, this
test's expected values will change — but until then, the current behavior must hold.

| Field | Value |
|---|---|
| target_entity_type | C_CORP |
| buyer_entity_type | FOREIGN |
| transaction_form | STOCK_SALE |
| seller_type | INDIVIDUAL (or equivalent non-consolidated) |
| percent_acquired | 100% |
| purchase_price | $100,000,000 |

**Expected (current baseline, pre-F-1):**
- §338(g), §338(h)(10): UNAVAILABLE — classifier reasons cite non-corporate buyer
- §336(e): AVAILABLE or UNAVAILABLE per standard §336(e) eligibility logic
  (buyer corp status is not a §336(e) requirement), ignoring F-1
- Plain stock sale: AVAILABLE
- No crashes; `ranking_by_buyer_npv` and `ranking_by_seller_proceeds` populated
  with whatever AVAILABLE routes actually executed
- Memo surfaces the UNAVAILABLE §338 routes with the "buyer not corporate" reason

**When F-1 lands:** this pattern's expected will flip §338(g) from UNAVAILABLE to
AVAILABLE (conditional on buyer being a per-se corp under Reg. §301.7701-2(b)).
Update both the classifier and this pattern in the same change.

## Findings Protocol

When Ace finds a discrepancy:

1. Record the fixture + the unexpected output
2. Classify: **structural** (wrong routes/flags), **KPI** (out-of-band numbers),
   **output** (rendering), **crash** (exception)
3. Check against decision log §4.5 "Delivered capabilities" — is the discrepancy
   a real defect or a scope-boundary misunderstanding?
4. File in the style of prior Ace reports (§6 Agent Testing Report)

## Expected findings budget

Based on the pattern of prior testing:
- Build 1 Ace testing: 0 engine bugs across 87 patterns
- Build 2 Ace testing: 0 engine bugs across deferred-path patterns
- Build 3 expected: ≤2 defects across 13 patterns (mostly rendering/output-layer edge cases)

Any crashes, zero-KPI-where-positive-expected, or routes appearing in wrong bucket
warrant immediate engineering attention.

---

*This test plan is deliberately structured around the Planning-mode contract,
not Section 4 computation correctness (which is already covered by 157 Build 1/2
release-gate tests). Its purpose is to pressure-test the new orchestration layer,
output renderers, and edge-case handling added in Build 3.*
