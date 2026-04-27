# Package 14 Section 743(b) Technical Reference

**Version:** v0.6.1  
**Date:** 2026-04-23  
**Status:** Technical base locked for Package 14 implementation and final integration review  
**Build:** Package 14 / Stage 1 prerequisite  
**Scope:** Purchased partnership-interest transfers that can produce a section 743(b) adjustment

## Version history

- **v0.6.1** — final documentation consistency pass before Opus handoff. No technical-rule changes; updates stale internal version references, clarifies that the document is the locked technical base for implementation and final integration review, and aligns the drafting note with the package’s close-out status.

- **v0.6** — closes the final BlueJ clarification loop; confirms no further research prompts are needed before implementation; locks the §752 exactness gate, mixed-character split scope, remedial lesser-of recovery rule, securities-partnership hard stop, and contingent-consideration Stage 1 policy.

- **v0.1 (2026-04-18):** Initial working draft based on the locked repo, spec v10.7 Section 4.5, the current engine architecture, Matt's pre-BlueJ feedback, and provisional assumptions pending regulatory confirmation.
- **v0.2 (2026-04-21):** Post-BlueJ and public-source verification draft. This version closed the key technical gaps before coding.
  - Confirms that both outside basis and inside-basis share use the **transferee's post-transfer section 752 liability share**.
  - Confirms that **previously taxed capital** under Reg. section 1.743-1(d) — not a stated scalar — governs the inside-basis-share computation.
  - Corrects section 755 purchased-transfer mechanics: the relevant within-class rules are the **direct item-level formulas in Reg. section 1.755-1(b)(3)**, not the substituted-basis two-step appreciation/depreciation-first method of Reg. section 1.755-1(b)(5).
  - Narrows the mandatory mixed-character split rule to components that are treated as **unrealized receivables under section 751(c)** and the regulations thereunder.
  - Confirms that **mere unrecaptured section 1250 gain is not an ordinary-income split trigger**.
  - Confirms the section 197 anti-churning general rule for an unrelated transferor, while preserving the partner-level **direct user / anti-churning partner override**.
  - Fixes the contingent-consideration section to state explicitly that there is **no direct partnership-specific authority** in section 742 / section 743 / Reg. section 1.743-1 / Reg. section 1.755-1, and locks the Stage 1 policy as a conservative operational choice.
  - Adds an explicit review-required rule for securities partnerships, aggregate reverse section 704(c), and tiered multiple-layer section 704(c) fact patterns that are not modeled in Stage 1.
- **v0.3 (2026-04-21):** Final pre-development lock after the last BlueJ clarification round.
  - Confirms the mixed-character split rule **asset by asset**: section 1245 recapture, actual section 1250 ordinary recapture, and flush-language section 197 ordinary components split; **mere unrecaptured section 1250 gain does not split**.
  - Refines the remedial-method cost-recovery rule to an **asset-by-asset, layer-by-layer, lesser-of calculation** where exact layer data are available.
  - Clarifies that reverse section 704(c) or multiple-layer cases are exact only if the relevant layer data are actually available and modelable; otherwise **review required**.
  - Converts the securities-partnership / aggregate reverse section 704(c) boundary from a general caution into a **locked Stage 1 hard stop to review required**.
- **v0.4 (2026-04-21):** Approved simplification-path and gating-field update.
  - Converts selected prior review-required boundaries into **approved simplified computation paths** where the facts are sufficiently narrow and the calculation remains audit-defensible.
  - Adds the **simple nonrecourse liability path** when partnership minimum gain, forward/reverse section 704(c), and special allocations are provably absent and the nonrecourse liability reduces to the excess-liability-by-profits tier.
  - Adds a **single forward section 704(c) exact path** for simple, fully specified layer data while preserving review-required treatment for reverse layers, multi-layer ambiguity, or unmodeled aggregation conventions.
  - Refines the contingent-consideration section into a **tiered Stage 1 policy**: fixed deferred amounts and capped earnouts with supportable supplied FMV/PV may compute; unsupported contingent amounts remain provisional / review required.
  - Adds a **bonus-depreciation operational path**: exact treatment when related-party / PTP facts are affirmatively resolved, and an explicit assumption-backed calculation path only where the implementation later chooses to permit non-exact planning outputs with warning language.
  - Adds **recommended future TaxInput gating fields** and a short list of fields to avoid adding, so later schema changes improve exactness rather than creating false precision.
- **v0.5 (2026-04-21):** Final technical lock after the last BlueJ clarification round and public-source verification.
  - Confirms section 752 gating around the **transferee's post-transfer liability share** for both outside basis and inside-basis share, and makes explicit that unresolved minimum-gain, section 704(c), recourse-guarantee, overlapping-obligation, related-person, or anti-abuse facts remain **review required**.
  - Locks the mixed-character split rule to **section 751(c)-type ordinary components**: section 1245 recapture, actual section 1250 ordinary recapture, and flush-language section 197 ordinary components split; mere unrecaptured section 1250 gain does **not**.
  - Refines the remedial-method cost-recovery rule to an **asset-by-asset, layer-by-layer lesser-of calculation** and confirms that multi-layer or reverse-layer cases are exact only if the relevant layer data are actually modeled.
  - Converts the securities-partnership / aggregate reverse section 704(c) boundary into a **locked Stage 1 review-required hard stop** when those aggregation conventions are not modeled.
  - Reaffirms contingent consideration as a **policy-based Stage 1 rule** rather than a direct partnership-specific authority, and distinguishes seller timing authorities from buyer-basis computation.

---

## 1. Scope and authority

### 1.1 What this document covers

This document is a self-contained technical reference for computing a **buyer-specific inside-basis adjustment under IRC section 743(b)** when a partnership interest is transferred and either:

