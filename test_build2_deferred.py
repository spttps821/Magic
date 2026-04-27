# Reverse-Mapper Constraint Priority Brief (U-2)

**Status:** STUB — to be completed collaboratively with Unicus team.

**Owner:** Matt (tax policy). Unicus developers own the solver mechanics.

**Consumed by:** U-2 reverse-mapper + adversarial comparison.

---

## Purpose

U-2 takes a seller's stated analysis and reverse-engineers the
`TaxInput` that would produce those outputs. The problem is
*underdetermined*: a stated AGUB of $183M is consistent with many
different asset FMV distributions. The solver must anchor on hard
constraints and leave soft constraints as free parameters (flagging
them as assumptions in the diff).

This brief specifies which seller outputs the solver should treat as
hard anchors vs. soft signals.

---

## Why This Is Tax Policy, Not Engineering

The solver mechanics are engineering: given a set of constraints,
minimize the assumed-fields set that produces a consistent `TaxInput`.
But which constraints are "hard" is a tax-domain call:

- Is the seller's stated AGUB a hard anchor (inarguable number the
  reconstructed TaxInput must match exactly) or a soft signal (a
  starting point that the reconstructed TaxInput should produce
  approximately)?
- Is the stated election type a hard anchor (if they say §338(h)(10),
  we route via §338(h)(10) and don't consider alternatives) or a soft
  signal (we consider all eligible routes and note where the seller's
  choice matters)?
- What's the hierarchy when two hard anchors are internally
  inconsistent?

---

## Constraint Classification — Fill In Per Output

For each seller-stated output U-2 might receive, answer:

### Output: `[name]`

| Question | Answer |
|---|---|
| **Classification** | HARD ANCHOR / SOFT SIGNAL / IGNORED |
| **Tolerance (if HARD ANCHOR with tolerance)** | |
| **Rationale** | |
| **What happens if inconsistent with another hard anchor** | |
| **Flag for human review threshold** | |

---

## Outputs to Classify

Walk through the typical fields on a seller's analysis deliverable:

### Identity / structure

- [ ] **Election type** (§338(g) / §338(h)(10) / §336(e) / none)
- [ ] **Transaction form** (asset sale / stock sale / etc.)
- [ ] **Target entity type** (C corp / S corp / partnership / etc.)
- [ ] **Buyer entity type**

### Economic quantities

- [ ] **Purchase price**
- [ ] **Liabilities assumed**
- [ ] **Total consideration (AGUB / ADSP / TC)**
- [ ] **Step-up amount**
- [ ] **Residual to goodwill**

### Computation outputs

- [ ] **Year-1 buyer D&A**
- [ ] **Total buyer D&A over projection**
- [ ] **NPV of tax shield**
- [ ] **Total seller tax**
- [ ] **Seller effective tax rate**
- [ ] **§1374 BIG tax (if applicable)**
- [ ] **§1366(f)(2) character bucket split (if applicable)**

### Per-asset detail (usually soft)

- [ ] **Asset-class FMV distribution**
- [ ] **Asset-class basis distribution**
- [ ] **Per-class allocation**

### Shareholder / seller detail

- [ ] **Shareholder percentages**
- [ ] **Per-shareholder stock basis**
- [ ] **Per-shareholder gain**

---

## Cross-Cutting Questions

### 1. Tolerance Policy

When a seller's stated quantity is a HARD ANCHOR but engine output
differs by a small amount (rounding, date-convention differences,
etc.), what's the tolerance?

- Exact match required?
- ±0.1% of purchase price?
- ±$10K absolute?
- Different tolerances for different output types?

### 2. Conflict Resolution

When two hard anchors are internally inconsistent (e.g., seller states
purchase price $150M AND AGUB $200M, but those are inconsistent given
liabilities assumed), which wins?

### 3. Escalation

What conflict patterns should the solver refuse to adjudicate and
escalate to the user?

### 4. Output Display

When a reconstructed `TaxInput` field is a free parameter that the
solver assumed (soft signal, not hard anchor), how is that flagged in
the adversarial diff?

- Different visual treatment?
- Separate section listing "assumed fields"?
- Confidence scores per reconstructed field?

### 5. Confidence Modeling

Should reconstructed fields carry confidence scores analogous to U-1's
extraction confidence? If so, how are they computed? Possibilities:

- Binary: hard-anchored = high confidence, free-parameter = low
- Continuous: function of how tightly the anchors constrain the field
- Discrete bucket: DEFINITE / DERIVED / ASSUMED / FREE

### 6. Policy on Seller's Stated Election

If the seller stated §338(h)(10), does U-2:

- (a) Assume the election was valid and route the reconstruction
  accordingly, or
- (b) Independently test eligibility and flag if the election they
  claim isn't actually available?

(b) is the more rigorous answer and closer to what makes the
adversarial comparison valuable. But it raises scope questions — is U-2
also an eligibility checker on the seller's analysis?

---

## Solver Contract — For Developers

The Unicus solver should accept:

```python
reverse_map(
    seller_outputs: SellerAnalysisInputs,
    constraint_priorities: ConstraintPriorityConfig,
) -> (reconstructed_input: TaxInput, assumed_fields: list[AssumedField])
```

Where `ConstraintPriorityConfig` is the structured output of this
brief, and `assumed_fields` lists the free parameters the solver
chose values for, with rationale.

---

## Output Contract

This brief, once completed, will drive:

1. The `ConstraintPriorityConfig` consumed by the solver
2. UI treatment of hard-anchored vs. soft-signaled vs. assumed fields
   in the adversarial comparison diff
3. Escalation rules for when the solver can't find a consistent
   reconstruction

The Unicus team needs a completed brief before U-2 can ship. U-2
infrastructure work (data models, API shape, UI scaffolding) can
proceed in parallel with brief completion.
