# LLM-as-Judge Prompt Template (U-1)

**Status:** STUB — to be completed collaboratively with Unicus team.

**Owner:** Matt (prompt content — tax policy). Unicus developers own
mechanics (LLM invocation, response parsing, integration).

**Consumed by:** U-1 forward extraction, specifically the cross-source
reconciliation step when deterministic rules can't resolve a conflict.

---

## Purpose

Forward extraction will often find the same `TaxInput` field stated
differently across two or more documents:

- LOI says purchase price is $145M, SPA says $150M
- CIM says "asset sale," draft SPA says "stock sale with §338(h)(10)"
- Financial model says target is a C corp, client email says S corp

Some conflicts resolve deterministically: "most recent document wins,"
"SPA controls over LOI," "signed controls over draft." Others don't:

- Both sources equally recent, equally authoritative, disagree
- One source is informal (email) but domain-expert authored; other is
  formal (draft SPA) but clearly a placeholder
- Numeric conflict small enough that either could be a typo
- Categorical conflict where the right answer depends on reading the
  full transaction context

For those, we use an LLM to adjudicate. The prompt is tax policy and
needs to be content-heavy enough to make the LLM's decisions
defensible.

---

## Why This Is Tax Policy, Not Engineering

The mechanics of running the adjudication are engineering — API call,
response parsing, integration with the assumption engine. But the
content of the prompt — "which source wins for which kind of field, and
why" — encodes tax policy decisions the developers cannot make without
a tax SME:

- Does a draft SPA's economic terms override a signed LOI's economic
  terms? (Tax SME: usually yes for purchase price, usually no for
  closing date.)
- When a CIM and a management presentation disagree on target entity
  type, which wins? (Tax SME: check with counsel; the entity's actual
  federal tax classification governs, not either document.)
- If two documents give different percent_acquired figures, does the
  larger one always win? (Tax SME: no — sometimes the larger figure
  includes rollover equity that isn't "acquired" for §338 purposes.)

---

## Prompt Structure (Fill In)

### System prompt (framing)

> [To be written — establish the adjudicator's role, explicitly say
> this is Phase 0 directional guidance not tax advice, require
> reasoning-before-answer, require citation to the specific passages
> in each source.]

### Input format

Per conflict, the prompt receives:

```
Field: [canonical TaxInput field name]
Field semantic: [what this field means in tax terms]

Source A:
  Document: [type, e.g. "draft SPA"]
  Signed/executed: [yes/no/unknown]
  Date: [ISO or unknown]
  Stated value: [value as extracted]
  Passage: [relevant text span]

Source B:
  [same structure]

[Additional sources as needed]

Context: [any other already-confirmed TaxInput fields that might
inform the adjudication]
```

### Decision framework (per field family — fill in)

For each family of field conflicts, specify:

1. **Decision criteria in priority order** — what matters most?
2. **Default winner when criteria don't discriminate** — if both
   sources are equally authoritative and recent, which wins?
3. **Escalation path** — when should the LLM refuse to adjudicate and
   return "UNRESOLVED, human review required"?
4. **Common traps** — known patterns where the surface-level rule
   misleads

Field families to cover:

- [ ] **Deal economics** (purchase_price, liabilities, transaction_costs)
- [ ] **Transaction form & election** (transaction_form, election_made,
      post_acquisition_action)
- [ ] **Parties** (target_entity_type, buyer_entity_type, seller_type)
- [ ] **Percentages** (percent_acquired, shareholder percentages)
- [ ] **Dates** (transaction_date, s_corp_NUBIG_at_election dates)
- [ ] **Asset detail** (asset_classes — FMV, basis, MACRS class)
- [ ] **Rates** (federal_*_rate, niit_rate, discount_rate)

### Output format

```json
{
  "field": "[field name]",
  "winner": "[source label, e.g. 'Source A']",
  "confidence": [0.0-1.0],
  "reasoning": "[short, specific]",
  "flag_for_human_review": [true/false],
  "suggested_user_question": "[if flag_for_human_review]"
}
```

### Refusal / escalation rules

When should the LLM return `"UNRESOLVED, human review required"`?
Content guidance for the prompt:

- Any conflict where the tax consequence materially changes (> $X in
  differential)
- Any conflict involving election_made (never decide unilaterally —
  too much downstream impact)
- Any conflict where the two sources are from different advisors in
  the same transaction (signals an actual dispute, not a doc error)
- [Additional criteria TBD]

---

## Integration Points (Unicus Developer Work)

- **When to invoke:** After deterministic reconciliation rules have
  tried and returned UNRESOLVED
- **What to do with output:** `winner` → assumption engine populates
  the field with that value; `confidence` flows into the confidence
  score for the field; `flag_for_human_review=true` blocks engine run
  until user confirms
- **Logging:** Every LLM adjudication is logged with full input +
  output for audit. Users must be able to see "this value was
  LLM-adjudicated" in the audit trail.

---

## Test Plan (Unicus Developer Work)

- Known-answer test set: N curated cases with a clear right answer per
  Matt's review, prompt must hit them
- Adversarial test set: cases where the right answer is "escalate,"
  prompt must refuse to adjudicate
- Regression set: once the prompt ships, new conflict patterns found
  in production get added to the test set

---

## Open Questions

1. Which LLM(s) are in scope? Model selection affects prompt design
   (Claude vs. GPT-4 vs. smaller local models).
2. Is there a latency budget? If extraction is batch-mode, larger
   prompts are fine. If interactive, prompt must be tight.
3. How does this interact with sensitivity mode? If the user runs a
   sensitivity on an LLM-adjudicated field, what does the memo say?
4. Audit retention — how long do we keep LLM adjudication logs? Tax
   statute of limitations is ~3 years for most items, longer for fraud.