- a section 754 election is in effect, or
- a mandatory section 743(d) basis adjustment applies.

It covers the core computational chain needed for Package 14 Stage 1:

1. transferee outside basis under section 742 / section 752 / capitalization rules;
2. transferee share of inside basis under Reg. section 1.743-1(d) using **previously taxed capital**;
3. signed section 743(b) adjustment;
4. valuation and class assignment under Reg. section 1.755-1(a);
5. between-class allocation under Reg. section 1.755-1(b)(2) for a **purchased transfer**;
6. within-class allocation under Reg. section 1.755-1(b)(3) for a **purchased transfer**;
7. buyer future character consequences, including section 724 overlays;
8. cost recovery and amortization consequences under Reg. section 1.743-1(j)(4), section 168(k), and section 197;
9. conservative treatment of contingent consideration;
10. exact-vs-review-required boundaries.

### 1.2 What this document does not cover

This document does not attempt to implement or resolve:

- tiered partnership computation under `R-TIERED-743B`;
- partnership merger computation under `R-PSHIP-MERGER-708`;
- section 736 liquidating-distribution rules;
- foreign / cross-border partnership-interest-sale consequences;
- state or local tax;
- valuation methodology beyond the regulatory assignment rules;
- output-layer rendering logic; or
- any governance decision about whether this content later moves into the production spec.

### 1.3 Authority hierarchy

If there is any conflict, the order of authority is:

1. Code and regulations;
2. Matt's tax-policy call;
3. coordinated production-spec changes;
4. this technical reference.

### 1.4 Primary authorities synthesized here

This document synthesizes the following authorities:

- **IRC sections 741, 742, 743(b), 743(d), 751, 752, 755, 724, 1245, 1250, 1231, 168, 197**
- **Reg. sections 1.742-1, 1.743-1, 1.751-1, 1.752-1 through -4, 1.755-1, 1.704-3(d), 1.168(k)-2, 1.197-2**
- **TD 9059** (section 755 / section 1060 coordination and section 197 valuation rules)
- **TD 9874** (bonus depreciation and section 743(b) recovery interaction)
- **TD 10014** (recourse partnership liabilities and related-person rules, effective December 2, 2024)
- **Rev. Proc. 2007-59** and **Notice 2009-70** (aggregate reverse section 704(c), securities partnerships, multiple layers)

### 1.5 Key framing decisions carried forward into v0.6.1

- This reference is for a **purchased transfer** under section 741 / section 742 / section 743(b), not for substituted-basis transfers.
- The operative section 755 rules are therefore **Reg. section 1.755-1(b)(2) and (b)(3)**, not Reg. section 1.755-1(b)(5).
- If the facts require section 755 aggregation or section 704(c) conventions the Stage 1 engine does not model, the result is **review required**, not a guessed approximation.
- The mixed-character split rule is limited to **section 751(c)-type ordinary components**. A rate distinction alone — for example unrecaptured section 1250 gain — is **not** a split trigger.
- Contingent consideration is governed in Stage 1 by a **conservative operational policy**, not by a purported partnership-specific regulation that does not exist.
- A small set of **approved simplification paths** may be used where the governing regulations permit an exact or tightly bounded result from limited facts; all other approximations remain out of bounds.
- The exact-result baseline and the provisional / warning-backed calculation baseline are distinct. The engine must never silently blur them.
- Future schema additions should favor **gating clarity** (for example, waterfall type, liability-allocation method, section 704(c) presence) rather than adding broad override fields that mask missing facts.

---

## 2. Inputs required

### 2.1 Current input categories the calculation can use today

The existing model already supports most of the data needed for a simple purchased-transfer calculation, including:

- purchase price / fixed consideration;
- buyer transaction costs;
- aggregate liabilities and liability-type fields;
- asset-level FMV and tax basis;
- depreciation taken;
- asset descriptions / MACRS class data;
- section 754 election status;
- section 704(c) flags and some lower-tier / related-party flags.

The current schema is therefore sufficient for a meaningful Stage 1 purchased-transfer module, but not for every fact pattern that the regulations can theoretically reach. The recommended additions in sections 2.5 and 2.6 below are intended to reduce unnecessary review-required results without creating false precision.

### 2.2 Inputs required for an exact result

An **exact, audit-defensible** section 743(b) result requires the following, depending on the fact pattern:

#### 2.2.1 Always required

- purchase price or other fixed consideration paid for the transferred partnership interest;
- capitalized acquisition costs;
- exact **post-transfer** transferee share of partnership liabilities under section 752;
- asset-level FMV and adjusted tax basis for all partnership assets;
- whether the partnership assets constitute a trade or business for Reg. section 1.755-1(a)(2).

#### 2.2.2 Required whenever the fact pattern is not strictly pro rata

- liquidation waterfall rights sufficient to determine the cash the transferee would receive in the hypothetical immediate liquidation required by Reg. section 1.743-1(d);
- exact hypothetical tax allocations of gain and loss to the transferee from the deemed fully taxable FMV sale;
- any special-allocation or targeted-allocation conventions that affect those hypothetical tax allocations.

#### 2.2.3 Required whenever section 704(c) is present

- exact forward section 704(c) layer data;
- exact reverse section 704(c) layer data if book-ups / book-downs exist;
- identification of the allocation method in use (traditional, curative, remedial, or securities-partnership aggregate method where relevant);
- enough detail to determine the transferee's share of the gain or loss that would be allocated in the hypothetical FMV sale.

#### 2.2.4 Required whenever section 752 is not purely simple and pro rata

- recourse-vs-nonrecourse split;
- guarantee / indemnity / deficit restoration data;
- overlapping economic-risk-of-loss facts for recourse liabilities;
- related-person status where recourse liability allocation may depend on it;
- enough facts to apply any anti-abuse / guarantee-disregard rule if potentially relevant;
- minimum-gain and nonrecourse allocation data where nonrecourse liabilities are not simply excess liabilities allocated by profits.

