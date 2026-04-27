"""
Planning mode — Build 3.

Eligibility-first comparison across tax-treatment alternatives available
within the transaction's legal form. Build 3 scope: corporate stock deals.

Per CLAUDE.md §4 (Planning mode) and decision log v4.0 §2:
- Enumerates routes legally/factually available given supplied facts
- Runs the existing engine across each eligible route (no new tax logic)
- Produces a side-by-side comparison of KPIs (buyer NPV, seller cost,
  total leakage, review-required flag count)
- User selects preferred route → hands off to interactive mode

This package intentionally contains ZERO tax computation logic.
All computation is delegated to app/engine/ (Section 4 canonical).
"""
