# Assumption Policy Brief (U-1)

**Status:** STUB — to be completed collaboratively with Unicus team.

**Owner:** Matt (tax policy content). Unicus developers own mechanics.

**Consumed by:** U-1 forward extraction assumption engine.

---

## Purpose

When a document-driven extraction doesn't yield a complete `TaxInput`,
the assumption engine must decide:

1. **Can this field be defaulted?** If yes, what default?
2. **Is this field blocking?** If yes, what message does the user see?
3. **When a default is applied, what warning does the engine produce?**

This brief specifies those decisions per-field. It is tax policy, not
engineering — the developers need the answers but cannot produce them.

---

## Structure — Fill In Per Field

For each field in `TaxInput` (see `app/shared/models.py`), answer:

### Field name: `[field_name]`

| Question | Answer |
|---|---|
| **Classification** | BLOCKING / DEFAULTABLE / INFERRABLE |
| **Default value (if DEFAULTABLE)** | |
| **Default warning text** | |
| **User-facing block message (if BLOCKING)** | |
| **Inference source (if INFERRABLE)** | |
| **Downstream impact if wrong** | |
| **Typical document signals** | |

---

## Fields to Classify

Walk through `app/shared/models.py` `TaxInput` field by field. Grouped
roughly by family; group ordering is just for review convenience.

### Transaction form & parties

- [ ] `transaction_form`
- [ ] `target_entity_type`
- [ ] `buyer_entity_type`
- [ ] `seller_type`

### Deal economics

- [ ] `purchase_price`
- [ ] `liabilities_assumed`
- [ ] `liabilities_recourse`
- [ ] `liabilities_nonrecourse`
- [ ] `transaction_costs_buyer`
- [ ] `transaction_costs_seller`
- [ ] `percent_acquired`
- [ ] `transaction_date`

### Election & post-acquisition

- [ ] `election_made`
- [ ] `s_corp_all_shareholder_consent`
- [ ] `post_acquisition_action`
- [ ] `related_party_status`
- [ ] `consolidated_group_status`

### Tax rates

- [ ] `federal_corporate_rate` (defaulting to current-law 21% is safe)
- [ ] `federal_ordinary_rate`
- [ ] `federal_capital_gains_rate`
- [ ] `niit_rate` / `niit_applicable`
- [ ] `discount_rate` (practitioner-preference default?)

### S corp BIG tax

- [ ] `s_corp_built_in_gain`
- [ ] `s_corp_recognition_period_remaining`
- [ ] `s_corp_NUBIG_at_election`
- [ ] `s_corp_taxable_income_as_C_corp`
- [ ] `s_corp_cumulative_prior_NRBIG`

### Asset detail

- [ ] `asset_classes: list[AssetDetail]` — defaulting strategy for
  missing FMV / basis / MACRS class

### Shareholder / §336(e) / other per-entity fields

- [ ] `shareholder_list: list[ShareholderDetail]`
- [ ] `recently_disposed_stock_holders: list[RDSHolder]`
- [ ] `partnership_*` fields
- [ ] `section_*` fields

---

## Cross-Cutting Questions

These are policy decisions that span multiple fields; answer once,
apply broadly:

1. **Default-as-estimate vs. block:** For what kinds of fields is it
   acceptable to default with a warning, vs. what kinds require the
   user to supply an answer before the engine runs?

2. **Confidence-thresholded defaulting:** Should extracted fields with
   confidence below a threshold (e.g. 0.5) be treated as missing and
   subject to the assumption engine, even if extraction produced a
   value?

3. **Conservative vs. optimistic defaulting:** Where the engine could
   default in either direction, does the default err toward a lower
   buyer NPV (conservative, less favorable result) or higher (optimistic)?

4. **Explicit vs. silent assumption:** When the engine applies a
   default, where does this show up in the output? Every defaulted
   field in the audit trail? Only in the assumptions log? Flagged in
   the memo with ⚠️?

5. **User override flow:** Once the engine has defaulted, what's the
   UX for the user to override? Which fields are worth surfacing
   prominently for override vs. hiding behind a "show assumptions"
   drawer?

---

## Output Contract

This brief, once completed, will drive:

1. Code in the Unicus forward-extraction layer that applies the defaults
2. Content in sufficiency-classification UI that the user sees
3. Warning text that appears in engine output and final memo

The Unicus team needs a completed brief before U-1 can ship. Initial
scoping and infrastructure work can proceed with a stubbed version.