### 2.3 Exact-vs-review-required matrix

| Fact pattern | Exact result possible? | Conditions |
|---|---|---|
| Strictly pro rata, no liabilities, no section 704(c), fixed cash price | Yes | Asset FMV/basis and ownership share known |
| Same, with simple nonrecourse liabilities that reduce entirely to the excess-liability-by-profits tier | Yes | Post-transfer liability share known or exactly derivable; no minimum gain; no forward/reverse section 704(c); no special allocations |
| Same, with complex recourse or nonrecourse liabilities | Yes, but only if fully specified | Exact section 752 inputs and post-transfer allocations known |
| Single forward section 704(c) layer | Yes, but only if fully specified | Layer amount, method, and remaining BIG known |
| Remedial method on a single modeled layer | Yes, but only if fully specified | Remaining BIG and remedial mechanics known |
| Reverse section 704(c) from book-up | Yes, but only if fully specified | Reverse layers and allocation method known |
| Multiple forward / reverse section 704(c) layers | Yes, but only if fully specified and modeled | Layer data must be complete and the chosen convention must be modeled |
| Non-pro-rata liquidation waterfall | Yes, but only if fully specified and modelable | Waterfall terms must be explicit |
| Fixed deferred consideration with stated amount | Yes | Amount and timing are stated and the amount is part of the purchase economics |
| Capped earnout with supportable supplied FMV / PV | Yes, but only for the supplied supported amount | Valuation support must be affirmatively supplied |
| Unsupported contingent consideration | No exact result in Stage 1 | Fixed leg only; provisional / review required |
| Securities partnership / aggregate reverse section 704(c) | Only if that regime is modeled | Otherwise review required |
| Tiered or multi-layer section 704(c) beyond modeled scope | No in Stage 1 | Review required |

### 2.4 Operational rule for Stage 1

Stage 1 recognizes three calculation states:

1. **Exact result** — the available facts support the actual regulatory formulas without approximation.
2. **Provisional but calculation-allowed result** — a specifically approved simplification path is used, with explicit warning language and no claim of exactness.
3. **Review required** — the available facts do not support either an exact result or an approved simplification path.

Stage 1 must never silently approximate. If any of the required non-pro-rata, section 704(c), or section 752 data are missing, ambiguous, or only approximated outside an approved simplification path, the result must be marked **review required**.

### 2.5 Approved simplification paths

The following simplification paths are approved for Stage 1 because they either preserve exactness in genuinely simple cases or provide a tightly bounded provisional result:

1. **Simple nonrecourse liability path**  
   If there is no partnership minimum gain, no forward or reverse section 704(c) layer, no special allocation, and a single nonrecourse liability pool, the section 752 result may collapse to the excess-liability-by-profits tier. In that narrow case, the profits allocation can be used without review.

2. **Single forward section 704(c) path**  
   If there is exactly one forward section 704(c) layer, no reverse layer, and the layer amount, method, and remaining BIG are fully specified, the section 743(b) calculation may proceed exactly on that layer.

3. **Structured contingent-consideration path**  
   Fixed deferred amounts and capped earnouts with a supportable supplied FMV / PV may be included in the initial outside-basis computation. Unsupported contingent rights remain fixed-leg-only and provisional / review required.

4. **Straight-line real-property no-split path**  
   Where there is no actual ordinary-income recapture component, mere unrecaptured section 1250 gain does not force a section 755 split. The asset remains entirely in the capital / section 1231 class.

5. **Bonus-depreciation assumption path (optional implementation decision)**  
   If the later implementation chooses to allow a non-exact planning-style assumption path, bonus may be computed with an explicit warning when the property is otherwise bonus-eligible and no disqualifying related-party or PTP fact is affirmatively indicated. This is not part of the exact-result baseline.

### 2.6 Recommended future TaxInput additions

The following fields are recommended because they improve gating clarity and reduce unnecessary review-required outcomes:

| Field | Suggested type | Purpose |
|---|---|---|
| `liability_allocation_method` | enum (`PRO_RATA`, `FULL_752_ANALYSIS`, `UNKNOWN`) | Distinguishes simple exact section 752 cases from those needing full liability modeling |
| `has_704c_layers` | bool | Fast gate for forward section 704(c) complexity |
| `has_reverse_704c_layers` | bool | Fast gate for reverse section 704(c) / book-up complexity |
| `liquidation_waterfall_type` | enum (`PRO_RATA`, `NON_PRO_RATA`, `UNKNOWN`) | Distinguishes simple PTC cases from modeled waterfall cases |
| `contingent_consideration_profile` | enum (`NONE`, `FIXED_DEFERRED`, `CAPPED_EARNOUT`, `UNCAPPED_EARNOUT`) | Drives contingent-consideration policy cleanly |
| `contingent_fmv_provided` | bool | Separates supported FMV/PV cases from unsupported contingent rights |
| `is_publicly_traded_partnership` | bool | Required for the section 168(k) / remedial-method interaction |
| `related_party_transfer` | bool | Required for bonus-depreciation and section 197 anti-churning gating |
| `has_minimum_gain` | bool (optional) | Improves section 752 nonrecourse gating |
| `recapture_breakdown_provided` | bool (optional) | Distinguishes assets that can be split exactly from those needing review |

### 2.7 Fields to avoid adding

The following fields should not be added because they create false precision or bypass the governing formulas:

- `partnership_inside_basis_share` as a scalar override for Reg. section 1.743-1(d);
- any generic `pro_rata_shortcut` or `exact_result_override` flag;
- any `open_transaction_elected` flag that purports to decide contingent-consideration law by user preference;
- any undifferentiated `mixed_character_asset` flag that does not quantify the actual section 751(c)-type ordinary component.

