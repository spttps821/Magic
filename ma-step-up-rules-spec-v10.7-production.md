# M&A Tax Basis Step-Up: Unified Rules Specification — v10.7

## Document Purpose

This is the authoritative technical knowledge base for a deterministic U.S. federal income tax M&A step-up computation engine. It consolidates rule definitions, computation formulas, allocation mechanics, amortization/depreciation schedules, seller tax cost chains, edge cases, and intake routing into a single reference. Every rule is linked to primary authority.

**Version:** 10.7 — Production (April 2026)
**Law basis:** U.S. federal income tax, current law as of 2026 (post-OBBBA).
**Not in scope:** State/local tax (except conformity matrix in Appendix D), international tax, ASC 740/book-tax, valuation methodology, negotiation strategy.
**Disclaimer:** Phase 0 directional guidance only. Not a substitute for professional tax advice. All computations flagged `review_required: true` require human tax professional review before reliance.

---

## Table of Contents

1. [Decision Tree](#1-decision-tree)
2. [Input Schema](#2-input-schema)
3. [Rule Catalog](#3-rule-catalog)
4. [Computation Formulas](#4-computation-formulas)
5. [Section 1060 Residual Method Allocation Waterfall](#5-section-1060-residual-method-allocation-waterfall)
6. [Buyer Amortization and Depreciation](#6-buyer-amortization-and-depreciation)
7. [Seller Tax Cost](#7-seller-tax-cost)
8. [Transaction Cost Treatment](#8-transaction-cost-treatment)
8A. [Open vs. Closed Transaction — Contingent Consideration](#8a-open-vs-closed-transaction)
8B. [Section 382 Interaction with Step-Up Elections](#8b-section-382-interaction)
9. [No-Step-Up and False Friends](#9-no-step-up-and-false-friends)
10. [Edge Cases and Warning Flags](#10-edge-cases-and-warning-flags)
11. [Rule Interaction Matrix](#11-rule-interaction-matrix)
12. [Intake Question Routing](#12-intake-question-routing)
13. [Worked Examples](#13-worked-examples)
14. [Authority Index](#14-authority-index)
15. [Implementation Notes](#15-implementation-notes)
A. [Election Deadlines Reference](#appendix-a-election-deadlines-reference)
B. [Test Vectors](#appendix-b-test-vectors-summary)
C. [Edge Case Stress Tests](#appendix-c-edge-case-stress-tests)
D. [State Tax Conformity Matrix](#appendix-d-state-tax-conformity-matrix)

---

## 1. Decision Tree

### Step 1: Transaction Form Routing

```
START
│
├─ Direct Asset Acquisition (excluding partial SMLLC sales — see DE section below)
│  └─ Result: FULL INSIDE STEP-UP
│     Rule: R-1060-1, R-DE-1
│     Minimum facts: asset sale, trade or business, purchase price,
│     liabilities, asset classes, parties
│
├─ Stock Acquisition (C corp or S corp target)
│  │
│  ├─ Plain stock sale, NO election
│  │  └─ Result: NO INSIDE STEP-UP (buyer gets outside basis in stock only)
│  │     Rule: R-STOCK-NOELECT
│  │
│  ├─ Section 338(g) election
│  │  └─ Result: FULL INSIDE STEP-UP (deemed asset sale at target level)
│  │     Rule: R-338G-1
│  │     Prerequisite: Buyer is a corporation; 80%+ acquired by purchase
│  │     in 12 months; timely election
│  │
│  ├─ Section 338(h)(10) election
│  │  └─ Result: FULL INSIDE STEP-UP (deemed asset sale; single level tax)
│  │     Rule: R-338H10-1
│  │     Prerequisite: Seller is consolidated group/affiliate or S corp
│  │     shareholders; 80%+ acquired by purchase; joint election;
│  │     all S corp shareholders consent
│  │
│  ├─ Section 336(e) election
│  │  └─ Result: FULL INSIDE STEP-UP (deemed asset sale; buyer need not
│  │     be a corporation)
│  │     Rule: R-336E-1
│  │     Prerequisite: Seller is domestic corp or S corp shareholders;
│  │     80%+ disposed in 12 months; joint election by seller and target;
│  │     all S corp shareholders consent
│  │
│  ├─ Stock purchase followed by Section 332 liquidation
│  │  └─ Result: CARRYOVER BASIS (no step-up)
│  │     Rule: R-332-1
│  │     Warning: This is a common false-friend
│  │
│  └─ Stock purchase followed by taxable liquidation (Section 331)
│     └─ Result: STEP-UP AT BUYER LEVEL
│        Rule: R-331-LIQ
│
├─ Disregarded Entity (SMLLC) Transactions
│  │
│  ├─ Sale of SMLLC interest (100% — buyer becomes sole owner)
│  │  └─ Result: FULL INSIDE STEP-UP (treated as asset sale for tax)
│  │     Rule: R-DE-1
│  │     Authority: Rev. Rul. 99-5; Reg. §301.7701-3
│  │
│  ├─ Partial SMLLC interest sale (buyer acquires <100%)
│  │  └─ Result: SPLIT — deemed asset sale + deemed §721 partnership formation
│  │     Rule: R-DE-1 (partial sale path — split basis, NOT full step-up)
│  │     Seller: recognizes gain on deemed sale of undivided interest in each asset
│  │     Both: deemed to contribute assets to new partnership (tax-free under §721)
│  │     New partnership has split basis: seller carryover + buyer cost
│  │
│  ├─ Two-member LLC buyout (one member buys out the other)
│  │  └─ Result: BIFURCATED — seller = §741 partnership interest sale;
│  │     buyer = deemed liquidation + asset purchase
│  │     Rule: Section 10.6, G-18 (Rev. Rul. 99-6)
│  │     Seller: §751 ordinary + §741 capital; Buyer: split basis (§732(b) + cost)
│  │
│  └─ Check-the-box election (conversion)
│     └─ Result: DEPENDS ON DIRECTION
│        If corp→DRE: deemed liquidation; step-up if taxable
│        If DRE→corp: deemed contribution under §351; generally carryover
│        Rule: R-CTB-1
│
├─ Partnership / LLC Taxed as Partnership
│  │
│  ├─ Direct asset sale by partnership
│  │  └─ Result: FULL INSIDE STEP-UP
│  │     Rule: R-1060-1
│  │
│  ├─ Partnership interest sale, Section 754 election IN EFFECT
│  │  └─ Result: BUYER-SPECIFIC INSIDE STEP-UP
│  │     Rule: R-743b-Adjustment, R-755-Allocation
│  │
│  ├─ Partnership interest sale, NO Section 754 election
│  │  │
│  │  ├─ Substantial built-in loss exists (>$250K)
│  │  │  └─ Result: MANDATORY BUYER-SPECIFIC ADJUSTMENT (decrease only)
│  │  │     Rule: R-743b-Mandatory
│  │  │
│  │  └─ No substantial built-in loss
│  │     └─ Result: NO INSIDE STEP-UP
│  │        Rule: R-PSHIP-NOELECT
│  │        Warning: Buyer gets outside basis only
│  │
│  ├─ Distribution of property by partnership
│  │  └─ Result: PARTNERSHIP-LEVEL ADJUSTMENT (if §754 in effect or
│  │     substantial basis reduction)
│  │     Rule: R-734b-Adjustment
│  │
│  ├─ Tiered partnership interest sale (target owns lower-tier partnership interest)
│  │  └─ Result: CASCADING §743(b) ADJUSTMENTS through tiers
│  │     Rule: R-TIERED-743B
│  │     Prerequisite: §754 election at EACH tier; requires liquidation-value
│  │     method at each level
│  │     WARNING: ALWAYS review_required
│  │
│  └─ Partnership merger (assets-over or assets-up)
│     └─ Result: DEPENDS ON METHOD — may trigger §743(b) and/or §734(b)
│        Rule: R-PSHIP-MERGER-708
│        WARNING: ALWAYS review_required
│
└─ Non-Step-Up Transactions (must be identified and rejected)
   │
   ├─ Section 332 liquidation → CARRYOVER BASIS
   ├─ Section 351 contribution → CARRYOVER BASIS
   ├─ Section 368 reorganization → CARRYOVER BASIS
   ├─ Forward merger (qualifying) → CARRYOVER BASIS
   ├─ Reverse merger (qualifying §368(a)(2)(E)) → CARRYOVER BASIS
   ├─ Triangular merger (qualifying) → CARRYOVER BASIS
   │  Rule: R-NONSTEPUP-1
   │
   ├─ Reverse merger (NON-qualifying — fails COI/COBE)
   │  └─ Result: TAXABLE stock purchase → §338 election may be available
   │     Rule: Section 10.6, G-8; then route to R-338G-1 or R-338H10-1
   │
   └─ Pre-sale F reorganization (S corp restructuring)
      └─ Result: FACILITATES step-up via post-F-reorg asset or interest sale
         Rule: R-FREORG-1
         NOTE: F reorg alone does NOT produce a step-up; it restructures
         the entity to enable a subsequent taxable transaction (asset sale,
         LLC interest sale, or §338(h)(10) election).
```

### Step 2: Within Each Regime — Key Sub-Routing

For stock acquisitions where an election is contemplated:

```
Is buyer a corporation?
├─ Yes → 338(g) or 338(h)(10) available
│  Is seller a consolidated group member or S corp?
│  ├─ Yes → 338(h)(10) available (preferred; single level tax)
│  └─ No → 338(g) available (double tax warning)
│
└─ No (buyer is partnership, individual, PE fund, etc.)
   → 338 NOT available
   → 336(e) may be available if seller qualifies
   → Check-the-box conversion may be alternative path

OVERLAP RULE (Reg. §1.336-1(b)(6)):
If a transaction qualifies as BOTH a qualified stock disposition (§336(e))
AND a qualified stock purchase (§338(d)(3)), the transaction is treated as
a QSP — NOT a QSD. This means §338 rules govern, and §336(e) is unavailable.
The engine must check this BEFORE routing to §336(e).

CRITICAL CLARIFICATION — Partnership buyer:
  The overlap rule ONLY blocks §336(e) if the transaction is ALSO a QSP.
  A QSP requires a "purchasing corporation" (§338(d)(1)).
  If the buyer is a partnership (e.g., PE fund vehicle), the buyer CANNOT
  make a QSP, so the overlap rule does NOT apply.
  Result: §336(e) IS available when buyer is a partnership.
  Authority: Reg. §1.336-1(b)(6)(ii)(A); §338(d)(1)

§351 CHECK — Must test BEFORE determining QSP eligibility:
  If Target stock is acquired in a §351 exchange (even with boot),
  NONE of the stock is "purchased" per §338(h)(3)(A)(ii).
  A §351 exchange with boot is still a §351 exchange — boot does
  not convert the acquisition into a "purchase."
  The engine must test:
    (a) Was ANY acquirer stock/equity issued to the Target sellers?
    (b) If yes, do the transferors (as a group) have 80% control of the
        acquiring corporation under §368(c) immediately after the exchange?
    (c) If both (a) and (b) = yes → §351 applies → NO QSP → NO §338
  "BUSTED §351": If the transferors do NOT have 80% control, §351 fails,
    and the acquisition IS a taxable "purchase" eligible for QSP.
    Authority: Reg. §1.338-3(b)(3)(iv), Example 1

  PARTNERSHIP DISTINCTION: §351 ONLY applies to transfers to CORPORATIONS.
    Equity rollovers into partnerships are governed by §721 (not §351).
    §721 has no control requirement and does NOT block a QSP or QSD.
    A seller rolling 25% into a PE fund's partnership acquisition vehicle
    does NOT create a §351 issue — but MAY trigger §197(f)(9) anti-churning
    if the rollover exceeds 20%. Authority: §351(a); §721(a)

12-MONTH QSP WINDOW:
  A NEW 12-month period begins with EACH purchase of Target stock.
  The engine must test every purchase date as a potential start date.
  If any 12-month period contains purchases totaling 80%+ of Target
  stock, a QSP has occurred. Earlier purchases outside the window
  are "nonrecently purchased stock" (NRPS). For §338(g), NRPS uses ORIGINAL
  basis in AGUB unless the buyer makes an OPTIONAL gain recognition election (GRE).
  For §338(h)(10), the GRE is AUTOMATIC — NRPS basis is stepped up to FMV.
  See Section 4.3 for the automatic GRE rule and worked example.
  Authority: §338(h)(1); Reg. §1.338-1(c); Reg. §1.338-5(b), (c)
```

For partnership interest acquisitions:

```
Does partnership have §754 election in effect?
├─ Yes → §743(b) adjustment applies
│  Does partnership hold §751 hot assets?
│  ├─ Yes → Seller has ordinary income; 743(b) allocated per §755
│  │  Does partnership hold §197 intangibles subject to anti-churning?
│  │  ├─ Yes → Amortization may be disallowed on stepped-up portion
│  │  └─ No → Standard amortization applies
│  └─ No → Standard §755 allocation
│
└─ No
   Is there a substantial built-in loss (>$250K)?
   ├─ Yes → Mandatory §743(b) adjustment (decrease only)
   └─ No → No inside step-up; advise on §754 election benefit
```

---

## 2. Input Schema

### Gating Inputs (required for regime determination)

| input_name | description | data_type | affects | example_values |
|---|---|---|---|---|
| transaction_form | Legal form of the transaction | enum | eligibility | "asset_sale", "stock_sale", "partnership_interest_sale", "smllc_interest_sale", "merger", "other" |
| target_entity_type | Federal tax classification of target | enum | eligibility, computation | "c_corp", "s_corp", "partnership", "disregarded_entity", "other" |
| buyer_entity_type | Federal tax classification of buyer | enum | eligibility (338 requires corp buyer) | "c_corp", "s_corp", "partnership", "individual", "disregarded_entity" |
| seller_type | Federal tax classification of seller | enum | seller cost, election eligibility | "c_corp", "s_corp_shareholders", "consolidated_group", "partnership", "individual" |
| percent_acquired | Percentage of target acquired (by vote and value for stock; by interest for partnership) | float | eligibility (80% threshold for 338/336(e)) | 100.0, 80.0, 50.0 |
| percent_recently_purchased_stock | Percentage of stock acquired in the QSP (recently purchased stock) | float | ADSP/AGUB gross-up computation | 80.0 |
| percent_nonrecently_purchased_stock | Percentage of stock owned before the QSP (nonrecently purchased stock) | float | AGUB computation with GRE | 10.0 |
| basis_nonrecently_purchased_stock | Buyer's historic basis in NRPS (before any GRE) | numeric | AGUB computation; GRE gain calculation | 1000000 |
| prior_year_RBIG_carryover | Recognized built-in gain carryover from prior year(s) under §1.1374-2(c) | numeric | §1374 PLĀ computation | 0, 10400 |
| prior_year_RBIG_carryover_ordinary | Ordinary income portion of prior-year RBIG carryover | numeric | §1374 character allocation | 0, 8000 |
| prior_year_RBIG_carryover_capital | Capital gain portion of prior-year RBIG carryover | numeric | §1374 character allocation | 0, 2400 |
| consolidated_group_status | Whether target is a member of a consolidated group | boolean | 338(h)(10) eligibility, intercompany/ELA issues | true, false |
| election_made | Which tax election is being made or contemplated | enum | regime determination | "338g", "338h10", "336e", "754", "none", "unknown" |
| s_corp_all_shareholder_consent | Whether all S corp shareholders consent to election | boolean | 338(h)(10) and 336(e) validity | true, false |
| section_754_election | Whether §754 election is in effect for the partnership | boolean | 743(b) availability | true, false |
| post_acquisition_action | Any planned post-closing restructuring | enum | step-up vs carryover | "section_332_liquidation", "section_331_liquidation", "ctb_election", "merger", "none" |
| consideration_mix | Components of total consideration | enum | installment method, contingent consideration routing | "all_cash", "cash_plus_note", "cash_plus_earnout", "cash_note_earnout", "stock_plus_cash" |
| related_party_status | Whether buyer and seller are related parties under §267/§707 | boolean | anti-churning, §336(e) exclusion, loss disallowance | true, false |
| pre_closing_distribution | Whether target made distributions before closing | boolean | affects basis, E&P, potential §304 issues | true, false |
| closing_timing | Whether closing is simultaneous or deferred | enum | tax year allocation, interim operations | "simultaneous", "deferred", "sign_then_close" |
| seller_buyer_cross_ownership | Seller's ownership interest in buyer (including §318 attribution) | float | §304 related party redemption flag | 0, 55.0 |
| buyer_nol_carryforwards | Whether buyer has significant NOL carryforwards | boolean | §384 limitation, §382 interaction | true, false |
| qsbs_eligible | Whether target stock qualifies as QSBS under §1202 | boolean | §1202/§1045 seller gain exclusion/rollover | true, false |

### Computational Inputs (required for step-up amount)

| input_name | description | data_type | affects | example_values |
|---|---|---|---|---|
| purchase_price | Total stated consideration (cash + FMV of property + notes) | numeric | ADSP/AGUB, allocation, seller gain | 50000000 |
| liabilities_assumed | Liabilities assumed by buyer | numeric | ADSP/AGUB, allocation, seller amount realized | 10000000 |
| liabilities_recourse | Recourse liabilities (subset of liabilities_assumed) | numeric | §752 allocation for partnerships | 6000000 |
| liabilities_nonrecourse | Nonrecourse liabilities (subset of liabilities_assumed) | numeric | §752 allocation for partnerships | 4000000 |
| contingent_consideration | Earnouts, escrows, milestones | object | timing, allocation adjustment | {"type": "earnout", "max_amount": 5000000, "fmv_ascertainable": true, "estimated_fmv": 3000000} |
| transaction_costs_buyer | Buyer's transaction costs | numeric | AGUB, basis | 500000 |
| transaction_costs_seller | Seller's transaction costs | numeric | amount realized, gain | 300000 |
| transaction_date | Date of acquisition/disposition | date | depreciation convention, bonus dep %, election deadlines | "2026-06-15" |
| transaction_year | Tax year of transaction | integer | bonus depreciation rate, time-sensitive rules | 2026 |

### Asset-Level Inputs (required for allocation and amort/dep)

| input_name | description | data_type | affects | example_values |
|---|---|---|---|---|
| asset_classes | List of asset classes with FMV and tax basis | list of objects | allocation, gain per asset, amort/dep | [{"class": "V", "description": "Equipment", "fmv": 10000000, "tax_basis": 3000000, "macrs_class": "7_year", "depreciation_taken": 2000000}] |
| target_aggregate_tax_basis | Total tax basis of all target assets | numeric | gain computation, 743(b) calculation | 20000000 |

### Seller-Specific Inputs (required for seller tax cost)

| input_name | description | data_type | affects | example_values |
|---|---|---|---|---|
| shareholder_list | Shareholders/partners with ownership % and basis | list of objects | pass-through, deemed liquidation gain | [{"name": "A", "pct": 50, "stock_basis": 5000000}] |
| s_corp_built_in_gain | REMAINING net unrealized built-in gain (NUBIG_at_S_election − cumulative prior-year NRBIG). This is the NUBIG LIMIT for the current year's §1374 computation. | numeric | §1374 three-part limitation (NUBIG cap) | 8000000 |
| s_corp_recognition_period_remaining | Whether target is still within §1374 recognition period (5 years from S election) | boolean | BIG tax applicability | true |
| s_corp_taxable_income_as_C_corp | Target's taxable income for the deemed-sale year computed as if it were a C corp (the TAXABLE INCOME LIMITATION) | numeric | §1374 three-part limitation | 20000000 |
| s_corp_NUBIG_at_election | Original NUBIG measured at S-election date (before any prior-year reductions) | numeric | §1374 NUBIG cap computation; distinguishes from §382 NUBIG | 15000000 |
| s_corp_cumulative_prior_NRBIG | Sum of NRBIG recognized in all prior years of the recognition period | numeric | Reduces remaining NUBIG: s_corp_built_in_gain = NUBIG_at_election − this amount | 0 |
| target_nols | Net operating losses available | numeric | offset against deemed sale gain | 0 |
| partnership_inside_basis_share | Buyer's share of partnership's adjusted basis in assets | numeric | §743(b) computation | 15000000 |
| partnership_allocation_method | Whether partnership uses pro rata or special allocations | enum | §743(b) liquidation value computation | "pro_rata", "special_allocations", "waterfall" |
| partnership_capital_account | Buyer's capital account balance (if stepping into seller's shoes) | numeric | Liquidation value method | 6000000 |
| partnership_profits_interest_pct | Buyer's profits interest percentage (may differ from capital %) | float | Liquidation value method — required when allocations are non-pro-rata | 25.0 |
| partnership_has_704c_property | Whether partnership holds §704(c) contributed property | boolean | §704(c)/§743(b) interaction flag | true, false |
| target_has_subsidiaries | Whether target owns stock of subsidiaries | boolean | §338-8 consistency rules | true, false |
| subsidiary_ownership_details | Ownership % and entity type of each subsidiary | list of objects | §338-8 consistency; tiered acquisition mechanics | [{"name": "Sub1", "pct": 100, "type": "c_corp"}] |
| contingent_consideration_type | Classification of contingent consideration for open/closed determination | enum | Open vs closed transaction routing | "stated_max_price", "fixed_period", "neither", "none" |
| C_corp_NOL_carryforward | C corp NOL carryforward available to offset §1374 BIG tax | numeric | §1374 BIG tax reduction; subject to §382 limitation | 500000 |
| C_corp_CL_carryforward | C corp capital loss carryforward from C corp years | numeric | §1374 BIG tax reduction (capital gain component only) | 200000 |
| C_corp_credit_carryforward | C corp §39 general business credit carryforwards ONLY (e.g., R&D credit). FTCs are NOT allowed (§1374(b)(3)(A); Reg. §1.1374-6(a)). Minimum tax credits under §53 are no longer available (fully refunded by 2021 per §53(e)). | numeric | §1374 BIG tax credit offset | 100000 |
| section_382_limitation | Pre-existing §382 annual limitation (if applicable) | numeric | Limits NOL usage against §1374 BIG tax | 800000 |
| section_382_applies | Whether pre-change NOLs are subject to §382 limitation | boolean | §382/§1374 interaction | true, false |
| section_382_NUBIG | NUBIG measured immediately BEFORE the ownership change (for §382(h) expansion) — may differ from §1374 NUBIG | numeric | §382(h)(1)(A) RBIG increase of annual limitation | 12000000 |
| target_has_qsub | Whether S corp target owns a QSub | boolean | QSub look-through in §338(h)(10) — deemed sale is of QSub's assets | true, false |
| trade_or_business_flag | Whether partnership assets constitute a trade or business | boolean | Mandatory residual method for §755 allocation per Reg. §1.755-1(a)(2) | true, false |
| seller_guarantee_on_debt | Amount of recourse debt personally guaranteed by selling partner | numeric | §752 allocation; guarantee may terminate on sale | 1000000 |
| section_351_stock_issued | Whether buyer issued stock/equity to Target sellers as part of consideration | boolean | §351 control-group check; may block QSP | true, false |
| seller_rollover_pct | Seller's equity rollover percentage into buyer entity | float | §197(f)(9) anti-churning threshold (>20%) | 22.0 |
| ELA_amount | Excess Loss Account in consolidated group | numeric | Triggered on deconsolidation; may be ordinary income | -5000000 |
| deferred_intercompany_gain | Deferred gain from prior intercompany transactions (Reg. §1.1502-13) | numeric | Triggered on deconsolidation; adds to taxable income | 3000000 |
| target_holds_partnership_interest | Whether target owns an interest in a lower-tier partnership | boolean | Tiered §743(b) cascading adjustment routing | true, false |
| partnership_merger_flag | Whether the transaction involves a partnership merger (assets-over or assets-up) | boolean | Partnership merger routing under §708; Reg. §1.708-1(c) | true, false |
| partnership_merger_method | Partnership merger form (assets-over or assets-up) | enum | R-PSHIP-MERGER-708 computation method | "assets_over", "assets_up" |
| lower_tier_section_754_election | Whether the lower-tier partnership has a §754 election in effect | boolean | R-TIERED-743B cascading computation | true, false |
| lower_tier_asset_classes | Lower-tier partnership asset FMV/basis detail | list of objects | R-TIERED-743B allocation | [{"name": "Building", "FMV": 5000000, "basis": 2000000}] |
| upper_tier_share_of_lower_tier_liabilities | Upper-tier partnership's share of lower-tier liabilities | numeric | R-TIERED-743B outside basis computation | 3000000 |
| lower_tier_704c_layers | Lower-tier §704(c) contributed-property layers | list of objects | R-TIERED-743B hypothetical sale allocations | [{"asset": "Building", "contributor": "D", "built_in_gain": 2000000}] |
| recently_disposed_stock_holders | List of purchaser objects for §336(e). Required object fields: holder_id, pct_rds, rds_cost_excl_acq_costs, rds_acq_costs, related_person_group_id, is_80_pct_purchaser. | list of objects | §336(e) GRD_all / AGUB per Reg. §1.336-4 | [{"holder_id":"A","pct_rds":70.0,"rds_cost_excl_acq_costs":700,"rds_acq_costs":25,"related_person_group_id":"Agrp","is_80_pct_purchaser":false}] |
| nonrecently_disposed_stock_holders | List of NRDS holders per Reg. §1.336-1(b)(18). Required object fields: holder_id, pct_nrds, historic_basis_nrds, is_80_pct_purchaser, is_related_to_80_pct_purchaser, gre_made, related_person_group_id. Optional: basis_amount_nrds_override (for holders with effective GRE but no holder-level RDS). | list of objects | §336(e) basis of NRDS / GRE logic per Reg. §1.336-4(c)(1)-(3) | [{"holder_id":"A","pct_nrds":8.0,"historic_basis_nrds":40,"is_80_pct_purchaser":false,"is_related_to_80_pct_purchaser":false,"gre_made":true,"related_person_group_id":"Agrp"}] |
| percent_recently_disposed_stock | Aggregate percent of recently disposed stock. Single-purchaser §336(e) simplification ONLY. | float | §336(e) single-purchaser simplification | 80.0 |
| percent_nonrecently_disposed_stock | Aggregate percent of nonrecently disposed stock. Single-purchaser §336(e) simplification ONLY. | float | §336(e) single-purchaser simplification | 10.0 |
| basis_nonrecently_disposed_stock | Historic basis of nonrecently disposed stock. Single-purchaser §336(e) simplification ONLY. | numeric | §336(e) single-purchaser simplification | 40 |

**§336(e) schema compatibility note:** The aggregate fields percent_recently_disposed_stock,
percent_nonrecently_disposed_stock, and basis_nonrecently_disposed_stock are defined for
single-purchaser / single-NRDS-holder cases only. For multi-purchaser or non-80-percent-
purchaser computations, the engine MUST use the per-holder list objects above. Authority:
Reg. §1.336-4(c)(1)-(3).

**NRDS holder with effective GRE but no holder-level RDS:** If a holder is automatically
deemed or affirmatively treated as having made GRE but has no holder-level recently disposed
stock from which to compute the basis amount, the engine must require basis_amount_nrds_override
and set review_required = true, or hard-block pending practitioner input. The engine must NOT
fabricate a basis amount from unrelated holders' RDS. Authority: Reg. §1.336-4(c)(1).

### Toggle / Assumption Inputs

| input_name | description | data_type | default | affects |
|---|---|---|---|---|
| discount_rate | Discount rate for NPV of tax shield | float | 0.08 | NPV of step-up benefit |
| include_npv | Whether to compute NPV of buyer deductions | boolean | true | output scope |
| include_seller_cost | Whether to compute seller tax cost | boolean | true | output scope |
| federal_corporate_rate | Corporate tax rate assumption | float | 0.21 | entity-level tax |
| federal_capital_gains_rate | Individual capital gains rate | float | 0.20 | shareholder-level tax |
| federal_ordinary_rate | Individual ordinary income rate | float | 0.37 | recapture, hot assets |
| niit_rate | Net investment income tax rate | float | 0.038 | applies to passive sellers |
| niit_applicable | Whether NIIT applies to seller | boolean | false | seller cost |

---

## 3. Rule Catalog

**CANONICAL FORMULA PRINCIPLE:** Section 4 is the SOLE source of truth for executable
computation formulas. Rule Catalog entries describe routing, required inputs, and
qualitative behavior. They do NOT contain independent arithmetic. Each computation rule
includes a `computation_ref:` pointer to its canonical Section 4 formula block. If any
text in Section 3 conflicts with Section 4, Section 4 controls. Rule Catalog
`required_facts` must also be canonical: every entry must be an exact Section 2
`input_name`, not a descriptive placeholder or a cross-reference to another rule's
input set.

**NARROW EXCEPTION — R-755-Allocation:** R-755-Allocation is the canonical §755 allocation
submodule expressly incorporated by Section 4.5 Step 6. Its `required_facts` must still be
exact Section 2 `input_name` values, but its detailed allocation mechanics may remain in
Section 3 unless and until they are migrated into a dedicated Section 4 subsection for §755
allocation mechanics. All other computation rules must remain metadata-only in Section 3 and
defer to Section 4 for executable arithmetic.

### R-1060-1: Direct Taxable Asset Acquisition

```yaml
rule_id: R-1060-1
computation_ref: "Section 4.1"
title: Direct Taxable Asset Acquisition — Section 1060
category: Asset Acquisition
transaction_forms:
  - Direct asset sale
  - SMLLC interest sale (deemed asset sale)
  - Partnership asset sale
entity_types:
  - C corp
  - S corp
  - Partnership
  - SMLLC
  - Individual
step_up_result: full_inside_step_up
buyer_benefit_location: asset_level
required_facts:
  - transaction_form
  - trade_or_business_flag
  - purchase_price
  - liabilities_assumed
  - asset_classes
  - transaction_costs_buyer
  - transaction_costs_seller
  - contingent_consideration
required_facts_notes:
  - "trade_or_business_flag must be true for §1060 residual method to apply."
  - "asset_classes must include FMV detail for allocation."
  - "contingent_consideration is required only if present."
gating_questions:
  - "Is the transaction a direct sale of assets constituting a trade or business?"
positive_conditions:
  - Buyer acquires assets constituting a trade or business
  - Taxable transaction (not a §351, §332, or §368 nonrecognition event)
  - Applicable asset acquisition under §1060(c)
negative_conditions:
  - Transaction qualifies as nonrecognition under §351, §332, or §368
  - Not a trade or business (§1060 does not apply; allocation still required but not under residual method)
  - Related party anti-abuse rules disqualify treatment
default_if_no_election: N/A (no election required for direct asset acquisition)
available_elections: None (§1060 applies automatically to applicable asset acquisitions)
mandatory_adjustments:
  - Residual method allocation under §1060/Reg. §1.338-6
  - Contingent consideration adjustment when fixed/paid
  - Transaction cost capitalization per §263(a)-5
computation_overview: >
  See Section 4.1 for the canonical buyer-basis, seller amount-realized, and
  Section 1060 residual-allocation computation.
seller_tax_cost_effect: >
  Gain/loss computed per asset. Character determined per asset: ordinary recapture under
  §1245/§1250/§291, then §1231 gain for trade/business property held >1 year,
  capital gain only for true capital assets (§1221). Hot asset rules apply if seller
  is partnership (§751). §197 intangibles: §1245 recapture up to amortization,
  then §1231 for remainder.
buyer_amortization_depreciation_effect: >
  Stepped-up basis recovered per asset class: §168 MACRS for tangible property,
  §197 15-year SL for intangibles, no recovery for non-depreciable assets.
exceptions_and_traps:
  - Anti-churning under §197(f)(9) may deny amortization of stepped-up intangible basis
  - Related party rules under §267, §707, §1239 may recharacterize gain or deny deductions
  - If not a trade or business, §1060 residual method does not apply but allocation is still required
  - Contingent consideration timing (open vs closed transaction) critically affects when basis is established
anti_abuse_or_related_party_issues:
  - §267 loss disallowance between related parties
  - §1239 ordinary income on depreciable property sold to related person
  - §197(f)(9) anti-churning for intangibles
  - §707(b) partnership related party rules
software_warning_flags:
  - "Asset class FMVs must be provided; cannot allocate without them"
  - "Contingent consideration must be tracked for future basis adjustments"
  - "Verify trade or business status for §1060 applicability"
  - "Check related party status — affects anti-churning, loss disallowance, and gain character"
authorities:
  primary:
    - IRC §1060
    - Treas. Reg. §1.1060-1
    - Treas. Reg. §1.338-6 (allocation method)
    - Treas. Reg. §1.338-7 (redetermination)
    - Treas. Reg. §1.263(a)-5 (transaction costs)
  secondary:
    - IRC §197, Reg. §1.197-2
    - IRC §168, Reg. §1.168(k)-2
time_sensitive: false
time_sensitive_notes:
  - "Bonus depreciation is permanent under current law."
  - "Qualified production property still has construction and placed-in-service deadlines."
review_required: false
```

### R-338G-1: Section 338(g) Election — Deemed Asset Sale

```yaml
rule_id: R-338G-1
computation_ref: "Section 4.2"
title: Section 338(g) Election — Deemed Asset Sale
category: Stock Acquisition with Election
transaction_forms:
  - Qualified stock purchase (80%+ by vote and value within 12 months)
entity_types:
  - C corp target
  - S corp target (rare; 338(h)(10) typically preferred)
  - Foreign corp target
step_up_result: full_inside_step_up (deemed_asset_sale)
buyer_benefit_location: target_level (inside basis of new target)
required_facts:
  - percent_acquired
  - buyer_entity_type
  - target_entity_type
  - election_made
  - purchase_price
  - liabilities_assumed
  - asset_classes
  - transaction_costs_buyer
  - percent_recently_purchased_stock
  - percent_nonrecently_purchased_stock
  - basis_nonrecently_purchased_stock
required_facts_notes:
  - "percent_acquired must be at least 80% by vote and value."
  - "buyer_entity_type must be a corporation."
  - "election_made must be 338g."
gating_questions:
  - "Is the buyer a corporation (or member of an affiliated group)?"
  - "Was 80%+ of target stock acquired by purchase within a 12-month period?"
  - "Was a timely 338(g) election filed?"
positive_conditions:
  - Qualified stock purchase (§338(d)(3)): 80%+ by vote and value acquired by purchase
  - Buyer is a corporation (§338(d)(1))
  - Election timely filed (15th day of 9th month after month of acquisition)
negative_conditions:
  - Buyer is not a corporation (partnerships, individuals, PE funds cannot make 338(g))
  - Less than 80% acquired
  - Acquisition not by "purchase" (e.g., §351 exchange, gift, inheritance excluded)
  - Related party acquisition disqualified under §338(h)(3)
  - Election not timely filed
default_if_no_election: >
  No inside step-up. Buyer gets outside basis in stock only. Target's inside asset
  basis is unchanged.
available_elections:
  - "338(g) — unilateral by purchasing corporation"
  - "Gain recognition election for nonrecently purchased stock (Reg. §1.338-5(d))"
computation_overview: >
  See Section 4.2 for the canonical ADSP and AGUB computations, including
  gross-up mechanics for recently purchased stock and residual-method allocation.
seller_tax_cost_effect: >
  DOUBLE TAX: Seller pays tax on stock sale (capital gain). Target pays tax on deemed asset
  sale (gain per asset, including ordinary recapture). This makes 338(g) expensive and
  rarely used for domestic C corp targets.
buyer_amortization_depreciation_effect: >
  Buyer recovers stepped-up basis per asset class. Deemed purchase date is day after
  acquisition date.
exceptions_and_traps:
  - DOUBLE TAX is the critical issue — entity-level tax on deemed sale PLUS shareholder-level tax on stock sale
  - Useful primarily when target has NOLs to offset deemed sale gain, or for foreign targets where foreign tax credit planning matters
  - Gain recognition election for NRPS can equalize per-share basis but triggers additional gain
  - "Purchase" excludes §351 exchanges, certain related party acquisitions, transfers at death, gifts
anti_abuse_or_related_party_issues:
  - §338(h)(3)(A): stock acquired from related person is not a "purchase"
  - §318 attribution rules apply to determine relatedness
  - Asset and stock consistency rules (Reg. §1.338-8)
software_warning_flags:
  - "WARNING: 338(g) causes DOUBLE TAX on domestic C corp targets. Consider 338(h)(10) or 336(e) instead."
  - "Election must be filed by [15th day of 9th month after acquisition month]"
  - "Buyer must be a corporation — partnerships, individuals, PE funds CANNOT make this election"
  - "Verify 80% threshold is met by vote AND value"
authorities:
  primary:
    - IRC §338(a), (g), (d)(1), (d)(3), (h)(3)
    - Treas. Reg. §1.338-1, -2, -3, -4, -5, -6, -7
  secondary:
    - Treas. Reg. §1.338-8 (consistency rules)
    - Treas. Reg. §1.338-10 (filing requirements)
time_sensitive: true
time_sensitive_notes:
  - "Election deadline is time-sensitive."
  - "Bonus depreciation placed-in-service date matters."
review_required: false
```

### R-338H10-1: Section 338(h)(10) Election — Deemed Asset Sale (Single Level Tax)

```yaml
rule_id: R-338H10-1
computation_ref: "Section 4.3"
title: Section 338(h)(10) Election — Deemed Asset Sale (Single Level Tax)
category: Stock Acquisition with Election
transaction_forms:
  - Qualified stock purchase of consolidated subsidiary
  - Qualified stock purchase of S corporation
  - Qualified stock purchase of affiliate
entity_types:
  - C corp target (consolidated subsidiary)
  - S corp target
step_up_result: full_inside_step_up (deemed_asset_sale)
buyer_benefit_location: target_level (inside basis of new target)
required_facts:
  - percent_acquired
  - percent_recently_purchased_stock
  - percent_nonrecently_purchased_stock
  - basis_nonrecently_purchased_stock
  - buyer_entity_type
  - target_entity_type
  - seller_type
  - consolidated_group_status
  - s_corp_all_shareholder_consent
  - election_made
  - purchase_price
  - liabilities_assumed
  - asset_classes
  - transaction_costs_buyer
  - transaction_costs_seller
  - contingent_consideration_type
  - shareholder_list
  - s_corp_built_in_gain
  - s_corp_recognition_period_remaining
  - s_corp_taxable_income_as_C_corp
  - s_corp_NUBIG_at_election
  - s_corp_cumulative_prior_NRBIG
  - prior_year_RBIG_carryover
  - prior_year_RBIG_carryover_ordinary
  - prior_year_RBIG_carryover_capital
  - C_corp_NOL_carryforward
  - C_corp_CL_carryforward
  - C_corp_credit_carryforward
  - section_382_applies
  - section_382_limitation
  - section_382_NUBIG
required_facts_notes:
  - "percent_acquired must be at least 80%."
  - "buyer_entity_type must be a corporation."
  - "seller_type must be consolidated group, affiliate, or S corp shareholders."
  - "percent_recently_purchased_stock and percent_nonrecently_purchased_stock are for creeping acquisitions. GRE is AUTOMATIC in §338(h)(10)."
  - "basis_nonrecently_purchased_stock is the historic NRPS basis before automatic GRE step-up."
  - "s_corp_all_shareholder_consent required for S corp targets."
  - "election_made must be 338h10."
  - "asset_classes must include FMV, basis, and depreciation/amortization history per asset."
  - "transaction_costs_buyer are capitalized acquisition costs added to AGUB after gross-up."
  - "transaction_costs_seller reduce amount realized in GUR computation."
  - "contingent_consideration_type drives open/closed transaction and redetermination treatment."
  - "shareholder_list required for S corp targets (name, pct, stock_basis per shareholder)."
  - "C_corp_credit_carryforward is §39 business credits only; FTCs excluded."
  - "section_382_NUBIG is measured at ownership change; distinct from §1374 NUBIG."
gating_questions:
  - "Is the buyer a corporation?"
  - "Is the seller a consolidated group member, affiliate, or S corp shareholder group?"
  - "Was a joint election made by buyer AND seller (plus all S corp shareholders)?"
positive_conditions:
  - Qualified stock purchase (80%+ by purchase within 12 months)
  - Buyer is a corporation
  - Seller is one of: consolidated group parent, affiliate, or S corp shareholders
  - Joint election by buyer and seller (all S corp shareholders must consent)
  - Election timely filed (15th day of 9th month after acquisition month)
negative_conditions:
  - Not all S corp shareholders consent → election INVALID
  - Buyer is not a corporation
  - Seller does not qualify (not consolidated member, affiliate, or S corp)
  - Not a purchase (§338(h)(3) exclusions)
default_if_no_election: >
  No inside step-up. Plain stock sale. Buyer gets outside basis in stock.
  Target's inside asset basis unchanged. Seller recognizes gain on stock.
available_elections:
  - "338(h)(10) — joint election by buyer and seller/all S corp shareholders"
computation_overview: >
  ADSP/AGUB computed same as 338(g). Key difference: stock sale is DISREGARDED.
  Old target is treated as selling all assets in a deemed asset sale, then distributing
  proceeds in a deemed liquidation. Single level of tax (entity level only for S corp
  pass-through; consolidated return treatment for C corp subsidiary).
seller_tax_cost_effect: >
  SINGLE LEVEL TAX: Stock sale is ignored. Target recognizes gain on deemed asset sale.
  For S corp: gain passes through to shareholders under §1366; §1374 BIG tax may apply
  at entity level; shareholders recognize gain/loss on deemed liquidation under §331.
  For consolidated subsidiary: gain included in consolidated return; intercompany items
  triggered; ELA recognized.
buyer_amortization_depreciation_effect: >
  Same as 338(g). Buyer gets stepped-up inside basis. Deemed purchase date is day after
  acquisition date. Recovery per asset class.
exceptions_and_traps:
  - ALL S corp shareholders must consent — including non-selling shareholders
  - S corp target must be a valid S corp (invalid S election voids the entire structure)
  - §1374 BIG tax applies if target was formerly a C corp and within recognition period
  - If §1374 applies, the §1374 tax flows through under §1366(f)(2) as a separate loss item allocated among the built-in-gain character buckets; do not model as scalar netting
  - Deemed liquidation step creates additional shareholder gain/loss that is often missed
  - For consolidated subsidiary: ELA triggered on deemed liquidation, not stock sale
  - For consolidated subsidiary: deferred intercompany gain may accelerate
  - Installment method available for deemed asset sale (eligible assets) but NOT for stock sale
  - Installment obligations distributed in deemed liquidation — special §453B rules
anti_abuse_or_related_party_issues:
  - §338(h)(3) related party exclusions from "purchase" definition
  - §318 attribution rules
  - Consolidated return intercompany rules (Reg. §1.1502-13) may accelerate deferred items
  - Unified loss rule (Reg. §1.1502-36) may require basis reduction
software_warning_flags:
  - "All S corp shareholders must consent — verify consent obtained"
  - "Validate S corp status — invalid S election voids the structure"
  - "Check §1374 BIG tax exposure if target was formerly a C corp"
  - "Deemed liquidation step generates additional shareholder gain — do not omit"
  - "Election deadline: 15th day of 9th month after acquisition month"
  - "For consolidated subsidiary: check for ELA and deferred intercompany items"
authorities:
  primary:
    - IRC §338(h)(10)
    - Treas. Reg. §1.338(h)(10)-1
    - Treas. Reg. §1.338-4, -5, -6, -7
  secondary:
    - IRC §1366, §1367, §1374 (S corp)
    - IRC §331 (deemed liquidation)
    - Treas. Reg. §1.1502-13 (intercompany)
    - Treas. Reg. §1.1502-19 (ELA)
    - Treas. Reg. §1.1502-36 (unified loss rule)
time_sensitive: true
review_required: true
review_required_when:
  - target is former C corp inside §1374 recognition period
  - C corp NOL/CL/credit carryforwards exist
  - §382 applies
  - contingent consideration/earnout present
  - consolidated group with ELA/intercompany gains
  - creeping acquisition with NRPS
review_required_override_false: >
  May be set to false ONLY for simple 100% stock purchase of S corp target
  with no BIG tax exposure, no contingent consideration, and no NRPS.
```

### R-336E-1: Section 336(e) Election — Deemed Asset Sale (Non-Corp Buyer Eligible)

```yaml
rule_id: R-336E-1
computation_ref: "Section 4.4"
title: Section 336(e) Election — Deemed Asset Sale
category: Stock Acquisition with Election
transaction_forms:
  - Qualified stock disposition (sale, exchange, distribution)
  - 80%+ disposed by domestic corp or S corp shareholders within 12 months
entity_types:
  - C corp target
  - S corp target
step_up_result: full_inside_step_up (deemed_asset_sale)
buyer_benefit_location: target_level (inside basis of new target)
required_facts:
  - percent_acquired
  - recently_disposed_stock_holders
  - nonrecently_disposed_stock_holders
  - target_entity_type
  - seller_type
  - buyer_entity_type
  - election_made
  - s_corp_all_shareholder_consent
  - purchase_price
  - liabilities_assumed
  - asset_classes
  - transaction_costs_buyer
  - transaction_costs_seller
  - contingent_consideration_type
  - shareholder_list
  - s_corp_built_in_gain
  - s_corp_recognition_period_remaining
  - s_corp_taxable_income_as_C_corp
  - s_corp_NUBIG_at_election
  - s_corp_cumulative_prior_NRBIG
  - prior_year_RBIG_carryover
  - prior_year_RBIG_carryover_ordinary
  - prior_year_RBIG_carryover_capital
  - C_corp_NOL_carryforward
  - C_corp_CL_carryforward
  - C_corp_credit_carryforward
  - section_382_applies
  - section_382_limitation
  - section_382_NUBIG
required_facts_notes:
  - "percent_acquired must be at least 80% disposed in a 12-month period."
  - "recently_disposed_stock_holders provides per-holder RDS data for multi-purchaser AGUB per Reg. §1.336-4."
  - "nonrecently_disposed_stock_holders provides per-holder NRDS data. GRE is NOT automatic for non-80-pct purchasers; see Reg. §1.336-4(c)."
  - "buyer_entity_type may be any person; unlike §338, the buyer need not be a corporation."
  - "election_made must be 336e."
  - "s_corp_all_shareholder_consent must include ALL S corp shareholders, including non-selling."
  - "asset_classes must include FMV, basis, and depreciation/amortization history per asset."
  - "transaction_costs_buyer are capitalized acquisition costs added to AGUB after gross-up."
  - "transaction_costs_seller reduce amount realized in GUR computation."
  - "contingent_consideration_type drives open/closed transaction and redetermination treatment."
  - "shareholder_list required for S corp targets (name, pct, stock_basis per shareholder)."
  - "s_corp_built_in_gain is remaining NUBIG; drives ADADP circularity."
  - "C_corp_credit_carryforward is §39 business credits only; FTCs excluded."
  - "section_382_NUBIG is measured at ownership change; distinct from §1374 NUBIG."
gating_questions:
  - "Did a domestic corporation or S corp shareholders dispose of 80%+ of target stock within 12 months?"
  - "Was a joint election made by seller/S corp and target?"
positive_conditions:
  - Qualified stock disposition (80%+ by vote and value)
  - Seller is domestic corporation or S corp shareholders
  - Joint election by seller (or all S corp shareholders) and target
  - Buyer can be ANY person (corporation, partnership, individual, PE fund)
negative_conditions:
  - Not all S corp shareholders consent
  - Seller is foreign corporation
  - Related party dispositions are EXCLUDED from the QSD count (but do not automatically kill the election — see below)
  - Not a "disposition" as defined
default_if_no_election: >
  Plain stock sale. No inside step-up. Buyer gets outside basis in stock.
available_elections:
  - "336(e) — joint election by seller/all S corp shareholders and target"
computation_overview: >
  See Section 4.4 for the canonical ADADP and AGUB computations, including
  per-holder gain-recognition-election logic under Reg. §1.336-4(c).
seller_tax_cost_effect: >
  Same as 338(h)(10): single level of tax. Stock sale disregarded. Deemed asset sale
  gain recognized at entity level. For S corp: pass-through + BIG tax if applicable.
buyer_amortization_depreciation_effect: >
  Same as 338(h)(10). Stepped-up inside basis recovered per asset class.
exceptions_and_traps:
  - KEY ADVANTAGE: Buyer need NOT be a corporation (unlike §338)
  - ALL S corp shareholders must consent — partial consent INVALIDATES the election
  - "Related party dispositions EXCLUDED from QSD count — but do NOT automatically kill
    the election. Test whether remaining qualifying dispositions meet 80% threshold.
    Authority: Reg. §1.336-1(b)(5)(i)(C), (b)(6)(i)."
  - Election made with timely filed return (not the 338 deadline)
  - §1374 BIG tax applies same as 338(h)(10) for former C corp S corp targets
  - "OVERLAP RULE (Reg. §1.336-1(b)(6)): If the transaction ALSO qualifies as a
    qualified stock purchase under §338(d)(3), it is treated as a QSP — NOT a QSD.
    §336(e) is UNAVAILABLE. The engine must check this before routing to §336(e)."
  - "§318 ATTRIBUTION for related party test: §318(a) applies, but WITHOUT §318(a)(4)
    (option attribution). Partnership-to-partner and partner-to-partnership attribution
    requires ≥5% interest by value. See Reg. §1.336-1(b)(5) and (b)(12)."
  - "§351/§354/§355/§356 exclusion: Dispositions to which any of these sections apply
    are NOT taken into account in determining whether a QSD has occurred."
anti_abuse_or_related_party_issues:
  - Reg. §1.336-1(b)(12) related party exclusion
  - §318 attribution rules (modified — no §318(a)(4); ≥5% for partnership attribution)
  - Reg. §1.336-1(b)(6) overlap rule (QSP takes priority over QSD)
software_warning_flags:
  - "All S corp shareholders must consent — election INVALID without unanimous consent"
  - "Verify seller is domestic corporation or S corp shareholders"
  - "Related party dispositions are excluded — check relatedness under modified §318"
  - "Election deadline: timely filed return (differs from §338 deadline)"
  - "KEY: Unlike §338, buyer does NOT need to be a corporation"
  - "OVERLAP CHECK: If transaction also qualifies as QSP under §338(d)(3), §336(e) is unavailable"
authorities:
  primary:
    - IRC §336(e)
    - Treas. Reg. §1.336-1, -2, -3, -4, -5
    - T.D. 9619 (final regulations)
  secondary:
    - Treas. Reg. §1.338-6 (allocation method incorporated by reference)
time_sensitive: true
review_required: false
```

### R-754-Election: Section 754 Election Mechanics

```yaml
rule_id: R-754-Election
title: Section 754 Election Mechanics
category: Partnership Election
transaction_forms:
  - Partnership interest transfer (sale, exchange, death)
  - Partnership property distribution
entity_types:
  - Partnership
  - LLC taxed as partnership
step_up_result: enables_buyer_specific_step_up (via §743(b) or §734(b))
buyer_benefit_location: transferee_partner_level
required_facts:
  - section_754_election
required_facts_notes:
  - "section_754_election may already be in effect or may be made for the current tax year."
gating_questions:
  - "Has the partnership made a §754 election, or will it make one for this tax year?"
election_mechanics:
  who_makes_it: "The partnership (not individual partners)"
  when: "Written statement filed with the partnership return for the taxable year of the transfer/distribution"
  deadline: "Due date of the return (including extensions)"
  form: "Written statement attached to Form 1065"
  revocability: >
    Once made, applies to ALL subsequent years unless revoked with IRS consent.
    Revocation requires application within 30 days after close of the year for which
    revocation is sought. Revocation is NOT permitted if principal purpose is to avoid
    a basis decrease.
  late_election_relief: "Available under Reg. §301.9100-1 through -3"
authorities:
  primary:
    - IRC §754
    - Treas. Reg. §1.754-1(a)-(c)
software_warning_flags:
  - "Election must be timely filed with partnership return"
  - "Once made, election is sticky — applies to all future years"
  - "Late election requires §9100 relief — review required"
  - "Revocation requires IRS consent and cannot be motivated by avoiding a step-down"
review_required: false
```

### R-743b-Adjustment: Section 743(b) Basis Adjustment

```yaml
rule_id: R-743b-Adjustment
computation_ref: "Section 4.5"
title: Section 743(b) Basis Adjustment — Buyer-Specific Inside Step-Up
category: Partnership Basis Adjustment
transaction_forms:
  - Partnership interest sale/exchange
  - Partnership interest transfer at death
entity_types:
  - Partnership
  - LLC taxed as partnership
step_up_result: buyer_specific_step_up
buyer_benefit_location: transferee_partner_level (does NOT affect other partners)
required_facts:
  - purchase_price
  - partnership_inside_basis_share
  - liabilities_assumed
  - asset_classes
  - section_754_election
required_facts_notes:
  - "purchase_price is the buyer's cost."
  - "partnership_inside_basis_share is the buyer's share of partnership adjusted basis in assets."
  - "liabilities_assumed is the buyer's share of partnership liabilities under §752."
  - "asset_classes must include FMV and basis for allocation."
  - "section_754_election must be in effect unless a mandatory adjustment applies under §743(d)."
gating_questions:
  - "Is a §754 election in effect, or does a mandatory adjustment apply?"
  - "What is the buyer's outside basis in the partnership interest?"
  - "What is the buyer's share of the partnership's inside basis?"
computation_overview: >
  See Section 4.5 for the canonical §743(b) computation, including outside basis,
  liquidation value method, §704(c) interaction, and liability allocation under §752.
exceptions_and_traps:
  - Adjustment is transferee-specific — does NOT adjust the common/book basis
  - If partnership holds IRD assets, special rules apply (Reg. §1.743-1(b)(4))
  - Tiered partnerships: adjustment may cascade but computation is complex
  - Negative adjustment (step-down) reduces basis but cannot go below zero per asset
  - "Liquidation value method REQUIRED — pro rata calculation is WRONG for non-pro-rata partnerships"
  - "§704(c) layer operates in parallel — do not double-count or ignore"
software_warning_flags:
  - "Ensure §754 election is in effect before computing adjustment"
  - "Adjustment is buyer-specific — do not apply to other partners"
  - "Verify liability allocation between recourse and nonrecourse"
  - "If partnership has non-pro-rata allocations, waterfall, or preferred returns: MUST use liquidation value method — simple percentage is WRONG"
  - "If partnership holds §704(c) contributed property, flag for §704(c)/§743(b) interaction"
  - "If partnership holds IRD assets, flag for review"
  - "If tiered partnership structure, flag for review — cascading adjustments required"
authorities:
  primary:
    - IRC §743(a), (b)
    - Treas. Reg. §1.743-1(b)-(d), (j)
    - IRC §752; Reg. §1.752-1 through -5
  secondary:
    - Treas. Reg. §1.704-3(a)(7) (§704(c) transferee)
    - Treas. Reg. §1.743-1(j)(3) (ordering of §704(c) and §743(b) on sale)
review_required: false
review_escalation_notes:
  - "If target_holds_partnership_interest = true, route to R-TIERED-743B instead of this rule."
  - "If IRD assets are identified during asset review, escalate to practitioner review."
  - "If §704(c) layers are unusually complex, escalate to practitioner review."
```

### R-755-Allocation: Section 755 Allocation of Basis Adjustment

```yaml
rule_id: R-755-Allocation
computation_ref: "Section 4.5"
computation_ref_notes:
  - "Section 4.5 Step 6 is the integration point that invokes R-755-Allocation."
title: Section 755 Allocation of Basis Adjustment
category: Partnership Basis Allocation
required_facts:
  - asset_classes
  - trade_or_business_flag
required_facts_notes:
  - "asset_classes must include all partnership assets with FMV and adjusted basis."
  - "trade_or_business_flag determines whether the mandatory residual method applies under Reg. §1.755-1(a)(2)."
  - "adjustment_amount is produced upstream by R-743b-Adjustment or R-734b-Adjustment and passed internally by the engine; it is not a Section 2 input_name."
  - "Hypothetical-sale gain/loss by asset is derived internally from asset_classes and the upstream transaction context; it is not a primary user input."
upstream_dependencies:
  - R-743b-Adjustment
  - R-734b-Adjustment
internal_derived_values:
  - adjustment_amount
  - hypothetical_sale_gain_loss_by_asset
computation_steps:
  0: "THRESHOLD TEST — MANDATORY RESIDUAL METHOD CHECK:"
  0a: "  Does the partnership's assets constitute a 'trade or business'?"
  0b: "  Definition: per Reg. §1.1060-1(b)(2), a group of assets constituting"
  0c: "    an active trade or business under §355, or assets to which"
  0d: "    goodwill or going concern value could attach."
  0e: "  If YES → Step 0f applies to §197 intangible VALUATION within the capital gain bucket."
  0f: "  MANDATORY RESIDUAL METHOD for §197 intangibles (Reg. §1.755-1(a)(2)):"
  0g: "    (i) Determine FMV of all partnership assets EXCEPT §197 intangibles"
  0h: "    (ii) Determine partnership gross value (total implied value from purchase price)"
  0i: "    (iii) Residual to §197 intangibles = gross value minus non-§197 asset FMV"
  0j: "    (iv) Within §197 intangibles, allocate in two sub-classes (Reg. §1.755-1(a)(5)):"
  0k: "      SUB-CLASS 1: §197 intangibles OTHER THAN goodwill/going concern (e.g., covenants, customer lists)"
  0l: "      SUB-CLASS 2: Goodwill and going concern value (residual after Sub-Class 1)"
  0m: "  If NO trade or business → use general proportional method (skip to Step 1)"
  0n: "  CRITICAL: The residual method OVERRIDES proportional allocation for §197 intangibles"
  0o: "    in trade-or-business partnerships. This changes the allocation materially."
  0p: "  Authority: Reg. §1.755-1(a)(2); cross-ref to Reg. §1.1060-1(b)(2)"
  1: "Divide all partnership assets into two buckets:"
  1a: "  Capital gain property: capital assets and §1231(b) property"
  1b: "  Ordinary income property: all other property, including §751(c) unrealized receivables"
  2: "Allocate total adjustment between the two buckets based on hypothetical sale"
  2a: "  Capital gain bucket adjustment = buyer's share of net gain/loss that would be capital"
  2b: "  Ordinary income bucket adjustment = buyer's share of net gain/loss that would be ordinary"
  3: "Within each bucket — for INCREASES (Reg. §1.755-1(b)(3)(ii)):"
  3a: "  TWO-BRANCH RULE — the method depends on whether the increase exceeds total appreciation:"
  3b: "  BRANCH A (increase ≤ total appreciation in class):"
  3c: "    Allocate PROPORTIONALLY among appreciated assets based on RELATIVE unrealized appreciation"
  3d: "    Example: $100K increase, Asset X has $50K appreciation, Asset Y has $150K appreciation"
  3e: "    Asset X gets $100K × ($50K/$200K) = $25K; Asset Y gets $100K × ($150K/$200K) = $75K"
  3f: "    Authority: Reg. §1.755-1(b)(3)(ii)(A)"
  3g: "  BRANCH B (increase > total appreciation in class):"
  3h: "    FIRST: Allocate to each appreciated asset to the FULL EXTENT of its appreciation (fill-up)"
  3i: "    THEN: Allocate REMAINDER among ALL assets in the class by relative FAIR MARKET VALUE"
  3j: "    Example: $250K increase, total appreciation = $200K ($50K + $150K), total FMV = $400K"
  3k: "    Step 1: Asset X gets $50K, Asset Y gets $150K (total $200K fills appreciation)"
  3l: "    Step 2: Remainder $50K allocated by FMV: Asset X gets $50K×($150K/$400K) = $18.75K"
  3m: "    Asset Y gets $50K×($250K/$400K) = $31.25K"
  3n: "    Total: Asset X = $68.75K, Asset Y = $181.25K"
  3o: "    Authority: Reg. §1.755-1(b)(3)(ii)(A) and (B)"
  3p: "  CRITICAL: Branch A uses PROPORTIONAL allocation, NOT fill-up. Branch B uses fill-up THEN FMV."
  3q: "    Regulatory example (Reg. §1.755-1(b)(4) Ex. 1): $6,667 increase allocated proportionally"
  3r: "    by relative appreciation ($4,762 and $1,905), confirming Branch A method."
  3s: "  FOR TRADE-OR-BUSINESS PARTNERSHIPS (Step 0 applies):"
  3t: "    The residual method in Step 0 determines the FMVs of §197 intangibles."
  3u: "    Once FMVs are determined, allocation within the capital gain class still"
  3v: "    uses the standard proportional/fill-up rules of (b)(3)(ii) above —"
  3w: "    NOT a sequential §1060 Class V→VI→VII waterfall."
  3x: "    The residual method changes VALUATION, not ALLOCATION mechanics."
  4: "Within each bucket — for DECREASES (Reg. §1.755-1(b)(3)(iii)):"
  4a: "  BRANCH A (decrease ≤ total depreciation): Allocate proportionally among depreciated assets by relative unrealized depreciation"
  4b: "  BRANCH B (decrease > total depreciation): Fill depreciation first, then remainder by adjusted basis"
  4c: "  Regulatory example (Reg. §1.755-1(b)(4) Ex. 2): ($3,000) decrease allocated proportionally"
  4d: "    by relative depreciation (($1,125) and ($1,875)), confirming proportional method."
  5: "Cap/floor: Decreases cannot reduce any asset's basis below zero"
  5a: "CASH AND CASH EQUIVALENTS: Under the proportional allocation mechanics,"
  5b: "  cash and cash equivalents have ZERO unrealized appreciation or depreciation"
  5c: "  (FMV = basis by definition). Therefore, under Branches A and B above,"
  5d: "  cash receives ZERO allocation of any positive or negative adjustment"
  5e: "  (zero appreciation → zero proportional share). If the engine encounters"
  5f: "  cash in a class, it should exclude cash from the allocation denominator."
  6: "EXCESS NEGATIVE ADJUSTMENT — PURCHASED TRANSFERS vs SUBSTITUTED BASIS:"
  6a: "  FOR PURCHASED TRANSFERS (§743(b) from a cash purchase — Reg. §1.755-1(b)(3)(iii)(B)):"
  6b: "    If a decrease allocated to an asset would exceed the partnership's basis in that"
  6c: "    asset, the excess is REALLOCATED among the OTHER assets in the SAME CLASS"
  6d: "    pro rata by their adjusted bases (as adjusted under this paragraph)."
  6e: "    There is NO carryforward to future-acquired property for purchased transfers."
  6f: "    Authority: Reg. §1.755-1(b)(3)(iii)(B)"
  6g: "  FOR SUBSTITUTED BASIS TRANSACTIONS (§732(d), §734(b) — Reg. §1.755-1(b)(5)):"
  6h: "    If a decrease cannot be fully allocated because basis is exhausted,"
  6i: "    the excess IS carried forward and applied when the partnership subsequently"
  6j: "    acquires property of like character."
  6k: "    Authority: Reg. §1.755-1(b)(5)(iii)(C)-(D)"
  6l: "  Validated against Reg. §1.755-1(b)(3)(iii)(B) and (b)(5)(iii)(C)-(D)."
special_rules:
  - "Anti-churning under §197(f)(9) may apply to stepped-up §197 intangible basis — see §197 anti-churning threshold test (more than 20%)"
  - "§704(c) built-in gain on contributed property does NOT increase the buyer's §743(b) for that property — the gain is allocated to the contributing partner, not the buyer"
authorities:
  primary:
    - IRC §755(a), (b)
    - Treas. Reg. §1.755-1(a)(2), (a)(3), (a)(4), (a)(5), (b)(1)-(4)
    - Treas. Reg. §1.1060-1(b)(2) (trade or business definition)
software_warning_flags:
  - "MUST test trade-or-business flag BEFORE allocating §743(b) — residual method changes results materially"
  - "Ensure proper classification of assets between capital gain and ordinary income buckets"
  - "Cash has zero appreciation/depreciation — receives zero allocation mechanically under proportional rules"
  - "Do not allocate decreases below zero basis — for purchased transfers, reallocate excess by adjusted basis; for substituted basis, carry forward"
  - "For §197 intangibles in a trade or business, apply mandatory residual method per Reg. §1.755-1(a)(2)"
  - "Anti-churning may deny amortization even if basis is stepped up"
review_required: false
```

### R-751-HotAssets: Section 751 Hot Asset Recharacterization

```yaml
rule_id: R-751-HotAssets
computation_ref: "Section 4.5A"
title: Section 751 Hot Asset Recharacterization
category: Partnership Seller Character
transaction_forms:
  - Partnership interest sale/exchange
entity_types:
  - Partnership
  - LLC taxed as partnership
step_up_result: N/A (character rule, not step-up rule)
required_facts:
  - asset_classes
required_facts_notes:
  - "asset_classes must include FMV and basis for all partnership assets."
  - "Unrealized receivables (including §1245/§1250 recapture amounts) are identified internally from asset_classes detail."
  - "Substantially appreciated inventory (FMV > 120% of basis) is determined internally from asset_classes detail."
computation_overview: >
  See Section 4.5A for the canonical hot-asset recharacterization computation.
interaction_with_743b: >
  See Section 4.5A for how the §743(b) adjustment affects the hypothetical-sale computation.
authorities:
  primary:
    - IRC §751(a)-(d)
    - Treas. Reg. §1.751-1(a)-(c)
software_warning_flags:
  - "Unrealized receivables include §1245/§1250 recapture — broader than receivables"
  - "§751 applies BEFORE §741 capital gain treatment"
  - "Seller may have significant ordinary income even on an otherwise capital transaction"
review_required: false
```

### R-743b-Mandatory: Mandatory Basis Adjustment

```yaml
rule_id: R-743b-Mandatory
computation_ref: "Section 4.5B"
title: Mandatory §743(b) Adjustment — Substantial Built-in Loss
category: Partnership Basis Adjustment
required_facts:
  - purchase_price
  - partnership_inside_basis_share
  - liabilities_assumed
  - asset_classes
  - section_754_election
required_facts_notes:
  - "section_754_election must be false; if true, route to R-743b-Adjustment instead."
  - "Substantial built-in loss is computed internally from asset_classes and the transferee-loss test."
gating_conditions:
  - Transfer of a partnership interest (sale, exchange, or death)
  - Partnership does NOT have a §754 election in effect
  - Partnership has a "substantial built-in loss" immediately after the transfer
thresholds:
  - "Substantial built-in loss exists if:"
  - "(a) Partnership's adjusted basis in property exceeds FMV by MORE than $250,000, OR"
  - "(b) Transferee would be allocated a loss of MORE than $250,000 if all assets were sold at FMV"
computation_overview: >
  See Section 4.5B for the canonical mandatory-adjustment threshold test and the
  downstream §743(b) computation once the trigger is met.
authorities:
  primary:
    - IRC §743(d)
    - Treas. Reg. §1.743-1(a), (d)
software_warning_flags:
  - "Mandatory adjustment applies even WITHOUT a §754 election"
  - "This is typically a step-DOWN (loss situation), not a step-up"
  - "Aggregation rules may apply for related partnerships"
review_required: true
review_required_notes:
  - "Threshold computation may require judgment."
```

### R-734b-Adjustment: Section 734(b) Adjustments on Distributions

```yaml
rule_id: R-734b-Adjustment
computation_ref: "Section 4.5C"
title: Section 734(b) Adjustments on Distributions
category: Partnership Basis Adjustment
required_facts:
  - section_754_election
  - asset_classes
required_facts_notes:
  - "section_754_election may be true, or mandatory application may arise from a substantial basis reduction."
  - "asset_classes must include remaining partnership property with FMV and basis."
gating_conditions:
  - Distribution of property by a partnership
  - §754 election in effect, OR substantial basis reduction exists (>$250,000)
computation_overview: >
  See Section 4.5C for the canonical increase/decrease determination and §755 allocation mechanics.
authorities:
  primary:
    - IRC §734(a)-(d)
    - Treas. Reg. §1.734-1(a)-(c)
    - Treas. Reg. §1.755-1(c)
software_warning_flags:
  - "Mandatory if substantial basis reduction (>$250K) even without §754 election"
  - "Do not allocate decrease below zero basis"
review_required: false
```

### R-732d-Adjustment: Section 732(d) Substitute Basis Adjustment

```yaml
rule_id: R-732d-Adjustment
computation_ref: "Section 4.5D"
title: Section 732(d) Substitute Basis Adjustment on Distribution to Transferee
category: Partnership Basis Adjustment
required_facts:
  - purchase_price
  - partnership_inside_basis_share
  - liabilities_assumed
  - asset_classes
  - section_754_election
  - transaction_date
required_facts_notes:
  - "section_754_election must have been false at the time of the original transfer."
  - "transaction_date is used to test the 2-year timing rule."
  - "asset_classes must support hypothetical §743(b) reconstruction."
gating_conditions:
  - Property is distributed to a partner who acquired their interest by transfer
  - No §754 election was in effect at the time of the transfer
  - Distribution occurs within 2 years of transfer (elective), or later (mandatory only in gross-distortion case per Reg. §1.732-1(d)(4))
computation_overview: >
  See Section 4.5D for the canonical substitute-basis computation.
exceptions_and_traps:
  - "This is a SUBSTITUTE for §743(b), not an addition — it applies only when §754 was NOT in effect"
  - "Applies only to the transferee partner, not other partners"
  - "Beyond 2 years: §1.732-1(d)(4) makes application mandatory only in specific abuse/distortion cases"
authorities:
  primary:
    - IRC §732(d)
    - Treas. Reg. §1.732-1(d)
software_warning_flags:
  - "Applies when §754 election was NOT in effect at time of transfer"
  - "Check whether distribution is within 2 years of transfer"
  - "This is a backstop mechanism — if §754 was in effect, §732(d) does not apply"
review_required: true
review_required_notes:
  - "Requires reconstructing hypothetical §743(b) adjustment."
```

### R-743b-SubsequentTransfer: Subsequent Transfer Rules

```yaml
rule_id: R-743b-SubsequentTransfer
computation_ref: "Section 4.5E"
title: Subsequent Transfer Rules for §743(b) Adjustments
category: Partnership Basis Adjustment
computation_overview: >
  See Section 4.5E for the canonical subsequent-transfer rule: each new transferee
  computes a fresh §743(b) adjustment without regard to prior transferee adjustments,
  except as specifically provided for gifts and death transfers.
key_rules:
  - "New transferee's §743(b) adjustment is determined fresh — prior transferee's adjustment is ignored (Reg. §1.743-1(f))"
  - "For gifts: the donor is treated as transferring, and the donee as receiving, the §743(b) adjustment attributable to the gifted interest"
  - "For death: the estate/beneficiary receives a new §743(b) adjustment based on date-of-death FMV"
  - "Partial transfers: §743(b) adjustment is allocated proportionally to the transferred portion"
authorities:
  primary:
    - Treas. Reg. §1.743-1(f) (subsequent transfers)
    - Treas. Reg. §1.743-1(g) (death)
software_warning_flags:
  - "Each transfer generates a NEW §743(b) adjustment — do not carry forward prior adjustments"
  - "For gifts, the donee inherits the donor's adjustment — no new computation"
  - "For death, a fresh adjustment is computed based on date-of-death values"
review_required: false
```

### R-DE-1: Disregarded Entity Interest Sale

```yaml
rule_id: R-DE-1
computation_ref: "Section 4.6"
title: Disregarded Entity Interest Sale — Deemed Asset Sale
category: Disregarded Entity Transaction
transaction_forms:
  - Sale of 100% interest in SMLLC
  - Sale of partial SMLLC interest where buyer and seller become co-owners
entity_types:
  - Single-member LLC (disregarded entity)
step_up_result: >
  100% sale: full_inside_step_up. Buyer gets cost basis in all assets.
  PARTIAL sale (<100%): SPLIT BASIS — NOT full step-up. Under Rev. Rul. 99-5,
  Situation 1, the transaction is treated as: (1) seller sells an undivided fractional
  interest in each asset to buyer (buyer gets cost basis in purchased fraction),
  then (2) seller and buyer are deemed to contribute their respective interests to
  a new partnership under §721 (tax-free). The new partnership has SPLIT basis:
  buyer's contributed assets = cost basis; seller's contributed assets = carryover basis.
  This is fundamentally different from a full inside step-up.
buyer_benefit_location: asset_level (100% sale) / split_inside_partnership (partial sale)
computation_overview: >
  See Section 4.6 for the canonical 100% sale vs partial-sale split-basis mechanics.
edge_cases:
  - "Partial SMLLC sale creates a new partnership — must check if §754 election should be made"
  - "Multi-member LLC becomes SMLLC pre-close → treated as asset sale by former partnership"
  - "Check-the-box election to treat entity as corporation before sale → changes to §351/corporate rules"
  - "Legal form is equity transfer; tax form is asset sale — these DIVERGE"
authorities:
  primary:
    - Rev. Rul. 99-5 (Situation 1 — partial sale; Situation 2 — contribution + sale)
    - Rev. Rul. 99-6
    - Treas. Reg. §301.7701-2, -3
    - IRC §1060; Reg. §1.1060-1
    - IRC §721 (deemed partnership formation on partial sale)
software_warning_flags:
  - "Legal form (equity transfer) DIFFERS from tax form (asset sale)"
  - "Confirm entity classification at time of sale"
  - "PARTIAL SALE: result is SPLIT BASIS, not full step-up — flag for user"
  - "Ensure §1060 allocation if trade or business"
review_required: true
review_required_when:
  - "Partial sale (<100%) — split basis under Rev. Rul. 99-5 requires judgment"
  - "§721 deemed partnership formation mechanics require verification"
review_required_override_false: >
  May be set to false ONLY for 100% SMLLC interest sales where the buyer
  acquires the entire entity (simple asset-sale treatment).
```

### R-CTB-1: Check-the-Box Election Conversions

```yaml
rule_id: R-CTB-1
computation_ref: "Section 4.10"
title: Check-the-Box Election — Entity Classification Changes
category: Entity Conversion
required_facts:
  - buyer_entity_type
  - target_entity_type
  - purchase_price
  - asset_classes
  - target_aggregate_tax_basis
  - liabilities_assumed
required_facts_notes:
  - "buyer_entity_type and target_entity_type determine the direction of the conversion."
  - "asset_classes and target_aggregate_tax_basis are required if the conversion triggers taxable liquidation consequences."
computation_overview: >
  See Section 4.10 for the canonical corp-to-DRE, DRE-to-corp, partnership-to-corp,
  and corp-to-partnership deemed-transaction consequences.
authorities:
  primary:
    - Treas. Reg. §301.7701-3(g)(1)(ii)-(iv)
    - IRC §331, §332, §334, §336
  secondary:
    - IRC §338(d)(1) (§338 not available to non-corporate buyer)
    - IRC §1060 (allocation of basis)
software_warning_flags:
  - "Direction of conversion determines tax result — get this right"
  - "Stock purchase + CTB to DRE by non-corporate buyer = §331 taxable liquidation → step-up"
  - "Stock purchase + CTB to DRE by corporate buyer = §332 tax-free → CARRYOVER, NO step-up"
  - "§351 contribution (DRE→corp or partnership→corp) = carryover basis, NOT step-up"
  - "Compare to §336(e) election as alternative"
review_required: true
review_required_notes:
  - "Fact-sensitive: direction of conversion and buyer type are critical."
```

### R-332-1: Section 332 Liquidation — No Step-Up

```yaml
rule_id: R-332-1
title: Section 332 Liquidation — No Step-Up
category: Nonrecognition / Carryover
transaction_forms:
  - Stock purchase followed by §332 liquidation
entity_types:
  - C corp parent acquiring C corp subsidiary, then liquidating
step_up_result: carryover_basis
buyer_benefit_location: none
computation_overview: >
  Parent takes carryover basis in assets under §334(b)(1). No step-up.
  No gain or loss recognized by parent or subsidiary (except certain
  built-in loss property under §336(d)).
software_warning_flags:
  - "NO STEP-UP — this is a common false friend"
  - "If step-up is desired, §338(h)(10) must be elected BEFORE liquidation"
  - "Carryover basis means buyer continues target's old depreciation/amortization"
authorities:
  primary:
    - IRC §332, §334(b)(1), §336(d)
    - Treas. Reg. §1.332-2, §1.334-1
review_required: false
```

### R-NONSTEPUP-1: Non-Recognition Transactions — Carryover Basis

```yaml
rule_id: R-NONSTEPUP-1
title: Non-Recognition Transactions — No Step-Up
category: Nonrecognition / Carryover
transaction_forms:
  - §351 contributions
  - §368 reorganizations (A, B, C, D, F, G types)
  - Forward mergers (qualifying)
  - Reverse mergers (qualifying)
  - Triangular mergers (qualifying)
step_up_result: carryover_basis
buyer_benefit_location: none
computation_overview: >
  In qualifying nonrecognition transactions, transferee takes carryover basis.
  No step-up occurs. If boot is paid, partial gain may be recognized and
  basis may be partially adjusted, but this is NOT a full step-up.
software_warning_flags:
  - "NO STEP-UP in qualifying reorganizations"
  - "If boot is paid, partial gain recognition may occur — but this is limited"
  - "Engine should identify these and return 'no step-up' with explanation"
  - "If parties want a step-up, the transaction must be restructured as taxable"
authorities:
  primary:
    - IRC §351, §358, §362
    - IRC §368, §354, §356, §361, §362
review_required: false
```

### R-STOCK-NOELECT: Plain Stock Sale — No Election

```yaml
rule_id: R-STOCK-NOELECT
computation_ref: "Section 4.7"
title: Plain Stock Sale with No Election — No Inside Step-Up
category: Stock Acquisition / No Election
transaction_forms:
  - Stock purchase of C or S corporation
  - No §338(g), §338(h)(10), §336(e), or CTB election made
entity_types:
  - C corp target
  - S corp target
step_up_result: no_step_up
buyer_benefit_location: none (outside basis in stock only)
required_facts:
  - purchase_price
  - transaction_costs_buyer
  - target_entity_type
computation_overview: >
  See Section 4.7 for the canonical outside-basis / no-inside-step-up computation.
available_elections_not_made:
  - "§338(g): requires corporate buyer + 80% QSP + timely election"
  - "§338(h)(10): requires corporate buyer + qualifying seller + joint election"
  - "§336(e): requires domestic corp or S corp seller + 80% QSD + joint election"
  - "CTB election: buyer can elect to treat target as DRE"
seller_tax_cost_effect: >
  Seller recognizes stock gain or loss under §1001. No corporate-level deemed sale occurs.
buyer_amortization_depreciation_effect: >
  No new inside basis. Buyer continues existing target recovery schedules.
authorities:
  primary:
    - IRC §1001, §1012
    - Reg. §1.263(a)-5
    - IRC §382, §383, §269 (attribute limitations)
software_warning_flags:
  - "No inside step-up. Consider §338(h)(10), §336(e), or CTB election."
  - "Target attributes (NOLs, credits) transfer but are subject to §382 limitation."
  - "Buyer gets NO new depreciation/amortization from this acquisition."
review_required: false
```

### R-331-LIQ: Stock Purchase Followed by Taxable §331 Liquidation

```yaml
rule_id: R-331-LIQ
computation_ref: "Section 4.8"
title: Stock Purchase + Taxable §331 Liquidation — Step-Up with Double Tax
category: Stock Acquisition / Liquidation
transaction_forms:
  - Non-corporate buyer acquires stock, then target liquidates
  - Corporate buyer acquires stock + CTB election (if §332 does not apply)
entity_types:
  - C corp target
  - Non-corporate buyer (individual, partnership, PE fund)
step_up_result: full_inside_step_up (via FMV basis under §334(a))
buyer_benefit_location: asset_level
required_facts:
  - purchase_price
  - target_entity_type
  - buyer_entity_type
  - asset_classes
  - target_aggregate_tax_basis
  - liabilities_assumed
required_facts_notes:
  - "purchase_price represents buyer stock basis for §331 gain/loss."
  - "buyer_entity_type must be non-corporate for §331 to apply."
  - "asset_classes must include FMV at liquidation."
gating_questions:
  - "Is the buyer a corporation? If yes → §332 applies (carryover, no step-up). If no → §331 applies."
  - "Does buyer own 80%+ by vote and value? If yes AND buyer is a corporation → §332. Otherwise → §331."
positive_conditions:
  - Buyer is NOT a corporation (or does not meet §332(b) 80% corporate parent test)
  - Target completely liquidates
negative_conditions:
  - Buyer IS a corporation owning 80%+ → §332 applies instead (carryover basis, no step-up)
computation_overview: >
  See Section 4.8 for the canonical target-level §336 and buyer-level §331 computation.
comparison_to_ctb:
  - "Stock purchase + CTB to DRE by non-corporate buyer = deemed §331 liquidation"
  - "Same tax result: target §336 gain + buyer §331 gain/loss + FMV basis in assets"
  - "Authority: Reg. §301.7701-3(g)(1)(ii)-(iii)"
comparison_to_332:
  - "If buyer WERE a corporation with 80%+: §332 applies"
  - "No gain/loss at either level. Carryover basis under §334(b)(1). NO step-up."
authorities:
  primary:
    - IRC §331(a), §334(a), §336(a)
    - Reg. §1.331-1, §1.334-1
    - Reg. §301.7701-3(g)(1)(ii)-(iii) (CTB deemed liquidation)
  secondary:
    - IRC §332(b)(1) (corporate parent exception)
    - IRC §336(d) (loss limitation)
software_warning_flags:
  - "DOUBLE TAX: Compare total cost to §338(h)(10) or §336(e) alternatives"
  - "If buyer is a corporation → §332 applies, NOT §331 — carryover basis, no step-up"
  - "Consider §336(e) as alternative — may produce better result"
review_required: false
```

### R-PSHIP-NOELECT: Partnership Interest Purchase — No §754 Election

```yaml
rule_id: R-PSHIP-NOELECT
computation_ref: "Section 4.9"
title: Partnership Interest Purchase with No §754 Election — No Inside Step-Up
category: Partnership / No Election
transaction_forms:
  - Partnership interest purchase (sale or exchange)
entity_types:
  - Partnership
  - LLC taxed as partnership
step_up_result: no_step_up (unless mandatory adjustment triggered)
buyer_benefit_location: none (outside basis only)
required_facts:
  - purchase_price
  - liabilities_assumed
  - section_754_election
  - asset_classes
required_facts_notes:
  - "liabilities_assumed is the buyer's share of partnership liabilities under §752."
  - "section_754_election must be false (if true, route to R-743b-Adjustment instead)."
  - "asset_classes must include partnership asset FMV/basis detail to check substantial built-in loss threshold under §743(d)."
  - "Substantial built-in loss (>$250K) is computed internally from asset_classes; it is not a separate primary input."
computation_overview: >
  See Section 4.9 for the canonical outside-basis / no-inside-step-up computation.
basis_mismatch_consequences:
  - "If partnership sells an asset: buyer's share of gain/loss is based on partnership's inside basis, NOT buyer's outside basis."
  - "If partnership makes a distribution: buyer's basis in distributed property may not reflect the price paid."
  - "§732(d) provides limited relief for distributions within 2 years."
advisory:
  - "Partnership SHOULD make a §754 election to avoid basis mismatch"
  - "Once made, §754 election is sticky — applies to all future years"
authorities:
  primary:
    - IRC §741, §742, §754
    - IRC §732(d)
    - Reg. §1.754-1
software_warning_flags:
  - "No inside step-up without §754 election. Recommend making the election."
  - "Basis mismatch will cause phantom gain/loss on future asset sales by partnership."
  - "Check if substantial built-in LOSS exists (>$250K) — mandatory adjustment may apply (see R-743b-Mandatory)."
review_required: false
```

### R-FREORG-1: F Reorganization — Pre-Sale S Corp Restructuring

```yaml
rule_id: R-FREORG-1
title: §368(a)(1)(F) Reorganization — Pre-Sale S Corp Restructuring
category: Pre-Sale Restructuring / Alternative Step-Up Path
transaction_forms:
  - S corp merges into new S corp or converts to LLC via F reorganization
  - Post-F-reorg, new entity sells assets or interests are sold
entity_types:
  - S corp target (converts to new S corp or LLC)
step_up_result: full_inside_step_up (achieved through post-F-reorg asset or interest sale)
buyer_benefit_location: asset_level
technique_overview: >
  The F reorganization is a "mere change in identity, form, or place of organization."
  Old S corp merges into New S corp (or converts to LLC). S election and history
  carry over — the new entity is treated as a CONTINUATION of the old for all tax
  purposes, including §1374 recognition period. After the F reorg, the new entity
  sells its assets, or (if converted to LLC) the members sell their interests
  (treated as asset sale under Rev. Rul. 99-6).
requirements:
  - "All stock of resulting corporation distributed for stock of transferor (Reg. §1.368-2(m))"
  - "Same persons own stock in identical proportions before and after (except de minimis)"
  - "Resulting corporation has no preexisting assets or tax attributes (except de minimis)"
  - "Transferor completely liquidates for tax purposes"
  - "No other corporation acquires transferor's property with §381 attribute succession"
  - "Resulting corporation acquires property only from transferor"
big_tax_interaction: >
  The F reorganization does NOT restart the §1374 recognition period. The new entity
  inherits the old S corp's full history. If the recognition period has EXPIRED,
  no BIG tax applies on the post-F-reorg asset sale. If the recognition period is
  still running, BIG tax still applies.
  KEY ADVANTAGE: If S corp has ALWAYS been an S corp (no C corp history), §1374
  never applies, and the F reorg + asset sale avoids BIG tax entirely.
  Authority: Rev. Rul. 2008-18; Reg. §1.381(b)-1(a)(2)
comparison_to_338h10:
  - "§338(h)(10): Deemed asset sale, BIG tax applies if within recognition period"
  - "F reorg + asset sale: Actual asset sale, same BIG tax rules, but can be structured to use LLC form for non-corporate buyers"
  - "F reorg is advantageous when: (a) BIG recognition period expired, (b) buyer is not a corporation (can't do §338), (c) state tax advantages"
comparison_to_336e:
  - "§336(e): Deemed asset sale, buyer need not be corporation, BIG tax applies if applicable"
  - "F reorg + sale may be preferred when state does not conform to §336(e)"
risks_and_limitations:
  - "Step-transaction doctrine: IRS may collapse F reorg + sale into single transaction if prearranged"
  - "Strict compliance with Reg. §1.368-2(m) requirements is essential"
  - "If S corp has C corp history and recognition period is running, BIG tax still applies"
  - "State tax nonconformity may create different results"
  - "Documentation must clearly establish F reorg as separate step"
authorities:
  primary:
    - IRC §368(a)(1)(F)
    - Treas. Reg. §1.368-2(m)
    - Rev. Rul. 2008-18
    - Treas. Reg. §1.381(b)-1(a)(2)
  secondary:
    - Rev. Rul. 99-5, Rev. Rul. 99-6 (LLC interest sale treatment)
    - IRC §1374 (BIG tax continuity)
software_warning_flags:
  - "Step-transaction risk: ensure F reorg has independent business purpose beyond tax"
  - "Verify all Reg. §1.368-2(m) requirements are met"
  - "If §1374 recognition period is running, BIG tax still applies"
  - "Check state conformity — some states do not recognize F reorganizations"
review_required: true
review_required_notes:
  - "Step-transaction risk requires judgment."
```

### R-338-CONSISTENCY: Asset and Stock Consistency Rules for Tiered Acquisitions

```yaml
rule_id: R-338-CONSISTENCY
title: §338 Asset and Stock Consistency Rules — Tiered Targets
category: Stock Acquisition / Tiered Structures
transaction_forms:
  - Acquisition of target that owns subsidiaries
  - §338 election for parent target
entity_types:
  - Target with subsidiaries (consolidated group or affiliated group)
gating_conditions:
  - Buyer makes §338 election for parent target
  - Parent target owns stock of subsidiaries (target affiliates)
  - Subsidiaries may themselves be targets of qualified stock purchases
asset_consistency_rule: >
  If buyer acquires an asset directly from the target or a target affiliate during
  the consistency period, and gain from the asset sale is reflected in the basis
  of target stock under Reg. §1.1502-32 investment adjustments, the buyer takes
  a CARRYOVER BASIS in the asset unless a §338 election is made for the target.
  This prevents the buyer from cherry-picking a step-up on specific assets
  without recognizing the corresponding gain.
  Authority: Reg. §1.338-8(a), (b)
stock_consistency_rule: >
  The stock consistency rule limits selective treatment of subsidiaries to
  prevent avoidance of the asset consistency rules. The buyer generally cannot
  treat some subsidiaries as asset purchases and others as stock purchases if
  doing so would circumvent the consistency requirements.
  Authority: Reg. §1.338-8(c)
tiered_acquisition_mechanics:
  - "If §338(h)(10) is made for parent, the deemed asset sale INCLUDES deemed sale of subsidiary stock"
  - "This deemed stock sale itself qualifies as a QSP for the subsidiary"
  - "Consistency rules generally require §338 election for subsidiary as well"
  - "Acquisition date for subsidiary = same as parent's acquisition date"
  - "BUT: deemed sale of subsidiary assets occurs AFTER parent's deemed asset sale"
exceptions:
  - "Assets disposed of in ordinary course of business"
  - "Assets whose basis is determined wholly by reference to transferor's basis"
  - "Debt or equity instruments issued by target or affiliate (with CFC exception)"
  - "De minimis exception: aggregate amount realized ≤ $250,000"
  - "Mitigation rule for §351 transfers"
  - "Authority: Reg. §1.338-8(d)"
required_inputs:
  - "Does target own any subsidiaries?"
  - "Ownership percentage in each subsidiary"
  - "Is a §338 election being made for each subsidiary?"
  - "Were any assets transferred between group members during consistency period?"
  - "Aggregate value of assets subject to consistency rules"
authorities:
  primary:
    - Treas. Reg. §1.338-8(a)-(d)
software_warning_flags:
  - "Tiered acquisition detected: check consistency rules for each subsidiary"
  - "If §338 election made for parent but NOT subsidiary, consistency rules may force carryover basis"
  - "Check for recent intragroup asset transfers during consistency period"
  - "De minimis exception: does aggregate amount exceed $250K?"
review_required: true
review_required_notes:
  - "Tiered structures require judgment."
```

### R-TIERED-743B: Tiered Partnership — Cascading §743(b) Adjustments

```yaml
rule_id: R-TIERED-743B
title: Tiered Partnership — Cascading §743(b) Basis Adjustments
category: Partnership / Complex Structure
transaction_forms:
  - Sale of interest in upper-tier partnership that owns interest in lower-tier partnership
entity_types:
  - Partnership (upper-tier)
  - Partnership (lower-tier)
step_up_result: buyer_specific_inside_step_up (cascading through tiers)
computation_overview: >
  When a buyer acquires an interest in an upper-tier partnership that itself owns
  an interest in a lower-tier partnership, and both have §754 elections in effect,
  the §743(b) adjustment cascades: the upper-tier adjustment flows through to the
  lower-tier partnership's assets under Reg. §1.743-1(l). The computation requires
  the liquidation-value method at EACH tier, with proper §704(c) exclusion and
  liability allocation at each level. This is one of the most complex computation
  paths in the engine and ALWAYS requires human review.
required_facts:
  - purchase_price
  - partnership_inside_basis_share
  - liabilities_assumed
  - asset_classes
  - section_754_election
  - target_holds_partnership_interest
  - lower_tier_section_754_election
  - lower_tier_asset_classes
  - upper_tier_share_of_lower_tier_liabilities
  - lower_tier_704c_layers
notes:
  - "Upper-tier computations use the same core inputs as R-743b-Adjustment."
  - "Lower-tier inputs must be provided separately using the dedicated lower-tier Section 2 fields."
authorities:
  primary:
    - IRC §743(b)
    - Reg. §1.743-1(l) (tiered partnerships)
    - IRC §755; Reg. §1.755-1
software_warning_flags:
  - "Tiered partnership detected — cascading §743(b) computation required"
  - "Both upper and lower tiers must have §754 elections for full cascade"
  - "§704(c) layers at each tier affect hypothetical-sale allocations"
review_required: true
review_required_notes:
  - "ALWAYS — tiered structures require expert judgment."
```

### R-PSHIP-MERGER-708: Partnership Merger — §708 Mechanics

```yaml
rule_id: R-PSHIP-MERGER-708
title: Partnership Merger — Assets-Over or Assets-Up Transaction
category: Partnership / Restructuring
transaction_forms:
  - Assets-over merger (terminating partnership transfers assets to surviving partnership)
  - Assets-up merger (terminating partnership distributes assets to partners, who contribute to surviving)
entity_types:
  - Partnership (terminating)
  - Partnership (surviving)
step_up_result: depends_on_method
computation_overview: >
  Partnership mergers are governed by Reg. §1.708-1(c). The assets-over method is the
  default: the terminating partnership transfers all assets and liabilities to the
  surviving partnership in exchange for interests, then distributes those interests to
  its partners in liquidation. The surviving partnership may have a §754 election in
  effect, which can generate §743(b) adjustments for the incoming partners. The
  assets-up method treats the terminating partnership as distributing assets to partners
  (triggering §734(b) if §754 in effect), followed by §721 contributions to the
  surviving partnership. Different methods produce different basis results.
required_facts:
  - partnership_merger_method
  - asset_classes
  - section_754_election
  - shareholder_list
  - liabilities_assumed
required_facts_notes:
  - "partnership_merger_method must be either assets_over or assets_up."
  - "asset_classes must capture both partnerships' FMV and basis detail."
  - "section_754_election must capture the election status of both partnerships."
  - "shareholder_list must include partner-by-partner basis and liability information."
  - "liabilities_assumed must include both partnerships' liabilities."
authorities:
  primary:
    - IRC §708
    - Treas. Reg. §1.708-1(c)
    - IRC §721
    - IRC §731
    - IRC §743(b)
    - IRC §734(b)
  secondary:
    - Rev. Rul. 2005-10 (limited to §704(c)(1)(B) / §737 consequences in assets-over mergers)
software_warning_flags:
  - "Partnership merger detected — determine assets-over vs assets-up"
  - "§754 election status of both partnerships affects basis results"
  - "Assets-up method may trigger §734(b) adjustments in terminating partnership"
review_required: true
review_required_notes:
  - "ALWAYS — merger mechanics require expert judgment."
```

---

## 4. Computation Formulas

### 4.1 Direct Asset Acquisition (R-1060-1)

```
ORDERED COMPUTATION STEPS:

Step 1: Compute Total Consideration (TC)
  TC = Cash_paid
     + FMV_of_property_transferred
     + Liabilities_assumed (all — recourse AND nonrecourse)
     + Contingent_consideration (if closed transaction: include PV at closing)
     + Buyer_transaction_costs (capitalizable portion only — see §8)

  NOTE: If contingent consideration is OPEN TRANSACTION (FMV not reasonably
  ascertainable), do NOT include until payment is fixed/received.

Step 2: Compute Seller Amount Realized (AR)
  AR = Cash_received
     + FMV_of_property_received
     + Liabilities_relieved (all — recourse AND nonrecourse)
     + Contingent_consideration (if closed transaction: include PV)
     - Seller_transaction_costs (allocable selling costs)

Step 3: Allocate TC Among Asset Classes I-VII
  See Section 5 (Residual Method Waterfall) for detailed class-by-class allocation.

Step 4: Buyer's Basis per Asset = Allocated TC per asset

Step 5: Seller's Gain/Loss per Asset
  Per asset: Amount_realized_allocated - Adjusted_basis
  Character: Apply §1245/§1250/§291 recapture first (ordinary), then §1231 gain/loss
  for trade/business property held >1 year. Inventory = ordinary. True capital assets
  (not used in trade/business) = capital gain/loss.

Step 6: Contingent Consideration Adjustments (future years)
  When CC becomes fixed or is paid:
    - Increase TC by the payment amount
    - Reallocate the additional amount through the Class I-VII waterfall
    - Adjust buyer's basis in affected assets
    - Adjust seller's gain/loss (may require amended returns)

Step 7: Earnout/Escrow/Indemnity/Working Capital True-Up Adjustments
  Treat same as contingent consideration:
    - If payment TO buyer: reduce basis of affected asset
    - If payment TO seller: increase seller's amount realized
    - If working capital adjustment: adjust purchase price and reallocate

HARD BLOCKERS (cannot compute without):
  - FMV of each asset class
  - Liability details (total, recourse/nonrecourse split)
  - Whether CC is open or closed transaction

DEFAULTS IF MISSING:
  - Transaction costs: default to zero (but flag)
  - CC terms: default to closed transaction if FMV arguably ascertainable
```

### 4.2 Section 338(g) (R-338G-1)

```
ORDERED COMPUTATION STEPS:

Step 1: Compute ADSP (Aggregate Deemed Sale Price)
  a. Grossed-Up Amount Realized (GUR):
     GUR = Amount_realized_on_RPS / Pct_RPS
     where:
       Amount_realized_on_RPS = price received for recently purchased stock
         (ignoring selling costs)
       Pct_RPS = percentage of target stock (by value) represented by
         recently purchased stock

  b. Net of Selling Costs:
     GUR_net = GUR - Selling_costs_allocable_to_RPS

  c. Add Liabilities:
     ADSP = GUR_net + Liabilities_of_old_target
     where:
       Liabilities = ALL liabilities (recourse + nonrecourse) of old target
         measured as of beginning of day after acquisition date
       CRITICAL — TAX GROSS-UP CIRCULARITY (THREE-BRANCH RULE):
         Whether circularity exists depends on WHO pays the deemed sale tax.
         The engine MUST route to the correct branch before computing ADSP.

         BRANCH A — C Corp Target, §338(g) Election: FULL CIRCULARITY
           The deemed sale tax is a liability of Old Target (paid by Old Target).
           Tax increases ADSP → increases gain → increases tax (true circular dependency).
           MUST use algebraic closed-form:

           ADSP = (GUR_net + Non_tax_liabilities - (Tax_rate × Asset_basis)) / (1 - Tax_rate)

           For a C corp target at 21%:
           ADSP = (GUR_net + Non_tax_liabilities - 0.21 × Asset_basis) / 0.79

           REGULATORY EXAMPLE (Reg. §1.338-4(g), Example 1):
             GUR = $75,000, Non-tax liabilities = $0, Asset basis = $50,400, Rate = 34%
             ADSP = $75,000 + 0 + 0.34 × (ADSP - $50,400)
             0.66 × ADSP = $75,000 - $17,136 = $57,864
             ADSP = $57,864 / 0.66 = $87,672.72
             Deemed sale gain = $87,672.72 - $50,400 = $37,272.72
               (consisting of $29,600 ordinary income + $7,672.72 capital gain)
             Tax = $37,272.72 × 0.34 = $12,672.72
             Check: $75,000 + $0 + $12,672.72 = $87,672.72 ✓

           IMPORTANT: ADSP ≠ AGUB in a §338(g) election.
             ADSP = $87,672.72 (includes deemed sale tax as liability)
             AGUB = $75,000 + $0 = $75,000 (buyer paid $75K, assumed $0 liabilities)
             The buyer does NOT assume the deemed sale tax liability.
             New Target does NOT inherit Old Target's NOLs (§338(a)(2)).
           Authority: Reg. §1.338-4(b)(2), (g) Example 1

         BRANCH B — S Corp Target, §338(h)(10), WITH §1374 BIG Tax:
           The engine must FIRST determine whether the NUBIG cap binds.

           CASE 1 — NUBIG CAP BINDS (deemed sale gain > NUBIG): NO CIRCULARITY
           The BIG tax is capped at NUBIG × tax_rate. NUBIG is a FIXED amount
           determined at the S election date — it does NOT change with ADSP.
           Therefore the BIG tax is a fixed liability, not a circular one.
           ADSP = GUR_net + Non_tax_liabilities + Fixed_BIG_tax
           where Fixed_BIG_tax = NUBIG × 21%
           NO algebraic formula needed — simple addition.
           This is the typical case in an acquisition at a premium.
           Authority: §1374(b)(1), (c)(2); Reg. §1.338(h)(10)-1(d)(3)

           CASE 2 — NUBIG CAP DOES NOT BIND (deemed sale gain ≤ NUBIG): CIRCULARITY EXISTS
           When NUBIG does not bind, BIG tax = deemed_gain × 21%.
           Since deemed_gain = ADSP - basis, and BIG tax is included in ADSP
           as a liability, this creates the SAME circularity as Branch A.
           MUST use the Branch A algebraic formula with 21% rate:
           ADSP = (GUR_net + Non_tax_liabilities - 0.21 × Asset_basis) / 0.79
           This occurs in bargain purchases, partial BIG situations, or when
           the target has significant NOLs that reduce the effective BIG exposure.

           ENGINE ROUTING: Compute preliminary_gain = GUR_net + Liabilities - Basis.
           Compute threshold = (1 - tax_rate) × remaining_NUBIG = 0.79 × remaining_NUBIG.
           If preliminary_gain ≥ threshold → Case 1 (cap binds, no circularity).
           If preliminary_gain < threshold → Case 2 (cap does not bind, use algebraic formula).
           IMPORTANT: Do NOT compare preliminary_gain to NUBIG directly. The circular
           solution inflates gain by 1/(1-t), so the cap binds at a LOWER preliminary
           gain than NUBIG. Example: prelim gain = 90, NUBIG = 100, t = 21%.
           Threshold = 0.79 × 100 = 79. Since 90 > 79, cap binds → Case 1.
           (Circular solution would give 90/0.79 = 113.92 > 100, confirming the cap binds.)
           If NOLs, capital loss carryforwards, or credits reduce the effective BIG
           exposure, the engine should solve against the actual capped tax function
           rather than using the simple threshold test.

         BRANCH C — Consolidated Subsidiary, §338(h)(10): NO CIRCULARITY
           The deemed sale tax is paid by the SELLING CONSOLIDATED GROUP
           (on the P-S consolidated return), NOT by Old Target itself.
           Per Reg. §1.338(h)(10)-1(d)(3), the deemed sale tax is NOT
           included as a liability of Old Target for ADSP purposes.
           ADSP = GUR_net + Liabilities (excluding deemed sale tax)
           NO algebraic formula needed — simple addition.
           Authority: Reg. §1.338(h)(10)-1(d)(3)

         For partnerships: No entity-level tax, so no circularity.
           §743(b) adjustment is computed at the partner level.

  d. Contingent Consideration:
     If closed transaction: include PV in GUR
     If open transaction: adjust ADSP when payment fixed/paid

Step 2: Target Recognizes Gain/Loss on Deemed Asset Sale
  Allocate ADSP among assets per §1.338-6 residual method
  Gain/loss per asset = Allocated_ADSP - Target's_adjusted_basis
  Character per asset (§1245/§1250 recapture → ordinary; §1231 for trade/business property; capital for true capital assets)

Step 3: Compute AGUB (Adjusted Grossed-Up Basis)
  a. Grossed-Up Basis of RPS (GBRPS):
     GBRPS = (Buyer's_basis_in_RPS × (100% - Pct_NRPS) / Pct_RPS) + Acq_costs_for_RPS
     where:
       Buyer's_basis_in_RPS = cost basis of recently purchased stock (EXCLUDING acq costs)
       Acq_costs_for_RPS = acquisition costs allocable to recently purchased stock
       NOTE: Per Reg. §1.338-5(c), the basis is FIRST grossed up by the fraction,
         THEN acquisition costs are ADDED. Costs are NOT grossed up.
         For 100% purchases: fraction = 1, so GBRPS = Basis + Acq_costs (no difference)
         For partial purchases: grossing up costs would overstate AGUB.
       Pct_NRPS = percentage of target stock (by value) represented by
         nonrecently purchased stock

  b. Add Basis of NRPS:
     If gain recognition election made: step up NRPS basis per §1.338-5(d)(3)
     If NO gain recognition election: use historic basis of NRPS
     NOTE: Acquisition costs for NRPS increase the historic basis of that stock.

  c. Add Liabilities:
     Add Liabilities_of_new_target (measured as of beginning of day after
     acquisition date; recourse + nonrecourse)

  AGUB = GBRPS (includes RPS acq costs) + Basis_of_NRPS (includes NRPS acq costs) + Liabilities
  NOTE: For 100% stock purchases (the vast majority of deals), Pct_NRPS = 0,
    and AGUB simplifies to: Purchase_price + Acq_costs + Liabilities

Step 4: Allocate AGUB Among Assets
  Per §1.338-6 residual method (see Section 5)
  Buyer's basis per asset = Allocated AGUB

Step 5: IMPORTANT — Double Tax Result
  Seller tax: capital gain on stock sale
  Target tax: gain on deemed asset sale
  Total tax = BOTH (this is why 338(g) is rare for domestic targets)

HARD BLOCKERS:
  - Percentage RPS and NRPS
  - FMV of target assets
  - Liabilities at measurement date
```

### 4.3 Section 338(h)(10) (R-338H10-1)

```
ORDERED COMPUTATION STEPS:

Steps 1-4: SAME AS 338(g) for ADSP computation, BUT with critical AGUB difference:

  AGUB FOR §338(h)(10) — AUTOMATIC GAIN RECOGNITION ELECTION (GRE):
    In a §338(g) election, the GRE for nonrecently purchased stock (NRPS) is OPTIONAL.
    In a §338(h)(10) election, the GRE is AUTOMATIC.
    Reg. §1.338(h)(10)-1(d)(1): "P is automatically deemed to have made a gain
    recognition election for its nonrecently purchased T stock, if any."
    
    EFFECT: The purchasing corporation is treated as having sold its NRPS on the
    acquisition date for the "basis amount," which steps up NRPS basis to FMV
    (matching the per-share price of the recently purchased stock).
    
    AGUB COMPUTATION WITH NRPS:
      # Step 1: Gross up RPS basis WITHOUT acquisition costs
      Raw_grossed_up_RPS = RPS_cost × (100% - Pct_NRPS) / Pct_RPS
      # Step 2: ADD acquisition costs AFTER gross-up (Reg. §1.338-5(c)(3))
      # "The grossed-up basis... is ADJUSTED to reflect... acquisition costs"
      # Costs are NOT inside the gross-up multiplication — they are added afterward.
      Grossed_up_RPS_basis = Raw_grossed_up_RPS + Acq_costs_allocable_to_RPS
      # Step 3: NRPS basis amount uses the RAW grossed-up amount (pre-cost)
      NRPS_basis_after_GRE = Raw_grossed_up_RPS × Pct_NRPS / (100% - Pct_NRPS)
      # Step 4: AGUB
      AGUB = Grossed_up_RPS_basis + NRPS_basis_after_GRE + Liabilities
    
    EXAMPLE: Buyer owns 10% NRPS (historic basis $1M), buys 80% for $16M,
      buyer acquisition costs $1M, no liabilities.
      Raw grossed-up RPS = $16M × 90/80 = $18M
      Grossed-up RPS basis = $18M + $1M (acq costs added after) = $19M
      NRPS after automatic GRE = $18M × 10/90 = $2M (uses raw, not adjusted)
      AGUB = $19M + $2M = $21M
    
    Authority: Reg. §1.338(h)(10)-1(d)(1); Reg. §1.338-5(c)(1)-(3), (d)(3)(ii)
   

Step 5: KEY DIFFERENCE — Stock Sale is DISREGARDED
  Seller does NOT recognize gain on the stock sale.
  Only the deemed asset sale gain is recognized.

Step 6: Deemed Liquidation (critical step — often missed)
  After deemed asset sale, old target is treated as distributing all assets
  to selling group/shareholders and ceasing to exist.

  FOR S CORP TARGET:
    a. Compute GROSS_DEEMED_SALE_ITEMS by character from the deemed asset sale:
       - Ordinary items (§1245/§1250/§291 recapture, inventory)
       - §1231 items (trade/business property held >1 year, after recapture)
       - Capital items (true §1221 capital assets)
    b. Compute §1374 BIG_TAX at entity level under Step 7
    c. Compute BIG_TAX_LOSS under §1366(f)(2):
       The §1374 tax is treated as a LOSS sustained by the S corporation.
       Allocate this loss proportionately among the recognized built-in gain
       character buckets that gave rise to the tax. This preserves character
       for the loss item flowing through to shareholders.
       Authority: §1366(f)(2); Reg. §1.1366-1
    d. Per shareholder pass-through (§1366):
       pass_through_income = pct × GROSS_DEEMED_SALE_ITEMS (by character)
       pass_through_BIG_tax_loss = pct × BIG_TAX_LOSS (by character)
    e. Basis adjustment under §1367:
       New_basis = Original_basis
                 + shareholder's income items (§1367(a)(1) — increases)
                 − shareholder's BIG-tax loss items (§1367(a)(2)(B) — decreases)
       NET effect: New_basis = Original_basis + (deemed_sale_gain − BIG_tax)
       The net number is identical to the simplified formula, but the engine
       MUST preserve both items separately for audit-grade K-1 reporting.
       Authority: Reg. §1.338(h)(10)-1(d)(5)(i); §1367(a)(1)-(2)
    f. Deemed liquidation under §331:
       Shareholder_liquidation_gain = Amount_received − Adjusted_basis_after_1367
       (Amount_received = shareholder's share of purchase price)
    g. Character of liquidation gain: CAPITAL

  FOR CONSOLIDATED SUBSIDIARY:
    a. Deemed sale gain included in consolidated return
    b. Deferred intercompany items may be triggered (Reg. §1.1502-13)
    c. ELA recognized on deemed liquidation (Reg. §1.1502-19)
    d. Unified loss rule may require basis reduction (Reg. §1.1502-36)

Step 7: §1374 BIG Tax (S Corp only, if applicable)
  Prerequisite: Target was formerly C corp; within recognition period (5 years)

  PSEUDOCODE — §1374 BIG TAX COMPUTATION:

  # Per-asset RBIG/RBIL determination (Reg. §1.1374-4)
  for each asset disposed during recognition_period:
    if asset_held_at_S_election_date:
      BIG_LIMIT = max(0, FMV_at_S_election - Basis_at_S_election)
      BIL_LIMIT = max(0, Basis_at_S_election - FMV_at_S_election)
      REALIZED_GAIN = max(0, Sale_price - Adjusted_basis_at_sale)
      REALIZED_LOSS = max(0, Adjusted_basis_at_sale - Sale_price)
      RBIG = min(REALIZED_GAIN, BIG_LIMIT)  # capped at built-in gain at S election
      RBIL = min(REALIZED_LOSS, BIL_LIMIT)  # capped at built-in loss at S election
    else:  # acquired after S election
      RBIG = 0
      RBIL = 0

  # Net RBIG computation (Reg. §1.1374-2(a))
  GROSS_RBIG = sum(RBIG for all assets)
  GROSS_RBIL = sum(RBIL for all assets)
  # CRITICAL: Prior-year RBIG carryover MUST be included in the pre-limitation amount.
  # Reg. §1.1374-2(a)(1) defines PLĀ as taxable income determined "considering only
  # its recognized built-in gain, recognized built-in loss, and recognized built-in
  # gain carryover." Reg. §1.1374-2(c) confirms the carryover is "included in its
  # pre-limitation amount for the succeeding taxable year."
  # The carryover retains its character (ordinary/capital) from the year it arose.
  # with exact regulatory text.
  PRE_LIMITATION_AMOUNT = GROSS_RBIG - GROSS_RBIL + PRIOR_YEAR_RBIG_CARRYOVER
  # When computing ratable character allocation below, the carryover's character
  # components (prior_year_RBIG_carryover_ordinary and _capital) must be added
  # to the corresponding current-year items BEFORE applying the ratable factor.

  # Three-part limitation — APPLIED FIRST (Reg. §1.1374-2(a)(1)-(3))
  TAXABLE_INCOME_LIMIT = S_corp_taxable_income_as_C_corp  # including operating expenses
  NUBIG_LIMIT = NUBIG_at_S_election - sum(NRBIG_prior_years)
  NRBIG = min(PRE_LIMITATION_AMOUNT, TAXABLE_INCOME_LIMIT, NUBIG_LIMIT)

  # Character allocation of NRBIG (Reg. §1.1374-2(b))
  # NRBIG consists of a RATABLE portion of each item of income, gain, loss,
  # and deduction in the pre-limitation amount. Each signed item is multiplied
  # by the SAME factor: NRBIG / PRE_LIMITATION_AMOUNT.
  # DO NOT use absolute values. This applies in ALL cases (with or without losses).
  # Authority: Reg. §1.1374-2(b), (e) Example
  if PRE_LIMITATION_AMOUNT > 0 and PRE_LIMITATION_AMOUNT != NRBIG:
    ratable_factor = NRBIG / PRE_LIMITATION_AMOUNT
    # Apply factor to each individual SIGNED item of RBIG/RBIL:
    for each item_i in all_RBIG_and_RBIL_items:
      ratable_item_i = item_i × ratable_factor
    # Aggregate ratable items by character:
    ORDINARY_SHARE = sum(ratable ordinary items)  # preserves sign
    CAPITAL_SHARE = sum(ratable capital items)     # preserves sign
    # Verify: ORDINARY_SHARE + CAPITAL_SHARE == NRBIG
  elif PRE_LIMITATION_AMOUNT > 0:  # NRBIG == PRE_LIMITATION (no cap applied)
    ORDINARY_SHARE = net_ordinary_RBIG  # sum of ordinary gains - ordinary losses
    CAPITAL_SHARE = net_capital_RBIG    # sum of capital gains - capital losses
  else:
    ORDINARY_SHARE = 0; CAPITAL_SHARE = 0

  # Recognized built-in gain carryover (Reg. §1.1374-2(c))
  # SETTLED (regulatory text): Carryover exists ONLY when the TAXABLE
  # INCOME LIMITATION is the binding constraint. Regulatory text:
  #   "If an S corporation's net recognized built-in gain for any taxable year
  #    is equal to its taxable income limitation, the amount by which its
  #    pre-limitation amount exceeds its taxable income limitation is a
  #    recognized built-in gain carryover included in its pre-limitation
  #    amount for the succeeding taxable year."
  # If NUBIG or pre-limitation is the binding constraint, NO carryover.
  if NRBIG == TAXABLE_INCOME_LIMIT and PRE_LIMITATION_AMOUNT > TAXABLE_INCOME_LIMIT:
    RBIG_CARRYOVER = PRE_LIMITATION_AMOUNT - TAXABLE_INCOME_LIMIT
    # Character: ratable portion of items NOT included in NRBIG (preserves character)
  else:
    RBIG_CARRYOVER = 0
  # Authority: Reg. §1.1374-2(c)

  # §382 interaction — compute available NOL (if §382 applies)
  # CRITICAL — TWO SEPARATE POOLS:
  #   §1374 NUBIG = measured at S-election date (for BIG tax cap)
  #   §382 NUBIG = measured immediately before ownership change (for §382(h) expansion)
  # CRITICAL — USE §382 RBIG, NOT §1374 NRBIG:
  #   §382(h)(1)(A) increase uses RBIG as defined under §382(h), which is the
  #   actual recognized built-in gain — NOT capped by §1374's taxable income limit.
  #   Using NRBIG (the §1374-capped amount) understates the expansion when TI binds.
  if section_382_applies:
    RBIG_FOR_382 = GROSS_RBIG  # actual RBIG, not §1374-capped NRBIG
    EXPANDED_382_LIMIT = section_382_limitation + min(RBIG_FOR_382, remaining_382_NUBIG)
    AVAILABLE_NOL = min(C_corp_NOL_carryforward, EXPANDED_382_LIMIT)
  else:
    AVAILABLE_NOL = C_corp_NOL_carryforward
  # Authority: §382(h)(1)(A); Notice 2003-65

  # Apply C corp NOL offset — reduces BOTH ordinary and capital PRO RATA
  # Authority: Reg. §1.1374-5(a); Reg. §1.1374-1(a)
  if NRBIG > 0 and AVAILABLE_NOL > 0:
    NOL_USED = min(AVAILABLE_NOL, NRBIG)
    ORDINARY_AFTER_NOL = ORDINARY_SHARE × (1 - NOL_USED / NRBIG)
    CAPITAL_AFTER_NOL = CAPITAL_SHARE × (1 - NOL_USED / NRBIG)
  else:
    ORDINARY_AFTER_NOL = ORDINARY_SHARE
    CAPITAL_AFTER_NOL = CAPITAL_SHARE

  # Apply C corp capital loss offset (only to POSITIVE capital gain component)
  # If capital component is already negative (from ratable allocation of RBIL),
  # CL carryforward does NOT apply — the negative amount flows through to final netting.
  CL_OFFSET = min(C_corp_CL_carryforward, max(0, CAPITAL_AFTER_NOL))
  CAPITAL_AFTER_CL = CAPITAL_AFTER_NOL - CL_OFFSET
  # NOTE: CAPITAL_AFTER_CL CAN be negative. Do NOT floor to zero here.
  # The negative capital must offset positive ordinary in the final netting step.

  # Final NRBIG after all offsets
  # CRITICAL: Do NOT separately floor ordinary before netting against capital.
  # Signed ordinary and capital must net first; floor only the combined total.
  # If ORDINARY_AFTER_NOL is negative, it offsets CAPITAL_AFTER_CL before flooring.
  NRBIG_AFTER_ALL_OFFSETS = max(0, ORDINARY_AFTER_NOL + CAPITAL_AFTER_CL)

  # Tax computation (§1374(b)(1), §11(b))
  TENTATIVE_BIG_TAX = NRBIG_AFTER_ALL_OFFSETS × 0.21  # highest §11 rate

  # Apply C corp §39 business credit carryforwards ONLY (§1374(b)(3))
  # ALLOWED: §39 business credits from C corp years (e.g., R&D credit)
  # NOT ALLOWED: Foreign tax credits (§1374(b)(3)(A); Reg. §1.1374-6(a))
  # NOT AVAILABLE: §53 minimum tax credits (fully refunded by 2021 per §53(e))
  # Authority: §1374(b)(3)(A)-(B); Reg. §1.1374-6(a)
  BIG_TAX = max(0, TENTATIVE_BIG_TAX - C_corp_credit_carryforward)

  # BIG tax treatment: see Step 6 above (§1366(f)(2) loss item).
  # The engine must NOT use "net pass-through = gain - BIG tax" as a scalar.
  # Instead, pass through gross deemed-sale items AND separate BIG-tax loss items.
  §199A INTERACTION: Post-BIG-tax pass-through income may qualify for the §199A
    QBI deduction (now permanent under OBBBA §70105).
  Authority: §1374; Reg. §1.1374-1 through -6; §199A; §382(h)(1)(A); Notice 2003-65

Step 8: Installment Method (if applicable)
  Available for eligible assets in the deemed sale:
    ELIGIBLE: Capital assets, depreciable property (excess over recapture)
    NOT ELIGIBLE: Inventory (§453(b)(2)(B)), dealer property (§453(b)(2)(A)),
      publicly traded securities (§453(k)), §1245/§1250 recapture portion (§453(i))
  Recapture income recognized in FULL in year of sale — only excess deferred.

  Special rule for §338(h)(10) — Reg. §1.338(h)(10)-1(d)(8):
    Old target treated as receiving installment obligations in deemed sale.
    In deemed liquidation, old target distributes obligations to shareholders.
    Under §453B(h) and §453(h), distribution does NOT trigger gain at corporate level
    (except for subchapter S taxes like §1374 BIG tax).
    Shareholders report gain as payments received using gross profit ratio.
  Authority: §453, §453B; Reg. §1.338(h)(10)-1(d)(8); Reg. §1.453-11

FORMULA SUMMARY — S CORP SELLER TOTAL TAX:
  Entity_tax = BIG_tax (if applicable)

  For each shareholder:
    Gross_pass_through_tax =
      ordinary_income_items × federal_ordinary_rate
      + unrecaptured_1250_items × 25%
      + net_1231_items × capital_gains_rate
      + true_capital_items × capital_gains_rate

    BIG_tax_loss_tax_benefit =
      ordinary_BIG_tax_loss_items × federal_ordinary_rate
      + unrecaptured_1250_BIG_tax_loss_items × 25%
      + net_1231_BIG_tax_loss_items × capital_gains_rate
      + true_capital_BIG_tax_loss_items × capital_gains_rate

    Pass_through_tax = Gross_pass_through_tax − BIG_tax_loss_tax_benefit
    Liquidation_tax = Liquidation_gain × capital_gains_rate
    NIIT = computed on applicable net-investment-income amounts

    Shareholder_tax = Pass_through_tax + Liquidation_tax + NIIT

  Total_seller_cost = Entity_tax + Sum_of_all_shareholder_taxes

S CORP TAX YEAR MECHANICS
  The S corporation's tax year ENDS on the acquisition date.
  The deemed sale gain is reported on the S corp's FINAL Form 1120-S
  for the short year ending on the acquisition date.
  ALL income (pre-sale operating income + deemed sale gain) is allocated
  to the SELLING shareholders — the buyer gets ZERO allocation.
  The §1377(a)(2) closing-of-the-books election is available (joint election
  by corporation and all affected shareholders) to allocate items based on
  actual results through the acquisition date rather than pro-rata.
  Authority: Reg. §1.338(h)(10)-1(d)(5)(iii); §1377(a)(2)

QSUB LOOK-THROUGH
  If the S corp target's only asset is 100% stock of a QSub:
    - The QSub is disregarded for federal tax purposes (§1361(b)(3)(A))
    - The deemed sale is of the QSub's UNDERLYING ASSETS (not QSub stock)
    - ADSP includes the QSub's liabilities (not just the parent S corp's liabilities)
    - AGUB is allocated among the QSub's assets per §1060
    - The shareholder's basis adjustment and §331 result flow through as usual
  Authority: Reg. §1.1361-4(a)(1); Reg. §1.338(h)(10)-1

EARNOUT REDETERMINATION
  When contingent consideration (earnout) becomes fixed/determinable in a later year:
    - ADSP is REDETERMINED under Reg. §1.338-4(b)(2)(ii) and Reg. §1.338-7
    - Additional amount allocated through §1060 waterfall
    - If Classes I-VI were already filled to FMV at closing, the entire
      earnout amount goes to Class VII (goodwill)
    - Additional goodwill basis amortized over REMAINING years of original
      15-year §197 period (not a new 15-year period)
      Authority: Reg. §1.197-2(f)(2)(i)
    - Shareholder recognizes additional gain in the earnout year as
      §1366 PASS-THROUGH income (not additional §331 liquidation proceeds)
      The deemed sale gain is recalculated; the S corp is treated as recognizing
      additional gain, which passes through to selling shareholders on amended K-1s.
  Authority: Reg. §1.338-7; Reg. §1.338(h)(10)-1(d)(8)

§1374 NOL/CAPITAL LOSS ORDERING
  THERE IS NO SPECIFIC ORDERING RULE in the regulations.
  When NRBIG consists of both ordinary income and capital gain components,
  and the S corp has both C corp NOL and capital loss carryforwards:
    - The regulations (§1.1374-5) say NOLs are "allowed as deductions" but
      do not specify whether they reduce ordinary first, capital first, or pro rata.
    - NOL reduces BOTH components pro rata (per Reg. §1.1374-2(b) ratable allocation).
    - Capital loss ONLY offsets the capital gain component.
    - MOST CONSERVATIVE approach: Apply NOL first (pro rata to both ordinary and
      capital), then apply capital loss to remaining capital gain. This produces
      the HIGHEST BIG tax.
    - review_required: true — Flag for practitioner review. No definitive authority.
  Authority: Reg. §1.1374-2(a), (b); Reg. §1.1374-5

DEEMED SALE AT A LOSS
  If ADSP < aggregate asset basis, the deemed sale produces a NET LOSS.
    - Loss allocated in REVERSE through §1060 waterfall: Class VII first,
      then VI, then V, etc. No asset's basis can go below zero.
    - Loss passes through to shareholders under §1366
    - Shareholder loss subject to THREE limitations:
      (a) §1366(d) basis limitation: cannot deduct more than stock basis + loans
      (b) §465 at-risk rules: limited to amount at risk
      (c) §469 passive activity rules: passive loss only offsets passive income
    - Buyer gets a STEP-DOWN in basis: AGUB < old target basis
      This means buyer's asset basis is LOWER than what target had.
  Authority: §1366(d); §465; §469; Reg. §1.338-6
```

### 4.4 Section 336(e) (R-336E-1)

```
ORDERED COMPUTATION STEPS:

Step 1: Compute GUR and GUR_net
  GUR = Amount_realized_on_RDS / Pct_RDS
  GUR_net = GUR - Selling_costs_allocable_to_RDS
  where:
    Amount_realized_on_RDS = price received for recently disposed stock
    Pct_RDS = percentage of target stock (by value) represented by recently disposed stock

Step 2: Compute ADADP (Aggregate Deemed Asset Disposition Price)
  Apply the SAME three-branch routing as Section 4.2 Branch B, substituting RDS for RPS:

  BRANCH A — C Corp Target, §336(e): FULL CIRCULARITY
    Same algebraic formula as Section 4.2 Branch A:
    ADADP = (GUR_net + Liabilities_of_old_target - Tax_rate × Asset_basis) / (1 - Tax_rate)
    Authority: Reg. §1.336-3(b), (d), (e)

  BRANCH B — S Corp Target, §336(e), WITH §1374 BIG Tax:
    - No BIG exposure: ADADP = GUR_net + Liabilities_of_old_target
    - NUBIG cap binds (Case 1): ADADP = GUR_net + Liabilities_of_old_target + Fixed_BIG_tax
      where Fixed_BIG_tax = remaining_NUBIG × 21%
    - NUBIG cap does NOT bind (Case 2): solve algebraically:
      ADADP = (GUR_net + Liabilities_of_old_target - 0.21 × Asset_basis) / 0.79
    Routing test: if preliminary_gain ≥ 0.79 × remaining_NUBIG → Case 1.
    Authority: Reg. §1.336-3(b), (d), (e) — "determinations may require
    trial-and-error computations" (same language as Reg. §1.338-4(e)).

Step 3: Compute AGUB

  3A. Grossed-up basis of all recently disposed stock (GRD_all)

    Aggregate_RDS_basis_excl_costs =
      sum(holder.rds_cost_excl_acq_costs for holder in recently_disposed_stock_holders)

    Total_RDS_acq_costs =
      sum(holder.rds_acq_costs for holder in recently_disposed_stock_holders)

    Total_Pct_RDS =
      sum(holder.pct_rds for holder in recently_disposed_stock_holders)

    Total_Pct_NRDS =
      sum(holder.pct_nrds for holder in nonrecently_disposed_stock_holders)

    GRD_all =
      Aggregate_RDS_basis_excl_costs × (100% - Total_Pct_NRDS) / Total_Pct_RDS
      + Total_RDS_acq_costs

    NOTE: Aggregate basis is computed WITHOUT acquisition costs; costs are added
    AFTER gross-up. This matches Reg. §1.336-4(d) Example 1.

  3B. Basis of nonrecently disposed stock (BND_total) — PER-HOLDER computation

    Under Reg. §1.336-4(c), three separate GRE rules apply:
      (c)(1): Any 80-percent purchaser is automatically deemed to have made GRE.
      (c)(2): All persons RELATED to the 80-percent purchaser are also automatically
              deemed to have made GRE — even if they did not affirmatively elect.
      (c)(3): A non-80-percent purchaser may affirmatively elect GRE, BUT all persons
              related to that non-80-percent purchaser must ALSO elect. If any related
              person does not elect, the election has NO EFFECT for the entire group.
    Each NRDS holder determines their OWN basis amount by reference to their OWN
    recently disposed and nonrecently disposed stock, NOT by reference to all stock
    in the aggregate. Authority: Reg. §1.336-4(c)(1)-(3); Reg. §1.336-1(b)(18).

    For each holder h in nonrecently_disposed_stock_holders:

      # Step 3B-1: Determine whether a GRE is effective for holder h

      If h.is_80_pct_purchaser = true OR h.is_related_to_80_pct_purchaser = true:
        h.gre_effective = true
        h.gre_effective_reason = "automatic_GRE_under_Reg_1.336-4(c)(1)-(2)"

      Else if h.gre_made = true:
        # Non-80-percent purchaser affirmative election — check group consistency
        Related_group = all holders r in nonrecently_disposed_stock_holders
          where r.related_person_group_id = h.related_person_group_id

        If every r in Related_group has r.gre_made = true:
          h.gre_effective = true
          h.gre_effective_reason = "affirmative_GRE_under_Reg_1.336-4(c)(3)"
        Else:
          h.gre_effective = false
          h.gre_effective_reason = "ineffective_GRE_not_all_related_persons_elected"
          Emit warning:
            "GRE ineffective for holder " + h.holder_id +
            " because not all related persons in related_person_group_id " +
            h.related_person_group_id + " made GRE. Reg. §1.336-4(c)(3)."

      Else:
        h.gre_effective = false
        h.gre_effective_reason = "no_GRE"

      # Step 3B-2: Determine basis of NRDS for holder h

      If h.gre_effective = false:
        h.BND = h.historic_basis_nrds

      Else:
        # Holder-specific RDS inputs are determined by matching holder_id in
        # recently_disposed_stock_holders. If multiple purchases were made by the
        # same holder, aggregate them before applying the basis-amount formula.
        h.Pct_RDS_holder =
          sum(r.pct_rds for r in recently_disposed_stock_holders
              where r.holder_id = h.holder_id)

        h.RDS_basis_holder_excl_costs =
          sum(r.rds_cost_excl_acq_costs for r in recently_disposed_stock_holders
              where r.holder_id = h.holder_id)

        If h.Pct_RDS_holder > 0:
          h.Raw_grossed_up_RDS =
            h.RDS_basis_holder_excl_costs × (100% - h.pct_nrds) / h.Pct_RDS_holder
          h.Basis_amount_NRDS =
            h.Raw_grossed_up_RDS × h.pct_nrds / (100% - h.pct_nrds)
          h.BND = h.Basis_amount_NRDS

        Else if h.basis_amount_nrds_override is provided:
          h.BND = h.basis_amount_nrds_override
          Set review_required = true
          Emit warning:
            "Holder " + h.holder_id +
            " has effective GRE but no holder-level RDS. " +
            "basis_amount_nrds_override used. Requires practitioner review."

        Else:
          HARD BLOCK:
            "Holder " + h.holder_id +
            " has effective GRE but no holder-level RDS from which to compute " +
            "basis amount. Provide basis_amount_nrds_override or route to " +
            "practitioner review. Reg. §1.336-4(c)."

    BND_total = sum(h.BND for h in nonrecently_disposed_stock_holders)

  3C. Final AGUB

    AGUB = GRD_all + BND_total + Liabilities_of_new_target

  SINGLE-PURCHASER SIMPLIFICATION:
    When there is only one purchaser who acquires all RDS and holds all NRDS,
    the aggregate fields (percent_recently_disposed_stock, etc.) may be used and
    the formulas simplify to the same structure as §338 AGUB in Section 4.3.

  Authority: Reg. §1.336-4(a)-(d); imports §1.338-5 AGUB principles.
  Regression tests: RT-9 (Example 1, AGUB = $1,051) and RT-10 (Example 2, AGUB = $1,091).

Steps 4-8: SAME AS §338(h)(10) (Section 4.3 Steps 2-8)
  Allocate ADADP/AGUB per §1060 residual method
  Deemed asset sale + deemed liquidation
  §1374 BIG tax if S corp (full pseudocode in Section 4.3 Step 7)
  §1366(f)(2) pass-through of gross items + BIG-tax loss items
  Single level of tax

KEY DIFFERENCES FROM §338(h)(10):
  - Buyer does NOT need to be a corporation
  - Election deadline: timely filed return (not §338 deadline)
  - Seller initiates (with target's cooperation)
  - Available for dispositions by sale, exchange, or distribution
  - "Disposition" is broader than "purchase" (§338 term)
  - Related party exclusion is different (Reg. §1.336-1(b)(12))
```

### 4.5 Partnership Interest Acquisition with §754/§743(b)

```
ORDERED COMPUTATION STEPS:

Step 1: Compute Seller's Amount Realized (AR)
  AR = Cash_received
     + FMV_of_property_received
     + Reduction_in_seller's_share_of_partnership_liabilities
  where:
    Liability_reduction = Seller's_pre_sale_share - Seller's_post_sale_share
    (For 100% sale: seller's entire share of liabilities)
    Liabilities bifurcated per §752:
      Recourse → allocated to partners bearing economic risk of loss (§1.752-2)
      Nonrecourse → allocated per minimum gain, §704(c) gain, excess per
        profit sharing ratio (§1.752-3)

Step 2: Compute Seller's Gain/Loss
  Gain/Loss = AR - Seller's_outside_basis
  Apply §751 FIRST:
    Ordinary income = seller's share of hot asset gain (hypothetical sale)
    Capital gain = total gain - ordinary income

Step 3: Compute Buyer's Outside Basis
  Outside_basis = Amount_paid + Buyer's_share_of_partnership_liabilities
                + Capitalized_acquisition_costs

Step 4: Compute Buyer's Share of Inside Basis
  Inside_basis_share = Buyer's share of partnership's adjusted basis in
    ALL assets (using liquidation value method per Reg. §1.743-1(d))
  NOTE: Includes buyer's share of partnership liabilities

Step 5: Compute §743(b) Adjustment
  Adj_743b = Outside_basis - Inside_basis_share
  If positive → increase basis of partnership assets (for buyer only)
  If negative → decrease basis of partnership assets (for buyer only)

Step 6: Allocate §743(b) Adjustment per §755
  CROSS-REFERENCE ONLY — do not restate allocation sub-rules here.
  The full two-stage allocation mechanics (between-class and within-class,
  including purchased-transfer vs substituted-basis distinctions, proportional
  allocation, fill-up rules, and basis-cannot-go-below-zero limitation) are
  defined EXCLUSIVELY in R-755-Allocation (Section 3).
  Section 4.5 does not contain independent allocation logic.
  Authority: Reg. §1.755-1(b)(1)-(5)

Step 7: Contingent Consideration
  If open: adjust AR and outside basis as payments made
  If closed: include PV; adjust if actual differs

HARD BLOCKERS:
  - Partnership asset FMVs and basis
  - Liability allocation (recourse/nonrecourse split)
  - §754 election status
  - Hot asset identification
```

### 4.6 Disregarded Entity Interest Sale (R-DE-1)

```
ORDERED COMPUTATION STEPS:

Step 1: Determine sale fraction
  Sale_fraction = percent_acquired / 100
  Retained_fraction = 1 - Sale_fraction

Step 2: Branch by 100% vs partial sale

  BRANCH A — 100% Sale (Full Inside Step-Up)
    1. Treat owner as receiving deemed liquidating distribution of all DE assets
       and liabilities.
    2. Owner is treated as selling ALL DE assets to buyer.
       AR = Cash + FMV_of_property + Liabilities_assumed
    3. If trade or business: allocate under §1060 / Section 5 waterfall.
    4. Buyer's basis per asset = allocated purchase price (full step-up).
    5. Seller's gain/loss per asset = allocated amount realized − adjusted basis.
       Character: §1245/§1250 recapture → ordinary; §1231 for trade/business
       property held >1 year; capital for true §1221 capital assets.
    Authority: Treas. Reg. §301.7701-2, -3 (general disregarded-entity asset-sale treatment);
    Reg. §301.7701-3.

  BRANCH B — Partial Sale (<100%) — SPLIT BASIS, NOT Full Step-Up
    Under Rev. Rul. 99-5, Situation 1:
    1. Treat owner as selling an undivided Sale_fraction interest in EACH
       of the DE's underlying assets directly to buyer.
    2. If trade or business: apply §1060 residual method to the consideration
       for the SOLD FRACTION only. The allocation attaches only to the sold
       slices of the underlying assets.
    3. For each asset:
         Sold_slice_basis = Sale_fraction × asset_adjusted_basis
         Buyer_cost_basis_in_sold_slice = allocated_amount_realized_on_sold_slice
         Seller_gain_or_loss = Buyer_cost_basis_in_sold_slice − Sold_slice_basis
         Character: same rules as Branch A.
    4. Immediately after the deemed sale, seller and buyer are treated as
       contributing their respective undivided interests to a newly formed
       partnership under §721 (tax-free contribution — no additional gain).
    5. New partnership inside basis for each asset:
         Buyer_contributed_basis = Buyer_cost_basis_in_sold_slice
         Seller_contributed_basis = Retained_fraction × asset_adjusted_basis
         Partnership_inside_basis = Buyer_contributed_basis + Seller_contributed_basis
    6. Result: SPLIT BASIS. The partnership has a mix of cost basis (from buyer)
       and carryover basis (from seller). This is fundamentally different from
       a full inside step-up.
    7. The new partnership should consider making a §754 election so that any
       future transfers trigger §743(b) adjustments.
    Authority: Rev. Rul. 99-5, Situation 1; IRC §721; Reg. §301.7701-3.
    Regression test: RT-7 (50% sale → basis $7M); RT-11 (40% sale → basis $15.6M).

Step 3: Output
  For 100% sales: buyer asset basis schedule under §1060.
  For partial sales: seller gain/loss on sold slices, buyer cost basis on sold slices,
    seller carryover basis on retained slices, and new partnership inside basis by asset.

NOTE: Legal form is equity transfer. Tax form is asset sale. These DIVERGE.
NOTE: For partial sales, the engine MUST flag review_required: true.
```

### 4.5A Section 751 Hot Asset Recharacterization (R-751-HotAssets)

```
ORDERED COMPUTATION STEPS:
  1: Identify hot assets: unrealized receivables (§751(c)) and inventory items (§751(d))
  2: Unrealized receivables INCLUDE §1245 and §1250 recapture amounts — broader than just receivables
  3: Compute hypothetical sale of all partnership assets at FMV
  4: Determine seller's share of gain/loss attributable to hot assets
  5: That portion = ordinary income to seller
  6: Remainder = capital gain/loss under §741
  7: §751 applies BEFORE §741 capital gain treatment

INTERACTION WITH §743(b):
  The §743(b) adjustment is taken into account in the hypothetical sale computation
  for the buyer's future share of gain/loss. This means the step-up effectively
  offsets the buyer's share of hot asset gain going forward.

Authority: IRC §751(a)-(d); Treas. Reg. §1.751-1(a)-(c)
```

### 4.5B Mandatory §743(d) Basis Adjustment Trigger (R-743b-Mandatory)

```
TRIGGER TEST:
  Substantial built-in loss exists if EITHER:
    (a) Partnership's adjusted basis in property exceeds FMV by MORE than $250,000, OR
    (b) Transferee would be allocated a loss of MORE than $250,000 if all assets were sold at FMV

COMPUTATION:
  If trigger is met: same computation as Section 4.5 (R-743b-Adjustment),
  forced even without §754 election.

Authority: IRC §743(d); Treas. Reg. §1.743-1(a), (d)
```

### 4.5C Section 734(b) Adjustments on Distributions (R-734b-Adjustment)

```
ORDERED COMPUTATION STEPS:
  1: INCREASE basis of remaining partnership property if:
  1a:   Distributee recognizes gain under §731(a)(1), OR
  1b:   Distributed property's basis to partnership exceeds basis to distributee under §732(a)(2) or (b)
  1c:   Increase amount = gain recognized + excess basis
  2: DECREASE basis of remaining partnership property if:
  2a:   Distributee recognizes loss under §731(a)(2), OR
  2b:   Distributed property's basis to distributee exceeds basis to partnership
  2c:   Decrease amount = loss recognized + excess basis
  3: Allocate adjustment among remaining partnership property under §755

Authority: IRC §734(a)-(d); Treas. Reg. §1.734-1(a)-(c); Treas. Reg. §1.755-1(c)
```

### 4.5D Section 732(d) Substitute Basis Adjustment (R-732d-Adjustment)

```
ORDERED COMPUTATION STEPS:
  1: Determine what the §743(b) adjustment WOULD have been at the time of the original transfer
  2: Apply that hypothetical adjustment to the distributed property's basis in the hands of the distributee
  3: ELECTIVE if distribution occurs within 2 years of transfer (Reg. §1.732-1(d)(1)(iii))
  4: Beyond 2 years: MANDATORY only if §1.732-1(d)(4) gross-distortion conditions are met
  4a:   (IRS may require application to prevent substantial basis distortions)

NOTE: This is a SUBSTITUTE for §743(b), not an addition — applies only when §754 was NOT in effect.
Authority: IRC §732(d); Treas. Reg. §1.732-1(d)
```

### 4.5E Subsequent Transfer Rules for §743(b) (R-743b-SubsequentTransfer)

```
CANONICAL RULES:
  - New transferee's §743(b) adjustment is determined fresh — prior transferee's adjustment
    is ignored (Reg. §1.743-1(f))
  - For gifts: the donor is treated as transferring, and the donee as receiving, the §743(b)
    adjustment attributable to the gifted interest
  - For death: the estate/beneficiary receives a new §743(b) adjustment based on date-of-death FMV
  - Partial transfers: §743(b) adjustment is allocated proportionally to the transferred portion

Authority: Treas. Reg. §1.743-1(f) (subsequent transfers); Treas. Reg. §1.743-1(g) (death)
```

### 4.7 Plain Stock Sale — No Election (R-STOCK-NOELECT)

```
ORDERED COMPUTATION STEPS:
  1: Buyer's outside basis = Cash paid + FMV of property transferred + Capitalized transaction
     costs (per §1012 and Reg. §1.263(a)-5)
  2: Inside basis of target assets: UNCHANGED — no adjustment
  3: Seller recognizes capital gain/loss: Amount realized (cash + FMV of property + liabilities
     assumed) minus seller's adjusted basis in stock (§1001)
  4: Target's tax attributes transfer: NOLs subject to §382 annual limitation
     (FMV × long-term tax-exempt rate); credits subject to §383; §269 anti-abuse

NOTE: No inside step-up. Buyer continues target's existing depreciation schedules.
Authority: IRC §1001, §1012; Reg. §1.263(a)-5; IRC §382, §383, §269
```

### 4.8 Stock Purchase Followed by Taxable §331 Liquidation (R-331-LIQ)

```
ORDERED COMPUTATION STEPS:
  1: Target gain under §336(a): For each asset, gain = FMV - adjusted basis.
     Target pays corporate tax on total gain.
  2: Buyer's amount received in liquidation = FMV of assets distributed - liabilities assumed
     - TARGET'S §336(a) TAX LIABILITY (reduces cash available for distribution)
  3: Buyer's gain/loss under §331: Amount received (net of target's tax) - Buyer's stock basis
  4: Buyer's basis in each distributed asset = FMV at distribution date (§334(a))
  5: Allocate basis under §1060 if target held a trade or business
  6: NOTE: Target's tax on §336(a) gain reduces the net amount distributed to buyer, which
     reduces buyer's §331 gain (or increases loss). The engine must compute target's tax FIRST,
     then net it from distributions.

DOUBLE TAX: Target §336 gain (corporate rate) + Buyer §331 gain/loss (capital rate).
Authority: IRC §331(a), §334(a), §336(a); Reg. §1.331-1, §1.334-1;
           Reg. §301.7701-3(g)(1)(ii)-(iii)
```

### 4.9 Partnership Interest Purchase with No §754 Election (R-PSHIP-NOELECT)

```
ORDERED COMPUTATION STEPS:
  1: Buyer's outside basis = Amount paid + Buyer's share of partnership liabilities under §752
  2: Inside basis: UNCHANGED — no §743(b) adjustment without §754 election
  3: Seller recognizes gain/loss under §741: Amount realized (cash + FMV of property +
     reduction in share of liabilities) minus seller's outside basis
  4: §751 hot asset ordinary income applies to seller regardless of §754 election status

MANDATORY OVERRIDE CHECK:
  If asset_classes reveal substantial built-in loss (>$250K), route to R-743b-Mandatory.

NOTE: No inside step-up. Creates basis mismatch until §754 election is made or §732(d) relief.
Authority: IRC §741, §742, §754; IRC §732(d); Reg. §1.754-1
```

### 4.10 Check-the-Box Election Conversions (R-CTB-1)

```
CONVERSION PATH: Corp → DRE (Non-Corporate Buyer)
  Treatment: Deemed liquidation under §331 (Reg. §301.7701-3(g)(1)(iii))
  Step-up: YES — taxable liquidation; buyer takes FMV basis under §334(a)
  Computation:
    1: §338 is NOT available — buyer is not a corporation (§338(d)(1))
    2: CTB election triggers deemed liquidation (Reg. §301.7701-3(g)(1)(iii))
    3: §332 does NOT apply — buyer is not a corporation (§332(b)(1))
    4: Target recognizes gain/loss on liquidating distribution under §336(a):
       Gain per asset = FMV - adjusted basis
    5: Buyer recognizes gain/loss under §331:
       Amount received (FMV of assets - liabilities - target's §336(a) tax) minus stock basis
    6: Buyer's basis in distributed assets = FMV under §334(a)
    7: Allocate under §1060 if trade or business
    8: DOUBLE TAX: Target §336 gain (corporate rate) + Buyer §331 gain/loss

CONVERSION PATH: Corp → DRE (Corporate Buyer)
  Treatment: Deemed liquidation under §332 (Reg. §301.7701-3(g)(1)(iii))
  Step-up: NO — carryover basis under §334(b)(1)
  Computation:
    1: §332 applies if buyer is corporation owning 80%+ (§332(b)(1))
    2: No gain/loss at either level
    3: Buyer takes CARRYOVER basis under §334(b)(1) — NO step-up
    4: Target's tax attributes carry over to buyer under §381
    5: WARNING: Must make §338 election BEFORE CTB election to achieve step-up

CONVERSION PATH: DRE → Corp
  Treatment: Deemed contribution under §351 (Reg. §301.7701-3(g)(1)(iv))
  Step-up: Generally carryover basis (no step-up)

CONVERSION PATH: Partnership → Corp
  Treatment: Deemed contribution of assets to new corporation under §351
  Step-up: Generally carryover basis (no step-up)

CONVERSION PATH: Corp → Partnership
  Treatment: Deemed liquidation of corporation + deemed contribution to partnership
  Step-up: Depends on liquidation tax treatment — if taxable, assets get FMV basis

NUMERIC EXAMPLE (Corp → DRE, Non-Corporate Buyer):
  Facts: Partnership buyer acquires 100% of C corp stock for $25M.
         Target: $8M asset basis, $18M asset FMV, $3M liabilities.
  Target gain: §336(a): $18M FMV - $8M basis = $10M gain
  Target tax: $10M × 21% = $2.1M
  Buyer gain/loss: §331: ($18M - $3M - $2.1M) - $25M = ($12.1M) loss
  Buyer basis: §334(a): $18M FMV (allocated per §1060)
  Total: Target $2.1M tax. Buyer $12.1M capital loss (subject to limitations).

COMPARISON TO §336(e):
  If buyer makes a §336(e) election instead of CTB:
  - Same step-up result (inside basis = FMV)
  - But §336(e) treats as deemed ASSET sale, not deemed LIQUIDATION
  - §336(e) may produce different state tax results
  - §336(e) requires seller to be domestic corp or S corp shareholders

Authority: Treas. Reg. §301.7701-3(g)(1)(ii)-(iv); IRC §331, §332, §334, §336;
           IRC §338(d)(1); IRC §1060
```

---

## 5. Section 1060 Residual Method Allocation Waterfall

The residual method allocates total consideration among asset classes in the following mandatory order. Within each class, if consideration remaining is less than total FMV of assets in that class, allocate pro rata within the class.

```
WATERFALL:

Remaining_TC = Total_Consideration

CLASS I: Cash and general deposit accounts (excluding CDs)
  Allocate up to FMV of Class I assets
  Remaining_TC = Remaining_TC - Allocated_to_Class_I
  Authority: Reg. §1.338-6(b)(1), (b)(2)(i)

CLASS II: Actively traded personal property
  (marketable securities, CDs, foreign currency)
  Allocate up to FMV of Class II assets
  Remaining_TC = Remaining_TC - Allocated_to_Class_II
  Authority: Reg. §1.338-6(b)(2)(ii)

CLASS III: Assets marked to market at least annually + debt instruments
  (including accounts receivable)
  Allocate up to FMV of Class III assets
  Remaining_TC = Remaining_TC - Allocated_to_Class_III
  Authority: Reg. §1.338-6(b)(2)(iii)

CLASS IV: Inventory / property held primarily for sale to customers
  Allocate up to FMV of Class IV assets
  Remaining_TC = Remaining_TC - Allocated_to_Class_IV
  Authority: Reg. §1.338-6(b)(2)(iv)

CLASS V: All other assets NOT in Classes I-IV, VI, or VII
  (land, buildings, equipment, furniture, vehicles, stock of affiliates)
  Allocate up to FMV of Class V assets
  Remaining_TC = Remaining_TC - Allocated_to_Class_V
  Authority: Reg. §1.338-6(b)(2)(v)

CLASS VI: Section 197 intangibles EXCEPT goodwill and going concern value
  (customer lists, covenants not to compete, workforce, trademarks, licenses,
  franchises, trade names)
  Allocate up to FMV of Class VI assets
  Remaining_TC = Remaining_TC - Allocated_to_Class_VI
  Authority: Reg. §1.338-6(b)(2)(vi)

CLASS VII: Goodwill and going concern value
  (whether or not amortizable under §197)
  Allocate ALL remaining consideration to Class VII
  If no residual remains, Class VII = $0
  Authority: Reg. §1.338-6(b)(2)(vii)

SPECIAL RULES:
  - Within each class: if remaining TC < sum of FMVs → allocate pro rata within that class
  - Across classes: strictly sequential — never skip a class
  - Class VII is always the residual (last) bucket
  - If AGUB < sum of Class I assets: new target recognizes ordinary income
    for the shortfall
  - Contingent consideration adjustments in later years: run the SAME
    waterfall with the revised total consideration; reallocate additional
    amount starting from the class where the original allocation left residual

BARGAIN PURCHASE (TC < aggregate FMV of all assets):
  When total consideration is LESS than aggregate FMV:
  1. Allocation proceeds sequentially through Classes I-VII as normal
  2. At the class where consideration is exhausted, allocate remaining TC
     PRO RATA within that class based on relative FMVs
  3. All higher-numbered classes receive ZERO allocation
  4. Class VII (goodwill) receives ZERO
  5. Buyer's basis in each asset = allocated amount (which is LESS than FMV)
  6. Buyer's depreciation/amortization is based on allocated basis, NOT FMV
  7. Seller's gain/loss is computed using allocated amount realized per asset
     (which may be less than FMV — seller may recognize losses on some assets)

  EXAMPLE: TC = $15M. Assets: Class I $1M, Class III $3M, Class IV $4M,
    Class V $10M, Class VI $2M. Total FMV = $20M.
    Class I: $1M (fully allocated; $14M remains)
    Class III: $3M (fully allocated; $11M remains)
    Class IV: $4M (fully allocated; $7M remains)
    Class V: $7M allocated pro rata to $10M FMV of Class V assets (70% of FMV each)
    Class VI: $0 (no consideration left)
    Class VII: $0

  CONTINGENT CONSIDERATION IN BARGAIN PURCHASE:
    If additional consideration is paid in a later year, allocate the increase
    using the SAME waterfall: first fill the partially-allocated class (Class V),
    then Class VI, then Class VII.
    Authority: Reg. §1.338-7; Reg. §1.1060-1(c)(2)

  WARNING: IRS may challenge FMVs in bargain purchases if they appear manipulated
    to distort allocation. Use reasonable, defensible FMVs.
  Authority: Reg. §1.338-6(b); Reg. §1.1060-1(c)(2)

CONTINGENT CONSIDERATION REALLOCATION:
  When earnout/escrow/true-up is paid in a later year:
  1. Compute revised Total Consideration (original + new payment)
  2. Re-run waterfall with revised TC
  3. Additional basis = Revised allocation per class - Original allocation per class
  4. Adjust buyer's basis per affected asset
  5. Adjust amortization/depreciation schedules prospectively
  Authority: Reg. §1.338-7
```

---

## 6. Buyer Amortization and Depreciation

### 6.1 Deemed Purchase Date and Placed-in-Service

| Regime | Deemed Purchase Date | Authority |
|---|---|---|
| Direct asset acquisition | Actual closing date | General principles |
| §338(g) | Day after acquisition date | Reg. §1.338-1 |
| §338(h)(10) | Day after acquisition date | Reg. §1.338(h)(10)-1 |
| §336(e) | Day after disposition date | Reg. §1.336-1 |
| §754/§743(b) | Transfer date | Reg. §1.743-1 |
| SMLLC interest sale | Actual closing date | Rev. Rul. 99-5 |

The deemed purchase date is treated as the placed-in-service date for ALL acquired assets for depreciation/amortization purposes. This may differ from the legal closing date.

### 6.2 MACRS Conventions

| Convention | Applies To | Rule | Authority |
|---|---|---|---|
| Half-year | Default for personal property | Depreciation allowed for half of first year | §168(d)(1) |
| Mid-quarter | Personal property if >40% placed in service in Q4 | Depreciation allowed for half of the quarter of placement | §168(d)(3) |
| Mid-month | Real property (27.5-year and 39-year) | Depreciation allowed for half of month of placement | §168(d)(2) |

**Mid-quarter test:** If aggregate basis of property placed in service during the last 3 months of the taxable year exceeds 40% of aggregate basis of ALL property placed in service during the year → mid-quarter convention applies to ALL personal property that year.

**CRITICAL — Mid-Quarter Convention in Deemed Asset Sales:**

In a §338(g), §338(h)(10), or §336(e) deemed asset sale, ALL acquired assets are treated as placed in service on the SAME DAY (the day after the acquisition date). If this date falls in Q4 (October through December):

- 100% of all assets are placed in service in the last 3 months of the taxable year
- The 40% test is AUTOMATICALLY satisfied (100% > 40%)
- The mid-quarter convention ALWAYS applies when the deemed purchase date is in Q4

Additionally, the "new target" begins a new taxable year starting the day after the acquisition date. If the acquisition occurs late in the year, this creates a SHORT YEAR (e.g., November 16 through December 31). Depreciation for the short year must be PRORATED for the number of months in the short year.

**Short year depreciation computation:**

```
Annual MACRS depreciation × (months in short year / 12) = short year depreciation
```

**Example A (Bonus-eligible property):** Deemed purchase November 15, 2026. 7-year MACRS asset, $1M basis. Property acquired after Jan 19, 2025.
- Bonus depreciation: $1M × 100% = **$1,000,000** (OBBBA permanent rate)
- Remaining basis: $0
- Mid-quarter convention is IRRELEVANT — entire cost expensed in Year 1
- Total first-year deduction: **$1,000,000**

**Example B (Bonus-INELIGIBLE property — e.g., 39-year nonresidential real property):** Deemed purchase November 15, 2026. Commercial building, $1M stepped-up basis. Short tax year Nov 16 – Dec 31.
- Bonus depreciation: $0 (39-year property is NOT eligible for §168(k) bonus)
- Mid-MONTH convention applies (not mid-quarter): property treated as placed in service Nov 15
- Annual SL depreciation: $1M / 39 years = $25,641
- Short year proration (1.5 months / 12): $25,641 × 1.5/12 = $3,205
- Total first-year deduction: **$3,205**

NOTE: With permanent 100% bonus depreciation, the mid-quarter convention is largely moot for eligible tangible property. It remains relevant ONLY for bonus-ineligible property (27.5-year residential rental, 39-year nonresidential real), which uses the mid-MONTH convention instead.

**Mid-quarter convention and §743(b):** The mid-quarter convention also applies to §743(b) special basis adjustments in partnership interest acquisitions. The adjustment is treated as newly placed-in-service property on the transfer date, and the convention is determined under the same rules as for any other newly placed property. Authority: Reg. §1.743-1(j)(4).

**Authority:** Reg. §1.168(d)-1; Reg. §1.338-10 (short year); IRS Pub. 946 (MACRS tables)

### 6.3 Bonus Depreciation (Post-OBBBA — Current Law)

**PERMANENT 100% BONUS DEPRECIATION (OBBBA §70301)**

For all qualified property acquired AFTER January 19, 2025, bonus depreciation is **100% — permanently**. The TCJA phasedown schedule no longer applies. Since this tool is designed for current and future M&A transactions, virtually all deals will use the 100% rate.

| Acquisition Date | Bonus Rate | Authority |
|---|---|---|
| After January 19, 2025 | **100% (PERMANENT)** | OBBBA §70301; Notice 2026-11 |

**Qualified property:** Tangible MACRS property with recovery period ≤ 20 years, computer software (§167(f)(1)), and qualified improvement property (QIP). Does NOT include 27.5-year residential rental property or 39-year nonresidential real property.

**Deemed asset sales:** In a §338 or §336(e) transaction, the "acquired" date for bonus depreciation is the DEEMED PURCHASE DATE (day after stock closing), NOT the legal closing date. Authority: Reg. §1.168(k)-2(b)(5)(ii)(D); Notice 2026-11.

**Used property in deemed asset sales:** Eligible for bonus depreciation IF the statutory
used-property acquisition requirements are met: (1) the property was not previously used by
the taxpayer or a predecessor at any time during the 5 calendar years ending on the date of
acquisition (this IS a 5-year test, but it is a PRIOR-USE test, not a standalone eligibility
rule), (2) not acquired from a related party under §179(d)(2)(A)-(B), (3) not acquired from
a component member of a controlled group, (4) basis is not determined by reference to the
transferor's basis, (5) cost is not determined by reference to the seller's adjusted basis
in a sale-leaseback. All five requirements must be satisfied.
Authority: §168(k)(2)(E)(ii); Reg. §1.168(k)-2(b)(3)(iii).

**§197 intangibles:** NOT eligible for bonus depreciation. Never. 15-year SL only.

**Mid-quarter convention note:** With 100% bonus depreciation, the mid-quarter vs half-year convention distinction is largely moot for eligible property because the entire cost is expensed in Year 1 regardless of quarter placed in service. The convention still matters for property NOT eligible for bonus dep (27.5-year and 39-year real property use mid-month convention).

### 6.3.1 Qualified Production Property (§168(n) — NEW)

The OBBBA introduced 100% expensing for "qualified production property" (QPP) — a category of nonresidential real property that would otherwise be depreciated over 39 years.

**What qualifies:** Nonresidential real property used as an integral part of a qualified production activity (manufacturing, production, or refining of tangible personal property with substantial transformation).

**What does NOT qualify:** Property used for offices, administration, lodging, parking, sales, R&D, software development, or other functions unrelated to production.

**Timing requirements:**
- Construction must begin AFTER January 19, 2025, and BEFORE January 1, 2029
- Property must be placed in service BEFORE January 1, 2031

**CRITICAL FOR M&A: QPP does NOT apply to existing manufacturing facilities acquired in a deemed asset sale.** The "construction begins after January 19, 2025" requirement is NOT met for facilities already built and placed in service before the acquisition. The narrow used-property exception (§168(n)(2)(B)) requires that the property was not used in a qualified production activity by ANY person from January 1, 2021 through May 12, 2025 — which would almost never apply to an operating manufacturing target. **Buyer must depreciate stepped-up basis of existing manufacturing real property over 39 years as nonresidential real property.** Authority: §168(n); Notice 2026-16.

**QPP may apply** if buyer constructs NEW manufacturing facilities post-acquisition using stepped-up cash or new capital.

**software_warning_flag:** "Do not apply §168(n) QPP expensing to existing facilities acquired in §338/§336(e) deemed sales. Construction must begin after Jan 19, 2025. Existing manufacturing real property = 39-year MACRS SL."

### 6.3.2 Section 179 Expensing (Updated for OBBBA §70306)

| Parameter | Post-OBBBA Value | Pre-OBBBA Value | Effective Date |
|---|---|---|---|
| Maximum deduction | **$2,500,000** | $1,250,000 | Tax years beginning after Dec 31, 2024 |
| Phaseout threshold | **$4,000,000** | $3,130,000 | Tax years beginning after Dec 31, 2024 |
| Full phaseout at | $6,500,000 | $4,380,000 | |
| Inflation indexing | After 2025 | After 2018 | |

**§179 interaction with bonus dep:** §179 expensing reduces basis before bonus depreciation is computed. §179 is useful for property not eligible for bonus dep (e.g., certain QIP, HVAC, roofs, security systems).

### 6.3.3 Related OBBBA Changes Affecting Step-Up Economics

**§163(j) Business Interest Limitation (OBBBA §70303):**
For tax years beginning after December 31, 2024, the ATI calculation permanently reverts to EBITDA (adds back depreciation, amortization, and depletion). This means the buyer's stepped-up depreciation and amortization deductions NO LONGER REDUCE the amount of acquisition interest the buyer can deduct. Both tax shields (step-up amort/dep AND interest deductions) can be used simultaneously. This significantly increases the NPV of a step-up election. Authority: §163(j) as amended by OBBBA §70303.

**§199A QBI Deduction (OBBBA §70105):**
The 20% qualified business income deduction is now PERMANENT (was set to expire after 2025). This affects S corporation pass-through economics: in a §338(h)(10) deal, the deemed asset sale gain that passes through to S corp shareholders may qualify for the §199A deduction on qualifying business income, reducing the effective tax rate on pass-through gain. The engine should flag this interaction. Authority: §199A as amended by OBBBA §70105.

**§461(l) Excess Business Loss Limitation (OBBBA §70601):**
Now permanent for non-corporate taxpayers ($305K single / $610K joint, indexed). However, this limitation is triggered by LOSSES exceeding income, not by gains. A large M&A gain increases the income side and makes the limitation less likely to bind. **The engine does not need to model §461(l) as part of seller tax cost** — it would only apply if the seller had massive unrelated operating losses exceeding the M&A gain. Authority: §461(l) as amended by OBBBA §70601.

**R&D Expensing (OBBBA §70302):**
Domestic R&E expenditures are again immediately expensible (reversing the 5-year amortization requirement from 2022-2024). This affects the target's tax attributes but does not directly change step-up computations. Foreign R&D remains amortized over 15 years. Authority: New §174A.

### 6.4 Section 197 Intangibles

**Recovery:** 15-year straight-line amortization beginning with the month of acquisition.

**Eligible categories:**
- Goodwill
- Going concern value
- Workforce in place
- Customer lists / customer-based intangibles
- Covenants not to compete
- Licenses and permits
- Franchises
- Trademarks and trade names
- Other similar intangibles

**Self-created vs. acquired:**
- Self-created: generally NOT amortizable under §197, except for certain government-granted rights, covenants not to compete, and franchises/trademarks/trade names
- Acquired in connection with trade or business: amortizable

**Anti-churning rules (§197(f)(9)):**

No amortization is allowed for the stepped-up basis of a §197 intangible (primarily goodwill and going concern value) if ANY of the following apply:

1. The intangible was held or used at any time on or after July 25, 1991 AND on or before August 10, 1993 by the taxpayer or a related person (§267(b) or §707(b), using 20% threshold instead of 50%); OR

2. The intangible was acquired from a person who held it during the transition period and the USER does not change; OR

3. The taxpayer grants the right to use the intangible to a person (or related person) who held or used it during the transition period, as part of a series of related transactions.

**"User" concept:** The person who uses the intangible in a trade or business.
**"Predecessor" concept:** Includes transferor in a nonrecognition transaction or related party.

**Computational effect:** If anti-churning applies, NO amortization is allowed on the stepped-up portion. The pre-existing basis (if any) may continue to be recovered under prior law.

**Anti-churning threshold test:** The test is "more than 20%" (NOT "20% or more").
  - 22% seller rollover → triggers anti-churning → goodwill NOT amortizable
  - 19% seller rollover → does NOT trigger → goodwill IS amortizable
  - Threshold: §267(b) as modified by §197(f)(9)(C), substituting "20%" for "50%"

**Gain recognition election (§197(f)(9)(B)):** If anti-churning applies, the seller
  can elect to recognize gain on the intangible and pay tax at the highest marginal rate.
  The buyer can then amortize the portion of basis equal to the gain recognized.
  This election IS available when the buyer is a partnership (Reg. §1.197-2(h)(9)(iv)).
  Authority: §197(f)(9)(B); Reg. §1.197-2(h)(9)

**§197(f)(1) ANTI-LOSS RULE ON DISPOSITION:**

If the buyer disposes of (or it becomes worthless) ANY amortizable §197 intangible
acquired in a transaction (or series of related transactions), AND the buyer RETAINS
one or more other amortizable §197 intangibles from that same transaction:
  - NO LOSS is recognized on the disposition
  - The disallowed loss is added to the adjusted bases of the RETAINED §197 intangibles
    (allocated among them based on relative FMV)

Loss is ONLY recognized when ALL §197 intangibles from the same transaction are disposed of.

SPECIAL RULE FOR COVENANTS NOT TO COMPETE (§197(f)(1)(B)):
A covenant not to compete is NEVER treated as disposed of or worthless before the
disposition of the entire business interest in connection with which it was entered into.
Even if the covenant expires by its terms (e.g., a 3-year covenant amortized over 15 years),
the remaining basis continues to be amortized — the covenant is not "disposed of."

Example: Buyer acquires goodwill ($10M), customer list ($5M), and covenant ($2M) in one deal.
  After 2 years, buyer sells the customer list for $1M. Remaining basis in customer list is $4.33M.
  Loss = $1M - $4.33M = ($3.33M). But because goodwill and covenant are RETAINED from the
  same transaction, the $3.33M loss is NOT recognized. Instead, it is added to the basis of
  the retained goodwill and covenant, increasing their amortizable basis.

Authority: §197(f)(1)(A), (B); Reg. §1.197-2(g)(1)

**Authority:** IRC §197; Reg. §1.197-2(f), (g), (h)

**Excluded intangibles (§197(e)):** Interests in corporations/partnerships/trusts, land, certain computer software, certain films/recordings/books, interests under leases or debt instruments, certain mortgage servicing rights, certain transaction costs. These are recovered under other provisions (§167, §174, §168).

### 6.5 Tangible Asset MACRS Classes

| MACRS Class | Examples | Method | Convention | ADS Life | Allocation Class |
|---|---|---|---|---|---|
| 3-year | Tractor units, racehorses | 200% DB | Half-year/mid-qtr | SL, 3 yr | V |
| 5-year | Computers, autos, office equipment | 200% DB | Half-year/mid-qtr | SL, 5 yr | V |
| 7-year | Office furniture, fixtures | 200% DB | Half-year/mid-qtr | SL, 7 yr | V |
| 10-year | Vessels, certain equipment | 200% DB | Half-year/mid-qtr | SL, 10 yr | V |
| 15-year | Land improvements, retail improvements | 150% DB | Half-year/mid-qtr | SL, 15 yr | V |
| 20-year | Farm buildings, municipal sewers | 150% DB | Half-year/mid-qtr | SL, 20 yr | V |
| 27.5-year | Residential rental property | SL | Mid-month | SL, 30 yr | V |
| 39-year | Nonresidential real property | SL | Mid-month | SL, 40 yr | V |

**ADS required when:** Property used predominantly outside U.S., tax-exempt use property, property financed with tax-exempt bonds, and certain other situations.

### 6.6 Non-Depreciable/Non-Amortizable Assets

Assets that receive stepped-up basis but generate NO depreciation/amortization deduction:

- **Land** — no recovery; reduces gain on future disposition
- **Financial assets** — stocks, bonds, partnership interests (allocation Class II or III)
- **Inventory** — recovered through COGS when sold (allocation Class IV)
- **§197(e) excluded intangibles** — recovered under other provisions or not at all

**NPV impact:** These assets reduce gain on future sale but do NOT generate current deductions, materially reducing the present value of the step-up compared to depreciable/amortizable assets.

---

## 7. Seller Tax Cost

### 7.1 Direct Asset Sale

```
COMPUTATION BY SELLER TYPE:

C CORPORATION SELLER:
  Entity level:
    Gain per asset = Amount_realized_per_asset - Adjusted_basis_per_asset
    §1245 recapture = lesser of (gain, depreciation taken) → ordinary income
    §1250 recapture = excess depreciation over SL (real property) → ordinary income
    §291 ADDITIONAL ORDINARY INCOME (C CORPS ONLY):
      For each §1250 asset (real property):
        §291_amount = 20% × (§1245_recapture_if_§1245_applied − actual_§1250_recapture)
        where §1245_recapture_if_§1245_applied = lesser of (gain, ALL depreciation taken)
        This is ADDITIONAL ordinary income beyond §1250 recapture.
      Example: Building sold for $10M, cost $8M, SL depreciation $3M, basis $5M:
        §1250 recapture = $0 (all SL, no excess depreciation)
        §1245 hypothetical = $3M (all depreciation)
        §291 amount = 20% × ($3M - $0) = $600K ordinary income
        Remaining gain: $5M - $600K = $4.4M §1231 gain (trade/business property held >1 year)
      §291 generally does NOT apply to S corps UNLESS the S corp (or any predecessor)
        was a C corp in any of the 3 immediately preceding taxable years (§1363(b)(4)).
        If within the 3-year lookback, §291 DOES apply to the S corp's §1250 property.
      Does apply to C corp partners in partnerships (at partner level).
      Does apply in §338(h)(10) deemed sales where target is a C corp.
      Authority: §291(a)(1)
    Remaining gain → §1231 gain for trade/business property held >1 year;
      capital gain only for true capital assets (§1221). For C corps, the distinction
      is less material (flat 21% rate), but character flows through for S corps.
    Corporate tax = Total_taxable_gain × Corporate_rate (21%)
  Shareholder level (if distributed):
    Dividend or liquidation distribution → additional tax
  Total: Entity tax + Shareholder tax (if applicable)

S CORPORATION SELLER:
  Entity level:
    If §1374 applies, compute BIG tax under Section 4.3 Step 7.
  Shareholder level:
    Gross asset-sale items pass through under §1366 by character:
      ordinary (recapture), unrecaptured §1250, §1231, capital.
    If §1374 applies, the §1374 tax is treated as a separate §1366(f)(2) loss item
      allocated proportionately among the recognized built-in gain character buckets.
    Basis adjusts under §1367 for BOTH gross income items AND BIG-tax loss items.
    Shareholder tax must be computed by rate bucket:
      Gross_pass_through_tax = sum of (each character item × its applicable rate)
      BIG_tax_loss_benefit = sum of (each BIG-tax loss item × its applicable rate)
      Net_pass_through_tax = Gross_pass_through_tax − BIG_tax_loss_benefit
    + NIIT if applicable
    Authority: §1366(f)(2); Reg. §1.338(h)(10)-1(d)(5)(i)

PARTNERSHIP SELLER:
  Entity level: None (pass-through)
  Partner level:
    §751 ordinary income for hot assets (including §1245 recapture)
    Remaining gain on trade/business property = §1231 gain
    Partner tax = (Ordinary × ordinary_rate) + (§1231 × LTCG_rate)
    + NIIT if applicable

INDIVIDUAL SELLER:
  §1245/§1250 recapture → ordinary income
  §291 does NOT apply to individuals
  Unrecaptured §1250 gain → 25% maximum rate (§1(h)(1)(E), §1(h)(6))
    This is the gain on §1250 property attributable to SL depreciation
    that is NOT recaptured under §1250 but IS above adjusted basis.
    It sits in a separate rate basket between ordinary (37%) and LTCG (20%).
  Remaining §1231/capital gain → LTCG rate (20% max) if held >1 year
  + NIIT if applicable (3.8% on lesser of NII or excess MAGI)
  Authority: §1(h)(1)(E), §1(h)(6); §1245; §1250
```

### 7.2 Section 338(h)(10) — S Corp Seller (Full Formula Chain)

This is the most complex seller cost computation. Detailed worked example:

```
GIVEN:
  Purchase price: $PP
  Target liabilities: $L
  Shareholders: list with {pct, stock_basis}
  Target assets: list with {class, fmv, tax_basis, depreciation_taken}
  NUBIG remaining: $NUBIG (if former C corp)
  Corporate rate: 21%
  Capital gains rate: 20%
  NIIT rate: 3.8%

STEP 1: ADSP
  Apply the THREE-BRANCH RULE from Section 4.2:
  IMPORTANT: For partial purchases (<100%), use the GROSSED-UP AMOUNT REALIZED
  (GUR_net), NOT raw purchase price (PP). GUR_net = PP / Pct_RPS − seller_costs.
  For 100% purchases with no seller costs, GUR_net = PP. Authority: Reg. §1.338-4(b),(c).
    - If NO BIG tax exposure (always been S corp, or outside recognition period):
      ADSP = GUR_net + L
    - If BIG tax exposure AND NUBIG cap binds (Case 1 — typical premium acquisition):
      ADSP = GUR_net + L + Fixed_BIG_tax
    - If BIG tax exposure AND NUBIG cap does NOT bind (Case 2 — rare):
      ADSP = (GUR_net + L - 0.21 × B) / 0.79 (circular formula required)
  The routing test: if preliminary_gain ≥ 0.79 × remaining_NUBIG → Case 1.
  See Section 4.2 Branch B for full details.

STEP 2: Deemed Asset Sale Gain per Class
  Allocate ADSP per residual method
  Gain_per_class = Allocated_ADSP_per_class - Tax_basis_per_class
  Character_per_class (FULL CHARACTER WATERFALL):
    §1245 recapture → ordinary (lesser of gain or accumulated depreciation)
    §1250 recapture → ordinary (excess of accelerated over SL depreciation; usually $0 with SL)
    §291 recapture (CONDITIONAL — §1363(b)(4)):
      Applies ONLY if the S corp or a predecessor was a C corp in ANY of the 3
      immediately preceding taxable years. If the S election was made 4+ years ago,
      §291 does NOT apply. When it does apply: 20% of (hypothetical §1245 amount
      on §1250 property − actual §1250 recapture) = additional ordinary income.
      Authority: §291(a)(1); §1363(b)(4)
    §1231 gain → remaining gain on §1231 property after recapture (held >1 year)
    Inventory → ordinary (not §1231 property)
    Class VI/VII (§197 intangibles — CORRECTED CHARACTER):
      §197 intangibles ARE §1245 property (§1245(a)(3), (a)(8)).
      §1245 recapture → ordinary (up to accumulated amortization taken).
      Remaining gain (if held >1 year in trade or business) → §1231 gain.
      NOT generic "capital gain." Authority: §1245(a)(3), (a)(8); §197(f)(7);
      Reg. §1.197-2(g)(8).
      NOTE: When multiple §197 intangibles from the SAME acquisition are
      disposed of simultaneously, §1245(a)(8) treats them as ONE property
      for recapture purposes. §197(f)(1) loss disallowance applies if
      any §197 intangibles from the same transaction are RETAINED.
  Total_gain = sum of all class gains (with character preserved)

STEP 3: §1374 BIG Tax
  Apply the FULL §1374 computation from Section 4.3 Step 7.
  DO NOT use the simplified min(Total_gain, NUBIG) formula — it omits the
  three-part limitation, ratable character allocation, NOL/CL offsets with
  §382 interaction, and credit carryforwards.
  Cross-reference: Section 4.3, Step 7 (complete pseudocode)

STEP 4: Pass-Through to Shareholders (§1366 + §1366(f)(2))
  Compute GROSS_DEEMED_SALE_ITEMS by character (from Step 2)
  Compute BIG_TAX_LOSS = BIG_tax allocated proportionately among
    the recognized built-in gain character buckets (§1366(f)(2))
  Per shareholder:
    pass_through_income = Pct × GROSS_DEEMED_SALE_ITEMS (by character)
    pass_through_BIG_tax_loss = Pct × BIG_TAX_LOSS (by character)
  The engine MUST output both items separately for K-1 reporting.
  NET effect per shareholder: income − BIG_tax_loss = Total_gain − BIG_tax (unchanged)
  Cross-reference: Section 4.3, Step 6 (canonical computation)

STEP 5: Basis Adjustment (§1367)
  New_basis = Original_stock_basis
            + shareholder income items (§1367(a)(1))
            − shareholder BIG-tax loss items (§1367(a)(2)(B))
  NET: New_basis = Original_stock_basis + (Total_gain − BIG_tax)

STEP 6: Deemed Liquidation (§331)
  Amount_received = Pct × PP (shareholder's share of purchase price)
  Liquidation_gain = Amount_received - New_basis
  Character: CAPITAL

STEP 7: Total Tax
  Entity_tax = BIG_tax

  Per shareholder:
    Gross_pass_through_tax =
      ordinary_income_items × federal_ordinary_rate (37%)
      + unrecaptured_1250_items × 25%
      + net_1231_items × capital_gains_rate (20%)
      + true_capital_items × capital_gains_rate (20%)

    BIG_tax_loss_tax_benefit =
      Allocate §1366(f)(2) BIG-tax loss proportionately among the
      recognized built-in gain character buckets, then compute
      the tax benefit at the applicable rate for each bucket.

    Pass_through_tax = Gross_pass_through_tax − BIG_tax_loss_tax_benefit
    Liquidation_tax = Liquidation_gain × Capital_gains_rate
    NIIT = (if applicable) relevant_gain × 3.8%

  Total_seller_cost = Entity_tax + Sum(Pass_through_tax + Liquidation_tax + NIIT)
```

### 7.3 Section 453 Installment Sale

```
AVAILABILITY:
  - At least one payment received after year of sale
  - NOT available for: inventory, dealer property, publicly traded stock,
    depreciation recapture (§1245/§1250 recapture recognized in year of sale)

COMPUTATION:
  Gross_profit_ratio = Total_gain / Contract_price
  Gain_per_payment = Payment × Gross_profit_ratio
  Recapture: recognized in FULL in year of sale (not deferred)

§453(i) RECAPTURE ACCELERATION — DETAILED RULES:
  ALL of the following recapture income is recognized in Year 1 regardless of
  the installment note. Only the EXCESS over recapture is eligible for deferral.

  (a) §1245 recapture: ALL depreciation previously taken on personal property
      (equipment, machinery, etc.) → ordinary income in Year 1
  (b) §1250 recapture: Excess of accelerated depreciation over straight-line
      on real property → ordinary income in Year 1 (rare with modern SL methods)
  (c) §291 recapture (C CORPS ONLY): 20% of hypothetical §1245 recapture on
      real property → ordinary income in Year 1
      CRITICAL: §291 IS accelerated under §453(i) because §291(a)(1) provides
      that the §291 amount "shall be treated as gain which is ordinary income
      under section 1250." Since §453(i) accelerates §1250 recapture, and §291
      is treated AS §1250 recapture, it gets accelerated too.
      Authority: §291(a)(1); §453(i)(1)
  (d) For INDIVIDUAL sellers: NO §291 applies. Only §1245 and §1250 recapture
      are accelerated. More gain is eligible for installment deferral.

GROSS PROFIT RATIO > 100%:
  When non-installment gain (recapture) is recognized in Year 1, the remaining
  installment-eligible gain may exceed the installment payments, producing a
  gross profit ratio > 100%. This is correct — each installment payment triggers
  gain equal to payment × ratio, which may exceed the payment amount.
  Authority: Reg. §15a.453-1(b)(2)

CONTINGENT CONSIDERATION:
  - If maximum price stated: use maximum as selling price
  - If maximum period stated: allocate basis ratably over payment period
  - If neither stated: basis recovered ratably over 15 years

INTERACTION WITH 338(h)(10):
  - Installment method available for deemed asset sale (eligible assets)
  - NOT available for the stock sale (which is disregarded anyway)
  - Installment obligations distributed in deemed liquidation → §453B applies
  - Under §453(h) and Reg. §1.338(h)(10)-1(d)(8), the shareholder can use
    installment method for their stock gain: shareholder reports gain as
    payments are received using the gross profit ratio
  Authority: §453, §453B, §453(h); Reg. §1.338(h)(10)-1(d)(8); Reg. §1.453-11
```

### 7.4 Net Investment Income Tax (§1411)

```
APPLICABILITY:
  - Individual, estate, or trust sellers
  - Gain from property NOT used in an active trade or business
  - 3.8% on lesser of: (a) net investment income, or (b) excess of MAGI over threshold

COMPONENTS SUBJECT TO NIIT:
  - Capital gain from asset/stock sale
  - §1231 gain (if net §1231 gain for the year)
  - Passive activity income

NOT SUBJECT TO NIIT:
  - Gain from active trade or business (material participation)
  - S corp shareholders who materially participate → generally exempt
  - Partnership interests: depends on partner's level of participation

COMPUTATION:
  NIIT = min(Net_investment_income, MAGI - Threshold) × 3.8%
  Thresholds: $250K (MFJ), $200K (single), $125K (MFS)
```

---

## 8. Transaction Cost Treatment

### Classification Table (§263(a)-5)

| Cost Type | Treatment | Authority | Affects |
|---|---|---|---|
| Purchase price for assets/stock | Capitalize to basis | Reg. §1.263(a)-5(b) | AGUB (buyer), AR (seller) |
| Legal/accounting — facilitative | Capitalize if facilitative | Reg. §1.263(a)-5(e) | AGUB (buyer), reduce AR (seller) |
| Inherently facilitative | Always capitalize | Reg. §1.263(a)-5(e)(2) | AGUB (buyer), reduce AR (seller) |
| Success-based fees (with safe harbor election) | 70% deduct / 30% capitalize | Rev. Proc. 2011-29 | AGUB (buyer — 30%), deduction (70%) |
| Employee compensation/overhead | Deduct | Reg. §1.263(a)-5(d)(1)-(2) | Not in AGUB/ADSP |
| De minimis costs (<$5,000) | Deduct | Reg. §1.263(a)-5(d)(3) | Not in AGUB/ADSP |
| Integration costs (post-close) | Deduct | Reg. §1.263(a)-5(c)(6) | Not in AGUB/ADSP |
| Borrowing costs | Capitalize to debt instrument | Reg. §1.263(a)-5(c)(1) | Not in AGUB/ADSP |
| Asset transfer costs (e.g., transfer taxes) | Capitalize to specific asset | Reg. §1.1060-1(c)(3) | AGUB (buyer), reduce AR (seller) |
| Selling costs (brokerage) | Reduce amount realized | Reg. §1.263(a)-5(g)(2)(ii) | ADSP (seller) |

### Inherently Facilitative Costs (always capitalize)

Per Reg. §1.263(a)-5(e)(2):
- Structuring the transaction
- Negotiating the transaction
- Regulatory filings/approvals
- Fairness opinions
- SEC filings related to the transaction
- Transfer of assets/stock
- Tax and legal advice on transaction structure

### Success-Based Fee Safe Harbor (Rev. Proc. 2011-29)

- Taxpayer may ELECT to capitalize 30% and deduct 70% of success-based fees
- Avoids the burden of documenting which portion of the fee is facilitative vs. non-facilitative
- Election made on timely filed return (statement attached to original return)
- Applies to both buyer and seller
- If no election: must analyze actual activities and capitalize the facilitative portion
  (requires detailed documentation: time records, itemized invoices, activity descriptions)
- Rev. Proc. 2011-29 text: "this safe harbor permits electing taxpayers to treat
  70 percent of the success-based fee as an amount that does not facilitate the
  transaction. The remaining portion of the fee must be capitalized."

### Bright-Line Date for Facilitative Cost Determination

The "bright-line date" under Reg. §1.263(a)-5(e)(1) is the EARLIER of:
  (a) Execution of a letter of intent, exclusivity agreement, or similar written
      communication (other than a confidentiality agreement); OR
  (b) Authorization/approval of the material terms by the taxpayer's board of directors

Costs incurred BEFORE the bright-line date → generally NOT facilitative (deductible),
  UNLESS they are "inherently facilitative" (which are ALWAYS capitalized regardless of timing).
Costs incurred ON OR AFTER the bright-line date → facilitative (capitalize).

### Financing Costs — Separate Treatment

CRITICAL DISTINCTION: Financing costs (loan commitment fees, bridge loan fees, debt
arrangement fees) are NOT capitalized into the basis of acquired stock or assets.
They are treated SEPARATELY from acquisition costs:
  - Capitalize as debt issuance costs under Reg. §1.446-5
  - Treated as reducing the issue price of the debt (creating/increasing OID)
  - Deducted over the term of the debt using the CONSTANT YIELD METHOD (OID rules
    under §1.1272-1(b)), NOT straight-line. Straight-line is permitted ONLY if the
    total OID (including debt issuance costs) is de minimis under §1.1273-1(d).
  - NOT included in AGUB or ADSP
Authority: Reg. §1.446-5(a), (b); Reg. §1.1272-1(b)

The engine must distinguish between:
  (1) Acquisition costs → capitalize into stock/asset basis (affects AGUB)
  (2) Financing costs → capitalize as debt issuance costs (does NOT affect AGUB)
  (3) Deductible costs → employee overhead, de minimis, integration costs
Authority: Reg. §1.263(a)-5(c)(1); Reg. §1.446-5

---

## 8A. Contingent Consideration — Two Distinct Frameworks

When a transaction includes contingent consideration (earnouts, milestones, escrows), TWO
separate legal frameworks apply. The engine must not conflate them.

### FRAMEWORK 1: Open vs. Closed Transaction (§1001 — Amount Realized)

This determines HOW MUCH the seller includes in amount realized at closing.

**Legal Standard:** Under §1001(b) and Reg. §1.1001-1(a), amount realized = cash received + FMV
of property (other than money) received. A contingent right (earnout) is "property" whose FMV
must be determined. Only in "rare and extraordinary cases" where FMV cannot be reasonably
ascertained does the open transaction doctrine apply (Burnet v. Logan, 283 U.S. 404 (1931)).

**KEY RULE confirmed):** A "stated maximum price" does NOT automatically
make the full maximum includible in amount realized. The amount realized at closing is the
CASH RECEIVED plus the FMV of the earnout right (which may be less than the stated maximum).

```
STEP 1: Can the FMV of the contingent right be reasonably ascertained?
├─ Yes (typical case) → CLOSED TRANSACTION
│    Amount realized = Cash + FMV of contingent right (NOT stated maximum)
│    Buyer's basis (AGUB) at closing = Cash paid + FMV of contingent right
│    Authority: §1001(b); Reg. §1.1001-1(a); Reg. §15a.453-1(d)(2)(iii)
└─ No (rare and extraordinary) → OPEN TRANSACTION
     Seller recovers basis as payments are received
     Buyer does NOT include contingent amount in basis at closing
     Authority: Burnet v. Logan; Reg. §15a.453-1(d)(2)(i)
```

### FRAMEWORK 2: Installment Method Basis Recovery (§453 — If Seller Elects Installment)

If the seller uses the installment method (default for qualifying sales), Reg. §15a.453-1(c)
provides rules for recovering basis across contingent payments. These are BASIS RECOVERY rules,
NOT open/closed determination rules.

| Scenario | Basis Recovery Rule | Authority |
|---|---|---|
| Stated maximum price | Treat max as selling price; gross profit ratio = Gain / Max price | Reg. §15a.453-1(c)(2) |
| Fixed period, no max price | Basis allocated ratably: Basis ÷ Number of years | Reg. §15a.453-1(c)(3) |
| Neither max nor fixed period | Basis recovered over 15 years: Basis ÷ 15 per year | Reg. §15a.453-1(c)(4) |

**CRITICAL DISTINCTION:** The (c)(2) "stated maximum" rule allocates BASIS for installment
reporting purposes. It does NOT mean the stated maximum is the amount realized at closing.
If the seller ELECTS OUT of the installment method, amount realized = cash + FMV of earnout
per Framework 1 above, not cash + stated maximum.

### Post-Closing Adjustments (Both Frameworks)

When contingent amounts become fixed after closing:
- **Seller:** Adjusts amount realized; for installment, adjusts gross profit ratio
- **Buyer:** Increases AGUB by amount paid; reallocates per Reg. §1.338-7 / §1.1060-1
- The additional basis typically flows to Class VII (goodwill) as a residual

---

## 8B. Section 382 Interaction with Step-Up Elections

When a buyer acquires target stock and an ownership change occurs, §382 limits the target's use of pre-change NOLs and credits. This interacts with step-up elections.

### §382 Annual Limitation Formula

```
§382_annual_limitation = FMV_of_target_stock_immediately_before_ownership_change
                       × Long_term_tax_exempt_rate

FMV ADJUSTMENTS (review_required: true):
  §382(e)(2): FMV is REDUCED for capital contributions made as part of a plan
    to increase the §382 limitation. Anti-stuffing rule.
  §382(k)(6)(A): FMV is adjusted for redemptions or corporate contractions
    occurring in connection with the ownership change.
  In leveraged buyouts with redemptions, failing to apply these adjustments
    will OVERSTATE the §382 limitation.

Authority: §382(b)(1), (e)(2), (k)(6)(A); Notice 2003-65
```

### NUBIG / NUBIL Analysis

```
If target's asset FMV > aggregate adjusted basis by MORE than the lesser of
(15% × asset FMV) or $10M → target has NUBIG

If target's aggregate adjusted basis > asset FMV by MORE than the lesser of
(15% × asset FMV) or $10M → target has NUBIL

IMPORTANT — §382(h)(3)(B)(ii) EXCLUSION:
  When computing NUBIG or NUBIL, EXCLUDE the following assets:
    - Cash and cash items
    - Marketable securities whose value does not SUBSTANTIALLY differ from basis
  This prevents a company from inflating NUBIG by stuffing itself with cash
  before an ownership change. The engine must remove these items from both
  the FMV and basis aggregates before testing the NUBIG/NUBIL threshold.

  THRESHOLD TEST CLARIFICATION
    The exclusion applies to the NUBIG/NUBIL COMPUTATION itself.
    It does NOT apply to the denominator (total FMV of all assets) used
    in the §382(h)(3)(A) threshold test (lesser of 15% of FMV or $10M).
    The 15% is calculated based on total FMV INCLUDING cash and marketable
    securities. Only the NUBIG amount excludes them.

  "SUBSTANTIALLY DIFFER" — No bright-line test exists. Facts and circumstances
    determination. Intent is to exclude securities where any gain/loss is de minimis.
  Authority: §382(h)(3)(B)(ii)

NUBIG EFFECT (§382(h)(1)(A)):
  During the 5-year recognition period, recognized built-in gain (RBIG)
  INCREASES the §382 limitation for that year, up to the total NUBIG.
  §382_limit_for_year = Base_limitation + RBIG (capped at remaining NUBIG)

NUBIL EFFECT (§382(h)(1)(B)):
  During the recognition period, recognized built-in loss (RBIL) is
  TREATED AS a pre-change loss → subject to the §382 limitation.
```

### Interaction with §338(h)(10) and §336(e) Elections

```
ORDERING:
  1. Ownership change occurs FIRST → §382 limitation established
  2. Deemed asset sale occurs AFTER ownership change
  3. Deemed sale gain = RBIG → increases §382 limit for the year
  4. If RBIG > §382 base limitation, the increased limit may allow
     IMMEDIATE use of all pre-change NOLs in the year of the transaction
  5. BUT: NUBIG is "used up" — no further RBIG increases in future years

EXAMPLE:
  Target NOLs: $5M
  FMV of target stock: $20M
  Long-term tax-exempt rate: 5%
  NUBIG: $8M

  Base §382 limitation: $20M × 5% = $1M/year
  Without step-up election: NOLs used $1M/year over 5 years
  With §338(h)(10): Deemed sale gain = $8M (RBIG)
    Year-of-transaction limit: $1M + $8M = $9M
    All $5M NOLs can be used immediately
    BUT: Target pays tax on $8M deemed sale gain (offset by $5M NOLs)
    Net taxable = $3M; buyer gets stepped-up basis in all assets

DECISION FRAMEWORK:
  Prefer step-up election when:
    - NOLs are small or would expire before fully used
    - Step-up generates significant depreciable/amortizable basis
    - Buyer has high projected taxable income to absorb deductions
    - NUBIG is large relative to NOLs

  Prefer preserving NOLs when:
    - NOLs are large and §382 limitation is high enough for reasonable use
    - Step-up would not generate significant additional deductions
    - Assets are already fully depreciated or have little remaining life

§382/§1374 INTERACTION — RBIG EXPANSION OF §382 LIMITATION
  When an S corp (former C corp) has C corp NOL carryforwards that are subject to a
  pre-existing §382 limitation, AND the S corp undergoes a deemed asset sale that
  generates recognized built-in gain (RBIG):

  Step 1: Compute base §382 limitation: FMV × long-term tax-exempt rate
  Step 2: The RBIG from the deemed sale INCREASES the §382 limitation for that year
    Expanded_limit = Base_limit + RBIG (capped at remaining NUBIG for §382 purposes)
  Step 3: Determine how much NOL is available: lesser of NOL carryforward or Expanded_limit
  Step 4: Apply available NOL to reduce NRBIG (for §1374 BIG tax purposes)
  Step 5: Compute BIG tax on NRBIG after NOL reduction

  EXAMPLE:
    Base §382 limit: $800,000/year
    C corp NOLs: $5,000,000 (subject to §382)
    RBIG from deemed sale: $8,000,000
    NUBIG for §382 purposes: $12,000,000

    Expanded §382 limit for year: $800K + $8M = $8.8M
    NOL available: min($5M, $8.8M) = $5,000,000 (FULL amount available)
    NRBIG after NOL: $8M - $5M = $3M
    BIG tax: $3M × 21% = $630,000

    WITHOUT the RBIG expansion: only $800K of NOLs would be available
    NRBIG after limited NOL: $8M - $0.8M = $7.2M → BIG tax = $1,512,000
    Savings from RBIG expansion: $882,000

  This interaction is CRITICAL for deal pricing. The engine must compute the
  expanded §382 limitation BEFORE determining available NOLs for §1374 offset.
  Authority: §382(h)(1)(A); §1374(b)(2); Reg. §1.1374-5
```

---

## 9. No-Step-Up and False Friends

The engine must correctly identify these and return "no step-up" with an explanation.

| Transaction | Why No Step-Up | Election That Would Create Step-Up | Warning Text |
|---|---|---|---|
| §332 liquidation (80%+ corporate parent) | Carryover basis under §334(b)(1) | §338(h)(10) if elected BEFORE liquidation | "No step-up. Parent takes carryover basis. Consider §338(h)(10) before liquidation." |
| §351 contribution | Nonrecognition; transferee takes carryover basis under §362 | None (taxable sale would be required) | "No step-up. §351 contribution gives carryover basis." |
| §368 reorganization | Nonrecognition; carryover basis under §362 | None (restructure as taxable) | "No step-up. Qualifying reorganization gives carryover basis." |
| Forward/reverse merger (qualifying) | Treated as §368 reorganization | Restructure as taxable acquisition | "No step-up if merger qualifies as reorganization." |
| Plain stock purchase (no election) | Stock purchase only changes OUTSIDE basis | §338(g), §338(h)(10), §336(e), or CTB election | "No INSIDE step-up. Buyer has outside basis in stock only." |
| Partnership interest purchase (no §754) | No inside adjustment without election | §754 election | "No inside step-up without §754 election. Outside basis only." |
| §1031 like-kind exchange | Deferred gain; substituted basis | None (boot triggers partial gain only) | "No step-up. Deferred gain with substituted basis." |

---

## 10. Edge Cases and Warning Flags

### 10.1 Corporate Edge Cases

| Issue | Why It Matters | Outcome | Facts That Flip | Authority | Warning | Review Required |
|---|---|---|---|---|---|---|
| SMLLC interest sale | Legal form is equity; tax form is asset sale | Step-up | DE classification at sale date | Rev. Rul. 99-5 | "Treat as asset sale" | No |
| Stock purchase + §332 liquidation | No step-up (carryover) | No step-up | §338(h)(10) election | §332, §334, §338 | "No step-up without election" | No |
| §338(g) double tax | Entity + shareholder tax | Very high cost | Target NOLs may offset | §338(g) | "Double tax warning" | Yes |
| §338 election not timely | Election deadline missed | No step-up | Timely filing | §338 | "Election deadline: [date]" | No |
| S corp 338(h)(10) — not all consent | Election invalid | No step-up | Unanimous consent | Reg. §1.338(h)(10)-1 | "ALL shareholders must consent" | No |
| §336(e) related party | Related-party transfers excluded from QSD count, but election survives if remaining qualifying dispositions meet 80% | Depends on remaining qualifying dispositions | Non-related dispositions ≥ 80% | Reg. §1.336-1(b)(5)(i)(C), (b)(6)(i) | "Exclude related-party transfers from QSD count; test remaining" | Yes |
| Buyer not a corporation | §338 unavailable | Consider §336(e) or CTB | Buyer entity type | §338(d)(1) | "§338 requires corporate buyer" | Yes |
| Stock purchase + CTB to DRE | Deemed liquidation | Step-up if §331 (taxable) | Buyer entity type | Reg. §301.7701-3 | "CTB triggers deemed liquidation" | Yes |
| Target has NOLs | May be lost or limited post-acquisition | §382 limitation | Ownership change | §382, §383 | "NOLs may be limited under §382" | Yes |
| §382 + step-up interaction | Step-up may reduce NOL benefit | Trade-off | NUBIG/NUBIL analysis | §382 | "Analyze §382 NUBIG/NUBIL" | Yes |
| Pre-closing distribution | Changes stock basis and purchase price | Affects AGUB/ADSP | Distribution amount | Reg. §1.338-5(f) | "Pre-closing distribution affects allocation" | Yes |

### 10.2 Partnership Edge Cases

| Issue | Why It Matters | Outcome | Facts That Flip | Authority | Warning | Review Required |
|---|---|---|---|---|---|---|
| No §754 election | No inside step-up | Outside basis only | Make §754 election | §754 | "No inside step-up without election" | No |
| Substantial built-in loss | Mandatory adjustment even without §754 | Forced step-down | >$250K BIL | §743(d) | "Mandatory adjustment applies" | Yes |
| §197 anti-churning | No amortization on stepped-up intangible | Reduced benefit | Related party/transition period | §197(f)(9) | "Anti-churning may deny amortization" | Yes |
| §751 hot assets | Ordinary income to seller | Higher seller tax | Hot asset presence | §751 | "Ordinary income on hot assets" | No |
| Tiered partnerships | §743(b) cascades | Complex computation | Partnership owns partnership interest | Reg. §1.743-1 | "Tiered structure — cascading adjustment" | Yes |
| 100% hot assets (no capital gain property) | ENTIRE gain is ordinary under §751 | Zero capital gain; all §743(b) to ordinary bucket | Professional services firm, all A/R and WIP | §751(a); Reg. §1.755-1(b) | "All gain ordinary — no capital gain" | No |
| Negative capital account with nonrecourse debt | Large amount realized from liability relief | Gain exceeds cash received | Negative capital + significant NR debt allocation | §752(d); Reg. §1.752-3 | "Amount realized includes $X liability relief" | No |
| Guarantee terminates on sale | Seller's personal guarantee on recourse debt likely ends | Changes buyer's §752 allocation and outside basis | Seller guaranteed recourse debt; buyer does not assume | Reg. §1.752-2(b)(3) | "Guarantee termination shifts recourse allocation" | Yes |
| Negative §743(b) (step-down) | Buyer paid less than share of inside basis | Allocated to depreciated assets first; cannot go below zero | Bargain purchase or premium partnership | Reg. §1.755-1(b)(3)(iii) | "Negative adjustment — basis step-DOWN" | No |
| §704(c) built-in gain on contributed property | NOT part of buyer's §743(b) | §704(c) gain allocated to contributor, not buyer | Contributing partner ≠ selling partner | Reg. §1.704-3(a)(7) | "§704(c) gain stays with contributor — does not increase buyer's adjustment" | No |

### 10.3 Computation Edge Cases

| Issue | Why It Matters | Outcome | Facts That Flip | Authority | Warning | Review Required |
|---|---|---|---|---|---|---|
| Contingent consideration — open vs closed | Determines when basis is established | Timing of step-up | FMV ascertainability | §1001, Burnet v. Logan | "Open/closed determination critical" | Yes |
| Earnout in later year | Triggers reallocation | Basis/amort adjustment | Payment amount | Reg. §1.338-7 | "Reallocation required" | No |
| Related party — no bonus depreciation | Disqualified from bonus dep | Reduced deductions | Related party status | §168(k) | "Related party — no bonus dep" | No |
| Transaction cost capitalization | Affects basis and gain | Allocation impact | Cost type | §263(a)-5 | "Classify costs correctly" | No |
| Mixed consideration (cash + stock + notes) | Different components flow differently | Complex allocation | Consideration type | Reg. §1.338-4, §453 | "Allocate each component" | Yes |
| Deferred closing with interim ops | Tax year-end issues | Allocation of income | Closing timing | Reg. §1.1502-76(b) | "Review tax year allocation" | Yes |

### 10.4 Anti-Abuse and Structural Edge Cases (from external review)

| Issue | Why It Matters | Outcome | Facts That Flip | Authority | Warning | Review Required |
|---|---|---|---|---|---|---|
| §304 related party stock redemption | Recharacterizes stock sale proceeds as DIVIDEND | Seller gets dividend income, not capital gain | Seller controls (≥50% vote/value) both issuing and acquiring corps | §304, §302, §318 | "CRITICAL: Sale to related corp may be recharacterized as dividend to extent of combined E&P" | Yes |
| §269 acquisitions to evade tax | IRS can disallow ALL tax benefits of acquisition | Deductions, credits, NOLs disallowed | Principal purpose is tax avoidance (exceeds any other single purpose) | §269 | "If primary motivation is tax benefit (e.g., acquiring NOLs), §269 may disallow the benefit" | Yes |
| §384 preacquisition loss limitation | Buyer's pre-acquisition losses cannot offset target's built-in gains for 5 years | NOLs blocked from offsetting RBIG | Loss corp acquires gain corp (or vice versa); NOT in same controlled group for prior 5 years | §384 | "Buyer's NOLs may be blocked from offsetting target's built-in gains for 5 years" | Yes |
| §197(f)(9)(B) gain recognition election | Can OVERRIDE anti-churning prohibition | Seller pays tax at highest rate; buyer can amortize | Parties are related between 20-50% (not >50%); seller makes election | §197(f)(9)(B) | "Anti-churning can be overridden if seller elects to recognize gain at highest rate" | Yes |
| §453(e) related party installment acceleration | If related buyer disposes of asset within 2 years, seller's deferred gain accelerates | Seller's installment gain recognized immediately | Buyer is related party AND disposes within 2 years | §453(e) | "Related party buyer — installment gain may accelerate if asset sold within 2 years" | Yes |
| §291 S corp 3-year lookback | §291 recapture applies to S corp if it was a C corp in prior 3 years | Additional ordinary income on §1250 property | S corp was C corp within 3 preceding tax years | §1363(b)(4) | "S corp §291 recapture applies if former C corp within 3 years" | No |
| QSub disposition treated as asset sale | Sale of 100% of QSub stock = deemed asset sale | Step-up to buyer; same as R-DE-1 | Target owns QSub | §1361(b)(3); Reg. §1.1361-5 | "QSub stock sale is treated as asset sale — route to R-DE-1" | No |
| Success-based fee safe harbor scope | Rev. Proc. 2011-29 applies to ALL "covered transactions" under Reg. §1.263(a)-5(e)(3) | 70/30 safe harbor IS available for direct taxable asset acquisitions of a trade or business, as well as stock/entity deals | Transaction is not a covered transaction (e.g., purchase of individual assets not constituting a trade or business) | Rev. Proc. 2011-29; Reg. §1.263(a)-5(e)(3)(i) | "Safe harbor available for qualifying asset acquisitions of trade/business —" | No |
| State tax nonconformity | States may not recognize §338/§336(e) elections | Different state vs federal treatment | State law | State-specific | "CRITICAL: State tax treatment may differ from federal — state-by-state analysis required" | Yes |
| §336(e) on taxable distribution (failed spin-off) | TWO layers of corporate tax | Sub Corp deemed sale gain + Parent §311(b) gain on stock distribution | Distribution fails §355 | §336(e); §311(b); §301(d) | "DOUBLE corporate tax — Sub asset sale + Parent stock distribution. Shareholders get FMV basis under §301(d)" | Yes |
| §338(g) ADSP ≠ AGUB | Deemed sale tax is Old Target's liability — not buyer's | ADSP > AGUB because ADSP includes deemed sale tax; AGUB does not | §338(g) election on C corp | Reg. §1.338-4(g); §1.338-5 | "ADSP includes tax liability; AGUB does not. New Target does NOT inherit Old Target's NOLs." | No |
| QSub look-through in §338(h)(10) | Deemed sale is of QSub's UNDERLYING assets | ADSP includes QSub's liabilities; allocation to QSub's assets | S corp target owns QSub | §1361(b)(3)(A); Reg. §1.1361-4 | "QSub is disregarded — deemed sale is of QSub's assets, not stock" | No |

### 10.5 Seller-Side Benefits (from external review)

| Issue | Why It Matters | Outcome | Facts That Flip | Authority | Warning | Review Required |
|---|---|---|---|---|---|---|
| QSBS §1202 gain exclusion | Seller may exclude up to 100% of gain | Zero federal tax on gain up to $10M (or 10× basis) | Target is C corp, gross assets ≤$50M at issuance, stock held >5 years, original issuance, qualified trade or business | §1202 | "Check if target stock qualifies as QSBS — potential 100% gain exclusion" | Yes |
| QSBS §1045 rollover | Seller can defer gain by reinvesting in new QSBS within 60 days | Gain deferred; holding period tacks | Stock held >6 months but <5 years; reinvestment in QSBS within 60 days | §1045 | "If stock held 6 months to 5 years, §1045 rollover may defer gain" | Yes |

### 10.6 Previously Deferred Rules — Now Closed

**G-2: Tiered Partnership §743(b) Cascading**

When a partnership (Upper) owns an interest in another partnership (Lower), and a buyer acquires an interest in Upper with a §754 election in effect, the §743(b) adjustment at Upper cascades to Lower:

```
Step 1: Compute §743(b) adjustment at Upper level (buyer's outside basis - share of Upper's inside basis)
Step 2: Upper's inside basis INCLUDES its interest in Lower (at Upper's outside basis in Lower)
Step 3: If Upper also has a §754 election for Lower, Upper must compute a §743(b)
  adjustment at the Lower level for the buyer's INDIRECT share of Lower's assets
Step 4: The Lower-level adjustment = buyer's indirect share of Lower's inside basis
  (through Upper) vs the portion of Upper's §743(b) adjustment allocated to the
  Lower partnership interest
Step 5: Apply §755 allocation at EACH level independently
CRITICAL: The Upper-level adjustment allocated to the Lower partnership interest
  is NOT simply passed through — it triggers a SEPARATE §743(b) computation at Lower.
Authority: Reg. §1.743-1(l); "Back to Basis, Part 2" (Tax Notes)
review_required: true — tiered structures require case-by-case analysis
```

**G-17: Rev. Rul. 99-5 — Sale of Partial Interest in SMLLC (Deemed Asset Sale + Partnership Formation)**

When the sole owner of a disregarded SMLLC sells a PARTIAL interest to an unrelated buyer:

```
Step 1: DEEMED ASSET SALE — Seller treated as selling an undivided percentage
  interest in EACH of the LLC's underlying assets directly to the buyer.
  Seller recognizes gain/loss per asset: Amount_realized - (Pct_sold × Basis_per_asset)
  Character determined by nature of each asset (ordinary for inventory/AR/recapture, §1231 for trade/business property, capital for true capital assets)

Step 2: DEEMED PARTNERSHIP FORMATION — Immediately after the deemed sale, BOTH
  the seller and buyer are treated as contributing their respective undivided
  interests in the assets to a newly formed partnership under §721 (tax-free).
  - Seller's basis in new partnership interest = adjusted basis of RETAINED assets
  - Buyer's basis in new partnership interest = purchase price (cost basis of acquired assets)
  - New partnership's inside basis = SPLIT: carryover basis from seller + cost basis from buyer

EXAMPLE: Owner sells 50% of SMLLC with $10M FMV assets, $4M basis, for $5M cash.
  Step 1: Owner recognizes $3M gain ($5M - 50% × $4M = $5M - $2M)
  Step 2: Owner contributes retained 50% (basis $2M) + Buyer contributes purchased 50% (basis $5M)
  Partnership inside basis = $7M ($2M + $5M) — a "split basis"

Authority: Rev. Rul. 99-5, Situation 1; Reg. §301.7701-3
review_required: true
```

**G-18: Rev. Rul. 99-6 — Two-Member LLC Buyout (Bifurcated Treatment)**

When one partner acquires the entire interest of the other partner in a two-member LLC:

```
The transaction is analyzed DIFFERENTLY for each party:

FOR THE SELLER: Sale of partnership interest under §741.
  - Amount realized = cash + relief of liabilities
  - Gain = amount realized - outside basis
  - §751(a) ordinary income for hot assets; remainder = capital gain
  - Standard partnership interest sale rules apply

FOR THE BUYER: NOT a purchase of a partnership interest.
  - Partnership is deemed to make a liquidating distribution of ALL assets to BOTH partners
  - Buyer is then treated as PURCHASING the assets deemed distributed to the seller
  - Buyer's basis = TWO PARTS:
    (a) Assets from seller's side: COST BASIS (purchase price)
    (b) Assets from buyer's own liquidation: §732(b) basis (= buyer's outside basis)
  - Holding period: (a) starts day after purchase; (b) tacks partnership's holding period
  - After buyout: LLC becomes a disregarded entity (sole proprietorship if individual buyer)
  - Final partnership return required for year of termination

Authority: Rev. Rul. 99-6; §708(b)(1)(A) (partnership termination)
review_required: false
```

**G-19: Partnership Mergers — Assets-Over vs Assets-Up**

```
When two or more partnerships merge, §708(b)(2)(A) determines the continuing entity:
  - The partnership whose members own >50% of capital and profits of the resulting
    partnership is the CONTINUING partnership. All others are TERMINATED.

TWO FORMS:
  ASSETS-OVER (default): Terminated partnership deemed to contribute all assets/liabilities
    to continuing partnership for an interest, then distribute that interest to its partners
    in liquidation. Result: carryover basis in assets; §752 liability shifts may trigger gain.
  ASSETS-UP (alternative): Terminated partnership distributes all assets to partners in
    liquidation, then partners contribute to continuing partnership. Result: may produce
    different basis if partners' outside basis differs from inside basis.

KEY RISK: §752 liability shifts can cause deemed cash distributions exceeding basis → gain.
The engine should flag partnership mergers for review but compute the §752 netting.
Authority: §708(b)(2)(A); Reg. §1.708-1(c)(1)-(4)
review_required: true
```

**G-8: Reverse Subsidiary Merger — Step-Up vs Carryover**

```
In a reverse subsidiary merger, the target survives and the acquisition subsidiary merges
into it. If the merger qualifies as a tax-free reorganization under §368(a)(2)(E):
  - CARRYOVER BASIS — no step-up (treated as §368 reorganization)
  - Target's tax attributes (NOLs, credits) survive, subject to §382

If the merger does NOT qualify (e.g., fails continuity of interest):
  - TAXABLE — treated as stock purchase by buyer
  - §338 or §336(e) election may be available for step-up

The engine should route based on whether the reorganization requirements are met.
Key tests: continuity of interest (COI), continuity of business enterprise (COBE),
  business purpose, step-transaction doctrine.
Authority: §368(a)(2)(E); Reg. §1.368-2(j); Rev. Rul. 2001-46
review_required: true — reorganization qualification is inherently facts-and-circumstances
```

**G-10: Success-Based Fee Allocation Without Safe Harbor**

```
If the taxpayer does NOT elect the Rev. Proc. 2011-29 safe harbor (70/30 split),
the taxpayer must DOCUMENT the actual allocation between facilitative and non-facilitative
activities performed by the service provider.

Required documentation (Reg. §1.263(a)-5(f)):
  - Detailed time records or activity logs from the service provider
  - Itemized invoices identifying each activity performed
  - Allocation of fees to pre-bright-line-date vs post-bright-line-date activities
  - Identification of inherently facilitative activities (always capitalized)

Without documentation: the ENTIRE success-based fee is presumed facilitative and
must be capitalized. The burden of proof is on the taxpayer.

The engine should default to the 70/30 safe harbor and note: "If safe harbor not
elected, provide documented allocation."
Authority: Reg. §1.263(a)-5(e), (f); Rev. Proc. 2011-29
review_required: false (use safe harbor as default)
```

**G-12: State-Only §338(g) Election**

```
Several states allow a §338(g) election for state tax purposes even if no federal
§338(g) election is made. This creates a disconnect: the target has a stepped-up
basis for state tax purposes but NOT for federal.

The engine should:
  - Flag when a state-only §338(g) may be advantageous
  - Note that state conformity varies (see Appendix D)
  - Compute the state-level deemed sale gain and state tax cost SEPARATELY
  - The federal computation is unaffected by a state-only election

States known to allow state-only elections: CA, CT, IL, NJ, NY, and others.
Authority: State-specific statutes; see Appendix D for conformity matrix
review_required: true — requires state-by-state analysis
```

**G-20: §338(h)(10)/§1031 Overlap**

```
In theory, a seller in a §338(h)(10) transaction could attempt to defer gain on the
deemed asset sale by using the proceeds in a §1031 like-kind exchange. This is highly
aggressive with NO clear IRS guidance approving or denying it.

KEY OBSTACLES:
  - The "held for" requirement: Old Target must hold property for use in trade/business
    or investment, but Old Target is deemed to liquidate — arguably not holding for use
  - Step-transaction doctrine: IRS could collapse the transaction
  - Same taxpayer rule: Old Target (the deemed seller) must be the exchanger
  - Only real property qualifies post-TCJA (personal property excluded since 2018)

The engine should NOT compute a §1031 deferral in a §338(h)(10) transaction.
Flag as review_required with warning: "§338(h)(10)/§1031 combination is highly
aggressive with no clear IRS authority. Consult tax advisor before proceeding."
Authority: §1031; §338(h)(10); no authoritative guidance on combination
review_required: true
```

---

## 11. Rule Interaction Matrix

### Scenario 1: §338(h)(10) on S Corp with Earnout and §1374 BIG Tax

```
Rule_ids: R-338H10-1 (includes §1374 BIG tax at Step 7, §453 installment at Step 8, §1060 allocation via Section 5)
Ordered sequence:
  1. Validate QSP and election (R-338H10-1)
  2. Compute ADSP/AGUB with initial earnout estimate (R-338H10-1)
  3. Allocate per residual method (Section 5 waterfall)
  4. Compute §1374 BIG tax at entity level FIRST (R-338H10-1 Step 7)
  5. Pass through gross deemed-sale items AND §1366(f)(2) BIG-tax loss items to shareholders
  6. Deemed liquidation — shareholder gain (§331)
  7. In earnout year: recompute ADSP/AGUB, reallocate, adjust basis/amort
Non-obvious: BIG tax (as §1366(f)(2) loss) reduces shareholder basis under §1367,
  which changes deemed liquidation gain. Earnout reallocation in later year
  may change the BIG tax computation if it reallocates among asset classes
  with different built-in gain characteristics.
```

### Scenario 2: §338(h)(10) on Consolidated Subsidiary with ELA

```
Rule_ids: R-338H10-1 (consolidated path), Reg. §1.1502-13, Reg. §1.1502-19, Reg. §1.1502-36
Ordered sequence:
  1. Validate QSP and election
  2. Intercompany gain acceleration (Reg. §1.1502-13) — triggered BEFORE deconsolidation
  3. Deemed asset sale — gain included in consolidated return
  4. Investment adjustment under Reg. §1.1502-32 — may eliminate ELA
  5. Deemed liquidation — recognize any remaining ELA (Reg. §1.1502-19)
  6. Unified loss rule check (Reg. §1.1502-36) — applies only if loss share transferred
Non-obvious: The investment adjustment (Step 4) increases parent's basis in sub stock
  by the deemed sale gain and intercompany gain BEFORE the deemed liquidation.
  This may ELIMINATE the ELA entirely (see Example 6 — ELA was eliminated,
  total taxable income was $25M, not $28M). Do not assume ELA is always recognized.
Review_required: true
```

### Scenario 3: Partnership Interest Sale with §754, §751 Hot Assets, §197 Anti-Churning

```
Rule_ids: R-743b-Adjustment, R-755-Allocation, R-751-HotAssets (§197(f)(9) anti-churning per §6.4)
Ordered sequence:
  1. Compute seller's §751 ordinary income (hot assets)
  2. Compute §743(b) adjustment
  3. Allocate per §755 to capital gain and ordinary income buckets
  4. For §197 intangibles in capital gain bucket: check anti-churning
  5. If anti-churning applies: stepped-up basis exists but NO amortization
Non-obvious: Buyer gets step-up allocated to §197 intangibles but may get
  ZERO amortization benefit if anti-churning applies. This dramatically
  reduces the NPV of the step-up. §751 recharacterization applies to
  seller independently of buyer's §743(b) treatment.
```

### Scenario 4: Stock Acquisition + CTB to DRE

```
Rule_ids: R-CTB-1, R-332-1 or R-331-LIQ, R-1060-1
Ordered sequence:
  1. Stock acquisition — buyer gets outside basis in stock
  2. CTB election — deemed liquidation
  3. If buyer is corporation and 80%+ owned: §332 applies → CARRYOVER (no step-up)
  4. If buyer is NOT corporation: §331 applies → TAXABLE → step-up
  5. If taxable: allocate under §1060
Non-obvious: If buyer is a corporation, CTB creates carryover basis (WORSE
  than no action if step-up was desired). Must make §338 election BEFORE CTB.
  If buyer is NOT a corporation, CTB creates the step-up path.
```

### Scenario 5: SMLLC Owned by Partnership — Buyer Acquires SMLLC Interest

```
Rule_ids: R-DE-1, R-1060-1, R-751-HotAssets (if applicable)
Ordered sequence:
  1. SMLLC interest sale = asset sale for tax (R-DE-1)
  2. Allocate under §1060 (R-1060-1)
  3. If SMLLC holds hot assets: §751 may apply to partnership seller
  4. Buyer gets full inside step-up in assets
Non-obvious: Transaction is always an asset sale for tax regardless of
  legal form. If the owning partnership has other partners, this may
  also trigger §754 adjustments for the partnership itself.
```

### Scenario 6: §336(e) on S Corp — Not All Shareholders Consent

```
Rule_ids: R-336E-1
Outcome: ELECTION INVALID
  Transaction treated as plain stock sale — no inside step-up.
Non-obvious: Partial consent is NOT sufficient. Even non-selling
  shareholders must consent. If one shareholder refuses, the entire
  election fails.
```

### Scenario 7: Earnout Payment in Year 3 — Reallocation

```
Rule_ids: R-1060-1 (or R-338H10-1), Reg. §1.338-7
Ordered sequence:
  1. Original allocation at closing
  2. Year 3 payment triggers redetermination
  3. Compute revised total consideration
  4. Re-run residual method waterfall with revised TC
  5. Additional basis = revised allocation - original allocation per class
  6. Adjust amortization/depreciation schedules PROSPECTIVELY
  7. May require amended returns for prior years
Non-obvious: Reallocation may shift basis between classes (e.g., from
  Class V tangible to Class VII goodwill), changing the recovery period
  and annual deduction amount.
```

---

## 12. Intake Question Routing

### Question Flow (ordered by dependency)

```
GATING TIER 1 (must answer first):

Q1: What is the legal form of the transaction?
  input: transaction_form
  options: [Stock purchase, Asset purchase, Partnership interest sale,
            LLC/membership interest sale, Merger, Other]
  rule_ids: ALL
  purpose: gating
  dependency: none

Q2: What is the federal tax classification of the target?
  input: target_entity_type
  options: [C corporation, S corporation, Partnership,
            Disregarded entity (SMLLC), Other]
  rule_ids: ALL
  purpose: gating
  dependency: none

Q3: What is the federal tax classification of the buyer?
  input: buyer_entity_type
  options: [C corporation, S corporation, Partnership,
            Individual, Disregarded entity, Other]
  rule_ids: R-338G-1, R-338H10-1, R-336E-1, R-CTB-1
  purpose: gating
  dependency: none

GATING TIER 2 (depends on Tier 1):

Q4: What percentage of the target is being acquired?
  input: percent_acquired
  purpose: gating (80% threshold)
  dependency: Q1 = stock purchase or partnership interest sale
  rule_ids: R-338G-1, R-338H10-1, R-336E-1

Q5: Is the target a member of a consolidated group?
  input: consolidated_group_status
  purpose: gating
  dependency: Q2 = C corporation
  rule_ids: R-338H10-1

Q6: Is a tax election being made or contemplated?
  input: election_made
  options: [338(g), 338(h)(10), 336(e), 754, None, Unknown]
  purpose: gating
  dependency: Q4 (if 80%+ for 338/336(e)); Q2 = Partnership (for 754)
  rule_ids: ALL elected regimes

Q7: [If S corp] Will ALL shareholders consent to the election?
  input: s_corp_all_shareholder_consent
  purpose: gating
  dependency: Q2 = S corporation AND Q6 = 338(h)(10) or 336(e)
  rule_ids: R-338H10-1, R-336E-1
  default: unknown → flag for confirmation

Q8: [If partnership] Is a §754 election in effect?
  input: section_754_election
  purpose: gating
  dependency: Q2 = Partnership
  rule_ids: R-743b-Adjustment
  default: unknown → flag for confirmation

COMPUTATIONAL TIER (triggered after gating):

Q9: Total purchase price / consideration
  input: purchase_price
  purpose: computational
  dependency: regime determined

Q10: Liabilities assumed by buyer
  input: liabilities_assumed
  purpose: computational
  dependency: regime determined

Q11: Asset classes with FMV and tax basis
  input: asset_classes
  purpose: allocation, amort/dep
  dependency: regime determined

Q12: Transaction date
  input: transaction_date
  purpose: timing, bonus dep rate
  dependency: regime determined

SELLER COST TIER (triggered if include_seller_cost = true):

Q13: Shareholder/partner list with ownership % and basis
  input: shareholder_list
  dependency: seller_type = S corp or partnership

Q14: §1374 built-in gain exposure
  input: s_corp_built_in_gain
  dependency: Q2 = S corporation, formerly C corp

Q15: Consideration mix (cash, stock, notes, earnout)
  input: consideration_mix
  dependency: always

EDGE CASE / WARNING TIER:

Q16: Related party status
  input: related_party_status
  dependency: always (anti-churning, loss disallowance)

Q17: Post-closing restructuring planned?
  input: post_acquisition_action
  dependency: Q1 = stock purchase

Q18: Pre-closing distributions?
  input: pre_closing_distribution
  dependency: always

Q19: Contingent consideration?
  input: contingent_consideration
  dependency: always

Q20: Simultaneous or deferred closing?
  input: closing_timing
  dependency: always

REVIEWER-IDENTIFIED ADDITIONS:

Q21: Does the seller have a >50% ownership interest in the buyer (including §318 attribution)?
  input: seller_buyer_cross_ownership
  purpose: §304 related party redemption flag
  dependency: Q1 = stock purchase
  rule_ids: §304 warning
  default: No

Q22: Does the buyer have significant NOL carryforwards?
  input: buyer_nol_carryforwards
  purpose: §384 limitation, §382 interaction
  dependency: always
  rule_ids: §382, §384 warnings

Q23: Does the target have any QSub elections in effect for subsidiaries?
  input: target_has_qsub
  purpose: Route QSub dispositions to R-DE-1
  dependency: Q2 = S corporation
  rule_ids: R-DE-1 (QSub path)
  default: No

Q24: Was the target stock acquired at original issuance from a C corp with gross assets ≤$50M?
  input: qsbs_eligible
  purpose: §1202/§1045 QSBS seller benefit
  dependency: Q1 = stock sale AND Q2 = C corporation
  rule_ids: §1202, §1045 seller benefit
  default: Unknown

Q25: Does the target have C corporation §39 general business credit carryforwards (e.g., R&D credit)?
  NOTE: FTCs are NOT allowed against §1374 (§1374(b)(3)(A); Reg. §1.1374-6(a)).
  §53 minimum tax credits are no longer available (fully refunded by 2021 per §53(e)).
  input: C_corp_credit_carryforward
  purpose: §1374 BIG tax offset
  dependency: Q2 = S corporation AND formerly C corp
  rule_ids: R-338H10-1 Step 7 (credit offset)

Q26: What is the seller's post-transaction ownership percentage in the buyer (including rollover equity)?
  input: seller_rollover_pct
  purpose: §197 anti-churning (>20% test); §304 (>50% test)
  dependency: always for stock acquisitions
  rule_ids: §197(f)(9), §304

Q27: Does the target own an interest in a lower-tier partnership?
  input: target_holds_partnership_interest
  purpose: Route to R-TIERED-743B for cascading §743(b) adjustments
  dependency: Q2 = Partnership
  rule_ids: R-TIERED-743B
  default: No

Q28: Does the transaction involve a partnership merger (assets-over or assets-up)?
  input: partnership_merger_flag
  purpose: Route to R-PSHIP-MERGER-708 for merger mechanics
  dependency: Q2 = Partnership OR Q1 = merger
  rule_ids: R-PSHIP-MERGER-708
  default: No

Q29: [If §336(e)] For each purchaser in the qualified stock disposition:
  - What percentage of recently disposed stock was acquired?
  - What was the purchaser's cost excluding acquisition costs?
  - What acquisition costs were capitalized?
  - What is the purchaser's related_person_group_id?
  - Is the purchaser an 80-percent purchaser (alone or with related persons)?
  input: recently_disposed_stock_holders
  purpose: Multi-purchaser AGUB computation and 80-percent purchaser determination
  dependency: election_made = 336e
  rule_ids: R-336E-1

Q30: [If §336(e)] For each holder of nonrecently disposed stock:
  - What percentage/value of NRDS is held?
  - What is the historic basis?
  - Is the holder an 80-percent purchaser?
  - Is the holder related to an 80-percent purchaser? (Reg. §1.336-4(c)(2))
  - What is the related_person_group_id?
  - Did the holder affirmatively make a gain-recognition election?
  - [If effective GRE but no holder-level RDS] What is the basis_amount_nrds_override?
  input: nonrecently_disposed_stock_holders
  purpose: Per-holder NRDS basis / three-branch GRE determination under Reg. §1.336-4(c)(1)-(3)
  dependency: election_made = 336e AND nonrecently disposed stock exists
  rule_ids: R-336E-1

Q31: [If partnership merger] Is the merger structured as assets-over or assets-up?
  input: partnership_merger_method
  purpose: Determines which merger mechanics apply under Reg. §1.708-1(c)
  dependency: Q28 = Yes
  rule_ids: R-PSHIP-MERGER-708
```

---

## 13. Worked Examples

### Example 1: Direct Asset Acquisition

```
FACTS:
  Buyer pays $10M cash
  Assumes $2M liabilities
  $1M earnout (fixed in year 2)
  Asset FMVs: Class V $8M, Class VI $2M, Class VII residual
  Asset basis: Class V $3M, Class VI $1M, Class VII $0
  Transaction costs: buyer $200K (facilitative), seller $100K

REGIME: R-1060-1

YEAR 1 COMPUTATION:
  TC = $10M + $2M + $200K (cap'd buyer costs) = $12.2M
  Allocate:
    Class V: $8M (up to FMV)
    Class VI: $2M (up to FMV)
    Class VII: $12.2M - $8M - $2M = $2.2M (residual)

  Seller AR = $10M + $2M - $100K = $11.9M
  Seller gain:
    Seller amount realized is allocated across classes using the same residual-method
    allocation described in Section 4.1 and Section 5. For brevity, this example does
    not restate the class-by-class seller arithmetic. Any displayed seller gain figures
    must be generated directly from the canonical engine output, not from a simplified
    hand formula.

  Buyer basis: Class V $8M, Class VI $2M, Class VII $2.2M
  Amortization (Class VI + VII): ($2M + $2.2M) / 15 = $280K/year
  Depreciation (Class V, assume 7-year): 100% bonus depreciation (post-OBBBA) = $8M in Year 1

YEAR 2 EARNOUT:
  Additional TC = $1M
  Revised TC = $13.2M
  Reallocate: Classes V and VI already at FMV, so $1M goes to Class VII
  Revised Class VII basis = $3.2M
  §197 amortization adjustment (Reg. §1.197-2(f)(2)(i)):
    Original Class VI/VII amortization: $4.2M / 15 = $280K/year (continues unchanged)
    Additional $1M in Class VII: amortized over REMAINING §197 period from original
    acquisition (approximately 14 remaining years if earnout fixed in Year 2)
    Additional annual amortization: $1M / 14 ≈ $71.4K/year (prospective)
    Revised total §197 amortization: $280K + $71.4K ≈ $351.4K/year
    NOTE: Do NOT restart a fresh 15-year period for the additional basis.
    Authority: Reg. §1.197-2(f)(2)(i)
```

### Example 2: §338(h)(10) on S Corporation

```
FACTS:
  Purchase price: $50M
  Target liabilities: $10M
  Two equal shareholders, each $5M stock basis
  Assets: Class V $30M (basis $10M, $2M depreciation taken on equipment,
          $1.5M SL depreciation on building — §1250/§291 may apply),
          Class VI $10M (basis $5M, §197 intangibles with $3M prior amortization),
          Class VII $20M (basis $5M, goodwill with $2M prior amortization)
  Former C corp: elected S effective Jan 1, 2024 (Year 3 of recognition period = 2026), $8M NUBIG remaining
  Transaction year: 2026

REGIME: R-338H10-1

STEP 1: ADSP (applying three-branch rule from Section 4.2 Branch B):
  Preliminary gain = $50M + $10M - $20M (total basis) = $40M
  Threshold = 0.79 × $8M (remaining NUBIG) = $6.32M
  $40M ≥ $6.32M → Case 1: NUBIG cap binds → BIG tax is FIXED
  BIG tax = $8M × 21% = $1.68M
  ADSP = $50M + $10M + $1.68M (BIG tax is a liability of old target) = $61.68M

STEP 2: Allocate and compute gain (character — CORRECTED):
  Class V ($30M FMV, $10M basis): Gain = $20M
    Equipment: §1245 recapture → $2M ordinary
    Building: §1250 recapture → $0 (SL only)
    §291 check: S corp elected S effective Jan 1, 2024. Sale in 2026.
      3-year lookback under §1363(b)(4): preceding years = 2023, 2024, 2025.
      2023 was the last C corp year → §291 APPLIES.
      §291 amount = 20% × ($1.5M SL depreciation − $0 §1250 recapture) = $300K ordinary
    Remaining Class V: $17.7M §1231 gain
  Class VI ($10M FMV, $5M basis): Gain = $5M
    §197 intangibles with $3M prior amortization:
    §1245 recapture → $3M ordinary (up to amortization taken)
    Remaining $2M → §1231 gain (NOT generic "capital")
  Class VII (residual = $61.68M − $30M − $10M = $21.68M, basis $5M): Gain = $16.68M
    Goodwill with $2M prior amortization:
    §1245 recapture → $2M ordinary (up to amortization taken)
    Remaining $14.68M → §1231 gain
    NOTE: §1245(a)(8) treats all §197 intangibles from same acquisition as
    one property for recapture; §197(f)(1) anti-loss rule applies if any retained.
  Total gain: $41.68M
  Character: $7.3M ordinary ($2M equip + $300K §291 + $3M Class VI + $2M Class VII)
             $34.38M §1231 gain ($17.7M + $2M + $14.68M)

STEP 3: BIG tax (apply Section 4.3 Step 7 FULL algorithm):
  Three-part limitation: min($41.68M PLĀ, TI, $8M NUBIG) = $8M
  BIG tax = $8M × 21% = $1.68M (same as routing predicted)

STEP 4: Pass-through (§1366 + §1366(f)(2)):
  Gross deemed-sale items per shareholder = $41.68M × 50% = $20.84M
  BIG-tax loss item per shareholder (§1366(f)(2)) = $1.68M × 50% = $0.84M
  Net basis increase per shareholder = $20.84M − $0.84M = $20.00M
  Character passes through (ordinary and §1231 retain character)

STEP 5: Basis adjustment (§1367):
  New basis per shareholder = $5M + $20.84M − $0.84M = $25.00M

STEP 6: Deemed liquidation (§331):
  Amount received per shareholder = $25M (50% of $50M purchase price)
  Liquidation gain = $25M - $25M = $0

STEP 7: Total seller cost:
  Entity: $1.68M (BIG tax)

  For each shareholder (50%):
    Gross deemed-sale items (from Step 2 character allocation):
      - §1245 recapture (ordinary): shareholder's share of equipment + §197 recapture
      - §291 recapture (ordinary): shareholder's share of building §291
      - Unrecaptured §1250: shareholder's share of building SL depreciation less §291
      - §1231 gain: shareholder's share of remaining trade/business property gain

    §1366(f)(2) BIG-tax loss: $1.68M × 50% = $0.84M per shareholder
      Allocated proportionately among the recognized built-in gain character buckets

    Pass-through tax = tax on gross items by rate bucket
                     − tax benefit of BIG-tax loss items by rate bucket

    Liquidation tax = $0 (liquidation gain = $0)

  No liquidation gain → no additional tax at shareholder level on deemed liquidation

BUYER AMORT/DEP (post-OBBBA, 100% bonus on eligible property):
  NOTE: Buyer's AGUB ≠ Seller's ADSP. AGUB = $50M (purchase price) + $10M (liabilities
  of new target, EXCLUDING deemed sale tax) = $60M. The $1.68M BIG tax is old target's
  liability and is NOT included in AGUB. Authority: Reg. §1.338-5.
  Class V — Equipment portion (~$10M): 100% bonus depreciation (≤20-year recovery) = $10M Year-1
  Class V — Building portion (~$20M): 39-year nonresidential real property, SL = $513K/year
    (Buildings are NOT bonus-eligible under §168(k)(2)(D) — recovery period >20 years)
  Class VI ($10M): §197, 15-year SL = $667K/year (NOT bonus-eligible)
  Class VII ($60M - $30M - $10M = $20M): §197, 15-year SL = $1.33M/year (NOT bonus-eligible)
  Total Year-1: $10M (equip bonus) + $513K (bldg) + $667K (§197) + $1.33M (§197) = $12.51M
  Total §197 amortization ongoing: $2M/year
  Total building depreciation ongoing: $513K/year
```

### Example 3: Partnership Interest Sale with §754 — Detailed §755 Allocation

```
FACTS:
  Buyer acquires 40% of partnership for $8M
  Partnership liabilities: $4M ($2M recourse, $2M nonrecourse)
  Partnership assets:
    (1) Accounts receivable: FMV $2M, basis $0
    (2) Inventory: FMV $3M, basis $1M
    (3) Equipment: FMV $5M, basis $2M (7-year MACRS)
    (4) Building: FMV $6M, basis $4M (39-year)
    (5) Goodwill: FMV $4M, basis $0
  §754 election in effect

REGIME: R-743b-Adjustment, R-755-Allocation, R-751-HotAssets

STEP 1: Buyer's outside basis
  Cash paid: $8,000,000
  Share of liabilities (40% × $4M): $1,600,000
  Outside basis = $9,600,000
  Authority: §752; Reg. §1.743-1(d)

STEP 2: Buyer's share of inside basis
  Total inside basis: $0 + $1M + $2M + $4M + $0 = $7,000,000
  Buyer's share (40%): $2,800,000
  Authority: Reg. §1.743-1(d)

STEP 3: §743(b) adjustment
  Adj = $9,600,000 - $2,800,000 = $6,800,000 (positive → increase)

STEP 4: Two-bucket classification (Reg. §1.755-1(b)(2))
  ORDINARY INCOME PROPERTY:
    Accounts receivable (§751(c) unrealized receivable): FMV $2M, basis $0, gain $2M
    Inventory (§751(d)): FMV $3M, basis $1M, gain $2M
    Total ordinary gain: $4,000,000

  CAPITAL GAIN PROPERTY:
    Equipment (§1231): FMV $5M, basis $2M, gain $3M
    Building (§1231): FMV $6M, basis $4M, gain $2M
    Goodwill (§197): FMV $4M, basis $0, gain $4M
    Total capital gain: $9,000,000

STEP 5: Allocate adjustment between buckets (Reg. §1.755-1(b)(2))
  Ordinary bucket = buyer's share of ordinary gain = 40% × $4M = $1,600,000
  Capital bucket = remainder = $6,800,000 - $1,600,000 = $5,200,000

STEP 6: Allocate within ordinary bucket (Reg. §1.755-1(b)(3))
  Buyer's share of gain per asset:
    Accounts receivable: 40% × $2M = $800,000
    Inventory: 40% × $2M = $800,000
  Allocation (pro rata to gain):
    Accounts receivable: $800,000
    Inventory: $800,000
  Total: $1,600,000 ✓

STEP 7: Allocate within capital gain bucket (Reg. §1.755-1(b)(3)(ii))
  Buyer's share of gain per asset:
    Equipment: 40% × $3M = $1,200,000
    Building: 40% × $2M = $800,000
    Goodwill: 40% × $4M = $1,600,000
  Total buyer's share of capital gain: $3,600,000
  Adjustment to allocate: $5,200,000 (exceeds gain by $1,600,000)

  FIRST: Allocate to each asset to the extent of its unrealized appreciation:
    Equipment: $1,200,000 (covers its $1.2M gain)
    Building: $800,000 (covers its $800K gain)
    Goodwill: $1,600,000 (covers its $1.6M gain)
    Subtotal: $3,600,000

  THEN: Allocate REMAINDER ($1,600,000) by relative FMV (NOT by gain):
    Total FMV of capital gain assets: $5M + $6M + $4M = $15M
    Equipment: ($5M / $15M) × $1,600K = $533,333
    Building: ($6M / $15M) × $1,600K = $640,000
    Goodwill: ($4M / $15M) × $1,600K = $426,667
    Subtotal: $1,600,000

  FINAL per asset:
    Equipment: $1,200,000 + $533,333 = $1,733,333
    Building: $800,000 + $640,000 = $1,440,000
    Goodwill: $1,600,000 + $426,667 = $2,026,667
  Total: $5,200,000 ✓

STEP 8: Final §743(b) adjustment per asset
  Asset               | 743(b) Adjustment | Recovery
  Accounts receivable | $800,000          | On collection (ordinary income offset)
  Inventory           | $800,000          | On sale (COGS offset)
  Equipment           | $1,733,333        | 7-year MACRS: ~$247,619/year
  Building            | $1,440,000        | 39-year SL: ~$36,923/year
  Goodwill            | $2,026,667        | 15-year SL: ~$135,111/year
  TOTAL               | $6,800,000        | Annual dep/amort: ~$419,653

  NOTE: All recovery deductions are buyer-specific — not shared with other partners.
  Authority: Reg. §1.743-1(j)(4)

SELLER TAX COST:
  Total gain = $8M + $1.6M (liability reduction) - seller's basis
  §751 ordinary income = seller's share of hot asset gain (AR + inventory)
  Remainder = capital gain under §741
```

### Example 4: No Step-Up (Stock Purchase, No Election)

```
FACTS:
  Buyer acquires 100% of C corp stock for $20M
  No election made
  Target assets: $15M FMV, $5M basis

REGIME: R-STOCK-NOELECT

RESULT:
  Buyer's outside basis in stock: $20M
  Target's inside asset basis: UNCHANGED at $5M
  NO step-up
  NO new depreciation/amortization from acquisition
  Seller: capital gain on stock sale ($20M - seller's stock basis)

WARNING: "No inside step-up. Consider §338(h)(10) or §336(e) if seller qualifies."
```

### Example 5: §1374 BIG Tax with Partial Built-in Gain

```
FACTS:
  S corp target, formerly C corp
  At S election date:
    Asset A (equipment): FMV $5M, basis $3M → BIG $2M
    Asset B (building): FMV $4M, basis $5M → BIL ($1M)
    Asset C (goodwill): FMV $6M, basis $0 → BIG $6M
    Asset D (inventory): FMV $2M, basis $2M → no BIG
  NUBIG at S election: $7M ($2M + $6M - $1M = $7M)

  3 years later, deemed sale under §338(h)(10):
    Asset A: FMV $7M, basis $3M → realized gain $4M
    Asset B: FMV $3M, basis $5M → realized loss ($2M)
    Asset C: FMV $10M, basis $0 → realized gain $10M
    Asset D: FMV $3M, basis $2M → realized gain $1M

REGIME: R-338H10-1 (§1374 BIG tax — Step 7)

STEP 1: Classify gains as RBIG vs post-conversion
  Asset A: RBIG = min($4M gain, $2M BIG at election) = $2M
           Post-conversion gain = $2M
  Asset B: RBIL = min($2M loss, $1M BIL at election) = ($1M)
           Post-conversion loss = ($1M)
  Asset C: RBIG = min($10M gain, $6M BIG at election) = $6M
           Post-conversion gain = $4M
  Asset D: RBIG = $0 (no BIG at election)
           Post-conversion gain = $1M
  Authority: Reg. §1.1374-4

STEP 2: Net RBIG for the year
  Total RBIG: $2M + $6M = $8M
  Total RBIL: ($1M)
  Net RBIG: $8M - $1M = $7M
  Authority: Reg. §1.1374-2(a)

STEP 3: Apply NUBIG limitation
  NUBIG = $7M (no prior year NRBIG to reduce it)
  Net RBIG ($7M) ≤ NUBIG ($7M) → limitation NOT binding
  Authority: Reg. §1.1374-2(a)(3)

STEP 4: BIG tax
  BIG tax = $7M × 21% = $1,470,000
  Authority: IRC §1374(b)(1)

STEP 5: Pass-through to shareholders (§1366 + §1366(f)(2))
  Gross deemed-sale items = $4M − $2M + $10M + $1M = $13M (pass through under §1366)
  §1374 tax of $1.47M treated as §1366(f)(2) loss allocated proportionately among
  the recognized built-in gain character buckets that generated the tax.
  Net economic effect = $13M − $1.47M = $11.53M, but engine must preserve both items separately.
  Character retained: ordinary for recapture, §1231 for trade/business property, capital for true capital assets

KEY INSIGHT: Only $7M of the $13M gain is subject to BIG tax.
  The $6M of post-conversion gain passes through with no entity-level tax.
  Built-in LOSSES offset built-in GAINS for BIG tax purposes.
```

### Example 6: Consolidated §338(h)(10) with ELA and Intercompany Gain

```
FACTS:
  Parent sells 100% of consolidated subsidiary stock for $30M
  Subsidiary liabilities: $5M
  Subsidiary aggregate asset basis: $12M
  Parent has $3M excess loss account (ELA) in subsidiary stock
  Parent has $2M deferred intercompany gain with subsidiary (Reg. §1.1502-13)

REGIME: R-338H10-1 (consolidated path), Reg. §1.1502-19, Reg. §1.1502-13

STEP 1: ADSP and AGUB
  ADSP = $30M (stock price) + $5M (liabilities) = $35M
  AGUB = $30M (purchase price) + $5M (liabilities) = $35M
  Authority: Reg. §1.338-4(b), §1.338-5(b)

STEP 2: Intercompany gain acceleration (FIRST in ordering)
  $2M deferred intercompany gain triggered immediately BEFORE
  subsidiary ceases to be a group member (deconsolidation event)
  Result: $2M recognized by the group
  Authority: Reg. §1.1502-13(d)(1)(i)(A)

STEP 3: Deemed asset sale gain
  Total gain = ADSP - aggregate basis = $35M - $12M = $23M
  Allocate per residual method to asset classes
  Authority: Reg. §1.338-6(b)

STEP 4: Investment adjustments BEFORE deemed liquidation (Reg. §1.1502-32)
  Parent's starting basis in S stock: ($3M) (negative — the ELA)
  Increase for S's deemed sale income: +$23M (Reg. §1.1502-32(b)(2)(i))
  Increase for intercompany gain: +$2M (Reg. §1.1502-32(b)(2)(i))
  Parent's adjusted basis in S stock: ($3M) + $23M + $2M = $22M
  RESULT: The ELA is ELIMINATED by the investment adjustments.
  No ELA remains to be recognized on the deemed liquidation.
  Authority: Reg. §1.1502-32(b)(2), (b)(3)

STEP 5: Deemed liquidation — ELA check
  After investment adjustments, Parent's basis = $22M (positive)
  ELA is fully eliminated → NO ELA recognition under §1.1502-19
  Parent recognizes gain/loss on deemed liquidation:
    Amount received = $30M (stock price) [or net assets value]
    Adjusted basis = $22M
    But under §338(h)(10), the stock sale is DISREGARDED — no separate
    gain is recognized on the stock sale. The deemed liquidation under
    §332/§337 is tax-free to the selling group.
  Authority: Reg. §1.1502-19(b); Reg. §1.338(h)(10)-1(d)

STEP 6: Unified loss rule check (Reg. §1.1502-36)
  ULR applies only when a member transfers a LOSS share of subsidiary stock
  (basis > value). Here, the stock is sold at a gain → ULR does NOT apply.
  Authority: Reg. §1.1502-36(a)

STEP 7: Total tax cost to consolidated group
  Deemed asset sale gain:       $23,000,000
  Intercompany gain:            $ 2,000,000
  ELA recognition:              $         0  (eliminated by investment adjustments)
  Total taxable income:         $25,000,000
  Tax (at 21%):                 $ 5,250,000

CRITICAL INSIGHT: The investment adjustment under Reg. §1.1502-32 increases
  Parent's basis in S stock by the deemed sale gain and intercompany gain
  BEFORE the deemed liquidation. This eliminates the ELA. The total group
  taxable income is $25M, NOT $28M. The ELA does NOT produce separate
  taxable income in this fact pattern.

ORDERING: Intercompany gain acceleration → Deemed asset sale → Investment
  adjustments → Deemed liquidation (ELA already eliminated)
  Authority: Reg. §1.338(h)(10)-1, §1.1502-13, §1.1502-19, §1.1502-32
```

---

## 14. Authority Index

### Primary Authorities by Rule

| Rule_ID | Code Sections | Regulations | Rulings/Admin |
|---|---|---|---|
| R-1060-1 | §1060 | Reg. §1.1060-1, §1.338-6, §1.338-7 | — |
| R-338G-1 | §338(a),(g),(d)(1),(d)(3),(h)(3) | Reg. §1.338-1 through -7, -10 | — |
| R-338H10-1 | §338(h)(10), §1366, §1367, §1374, §331 | Reg. §1.338(h)(10)-1, §1.338-4 through -7 | — |
| R-336E-1 | §336(e) | Reg. §1.336-1 through -5 | T.D. 9619 |
| R-754-Election | §754 | Reg. §1.754-1 | — |
| R-743b-Adjustment | §743(a),(b), §752, §704(c) | Reg. §1.743-1, §1.752-1 through -5, §1.704-3(a)(7) | — |
| R-755-Allocation | §755(a),(b) | Reg. §1.755-1(a)(2)-(5), (b)(1)-(4); §1.1060-1(b)(2) | T.D. 9059 |
| R-751-HotAssets | §751(a)-(d) | Reg. §1.751-1 | — |
| R-743b-Mandatory | §743(d) | Reg. §1.743-1(a),(d) | — |
| R-734b-Adjustment | §734(a)-(d) | Reg. §1.734-1, §1.755-1(c) | — |
| R-732d-Adjustment | §732(d) | Reg. §1.732-1(d) | — |
| R-743b-SubsequentTransfer | §743(b) | Reg. §1.743-1(f),(g) | — |
| R-DE-1 | §1060 | Reg. §301.7701-2, -3, §1.1060-1 | Rev. Rul. 99-5, Rev. Rul. 99-6 |
| R-CTB-1 | §331, §332, §334, §336 | Reg. §301.7701-3(g)(1) | — |
| R-332-1 | §332, §334(b)(1), §336(d) | Reg. §1.332-2, §1.334-1 | — |
| R-NONSTEPUP-1 | §351, §358, §362, §368, §721 | Reg. §1.338-3(b)(3)(iv) Ex. 1 | Rev. Rul. 59-259 |
| R-STOCK-NOELECT | §1001, §1012, §382, §383, §269 | Reg. §1.263(a)-5 | — |
| R-331-LIQ | §331, §334(a), §336(a) | Reg. §1.331-1, §1.334-1, §301.7701-3(g)(1) | — |
| R-PSHIP-NOELECT | §741, §742, §754, §732(d) | Reg. §1.754-1 | Rev. Rul. 84-53 |
| R-FREORG-1 | §368(a)(1)(F), §1374 | Reg. §1.368-2(m), §1.381(b)-1(a)(2) | Rev. Rul. 2008-18, Rev. Rul. 99-5, Rev. Rul. 99-6 |
| R-338-CONSISTENCY | §338 | Reg. §1.338-8(a)-(d) | — |
| Transaction Costs | §263(a) | Reg. §1.263(a)-5, §1.446-5 | Rev. Proc. 2011-29; INDOPCO, Inc. v. Commissioner |
| Amort/Dep | §168, §197 | Reg. §1.168(k)-2, §1.168(d)-1, §1.197-2(f),(g),(h) | IRS Pub. 946 |
| §197 Anti-Loss | §197(f)(1)(A),(B) | Reg. §1.197-2(g)(1) | — |
| §197 Anti-Churning | §197(f)(9), §267(b) (modified 20%) | Reg. §1.197-2(h)(6),(9),(12) | CCA 20181701F |
| §291 Recapture | §291(a)(1), §1245, §1250 | — | — |
| §1374 BIG Tax | §1374, §11, §382(h) | Reg. §1.1374-1 through -6 | Notice 2003-65 |
| NIIT | §1411 | Reg. §1.1411-1 through -10 | — |
| Installment | §453, §453B, §453(h) | Reg. §15a.453-1, §1.453-11, §1.338(h)(10)-1(d)(8) | IRS Pub. 537 |
| Open/Closed Transaction | §1001 | Reg. §15a.453-1(c)-(d), §1.1001-1 | — |
| §382 Limitation | §382, §383, §382(h) | Reg. §1.382-2, -3, -7 | Notice 2003-65 |
| Consolidated Return | §1502 | Reg. §1.1502-13, -19, -32, -36 | Rev. Rul. 89-98 |
| S Corp Tax Year | §1377(a)(2) | Reg. §1.338(h)(10)-1(d)(5)(iii) | — |
| QSub Treatment | §1361(b)(3)(A) | Reg. §1.1361-4(a)(1) | — |

### Key Cases

| Case | Relevance |
|---|---|
| Burnet v. Logan, 283 U.S. 404 (1931) | Open transaction doctrine for contingent consideration |
| Logan v. Commissioner, 12 B.T.A. 586 (1928) | Same |
| Bartolme v. Commissioner, 62 T.C. 821 (1974) | §743(b) allocation mechanics |
| Argo Sales Co. v. Commissioner, 105 T.C. 86 (1995) | §1374 BIG tax computation |
| Commissioner v. Danielson, 378 F.2d 771 (1967) | Purchase price allocation — parties bound by agreed allocation |
| Peco Foods Inc. v. Commissioner, T.C. Memo. 2012-18 | Purchase price allocation challenges |
| Gregory v. Helvering, 69 F.2d 809 (1934) | Step-transaction doctrine / substance over form |
| Schulz v. Commissioner, 294 F.2d 52 (1961) | Bargain purchase allocation |

---

## 15. Implementation Notes

### Developer Implementation Tasks

| ID | Task | Type | Notes |
|---|---|---|---|
| IMP-1 | Load MACRS percentage tables for year-by-year depreciation computation | Data | Source: IRS Rev. Proc. 87-57 / Pub. 946. Required for buyer amort/dep module. |
| IMP-2 | Partnership agreement allocation waterfall as structured input | Architecture | Engine must support non-pro-rata allocations (special allocations, minimum gain chargebacks, §704(c) layers). Define input schema for partnership agreement terms. |
| IMP-3 | Build Input-to-Rule matrix: cross-reference each input_name to every rule_id it affects | Developer usability | Enables input validation — if a required input is missing, the engine can identify which rules are affected. |
| IMP-4 | De-duplicate formulas: Rule Catalog (§3) should cross-reference Section 4, not repeat formulas | Structural | Section 4 is the single source of truth for computation formulas. Exception: R-755-Allocation is the canonical §755 allocation submodule referenced by Section 4.5 Step 6. All other Rule Catalog entries should contain `computation_ref:` and avoid duplicating executable arithmetic. |
| IMP-5 | Monitor proposed regulations on partnership's share of §382 limitation for corporate partners | Regulatory watch | If finalized, may require new computation module for corporate partners in loss partnerships. |
| IMP-6 | Bonus depreciation rates: parameterize by transaction_year | Architecture | Current spec assumes 100% bonus (post-OBBBA). Engine should accept year-specific rates to handle future legislative changes. Store in a dated parameters table. |
| IMP-7 | Build automated spec-lint validation suite | Engineering/QA | Implement the FULL v10.7 Specification Validation Framework as automated pre-release checks: SV-1 through SV-8, CV-1 through CV-5, PL-1 through PL-4, RG-1 through RG-5, and RV-1 through RV-2. Run against the spec markdown file. Any violation blocks production release. This prevents the class of errors where prose is corrected but executable logic or schema wiring is not updated to match. |

### Items Flagged as Time-Sensitive

| Item | Current Law (Post-OBBBA) | Risk |
|---|---|---|
| Bonus depreciation | **100% — PERMANENT** (property acquired after Jan 19, 2025) | Stable — no sunset. Could change with future legislation. |
| §168(n) QPP expensing | 100% for qualifying new construction (begin construction before Jan 1, 2029; placed in service before Jan 1, 2031) | **TEMPORARY** — construction start deadline approaching |
| §1374 recognition period | 5 years | Was 10 years pre-2014; could change |
| Corporate tax rate | 21% | Legislative risk |
| Capital gains rate | 20% (+ 3.8% NIIT) | Legislative risk |
| Individual rates | 37% top rate — **PERMANENT** (OBBBA made TCJA rates permanent) | Stable |
| §199A deduction | **PERMANENT** (OBBBA §70105) | Stable |
| §179 expensing | $2.5M limit, $4M phaseout (indexed for inflation) | Stable |
| §163(j) ATI calculation | **EBITDA-based — PERMANENT** (OBBBA §70303) | Stable |

### Rounding Policy

Unless a form-specific rule or regulation overrides this section:

1. **Full precision internally.** Maintain full computational precision (at least 10 decimal places) for ALL intermediate values. Do not round or truncate inside a formula.
2. **Display rounding.** For final output values displayed to two decimal places, truncate to two decimals unless the test case or form explicitly states another convention.
3. **Shareholder allocations.** Preserve exact proportional values in engine storage. Apply display rounding only at output time. Never round mid-computation when allocating among shareholders.
4. **Regression tests.** Regression suite expected values are stated to two decimal places using truncation (e.g., $87,672.72 = truncation of $87,672.7272...).
5. **Audit trace.** The audit_trace payload must include both the full-precision internal value and the displayed value for any item tested to cents.

### Specification Validation Framework

This framework defines machine-enforceable validation rules that MUST be applied to the
specification itself — both during authoring and before any production release. These rules
prevent the class of errors where prose descriptions are corrected but executable logic
is not updated to match, or where schema fields are referenced but never defined.

**SCHEMA VALIDATION RULES:**

| Rule ID | Rule | Example Violation |
|---|---|---|
| SV-1 | Every field in every rule's `required_facts` MUST map to a defined row in Section 2 Input Schema. | R-PSHIP-NOELECT requires `partnership_liabilities` but Section 2 only defines `liabilities_assumed`. |
| SV-2 | Every variable referenced in Section 4 pseudocode MUST trace to a defined Section 2 field OR be explicitly marked as an internally derived intermediate. | Section 4.3 uses `S_corp_taxable_income_as_C_corp` — must be in Section 2. |
| SV-3 | Every intake question `input:` field MUST exactly match a Section 2 `input_name`. | Q25 maps to `target_credit_carryforwards` but schema defines `C_corp_credit_carryforward`. |
| SV-4 | Every example object key in Section 2 MUST match the canonical field name described in the same row's text. | Example uses `rds_cost` but canonical name is `rds_cost_excl_acq_costs`. |
| SV-5 | Every `computation_ref:` pointer in Section 3 MUST resolve to an existing Section 4 subsection. | `computation_ref: "Section 4.7"` when Section 4.7 does not exist. |
| SV-6 | Every field in the audit trace payload schema MUST match a variable name used in Section 4 pseudocode. | Trace says `CL_USED` but pseudocode uses `CL_OFFSET`. |
| SV-7 | A rule's `required_facts` entries MUST be exact Section 2 `input_name` values. Descriptive placeholders, aliases, or prose references to another rule's inputs are prohibited. | `All R-743b-Adjustment required_facts (for upper tier)` instead of listing each field. |
| SV-8 | If a Section 2 field is a list-of-objects input, any nested object keys described as required in that row MUST be explicitly validated by the spec-lint suite. | `recently_disposed_stock_holders` missing `related_person_group_id` in example object. |

**COMPUTATION VALIDATION RULES:**

| Rule ID | Rule | Example Violation |
|---|---|---|
| CV-1 | Section 4 is the SOLE source of executable formulas. Exception: R-755-Allocation is the canonical §755 allocation submodule expressly incorporated by Section 4.5 Step 6 and may retain its detailed allocation mechanics in Section 3. Sections 7 and 13, and all other Rule Catalog entries in Section 3, MUST NOT contain independent arithmetic. | Section 7.2 Step 7 uses `Share × blended_rate` instead of referencing Section 4.3's character-bucket computation. |
| CV-2 | If Section 7 or 13 displays a numeric result, that result MUST be reproducible by tracing through the canonical Section 4 formula with the stated inputs. | Example 2 shows ADSP = $60M but Section 4.2 formula with the same inputs produces $61.68M. |
| CV-3 | Every formula in Section 4, and any explicit canonical exception outside Section 4 (currently only R-755-Allocation), MUST have at least one corresponding regression test, gold-standard vector, or route-validation test in Section 15 or Appendix B/C. | A canonical §755 allocation branch exists in Section 3 but no regression or gold-standard vector exercises it. |
| CV-4 | Every `if/else` branch in Section 4 pseudocode, and every branch in any explicit canonical exception outside Section 4 (currently only R-755-Allocation), MUST have at least one RT test, gold-standard vector, or stress test that exercises it. | The automatic GRE / affirmative GRE / no GRE branches exist, but only one is tested. |
| CV-5 | Every `review_required: true` computational route MUST still have schema-normalized `required_facts`, even if the ultimate computation requires practitioner review. | Tiered partnership rule uses prose placeholders instead of canonical Section 2 fields. |

**PROSE-TO-LOGIC CONSISTENCY RULES:**

| Rule ID | Rule | Example Violation |
|---|---|---|
| PL-1 | If a rule's prose description mentions a condition (e.g., "related persons," "80-percent purchaser," "within 3-year lookback"), the pseudocode MUST contain an explicit branch testing that condition. | Prose says "automatic GRE for related persons" but pseudocode only tests `is_80_pct_purchaser`. |
| PL-2 | If a `review_required_when:` list names a scenario, the routing logic MUST be capable of detecting that scenario from the defined Section 2 inputs. | `review_required_when: "tiered partnership"` but no schema field identifies tiered partnerships. |
| PL-3 | If a Section 4 formula uses a tax rate, the rate MUST be either parameterized (e.g., `tax_rate`) or explicitly stated with the current-law value AND a note about legislative risk. | Hardcoded `0.34` in a post-TCJA formula where the rate should be `0.21`. |
| PL-4 | If Section 4 describes a computation as "same as" another section, the referenced section MUST actually exist and contain the stated logic. | "Steps 4-8: SAME AS §338(h)(10)" but Section 4.3 Steps 4-8 don't exist as labeled. |

**REGRESSION GATE RULES:**

| Rule ID | Rule | Example Violation |
|---|---|---|
| RG-1 | ALL RT tests in Section 15 MUST pass before any spec version is tagged as production. | RT-9 fails but spec is released anyway. |
| RG-2 | Any new computation path added to Section 4 MUST add at least one corresponding RT test in the same version. | New §336(e) per-holder GRE logic added without RT-13/RT-14. |
| RG-3 | Any bug fix MUST add a regression test that would have caught the original error. | Mirror-image netting bug fixed but no RT-4 added. |
| RG-4 | RT tests MUST exercise boundary conditions, not just the happy path. | Only one §1374 test (RT-2) but no edge cases (RT-3/RT-4). |
| RG-5 | RT expected values MUST include both the final result AND key intermediates that confirm the correct branch was taken. | RT-13 says AGUB = $1,000 but doesn't confirm GRD_all = 950 and B.BND = 50. |

**ROUTING VALIDATION RULES:**

| Rule ID | Rule | Example Violation |
|---|---|---|
| RV-1 | Every decision-tree branch that names a `rule_id` MUST have a Rule Catalog entry with schema-normalized `required_facts` (no prose placeholders). | Decision tree routes to R-TIERED-743B but the rule uses descriptive phrases rather than Section 2 field names. |
| RV-2 | Every intake question that routes to a `rule_id` MUST provide all non-derived Section 2 fields needed by that rule, or the rule must explicitly state which items are derived internally. | Intake asks for `target_holds_partnership_interest` but the target rule still uses undefined lower-tier inputs. |

**IMPLEMENTATION NOTE:** These rules should be automated as pre-release validation checks
(spec-lint) during the build phase. Any SV, CV, PL, RG, or RV violation should block release
until resolved. See IMP-7 below.

### Items Flagged as Review Required

Any computation where `review_required: true` means the engine should produce a preliminary result but flag it for human tax professional review before reliance. These include:
- Consolidated return intercompany/ELA scenarios (improved but complex edge cases remain)
- Anti-churning determinations under §197(f)(9) (threshold validated at >20%, complex attribution chains require case-by-case analysis)
- Open vs. closed transaction determinations for contingent consideration
- §382 limitation analyses and step-up vs NOL trade-off
- Tiered partnership adjustments
- Related party status determinations (modified §318 tests)
- Mixed consideration with stock or contingent elements
- Entity classification questions (DRE vs partnership vs corp)
- §732(d) substitute basis adjustment (requires hypothetical reconstruction)
- §336(e)/§338 overlap determination (though partnership buyer case is now clear)
- F reorganization step-transaction risk assessment (Reg. §1.368-2(m) provides protection, but IRS scrutiny increasing)
- §338-8 consistency rule determinations for tiered targets
- §704(c) interaction with §743(b) in complex contributed property scenarios
- §1374 NOL/CL ordering (no definitive authority — pro rata approach recommended; flag for review)
- §336(e) on taxable distribution (double tax at both Sub and Parent level — rare but valid)
- §338(h)(10)/§1031 overlap (highly aggressive — no clear IRS guidance)
- Creeping acquisition AGUB with NRPS basis (validated formula, but complex with gain recognition elections)

### Mandatory Regression Test Suite — Release Blockers

The following tests MUST pass before any production release. Each test exercises a
specific computation path and has a single correct numeric answer.

| Test ID | Description | Input Summary | Expected Result | Authority |
|---|---|---|---|---|
| RT-1 | §338(g) ADSP algebraic formula | GUR=$75K, L=$0, B=$50.4K, t=34% | ADSP = $87,672.72 | Reg. §1.338-4(g) Ex. 1 |
| RT-2 | §1374 full computation chain | Ord RBIG $8M, Cap RBIG $5M, Cap RBIL ($2M), Carryover $1M ord, TI=$9M, NUBIG=$20M, NOL=$2M, CL=$500K | NRBIG = $6.5M; Tax = $1,365,000 | Reg. §1.1374-2(a)-(c) |
| RT-3 | §1374 netting edge case (negative ordinary) | ORDINARY_AFTER_NOL = -$1M, CAPITAL_AFTER_CL = +$500K | NRBIG = $0; Tax = $0 | Reg. §1.1374-2(b) |
| RT-4 | §1374 mirror netting (negative capital) | Ordinary $10M, Capital RBIL ($6M), TI=$4M, NOL=0, CL=0 | NRBIG = $4M; Tax = $840K | Reg. §1.1374-2(b) |
| RT-5 | Partial purchase S corp ADSP | 80% for $40M, L=$10M, B=$20M, NUBIG=$8M | GUR=$50M; ADSP=$61.68M | Reg. §1.338-4(c); §1.338(h)(10)-1 |
| RT-6 | Automatic GRE AGUB with acq costs | 10% NRPS (basis $1M), 80% for $16M, acq costs $1M, L=$0 | AGUB = $21.0M (not $21.25M) | Reg. §1.338-5(c)(1)-(3) |
| RT-7 | Rev. Rul. 99-5 partial SMLLC | 50% sale of DE: FMV $10M, basis $4M, price $5M | Split basis: partnership inside basis = $7M | Rev. Rul. 99-5 Sit. 1 |
| RT-8 | 100% stock sale, no election, S corp | Stock sale at $20M, basis $5M per shareholder | Shareholder §1001 stock gain only (NOT §1366) | §1001; §1012 |
| RT-9 | §336(e) Example 1 (no GRE by non-80% purchaser) | Facts from Reg. §1.336-4(d) Ex. 1: A buys 70 shares for $700, B buys 5 for $70, C buys 5 for $70; A holds 8 NRDS (basis $40); A does NOT make GRE; acq costs $25/$10/$10; no liabilities | AGUB = $1,051 | Reg. §1.336-4(d) Ex. 1 |
| RT-10 | §336(e) Example 2 (GRE by non-80% purchaser) | Same facts as RT-9 but A affirmatively makes GRE | AGUB = $1,091 | Reg. §1.336-4(d) Ex. 2 |
| RT-11 | Section 4.6 partial SMLLC canonical path | 40% sale of DE; FMV $30M; basis $6M; price $12M | New partnership inside basis = $15.6M (split: $12M buyer cost + $3.6M seller carryover) | Rev. Rul. 99-5 Sit. 1 |
| RT-12 | §1366(f)(2) tax-bucket test | Example 2 facts: per-shareholder gross items = $20.84M, BIG-tax loss = $0.84M | Shareholder tax computed by character bucket, not blended scalar; net basis = $20M | §1366(f)(2); Reg. §1.338(h)(10)-1(d)(5)(i) |
| RT-13 | §336(e) automatic GRE for related person to 80-pct purchaser | Target has 100 shares. A buys 82 shares for $820 (80-pct purchaser). B is related to A, buys 3 shares for $30, holds 5 NRDS (historic basis $25). No liabilities, no acq costs. | GRD_all = 850 × 95/85 = 950. B gets automatic GRE (related to 80-pct purchaser). B basis = 30 × 95/3 × 5/95 = 50. AGUB = 950 + 50 = $1,000. | Reg. §1.336-4(c)(2) |
| RT-14 | §336(e) non-80-pct GRE ineffective unless all related persons elect | Target has 100 shares. A buys 70 for $700. B buys 10 for $100, holds 6 NRDS (basis $30). C buys 8 for $80, holds 6 NRDS (basis $30). B and C related; neither is 80-pct purchaser. B makes GRE; C does not. No liabilities, no acq costs. | GRD_all = 880 × 88/88 = 880. B's GRE ineffective (C didn't elect). BND = 30 + 30 = 60. AGUB = $940. | Reg. §1.336-4(c)(3) |
| RT-15 | Tiered partnership routing test | Q2=Partnership; Q27=Yes; lower_tier_section_754_election=true | Route to R-TIERED-743B; review_required=true | Reg. §1.743-1(l) |
| RT-16 | Partnership merger routing test | Q1=merger; Q2=Partnership; Q28=Yes; Q31=assets_over | Route to R-PSHIP-MERGER-708; review_required=true | Reg. §1.708-1(c) |

**Release gate:** All 14 numeric tests (RT-1 through RT-14) and both route-only tests (RT-15, RT-16) must pass. Any failure blocks deployment.

### Audit Trace Payload — Required Engine Output

For enterprise/audit-grade deployment, every computation MUST emit a reproducible
trace payload containing at minimum:

```yaml
audit_trace:
  regime_id: R-338H10-1  # which rule was applied
  routing_path: [Step1_stock_acquisition, Step2_s_corp_target, Step3_338h10_election]
  formula_version: "v10.7"
  review_required: true
  review_required_reasons:
    - "Former C corp within §1374 recognition period"
    - "Contingent consideration present"
  key_intermediates:
    GUR: 50000000
    GUR_net: 49500000
    preliminary_gain: 39500000
    threshold: 6320000
    ADSP: 61680000
    AGUB: 60000000
    NRBIG: 8000000
    NOL_USED: 0
    CL_OFFSET: 0
    BIG_TAX: 1680000
    BIG_TAX_LOSS_1366f2: 1680000  # allocated by character
  allocation_by_class:
    # Total ADSP = $61.68M allocated. Total basis = $20M. Total gain = $41.68M.
    - {class: V_equipment, FMV: 10000000, basis: 3000000, gain: 7000000}
    - {class: V_building, FMV: 20000000, basis: 7000000, gain: 13000000}
    - {class: VI_intangibles, FMV: 10000000, basis: 5000000, gain: 5000000}
    - {class: VII_goodwill, FMV: 21680000, basis: 5000000, gain: 16680000}
    # Check: 7 + 13 + 5 + 16.68 = 41.68M ✓
  character_buckets:
    # Ordinary: §1245 recapture on equipment ($2M) + §291 on building ($0.3M)
    #   + §1245 on Class VI ($3M amort) + §1245 on Class VII ($2M amort) = $7.3M
    # Unrecaptured §1250: building SL dep ($1.5M) less §291 ($0.3M) = $1.2M
    # §1231: all remaining trade/business property gain = $33.18M
    ordinary: 7300000
    unrecaptured_1250: 1200000
    section_1231: 33180000
    capital: 0
    # Check: 7.3 + 1.2 + 33.18 = 41.68M ✓
  shareholder_items:
    - {name: A, pct: 50, gross_income: 20840000, BIG_tax_loss: 840000, basis_adj: 20000000, liq_gain: 0}
    - {name: B, pct: 50, gross_income: 20840000, BIG_tax_loss: 840000, basis_adj: 20000000, liq_gain: 0}
  authorities_applied:
    - "§338(h)(10); Reg. §1.338(h)(10)-1"
    - "§1374; Reg. §1.1374-1 through -6"
    - "§1060; Reg. §1.338-6"
  warnings:
    - "§291 may apply — within 3-year lookback under §1363(b)(4)"
```

This trace enables tax reviewers to verify every intermediate step and
allows engineering to reproduce results deterministically.

---

## Appendix A: Election Deadlines Reference

| Election | Who Elects | Deadline | Form | Revocable? | Late Relief |
|---|---|---|---|---|---|
| §338(g) | Purchasing corporation (unilateral) | 15th day of 9th month after month of acquisition date | Form 8023 | No | Reg. §301.9100-3 (PLR required) |
| §338(h)(10) | Purchasing corp + seller (joint) | 15th day of 9th month after month of acquisition date | Form 8023 | No | Reg. §301.9100-3 (PLR required) |
| §336(e) | Seller + target (written agreement) | Due date (with extensions) of seller's return for year of disposition | Written statement per Reg. §1.336-2(h)(5) | No | Reg. §301.9100-3 (PLR required) |
| §754 | Partnership | Due date (with extensions) of partnership return for year of transfer | Written statement with return | Only with IRS consent | Automatic 12-month extension under Reg. §301.9100-2(a)(2)(vi); otherwise PLR |
| CTB (Form 8832) | Eligible entity | Effective date ± 75 days before / 12 months after filing | Form 8832 | 60-month re-election lock | Rev. Proc. 2009-41 (automatic if within 3 years 75 days); otherwise PLR |
| §197(f)(9)(B) gain recognition | Transferor (seller) | Due date (with extensions) of seller's return for year of disposition | Written statement per Reg. §1.197-2(h)(9)(viii) | Only with IRS consent | Reg. §301.9100-3 (PLR required) |
| §1045 QSBS rollover | Selling taxpayer (non-corporate) | Due date (with extensions) of return for year of sale | Statement with Schedule D | No | Reg. §301.9100-3 (PLR required) |

**WARNING:** Missing the §338 election deadline is a deal-breaker — the election is invalid and the transaction remains a stock sale with NO step-up. Rev. Proc. 2013-30 does NOT apply to §338/§336(e)/§754/§197(f)(9)(B)/§1045 elections.

---

## Appendix B: Test Vectors (Summary)

All test cases use post-OBBBA law (100% bonus dep, §199A permanent, 21% corporate rate, 37%/23.8% individual rates).

### B.1 Standard Test Cases

| # | Description | Key Inputs | Key Output | Validated? |
|---|---|---|---|---|
| 1 | Direct asset acquisition — standard | $50M purchase, Classes I-VII | Year-1 dep/amort: $16.87M (equip 100% bonus + §197 SL) | ✓ |
| 2 | Direct asset acquisition — bargain | $15M for $20M FMV assets | Class V pro rata: Equip $5.33M, Bldg $4.67M; Class VII = $0 | ✓ |
| 3 | §338(h)(10) S corp — no BIG | $30M stock, 2 equal shareholders, $5M basis each | ADSP $35M; per-seller: $6M ordinary + $4M net capital; tax $3.17M each | ✓ |
| 4 | §338(h)(10) S corp — with BIG | Same + 3-yr former C corp, $12M NUBIG | BIG tax $2.52M (corp level); total transaction tax $8.53M | ✓ |
| 5 | Consolidated §338(h)(10) — ELA | $30M stock, $3M ELA, $2M intercompany gain | ELA eliminated; total group income = **$25M** (NOT $33M); tax $5.25M | ✓ (corrected) |
| 6 | §743(b) partnership — pro rata | 25% interest for $10M, $10M liabilities | §743(b) = **$5M** (NOT $2.5M — see note below); §755 proportional allocation | ✓ (corrected) |

**Test Case 6 — Computational Note:** The §743(b) adjustment is $5M, not $2.5M.
A common error is computing inside basis share as (25% × $30M assets) + (25% × $10M liabilities) = $10M, yielding $12.5M − $10M = $2.5M. This DOUBLE-COUNTS liabilities.
The correct computation under Reg. §1.743-1(d):
- PTC = Cash buyer would receive on hypothetical liquidation ($10M) minus gain allocated ($5M) = $5M
- Inside basis share = PTC ($5M) + share of liabilities ($2.5M) = $7.5M
- Alternatively: 25% × $30M total asset basis = $7.5M (same result — liabilities are NOT added to this)
- Outside basis = $10M cash + $2.5M liabilities = $12.5M
- §743(b) = $12.5M − $7.5M = $5M = buyer's share of total unrealized appreciation (25% × $20M)
| 7 | §743(b) — with §704(c) property | 25% interest, contributed property with $3M BIG | §704(c) layer parallel; complex interaction on subsequent sale | ✓ |
| 8 | §336(e) — non-corporate buyer | Individual buys S corp for $20M; $6M asset basis, $3M liabilities | ADADP $23M; gain $17M; seller capital loss ($1M) on liquidation | ✓ |
| 9 | No step-up — plain stock sale | $25M stock purchase, no election | Inside basis unchanged; seller capital gain $20M; tax $4.76M | ✓ |
| 10 | F reorg — partial sale/rollover | 80% sold for $40M, 20% rolled | Gain on cash portion $32M; rollover tax-deferred; buyer basis $40M | ✓ |

### B.2 Additional Test Cases

| # | Description | Key Output |
|---|---|---|
| 11 | §338(h)(10) with earnout | Initial ADSP excludes earnout; Year 3 redetermination adds $5M to Class VII goodwill; amortized over remaining 12 years |
| 12 | R-331-LIQ: CTB by partnership buyer | Target §336(a) tax $2.1M reduces distributions; buyer §331 loss = **($12.1M)** (NOT ($7M)); buyer FMV basis $18M |
| 13 | §1374 BIG tax — taxable income limit binds | NRBIG = $6M (least of $10M, $6M, $15M); BIG tax $1.26M; $4M carryover ($2.8M ordinary, $1.2M capital) |
| 14 | C corp §291 recapture | $5M gain on building; §1250 recapture $0; §291 = 20% × $3M = $600K ordinary; remaining $4.4M §1231 gain |

### B.3 Gold-Standard Regulatory Examples

| Reg. Section | Example | Key Result |
|---|---|---|
| §1.338-4(g) Ex. 1 | ADSP with tax gross-up | ADSP = $87,672.72 (algebraic formula; GUR $75,000, basis $50,400, rate 34%) |
| §1.338-5(e) Ex. 1 | AGUB computation | AGUB = $3,000 ($2,500 stock + $500 liabilities) |
| §1.338(h)(10)-1(e) Ex. 1 | S corp deemed sale | $50 gain on sale, $25 loss on liquidation, net $25 gain to shareholder |
| §1.755-1(b)(4) Ex. 1 | §755 increase allocation | $6,667 allocated proportionally: $4,762 and $1,905 by relative appreciation |
| §1.755-1(b)(4) Ex. 2 | §755 decrease allocation | ($3,000) allocated proportionally: ($1,125) and ($1,875) by relative depreciation |
| §1.1374-2(e) Ex. 1 | BIG tax three-part limitation | NRBIG = $9,600; carryover = $10,400 ($7,800 ordinary, $2,600 capital) |
| §1.1060-1(e) Ex. 1 | §1060 residual method | $12M allocated: Class III $2M, Class V $8M, Class VI $0.8M, Class VII $1.2M residual |
| §1.743-1(e) Ex. 1 | §743(b) adjustment | Outside basis $25,333; inside share $18,333; adjustment = $7,000 |
| §1.336-3(g) Ex. 1 | §336(e) ADADP | ADADP = $9,000 ($8,000 stock + $1,000 liabilities) |

**Gold-Standard Vectors for New Section 4 Subsections:**

| ID | Test | Module | Confirms |
|---|---|---|---|
| GV-10 | §751 hot asset recharacterization | Section 4.5A | Seller ordinary / capital split on partnership interest sale |
| GV-11 | Mandatory §743(d) adjustment threshold | Section 4.5B | No §754 election + substantial built-in loss triggers mandatory adjustment |
| GV-12 | §734(b) increase case | Section 4.5C | Gain-recognition distribution with §754 — confirms increase amount and §755 allocation |
| GV-13 | §734(b) decrease case | Section 4.5C | Loss / excess-basis distribution — confirms decrease amount and zero-floor handling |
| GV-14 | §732(d) substitute-basis case | Section 4.5D | Transfer partner receives distribution within 2 years — confirms hypothetical §743(b) |
| GV-15 | Subsequent transfer A→B→C | Section 4.5E | Fresh §743(b) computation for new transferee |
| GV-16 | Plain stock sale / no election | Section 4.7 | Outside basis only, no inside step-up |
| GV-17 | §331 liquidation double tax | Section 4.8 | Target §336 + buyer §331 + FMV basis under §334(a) |
| GV-18 | Partnership purchase / no §754 | Section 4.9 | Outside basis only, no inside step-up, mandatory-override check |
| GV-19 | CTB corp→DRE, non-corporate buyer | Section 4.10 | Deemed liquidation, FMV basis result |

---

## Appendix C: Edge Case Stress Tests

These scenarios would break a naive computation engine. The engine should either handle them deterministically or flag for human review.

| # | Scenario | Why Tricky | Correct Treatment | Flag? |
|---|---|---|---|---|
| 1 | §338(h)(10) deemed sale at a LOSS | Engine built for gains | Loss allocated through §1060 waterfall; shareholder loss recognition subject to basis/at-risk/§267 limitations | Yes |
| 2 | §743(b) NEGATIVE adjustment (step-down) | Inverse allocation rules | Allocate to DEPRECIATED assets first by relative depreciation; remainder by adjusted basis | No |
| 3 | Partnership with 100% hot assets | §741 capital gain completely overridden | Entire gain is ordinary under §751(a) | No |
| 4 | §338(g) buyer-only election | Different tax burden than §338(h)(10) | Seller: stock sale (capital gain). Buyer's group: deemed asset sale tax. New target: NO inherited attributes | No |
| 5 | §336(e) on a distribution (failed spin) | Two layers of tax | Sub recognizes deemed sale gain + parent recognizes gain on stock distribution | Yes |
| 6 | §338(h)(10) on S corp with C corp sub | Top-down cascading | Parent deemed sale considered to precede subsidiary's per Reg. §1.338(h)(10)-1(d)(3)(ii). Sub's assets included in parent's deemed sale if QSub; separate election if C corp sub. | Yes |
| 7 | Assumed contingent liabilities | Not included at closing | Ignored in initial allocation; AGUB redetermined when fixed/paid; almost always goes to Class VII | No |
| 8 | Negative capital account + nonrecourse debt | Counterintuitive amount realized | Amount realized = cash + debt relief; basis = negative capital + liabilities. Both are large. | Yes |
| 9 | §338(h)(10) with NRA shareholder | ECI determination | Deemed asset sale gain = ECI to NRA; §1446(f) withholding may apply | Yes |
| 10 | Creeping acquisition (multi-step) | 12-month period identification | QSP occurs when 80% threshold crossed; acquisition date = date of crossing, not first purchase | No |

---

## Appendix D: State Tax Conformity Matrix

| State | §338(h)(10) | §336(e) | Bonus Dep (100%) | §199A | §1060 Allocation |
|---|---|---|---|---|---|
| New York | Conforms (may need NY election) | Conforms | **Does not conform** | Does not conform | Conforms |
| California | Conforms (separate state election for S corps) | Conforms | **Does not conform** | Does not conform | Conforms |
| Texas | N/A (no income tax) | N/A | N/A | N/A | N/A |
| Illinois | Conforms (rolling conformity) | Conforms | Conforms | Does not conform | Conforms |
| Florida | Conforms | Conforms | Conforms (corp tax) | N/A (no personal income tax) | Conforms |
| **Pennsylvania** | **Does not conform** | **Does not conform** | **Does not conform** | Does not conform | Conforms |
| New Jersey | Conforms (separate state election) | Conforms | **Does not conform** | Does not conform | Conforms |
| Massachusetts | Conforms | Conforms | **Does not conform** | Does not conform | Conforms |
| Ohio | N/A (CAT, not income tax) | N/A | N/A | Does not conform | N/A |
| Connecticut | Conforms | Conforms | **Does not conform** | Partial | Conforms |

**CRITICAL:** Pennsylvania does not recognize §338(h)(10) or §336(e) elections — the transaction is treated as a stock sale for PA purposes. NY, CA, NJ, MA, CT all decouple from federal bonus depreciation. These non-conformities can materially change the total tax cost of a deal.

---

*End of Unified Rules Specification — v10.7 Production*
*Scope: U.S. federal income tax M&A transactions. Current law as of April 2026 (post-OBBBA).*
*Rule catalog: 23 rule_ids + 8 supplementary rules (Section 10.6)*
*Computation modules: 7 regimes with ordered steps*
*Worked examples: 6 deal archetypes + 14 test vectors + 9 regulatory gold-standard vectors*
*Edge cases: 45 core + 10 stress tests = 55 total*
*Intake questions: 31*
*Appendices: Election deadlines (A), test vectors (B), edge cases (C), state conformity matrix (D)*
