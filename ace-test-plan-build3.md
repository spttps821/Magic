"""
Sensitivity Analysis Subsystem (Package 13)

ANTI-DRIFT CONTRACT
-------------------
This subsystem exists to let a practitioner see what changes when one or
more known TaxInput fields are modified. It runs the existing engine twice
(baseline + modified), extracts a small number of practitioner-relevant KPIs
from each EngineResult, and returns a structured diff.

RULES:
  1. NO tax arithmetic lives in app/sensitivity/. All tax logic is in
     app/engine/ and is already covered by Build 1/2/3 tests.
  2. Sensitivity reads from EngineResult only. It does not recompute,
     re-allocate, re-derive NPV, or re-apply rates. If a KPI is not
     directly available from EngineResult, add it to the engine first —
     do NOT compute it here.
  3. When the sensitivity run crosses a routing boundary (different
     rule_id between baseline and modified), the step-up KPI is NOT
     differenced. Step-up under different routes is not a comparable
     quantity. Renderer shows labeled values side-by-side.
  4. Input immutability. The baseline TaxInput passed in by the caller
     must be untouched after the run returns. All modifications happen
     on a dataclasses.replace() copy.

See CLAUDE.md v2.0 §4 and AGENTS.md for broader architecture.
"""