---

## 3. Algorithm - step by step

## 3.1 Compute transferee's section 742 outside basis

### Rule

The transferee's outside basis equals:

```text
amount paid for the partnership interest
+ transferee's post-transfer share of partnership liabilities under section 752
+ capitalized acquisition costs
```

### Key points

- The relevant liability amount is the **transferee's post-transfer share**, not the transferor's prior share.
- Capitalized acquisition costs are included in outside basis.
- For Stage 1, contingent consideration is handled under section 3.10 below; it is not silently forced into the initial outside-basis amount absent a supportable value.

### Section 752 liability component

#### Recourse liabilities

Use the transferee's post-transfer share of recourse liabilities determined under Reg. section 1.752-2, including guarantees, indemnities, deficit restoration obligations, and other obligations that create economic risk of loss. If the guarantee / indemnity structure, related-person consequences under TD 10014, or overlapping-obligation analysis cannot be determined exactly, return **review required**.

#### Nonrecourse liabilities

Use the transferee's post-transfer share under Reg. section 1.752-3(a):

1. share of partnership minimum gain;
2. share of hypothetical section 704(c) / reverse-section-704(c) gain if the partnership sold all property subject to the liability in full satisfaction of the liability and for no other consideration;
3. share of excess nonrecourse liabilities.

Approved simple path: if there is no partnership minimum gain, no forward or reverse section 704(c), no revaluation layer, no special allocation, and a single nonrecourse liability pool, the transferee's nonrecourse share may reduce entirely to the excess-liability-by-profits tier. In that narrow case, the profits allocation can be treated as exact.

Otherwise, exact calculation requires the actual section 752 inputs and the calculation must not guess its way past the minimum-gain or section 704(c) tiers.

### Citations

- IRC sections 742, 752
- Reg. sections 1.743-1(c), 1.752-1, 1.752-2, 1.752-3

---

## 3.2 Compute transferee's share of inside basis under Reg. section 1.743-1(d)

### Rule

The transferee's share of inside basis equals:

```text
previously taxed capital
+ transferee's post-transfer share of partnership liabilities under section 752
```

### Previously taxed capital formula

Under Reg. section 1.743-1(d), previously taxed capital is determined by assuming, immediately after the transfer, that:

1. the partnership sells all assets in a fully taxable transaction for cash equal to FMV;
2. the partnership satisfies all liabilities; and
3. the partnership liquidates.

The formula is:

```text
PTC = cash the transferee would receive on the hypothetical liquidation
    + tax loss allocated to the transferee in the hypothetical FMV sale
    - tax gain allocated to the transferee in the hypothetical FMV sale
```

### Implications

- This is **not** a simple pro rata share of aggregate inside basis unless the facts are genuinely pro rata.
- If forward section 704(c), reverse section 704(c), remedial allocations, or targeted / waterfall allocations exist, the inside-basis-share calculation must follow those actual hypothetical allocations.
- If the required allocation inputs are missing, the result is **review required**.

### Citations

- Reg. section 1.743-1(d)

---

## 3.3 Compute the signed section 743(b) adjustment amount

### Rule

```text
section 743(b) adjustment = outside basis - inside basis share
```

- positive result = step-up;
- negative result = step-down.

### Citation

- IRC section 743(b)
- Reg. section 1.743-1(b)

---

## 3.4 Value assets under Reg. section 1.755-1(a)

### Step 3.4.1 Value non-section 197 assets

Determine FMV of non-section 197 assets under the general facts-and-circumstances valuation rules of Reg. section 1.755-1(a), including the section 7701(g) floor where applicable.

### Step 3.4.2 Determine partnership gross value

For a purchased transfer, partnership gross value is the amount that, if assigned to all partnership assets, would produce a liquidating distribution to the transferee equal to the transferee's basis in the partnership interest immediately after the transfer, reduced by the portion of that basis attributable to partnership liabilities.

### Step 3.4.3 If assets constitute a trade or business, use the residual method for section 197 intangibles

If the partnership assets constitute a trade or business described in Reg. section 1.1060-1(b)(2):

1. determine the value of all non-section 197 assets first;
2. compare that total to partnership gross value;
3. residual value, if any, is assigned to section 197 intangibles;
4. assign that residual value first to section 197 intangibles other than goodwill / going concern value, following the ordering rules in Reg. section 1.755-1(a)(5);
5. any remainder goes to goodwill / going concern value.

### Flush-language section 751(c) section 197 intangibles

Where a section 197 intangible has potential ordinary income under the flush language of section 751(c), the ordinary component is treated as a separate ordinary-income-property asset for section 755 class assignment.

### Citations

- Reg. sections 1.755-1(a)(2) through (a)(5)
- Reg. section 1.1060-1

---

## 3.5 Classify assets into the two section 755 classes

### The two classes

Reg. section 1.755-1(a)(1) divides partnership property into:

1. **capital gain property**: capital assets and section 1231(b) property;
2. **ordinary income property**: any other partnership property.

### Mandatory split rule

For purposes of section 755, **properties and potential gain treated as unrealized receivables under section 751(c)** must be treated as separate assets that are ordinary income property.

That is the mandatory split rule. This is narrower than a generic statement that every mixed-character asset must always be split for every possible character nuance. The trigger is that the ordinary component is a section 751(c)-type unrealized receivable component.

### Asset-specific treatment

#### Equipment with section 1245 recapture and residual appreciation

**Split required.**

- the section 1245 recapture component is treated as ordinary-income property;
- the residual appreciation component is treated as capital gain / section 1231 property.

#### Depreciable real property with only unrecaptured section 1250 gain and no ordinary recapture

**No split required.**

Mere unrecaptured section 1250 gain is not an ordinary-income split trigger for section 755 class assignment. The asset stays in the capital gain / section 1231 class.

#### Depreciable real property with an actual ordinary-income recapture component

**Split required.**

To the extent there is an actual ordinary-income recapture component treated as an unrealized receivable under section 751(c), that component is separated into ordinary-income property, with the remainder staying in the capital gain / section 1231 class.

#### Section 197 intangible with flush-language section 751(c) ordinary-income component

**Split required.**

The flush-language receivables portion is treated as a separate ordinary-income-property component. The remaining portion stays in the capital gain property class.

### Section 724 overlay

Section 724 affects the **future character** of the partnership's disposition of contributed property. A section 743(b) adjustment allocated to contributed inventory, contributed unrealized receivables, or contributed capital loss property changes the buyer's amount consequences, but the character of the partnership's later sale continues to follow section 724 to the extent applicable.

### Missing recapture breakdown

If an asset appears to have a potential section 751(c)-type ordinary component but the record does not contain enough information to quantify that component, Stage 1 must return **review required** rather than silently classifying the entire item into one class. This includes missing section 1245 recapture amounts, missing actual section 1250 ordinary-recapture detail, or missing flush-language section 197 ordinary-income detail.

### Citations

- IRC sections 751, 724, 1245, 1250, 1231
- Reg. sections 1.751-1, 1.755-1(a)(1)

---

## 3.6 Allocate the signed adjustment between the classes - purchased transfer only

### Scope note

This section applies to a **purchased transfer** and therefore uses **Reg. section 1.755-1(b)(2)**. The substituted-basis method of Reg. section 1.755-1(b)(5) is out of scope.

### Rule

For a purchased transfer:

```text
ordinary class allocation
= total income, gain, or loss (including remedial allocations)
  that would be allocated to the transferee from the hypothetical sale
  of all ordinary income property
```

```text
capital class allocation
= total signed section 743(b) adjustment - ordinary class allocation
```

### Negative capital-class limitation

A negative allocation to capital gain property may not exceed the partnership's basis in capital gain property. Any excess negative allocation is applied to reduce ordinary-income-property basis.

### Consequences

- The between-class stage is **not** a proportional allocation rule.
- Mixed-sign class results are permitted. For example, a positive total section 743(b) adjustment can produce a negative ordinary-class allocation and a larger positive capital-class allocation.

### Citations

- Reg. section 1.755-1(b)(2)

---

## 3.7 Allocate within each class - purchased transfer only

### Scope note

For purchased transfers, within-class allocation uses the **direct item-level formulas in Reg. section 1.755-1(b)(3)**. It is **not** the appreciation/depreciation-first two-step method of Reg. section 1.755-1(b)(5), which applies to substituted-basis transfers.

### Step 3.7.1 Ordinary-income-property item formula

For each ordinary-income-property item `j`:

```text
ordinary item adjustment_j
= hypothetical gain/loss allocated to the transferee from item j
  - [ordinary-class decrease rerouted from capital class
     x FMV_j / total FMV of all ordinary-income-property items]
```

If there is no capital-class overflow into ordinary property, the ordinary item adjustment is simply the transferee's hypothetical gain or loss from that ordinary item.

### Step 3.7.2 Capital-gain-property item formula

For each capital-gain-property item `k`:

```text
capital item adjustment_k
= hypothetical gain/loss allocated to the transferee from item k
  - [(total hypothetical capital-class gain/loss
      - actual capital-class allocation)
     x FMV_k / total FMV of all capital-gain-property items]
```

### Step 3.7.3 Capital-item decrease limitation and overflow reallocation

No decrease allocated to a capital-gain-property item may exceed:

- the partnership's adjusted basis in that item, or
- for property subject to the remedial allocation method, the transferee's share of any remedial loss from the hypothetical transaction.

If the decrease otherwise allocable to a capital item would exceed that limit, the excess must be reallocated to the remaining basis of other capital-gain assets pro rata by adjusted basis.

### Step 3.7.4 Practical implication for Stage 1

The compute module must implement the purchased-transfer formulas directly. It must **not** import the substituted-basis appreciation/depreciation-first method into the purchased-transfer path.

### Citations

- Reg. section 1.755-1(b)(3)(i)
- Reg. section 1.755-1(b)(3)(ii)
- Reg. section 1.755-1(b)(3)(iii)(B)

---

## 3.8 Cost recovery and amortization consequences

### 3.8.1 Positive section 743(b) increases - general rule

Except as provided below, a positive section 743(b) increase to recovery property is taken into account as if it were **newly purchased recovery property placed in service when the transfer occurs**.

Accordingly:

- tangible recovery property uses the applicable section 168 recovery period and method as of the transfer date;
- a section 197 intangible basis increase is generally treated as a separate section 197 intangible and amortized over 15 years.

### 3.8.2 Remedial-method carve-out

If the partnership uses the remedial allocation method for an item of recovery property, then the **portion of the basis increase attributable to section 704(c) built-in gain** is recovered over the remaining recovery period for the partnership's excess book basis in the property, as determined under the final sentence of Reg. section 1.704-3(d)(2).

Any remaining portion of the basis increase is recovered under the newly purchased property rule.

### 3.8.3 Locked Stage 1 calculation rule for the remedial-attributable portion

The regulation states the governing concept — the portion of the item's basis increase that is attributable to section 704(c) built-in gain — but does not provide a separate mechanical formula for every multi-layer fact pattern.

For Stage 1, use the following locked rule:

1. determine the positive section 743(b) increase **item by item**;
2. if the item has a single forward section 704(c) remedial layer and exact remaining built-in-gain data are available, the remedial-attributable portion is the **lesser of**:
   - the positive section 743(b) increase allocated to that item; and
   - the transferee's share of the **remaining** built-in gain for that item;
3. if the item has multiple modeled layers and exact layer data are available, apply the same **lesser-of** rule **layer by layer** until the item-level increase is fully assigned or the relevant remaining built-in gain is exhausted;
4. any excess of the item-level increase over the sum of the remedial-attributable portions is recovered under the newly purchased property rule;
5. if the relevant layer data are missing, ambiguous, aggregated in a way the Stage 1 engine does not model, or otherwise do not permit exact attribution, return **review required** rather than guessing.

### 3.8.4 Bonus depreciation interaction

The first sentence of the remedial-method carve-out does **not** apply to a partnership that is **not** a publicly traded partnership, within the meaning of section 7704(b), with respect to any section 743(b) basis increase that is recovered using the additional first year depreciation deduction under section 168(k).

Practical effect:

- for a **non-PTP**, a positive section 743(b) increase to otherwise qualified property may use section 168(k), even if some or all of the increase is attributable to remaining section 704(c) built-in gain, provided the general section 168(k) requirements are met;
- for a **PTP**, the remedial carve-out still matters, and the remedial-attributable portion is recovered over the remaining remedial period rather than through section 168(k).

Exact-result baseline:

- if `is_publicly_traded_partnership` and `related_party_transfer` are affirmatively known, bonus eligibility can be determined exactly under the modeled facts;
- if those disqualifying facts are unknown, the exact-result baseline does **not** permit the calculation to assume bonus eligibility.

Optional provisional path:

- if the later implementation chooses to support an assumption-backed planning output, bonus may be computed for otherwise qualified property when no disqualifying fact is affirmatively indicated, but the result must be marked **provisional / warning-backed**, not exact.

### 3.8.5 Negative section 743(b) adjustments

A negative section 743(b) adjustment to recovery property is recovered over the **remaining useful life / remaining recovery period** of the affected property.

### 3.8.6 Section 197 anti-churning

Under Reg. section 1.197-2(h)(12)(v)(A), the anti-churning rules generally do **not** apply to a section 743(b) increase if the person acquiring the partnership interest is **not related** to the person transferring the partnership interest.

However, the partner-level anti-churning rules can still reapply if, as part of a related series of transactions, an anti-churning partner or related person becomes or remains a **direct user** of the intangible. Stage 1 therefore adopts the following rule:

- if transferor and transferee are unrelated, treat the section 743(b) section 197 increase as amortizable under the general rule;
- if direct-user / anti-churning-partner facts are present, related-party facts exist, or the facts are unclear, return **review required** on the anti-churning determination.

### Citations

- Reg. section 1.743-1(j)(4)
- Reg. section 1.704-3(d)
- Reg. section 1.168(k)-2
- Reg. section 1.197-2(h)(12)(v)(A), (vi)
- TD 9874

---

## 3.9 Seller-side section 751(a), buyer future character, and section 724

### Seller side

On the transfer itself:

- the seller recognizes ordinary income under section 751(a) to the extent the amount realized is attributable to hot assets;
- the remainder of the seller's gain or loss is determined under section 741.

### Buyer side

The buyer's section 743(b) adjustment changes the buyer's future amount consequences at the asset level. Character follows the character of the underlying asset or asset component, including:

- ordinary consequences for adjustments allocated to section 751(c)-type assets or components;
- capital / section 1231 consequences for adjustments allocated to capital-gain / section 1231 property;
- section 724 character-preservation rules for contributed property.

### Section 724 overlay

For contributed unrealized receivables, contributed inventory, and contributed capital loss property, section 724 controls the character of the partnership's later disposition to the extent applicable. The buyer's section 743(b) adjustment changes the amount of gain or loss attributable to the buyer, but it does not override section 724's character rule.

### Out of scope

Section 751(b) disproportionate distributions are not part of the Stage 1 purchased-transfer computation.

### Citations

- IRC sections 741, 751, 724
- Reg. section 1.751-1

---

## 3.10 Contingent consideration treatment

### 3.10.1 Direct-authority statement

There is **no direct partnership-specific authority** in IRC section 742, Reg. section 1.743-1, or Reg. section 1.755-1 that tells a calculation exactly how to treat contingent purchase price for a section 743(b) computation.

### 3.10.2 Seller timing vs buyer basis

Authorities such as Rev. Rul. 58-402, Rev. Rul. 79-292, and Burnet v. Logan primarily address **seller-side amount-realized / timing / accounting-method** questions. They are useful only by analogy when evaluating a buyer's outside-basis treatment. Stage 1 therefore does **not** treat those authorities as direct partnership-specific buyer-basis rules.

### 3.10.3 Governing Stage 1 policy

Because the partnership-specific rules do not provide a bespoke contingent-consideration mechanic, Stage 1 adopts the following conservative policy:

1. include all fixed consideration in the initial outside basis;
2. treat a **fixed deferred amount** as part of the purchase economics and include it in the initial outside basis according to the adopted pricing convention;
3. include the FMV / PV of a **capped earnout or other contingent leg** in the initial outside basis **only if** a supportable valuation is affirmatively supplied;
4. if contingent consideration exists but no supportable FMV / PV is supplied, compute from the fixed leg only and mark the result **review required / provisional**;
5. reserve true open-transaction treatment for the rare case in which the contingent right's FMV is not reasonably ascertainable.

### 3.10.4 Later payments

Stage 1 will not automatically recompute section 743(b) for later contingent payments. If a later enhancement adds incremental recomputation, the conservative rule is to use the **original transfer-date asset mix and values**, not payment-date values.

### 3.10.5 Why this is the locked policy

This policy is grounded in:

- the absence of direct partnership-specific authority;
- the general amount-realized rule that FMV-not-reasonably-ascertainable is a **rare and extraordinary** case; and
- the desire to avoid silently importing corporate contingent-stock rules into a taxable purchased partnership-interest calculation.

### Citations

- IRC section 742
- Reg. sections 1.743-1, 1.755-1, 1.1001-1
- Rev. Rul. 58-402
- Burnet v. Logan

---

## 4. Worked numerical examples

## 4.1 Positive adjustment - simple case based on Reg. section 1.743-1(d)(3) Example 1

### Facts

Three equal partners. PRS has the following balance sheet at the transfer date:

| Asset | Basis | FMV |
|---|---:|---:|
| Cash | 5,000 | 5,000 |
| Accounts receivable | 10,000 | 10,000 |
| Inventory | 20,000 | 21,000 |
| Depreciable assets | 20,000 | 40,000 |
| **Total** | **55,000** | **76,000** |

Liabilities = 10,000.  
A sells its one-third interest to T for 22,000.  
T's post-transfer share of liabilities = 3,333.

### Expected values

| Step | Result |
|---|---:|
| Outside basis | 25,333 |
| Cash on hypothetical liquidation | 22,000 |
| Tax gain allocated to T in hypothetical sale | 7,000 |
| Previously taxed capital | 15,000 |
| Inside basis share | 18,333 |
| Signed section 743(b) adjustment | +7,000 |

This is the core gold-standard simple example.

---

## 4.2 Positive adjustment with forward section 704(c) built-in gain based on Reg. section 1.743-1(d)(3) Example 2

### Facts

A contributes land with FMV 1,000 and basis 400.  
B and C each contribute 1,000 cash.  
The land later has FMV 1,300.  
A sells its one-third interest to T for 1,100.  
No liabilities.

### Expected values

| Step | Result |
|---|---:|
| Outside basis | 1,100 |
| Cash on hypothetical liquidation | 1,100 |
| Tax gain allocated to T in hypothetical sale | 700 |
| Previously taxed capital | 400 |
| Inside basis share | 400 |
| Signed section 743(b) adjustment | +700 |

This is the gold-standard example showing why a pro rata inside-basis shortcut is wrong when section 704(c) is present.

---

## 4.3 Purchased-transfer section 755 class and item allocation based on Reg. section 1.755-1(b)(2) and (b)(3)

### Facts

T purchases a partnership interest and receives a section 743(b) basis adjustment of 45,000. In the hypothetical fully taxable FMV sale immediately after the transfer:

| Asset | Class | Hypothetical amount allocable to T |
|---|---|---:|
| Asset 1 | Capital gain property | 37,500 |
| Asset 2 | Capital gain property | 8,750 |
| Asset 3 | Ordinary income property | 2,500 |
| Asset 4 | Ordinary income property | -3,750 |

Therefore:

- ordinary-class allocation = -1,250
- capital-class allocation = 46,250

### Expected item-level allocations

| Asset | Final section 743(b) allocation |
|---|---:|
| Asset 1 | 37,500 |
| Asset 2 | 8,750 |
| Asset 3 | 2,500 |
| Asset 4 | -3,750 |

This example is important because it confirms the purchased-transfer rule is a **direct item-level formula**, not the appreciation/depreciation-first substituted-basis method.

---

## 4.4 Hot-asset-heavy partnership with a split section 1245 component

### Facts

Assume a 50% interest is purchased for 105. There are no liabilities.

Partnership assets:

| Asset / component | Basis | FMV | Character bucket | T's hypothetical share |
|---|---:|---:|---|---:|
| Unrealized receivable | 0 | 50 | Ordinary | 25 |
| Inventory | 20 | 40 | Ordinary | 10 |
| Equipment - section 1245 recapture component | 0 | 80 | Ordinary | 40 |
| Equipment - residual appreciation component | 20 | 40 | Capital / section 1231 | 10 |

Totals:

- liquidation cash to T = 105
- tax gain allocated to T = 85
- previously taxed capital = 20
- inside basis share = 20
- signed section 743(b) adjustment = +85

### Expected between-class split

| Class | Allocation |
|---|---:|
| Ordinary-income property | 75 |
| Capital / section 1231 property | 10 |

### Expected significance

- seller-side section 751(a) ordinary character is heavy;
- buyer-side future ordinary consequences are heavy because most of the special basis is allocated to ordinary-income components;
- the equipment is split because the recapture portion is an unrealized-receivable-type component, while the residual appreciation remains in the capital / section 1231 bucket.

---

## 5. Edge cases and conservative resolutions

1. **Simple pro rata case**  
   Exact result allowed if all economics are pro rata, liabilities are simple and known, there are no section 704(c) layers, and there are no special allocations.

2. **Simple nonrecourse liability case**  
   Exact result allowed if partnership minimum gain, forward section 704(c), reverse section 704(c), and special allocations are all provably absent and the nonrecourse liability reduces entirely to the excess-liability-by-profits tier.

3. **Complex section 752 allocations**  
   If recourse / nonrecourse allocation cannot be computed exactly from the available facts, mark **review required**.

4. **Single forward section 704(c) layer fully specified**  
   Exact result allowed if the layer amount, method, and remaining BIG are known and there are no reverse layers or unmodeled conventions.

5. **Forward, reverse, or remedial section 704(c) layers not fully specified**  
   Mark **review required**. Do not use a pro rata shortcut.

6. **Non-pro-rata liquidation waterfall not fully specified**  
   Mark **review required**.

7. **Mixed-character asset with only unrecaptured section 1250 gain**  
   No split. Keep the asset in the capital / section 1231 class.

8. **Mixed-character asset with actual section 751(c)-type ordinary component**  
   Split the ordinary component from the remainder.

9. **Mixed-character asset without enough recapture detail to quantify the ordinary component**  
   Mark **review required** rather than silently forcing the entire item into one class.

10. **Purchased transfer vs substituted-basis transfer**  
   If the fact pattern is not a section 741 purchase (for example, a section 351 contribution, section 721 contribution, or gift), this document's section 755 formulas do not apply. Review or route to the correct substituted-basis rule set.

11. **Securities partnership / aggregate reverse section 704(c)**  
   If the partnership is or may be a securities partnership using aggregate reverse section 704(c), and the Stage 1 calculation does not model that regime, return **review required**.

12. **Multiple forward and reverse section 704(c) layers in tiered structures**  
   If the exact layer data and conventions are not modeled, return **review required**.

13. **Fixed deferred consideration**  
   Calculation may proceed using the adopted fixed-price convention; if the amount and timing are not actually fixed, this edge case does not apply.

14. **Capped earnout with supportable FMV / PV**  
   Calculation may proceed for the supplied supported amount. Unsupported or implied valuation remains provisional / review required.

15. **Contingent consideration with no supportable FMV / PV**  
   Compute from the fixed leg only and mark the result **review required / provisional**.

16. **Section 197 direct-user / anti-churning partner facts are present or unclear**  
   Return **review required** for the anti-churning determination.

17. **Bonus depreciation where disqualifying facts are unresolved**  
   The exact-result baseline does not assume eligibility. A later implementation may choose to produce a warning-backed provisional result, but not an exact one.

---

## 6. Open questions and current resolution

| Question | Current resolution |
|---|---|
| Is there any direct partnership-specific contingent-consideration rule? | No. Stage 1 uses a conservative policy choice instead of pretending the regs provide a bespoke answer. |
| Do purchased transfers use the substituted-basis appreciation/depreciation-first method? | No. Purchased transfers use Reg. section 1.755-1(b)(2) and (b)(3). |
| Must every mixed-character asset be split? | No. Mandatory split is tied to section 751(c)-type unrealized-receivable components. |
| Is mere unrecaptured section 1250 gain a split trigger? | No. |
| Can a non-pro-rata partnership be computed exactly? | Yes, but only if the full liquidation waterfall and hypothetical tax allocations are fully specified and modelable. Otherwise review required. |
| Can simple nonrecourse liabilities be treated as an exact path? | Yes, but only where the facts prove the section 1.752-3 minimum-gain and section 704(c) tiers are zero and the result reduces to the excess-liability-by-profits tier. |
| Can a single forward section 704(c) layer be handled exactly in Stage 1? | Yes, if the layer amount, method, and remaining BIG are fully specified and there are no reverse layers or unmodeled conventions. |
| How should multiple forward/reverse section 704(c) layers be handled in Stage 1? | Exact only if all layer data are present and modeled. Otherwise review required. |
| Can the remedial-attributable cost-recovery portion always be calculated exactly? | For simple single-layer assets, yes. For multi-layer or reverse-layer assets, only if layer data are sufficient; otherwise review required. |
| Are securities-partnership aggregation methods in scope for Stage 1? | No. Stage 1 returns review required if those methods would matter and are not modeled. |
| Should Stage 1 assume bonus depreciation where disqualifying facts are unknown? | No for exact results. A future planning-style implementation may optionally allow a warning-backed provisional assumption path. |
| Which schema additions are most valuable if future changes are permitted? | Gating fields, not scalar overrides: section 752 method, section 704(c) presence, waterfall type, contingent profile, PTP status, related-party status, and recapture-detail flags. |

---

## 7. Regulatory citation index

### Code sections

- IRC sections 741, 742, 743(b), 743(d)
- IRC sections 751, 752, 755
- IRC section 704(c)
- IRC section 724
- IRC sections 1231, 1245, 1250
- IRC sections 168, 197

### Regulations

- Reg. sections 1.742-1, 1.743-1(c), (d), (j)(4)
- Reg. sections 1.751-1, 1.752-1 through -4
- Reg. section 1.755-1(a)(1) through (5), (b)(2), (b)(3), (b)(5)
- Reg. section 1.704-3(d)
- Reg. section 1.168(k)-2
- Reg. section 1.197-2(h)(12)(v), (vi)
- Reg. section 1.1001-1
- Reg. section 1.1060-1(b)(2)

### Published guidance and judicial anchor

- TD 9059
- TD 9874
- TD 10014
- Rev. Proc. 2007-59
- Notice 2009-70
- Rev. Rul. 58-402
- Burnet v. Logan

### Existing internal cross-references

- `ma-step-up-rules-spec-v10.7-production.md` (locked)
- `CLAUDE.md` (locked)
- `docs/package-14-build-instructions.md`
- existing related modules:
  - `app/engine/section4/partnership_no754.py`
  - `app/engine/section4/mandatory_743d.py`
  - `app/engine/section4/sec751_hot_assets.py`

---

## Drafting note for the next step

No further BlueJ round is required before Package 14 implementation and final integration. The technical points that were still open in v0.1 have now been resolved to one of three states, with v0.6 additionally locking the final section 752 gate, mixed-character split scope, remedial-method lesser-of rule, and the securities-partnership hard stop:

1. **Direct rule confirmed by primary authority**;
2. **Conservative operational rule locked because direct partnership authority does not exist**; or
3. **Exact only if specified facts are present; otherwise review required**.

That is sufficient to begin the Stage 1 compute-module draft.


## v0.7 integration corrections

- Mandatory §743(d) should expose derived `step_up_amount` and `step_down_amount` fields for planning/output symmetry.
- When `review_required=True` in the Stage 1 §743(b) engine path, pro-rata-derived inside-basis figures must not be presented as exact; only independently reliable scalars (such as `share_pct`, `liability_share`, `outside_basis`) should be treated as usable.
- Mixed-character support remains intentionally narrow: simple §1245, actual §1250 ordinary recapture, and flush-language §197 ordinary components only. Outside that narrow scope the module should fail closed.
- Final integration target is the existing repo files, not parallel `_package14` wrapper modules.
