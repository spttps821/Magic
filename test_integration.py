# Magic-Step Engine Contract for Unicus

**Audience:** Unicus U-1/U-2/U-3 developers building against Magic-Step.
**Scope:** Formal interface specification — function signatures, schemas,
error codes, call protocols.
**Companion document:** `docs/unicus-integration-brief.md` — the narrative
context for why the Unicus workstream exists and what each phase does.
This contract document assumes that brief has been read.

**Version:** v1.0 (Package 18, April 2026)
**Targeting engine HEAD:** Post-Package 17 (42f122e or later)

---

## 0. How to use this document

This is a reference spec, not a tutorial. Read §1 once to understand
the call protocol, then use §2-§9 as lookup. Every signature, schema,
and error code is authoritative — if anything in this document conflicts
with what the code does at HEAD, the code wins and this document gets
updated.

**Three callable layers Unicus integrates with:**

1. **Validation** — `validate_and_normalize(raw_payload) -> (TaxInput, list[ValidationError])`
2. **Pre-run sufficiency** — `check_sufficiency(tax_input, ...) -> SufficiencyReport`
3. **Engine execution** — `run_engine(tax_input) -> EngineResult` (single-scenario) or `run_scenarios(tax_input, eligibility) -> PlanningComparison` (planning mode)

**Two output-rendering surfaces:**

1. **Memo builders** — produce markdown strings from `EngineResult` or `PlanningComparison`
2. **Workbook builder** — produces `.xlsx` files with 4-5 tabs

Unicus U-1 populates the input side (validation + sufficiency + assumptions).
Unicus U-3 renders the output side (memos + workbook + UI).
Unicus U-2 (reverse-mapper) is orthogonal and not covered here — see the
integration brief §U-2.

---

## 1. Call protocol

The normal order of operations for a Unicus-hosted deal analysis:

```
raw_payload (dict from U-1 extraction)
    │
    ▼
┌───────────────────────────────────┐
│ validate_and_normalize(payload)   │  ← structural gate
└───────────────────────────────────┘
    │
    ▼
(tax_input, errors)
    │
    │ if any error.severity == "error": abort, surface errors to reviewer
    ▼
┌───────────────────────────────────┐
│ check_sufficiency(tax_input,      │  ← pre-run manifest
│   applied_assumptions=...)        │
└───────────────────────────────────┘
    │
    ▼
SufficiencyReport
    │
    │ if not report.any_route_can_run: abort, show blocking_missing_fields
    │ show manifest_defaults and manifest_assumptions for user confirmation
    ▼
┌───────────────────────────────────┐                 ┌────────────────────────────┐
│ run_engine(tax_input)             │   or for        │ run_scenarios(tax_input,   │
│   → EngineResult (single route)   │   planning →    │   eligibility)             │
│                                   │                 │   → PlanningComparison     │
└───────────────────────────────────┘                 └────────────────────────────┘
    │                                                          │
    ▼                                                          ▼
build_internal_memo(er, ti) ─┐                    build_planning_memo(cmp, ti) ─┐
build_client_memo(er, ti)    ├─ markdown           build_workbook(...)            │
build_workbook(er, ti, path) ┘                     (planning kwargs add Tab 5)    │
                                                                                 ▼
                                                                              markdown + xlsx
```

**Hard rules:**

- `validate_and_normalize` runs first. Always. No exceptions.
- `check_sufficiency` is optional but recommended — Unicus should call
  it so the UI can show the manifest before firing the engine.
- `run_engine` and `run_scenarios` accept only a `TaxInput` instance,
  not a dict. Use `validate_and_normalize` to convert.
- Nothing in this contract is async. The engine is pure Python,
  synchronous, deterministic for a given `TaxInput`.

---

## 2. Validation layer — `validate_and_normalize`

### Signature

```python
from app.shared.input_validation import validate_and_normalize, ValidationError

def validate_and_normalize(
    raw_input: Any,
) -> tuple[TaxInput, list[ValidationError]]:
    ...
```

### Input

`raw_input` accepts two shapes:

1. **dict** — the common case. Keys MUST match `TaxInput` field names
   exactly. The validator does NOT perform external-to-internal field-
   name translation; if Unicus U-1 extracts a field as `purchasePrice`
   or `transaction.purchase_price`, Unicus must map that to
   `purchase_price` before calling `validate_and_normalize`.
2. **TaxInput instance** — range checks only, no coercion. Returns a
   defensive copy plus any range-check violations.

### Accepted dict shape

The validator performs coercion on the following field categories:

- **Decimal fields** (`purchase_price`, `liabilities_assumed`, etc.) —
  accept `Decimal`, `int`, `float`, or a numeric string like `"50000000"`
  or `"50000000.00"`. Construction goes through `Decimal(str(value))`,
  so formatted strings like `"$50,000,000"` or `"50,000,000"` FAIL with
  `type_coercion_failed`. **Unicus U-1 MUST strip currency symbols and
  thousands separators before calling the validator.**
- **Bool fields** — accept `True`/`False`, plus strings `"true"/"false"`,
  `"yes"/"no"`, `"1"/"0"` (case-insensitive).
- **Date fields** (`transaction_date`) — accept a Python `date` object
  or an ISO date string (`"2026-04-15"`).
- **Enum fields** (`transaction_form`, `target_entity_type`, etc.) —
  accept either the enum value string (e.g. `"stock_sale"`) or the
  enum name (e.g. `"STOCK_SALE"`). Case-sensitive on the value form.
- **Nested list fields** — the validator coerces list-of-dict inputs
  into dataclasses for two fields only:
  - `asset_classes` — list of dicts with keys `asset_class`, `fmv`,
    `tax_basis` → list of `AssetDetail`
  - `shareholder_list` — list of dicts with `name`, `pct`,
    `stock_basis` → list of `ShareholderDetail`
- **Integer field** — `transaction_year`.

### Nested fields that MUST already be dataclass-shaped

The validator does not coerce these from dicts; if Unicus needs to
populate them, it must construct the dataclass instances upstream and
pass them in directly:

- `contingent_consideration` (must be a `ContingentConsideration`
  dataclass instance or `None`)
- `recently_disposed_stock_holders` (list of `RDSHolder` instances)
- `nonrecently_disposed_stock_holders` (list of `NRDSHolder` instances)
- `lower_tier_asset_classes` (list of `AssetDetail` instances)
- `lower_tier_704c_layers` (list of `Section704cLayer` instances)

A dict in any of these fields will trigger `taxinput_construction_failed`.

### Numeric format examples

| Input value | Result |
|---|---|
| `Decimal("50000000")` | ✅ accepted |
| `50000000` (int) | ✅ accepted |
| `50000000.0` (float) | ✅ accepted (but prefer Decimal for precision) |
| `"50000000"` | ✅ accepted |
| `"50000000.00"` | ✅ accepted |
| `"50,000,000"` | ❌ `type_coercion_failed` — strip commas upstream |
| `"$50,000,000"` | ❌ `type_coercion_failed` — strip symbols + commas upstream |
| `"50M"` / `"50mm"` | ❌ `type_coercion_failed` — expand abbreviations upstream |
| `True` | ❌ `type_coercion_failed` (bool rejected for Decimal fields specifically) |

### Output

A tuple `(tax_input, errors)`:

- `tax_input` — a `TaxInput` instance. Always returned, even when
  errors are present. Fields that failed coercion fall back to their
  dataclass default; the caller MUST inspect `errors` before using
  this object.
- `errors` — a list of `ValidationError`. May be empty.

### `ValidationError` schema

```python
@dataclass
class ValidationError:
    attribute: str       # TaxInput field name, e.g. "purchase_price"
    severity: str        # "error" | "warning"
    code: str            # machine-readable, e.g. "type_coercion_failed"
    message: str         # human-readable for UI display
    supplied_value: str  # original value, stringified
```

### Error codes (stable — Unicus may branch on these)

Every value listed here is emitted by the current validator
(`app/shared/input_validation.py`). Unknown codes must be treated
defensively.

| Code | Severity | Meaning |
|---|---|---|
| `type_coercion_failed` | error | Value could not be converted to the declared type (includes boolean-in-decimal cases; the supplied value string carries detail) |
| `invalid_enum_value` | error | Value not in the enum's allowed set |
| `invalid_bool_value` | error | Bool field supplied a value that is not a recognized bool representation (accepted: `True`/`False`, `"true"/"false"`, `"yes"/"no"`, `"1"/"0"`) |
| `invalid_date_value` | error | Date field supplied a value that is not an ISO date string or a `date` object |
| `invalid_structure` | error | Nested dict/list could not be parsed into a dataclass (`asset_classes`, `shareholder_list`, etc.) |
| `invalid_input_type` | error | Top-level payload was neither a dict nor a `TaxInput` instance |
| `taxinput_construction_failed` | error | After per-field normalization, constructing the `TaxInput` dataclass raised (typically a required field left unset after coercion errors) |
| `out_of_range` | error | Numeric field outside its declared range. The specific constraint violated (percent 0-100, rate 0-1, non-negative Decimal) is carried in the `message`, not a sub-code |
| `unknown_field` | warning | Key in the payload dict not recognized as a `TaxInput` field |
| `zero_value_suspicious` | warning | `purchase_price = 0` — engine will short-circuit; also fires for other fields where zero is usually a bug |

**What this means for Unicus UI branching:**

- Branch on `code` for categorical handling (show a "type error" vs
  "range error" message group).
- Use `message` for user-facing text; do not parse it.
- Use `supplied_value` for "you entered X" echo.
- Use `attribute` to scroll the form to the offending field.
- Do NOT branch on sub-codes like `out_of_range_percent` — those do
  not exist. Read the `message` string when you need to distinguish.

### Calling pattern

```python
tax_input, errors = validate_and_normalize(payload_dict)

blocking = [e for e in errors if e.severity == "error"]
if blocking:
    # Surface to reviewer. Do not proceed.
    return render_validation_errors(blocking)

warnings = [e for e in errors if e.severity == "warning"]
# Pass warnings through to the UI; they do not block execution.
```

**What this layer does NOT do:**

- Tax-law consistency checks (e.g. §338(h)(10) on partnership target) —
  use the planning consistency validator at `app/planning/consistency.py`.
- Extraction — the dict must already have the right keys.
- Inference — missing fields fall back to defaults, not inferred values.

---

## 3. Pre-run sufficiency layer — `check_sufficiency`

### Signature

```python
from app.planning.sufficiency import check_sufficiency
from app.planning.sufficiency_report import SufficiencyReport, ManifestAssumption
from app.shared.enums import RuleID

def check_sufficiency(
    tax_input: TaxInput,
    intended_routes: Optional[list[RuleID]] = None,
    applied_assumptions: Optional[list[ManifestAssumption]] = None,
) -> SufficiencyReport:
    ...
```

### Parameters

- `tax_input` — normalized `TaxInput` from `validate_and_normalize`.
- `intended_routes` — optional subset of `RuleID` values. When `None`,
  every route in `app.planning.route_required_fields.ROUTE_REQUIREMENTS`
  is evaluated (23 routes at Package 17; the catalog is
  module-load-guarded to cover every `RuleID` exactly once). Pass a
  subset when the caller already knows which routes are in play (for
  example, a planning-mode caller that has already run eligibility
  classification).
- `applied_assumptions` — optional list of `ManifestAssumption`
  instances populated by U-1 extraction. These flow through to the
  report's `manifest_assumptions` field.

**Discovering route requirements statically.** The
`ROUTE_REQUIREMENTS` catalog is importable:

```python
from app.planning.route_required_fields import ROUTE_REQUIREMENTS

for req in ROUTE_REQUIREMENTS:
    print(req.rule_id, req.display_name, req.required_fields)
```

Unicus UI that wants to preview "what does each route need?" at design
time should read this catalog directly rather than running
`check_sufficiency` on a dummy `TaxInput`.

### `SufficiencyReport` schema

```python
@dataclass
class SufficiencyReport:
    route_availability: list[RouteAvailability]
    manifest_defaults: list[ManifestDefault]
    manifest_assumptions: list[ManifestAssumption]
    any_route_can_run: bool
    global_blocking_issues: list[str]

    def to_dict(self) -> dict: ...               # JSON-serializable export
    def routes_that_can_run(self) -> list[RouteAvailability]: ...
    def routes_blocked(self) -> list[RouteAvailability]: ...
    def summary_for_display(self) -> str: ...    # one-paragraph UI banner
```

### `RouteAvailability` schema

```python
@dataclass
class RouteAvailability:
    rule_id: RuleID
    display_name: str
    can_run: bool
    blocking_missing_fields: list[RequiredField]
    warnings: list[str]
```

### `RequiredField` schema

```python
@dataclass
class RequiredField:
    attribute: str    # TaxInput field name
    label: str        # UI-facing label
    reason: str       # rationale for why this field is required for this route
```

### `ManifestDefault` schema

```python
@dataclass
class ManifestDefault:
    named_default: NamedDefault   # see §6 for NamedDefault schema
    effective_value: Decimal      # the value actually used
    user_overridden: bool         # True when TaxInput supplied a value
    override_reason: str          # human-readable override note
```

### `ManifestAssumption` schema

```python
@dataclass
class ManifestAssumption:
    field_attribute: str    # TaxInput field name this fills, or "" for derived
    label: str              # UI-facing label
    assumed_value: str      # stringified value
    source: str             # "extraction" | "inference" | "defaulted" | "user_confirmed"
    confidence: str         # "high" | "medium" | "low" | "confirmed"
    editable: bool          # True if reviewer may override
```

### Calling pattern

```python
report = check_sufficiency(
    tax_input,
    applied_assumptions=u1_extracted_assumptions,
)

if not report.any_route_can_run:
    # All routes are blocked. Show blocking_missing_fields and
    # global_blocking_issues to the reviewer.
    return render_sufficiency_block(report)

# Show the manifest for user confirmation before firing the engine.
render_manifest(report)
```

### Purity guarantee

`check_sufficiency` is a pure function. It does not mutate `tax_input`.
It does not read disk. It does not call the engine. Calling it N times
with the same inputs returns N equivalent reports.

---

## 4. Engine execution — `run_engine`

### Signature

```python
from app.engine.orchestrator import run_engine, EngineResult

def run_engine(tax_input: TaxInput) -> EngineResult:
    ...
```

### Input

A fully-normalized `TaxInput`. Do not pass a dict. Do not pass raw
user input. Always route through `validate_and_normalize` first.

### `EngineResult` schema — top level

```python
@dataclass
class EngineResult:
    # Layer 1: Routing
    routing: RoutingResult | None

    # Layer 2: Section 4 computation — exactly one populated per run
    direct_asset: DirectAssetResult | None
    sec338g: Sec338gResult | None
    sec338h10: Sec338h10Result | None
    sec336e: Sec336eResult | None
    disregarded_entity: DisregardedEntityResult | None
    stock_no_election: StockNoElectionResult | None
    sec331_liq: Sec331Result | None
    partnership_no_elect: PartnershipNoElectResult | None
    ctb: CTBResult | None
    sec751: Sec751Result | None
    mandatory_743d: MandatoryAdjResult | None
    sec743b: Sec743bResult | None

    # Layer 3: Buyer D&A
    buyer_da: BuyerDAResult | None

    # Layer 4: Seller tax cost
    seller_tax: SellerTaxResult | None

    # Metadata
    computed: bool                        # True if layers 2-4 executed
    computation_skipped_reason: str       # populated when computed is False
    warnings: list[str]                   # engine-level warnings, user-safe text

    # Package 15 additive (optional, populated by callers):
    named_defaults_used: list             # list[ManifestDefault] if attached
```

### `RoutingResult` schema

```python
@dataclass
class RoutingResult:
    rule_id: RuleID
    computation_ref: str                  # e.g. "Section 4.3"
    routing_path: list[str]               # ordered branch decisions
    step_up_result: StepUpResult          # see enum values below
    review_required: bool                 # True when practitioner review flagged
    review_required_reasons: list[str]    # human-readable, surface to UI
    warnings: list[str]                   # routing-layer warnings
```

**`StepUpResult` allowed values** (authoritative: `app.shared.enums.StepUpResult`):

| Enum member | `.value` string |
|---|---|
| `FULL_INSIDE` | `"full_inside_step_up"` |
| `BUYER_SPECIFIC` | `"buyer_specific_inside_step_up"` |
| `SPLIT_BASIS` | `"split_basis"` |
| `NO_STEP_UP` | `"no_step_up"` |
| `CARRYOVER` | `"carryover_basis"` |
| `DEPENDS` | `"depends_on_facts"` |

Unicus UI code that branches on step-up result MUST read from
`app.shared.enums.StepUpResult` directly rather than hard-coding the
strings — new members may be added in future packages.

### Which computation field is populated

Exactly one of the Layer 2 fields is populated per run, based on
`routing.rule_id`. The mapping is defined in
`app.engine.orchestrator.COMPUTATION_DISPATCH` and is authoritative:

| RuleID | Field populated |
|---|---|
| `R_1060_1` | `direct_asset` |
| `R_338G_1` | `sec338g` |
| `R_338H10_1` | `sec338h10` |
| `R_336E_1` | `sec336e` |
| `R_DE_1` | `disregarded_entity` |
| `R_STOCK_NOELECT` | `stock_no_election` |
| `R_331_LIQ` | `sec331_liq` |
| `R_PSHIP_NOELECT` | `partnership_no_elect` |
| `R_CTB_1` | `ctb` |
| `R_751_HOT_ASSETS` | `sec751` |
| `R_743B_MANDATORY` | `mandatory_743d` |
| `R_743B_ADJUSTMENT` | `sec743b` |

### When `computed` is False

The engine sets `computed = False` in exactly three circumstances:

1. **Route-and-flag only routes** — `routing.rule_id` is in the
   `ROUTE_ONLY` set (routes that classify the deal but have no
   computation module, typically review-required paths). The
   `computation_skipped_reason` carries the routing's
   `review_required_reasons` joined.
2. **Missing dispatch** — `routing.rule_id` is not in
   `COMPUTATION_DISPATCH`. Future RuleIDs added before their
   computation module is wired hit this path. Reason:
   `"No computation module for rule {rule_id}"`.
3. **§743(b) review-required** — the sec743b computation executed but
   returned `review_required=True`, meaning the facts are insufficient
   for an exact adjustment. Reason:
   `"Section 4.5 review_required: exact §743(b) computation not available from current facts."`

In all three cases, `result.warnings` also carries the
`computation_skipped_reason` string for visibility.

Layer 3 (buyer D&A) and Layer 4 (seller tax) do not run when
`computed` is False.

### Exception handling — what run_engine does and does not catch

- **Routing errors** — NOT caught. If the router raises (corrupt
  `TaxInput`, enum mismatches the routing tree didn't anticipate),
  `run_engine` raises. Unicus should wrap `run_engine` in a try/except
  and treat any unhandled exception as an integration bug.
- **Layer 2 computation errors** — NOT caught. If a Section 4
  computation module raises, `run_engine` raises.
- **Layer 3 (buyer D&A) errors** — caught and downgraded. An exception
  in `compute_buyer_da` appends a warning like
  `"Buyer D&A computation error: {exc}"` and leaves `result.buyer_da`
  as `None`. `computed` remains `True`.
- **Layer 4 (seller tax) errors** — caught and downgraded. Same
  pattern: warning appended, `result.seller_tax` is `None`, `computed`
  stays `True`.

**Implication for Unicus UI:** after `run_engine` returns, always
check `result.buyer_da is None` and `result.seller_tax is None`
separately from `result.computed` — a `computed=True` result can still
have missing sublayers. Inspect `result.warnings` for the reason.

### Purity and determinism

`run_engine` is deterministic and pure with respect to `tax_input`. It
does not mutate its input. It does not read disk. Calling it N times
with the same input returns N equivalent `EngineResult` objects (up
to reference equality of the dataclass field values). Signature is
fixed — no new parameters will be added.

Important: "pure" does NOT mean "never raises." As documented above,
routing errors and Layer 2 computation errors propagate. Unicus MUST
wrap `run_engine` in try/except.

---

## 5. Planning mode — `run_scenarios`

When Unicus wants a side-by-side comparison across all available
structures for a deal (instead of one user-selected route):

### Signatures

```python
from app.planning.eligibility import classify_eligibility
from app.planning.scenario_runner import run_scenarios
from app.planning.models import PlanningComparison, PlanningEligibilityResult

def classify_eligibility(ti: TaxInput) -> PlanningEligibilityResult: ...

def run_scenarios(
    ti: TaxInput,
    eligibility: PlanningEligibilityResult,
    deal_id: Optional[str] = None,
    run_id: Optional[str] = None,
) -> PlanningComparison:
    ...
```

### Calling pattern

```python
eligibility = classify_eligibility(tax_input)
if not eligibility.in_scope:
    # Out of planning scope (e.g. asset sale, partnership interest sale
    # in certain shapes). Fall back to single-scenario run_engine.
    return handle_out_of_scope(eligibility)

comparison = run_scenarios(tax_input, eligibility, deal_id=..., run_id=...)
```

### `PlanningComparison` schema

```python
@dataclass
class PlanningComparison:
    eligibility: PlanningEligibilityResult
    scenarios: list[ScenarioComparison]          # one per available route
    consistency_issues: list[ConsistencyIssue]   # Layer 1 + Layer 3 findings
    ranking_by_buyer_npv: list[int]              # indexes into scenarios
    ranking_by_seller_proceeds: list[int]
    deal_id: Optional[str]
    run_id: Optional[str]
```

### `ScenarioComparison` schema (per-route row)

Authoritative source: `app.planning.models.ScenarioComparison`. Every
field below is on the current dataclass; types and defaults mirror
the source.

```python
@dataclass
class ScenarioComparison:
    # Identity
    rule_id: RuleID
    election_type: ElectionType
    display_name: str

    # KPIs — populated when executed is True
    buyer_npv_tax_shield: Decimal             # default ZERO
    seller_after_tax_proceeds: Decimal        # default ZERO
    total_tax_leakage: Decimal                # default ZERO — note name, not `total_leakage`
    step_up_amount: Decimal                   # aggregate inside step-up amount
    step_down_amount: Decimal                 # aggregate step-down (where applicable)

    # Review
    review_required_count: int                # how many review-required reasons fired
    review_required_reasons: list[str]
    warnings: list[str]                       # scenario-level engine warnings

    # KPI completeness (some routes don't populate all seller-side KPIs)
    seller_side_kpis_complete: bool

    # Forward-looking (Unicus U-1 populates):
    assumptions_applied: list[AppliedAssumption]

    # Execution metadata
    executed: bool                            # False when skipped
    skip_reason: Optional[str]

    # Back-reference (Package 10+ populates):
    engine_result_ref: Optional[object]       # the underlying EngineResult
```

Common Unicus pitfalls on this schema:

- The leakage field is `total_tax_leakage`, not `total_leakage`.
- `review_required_count` is a precomputed integer; prefer it over
  `len(review_required_reasons)` because the two can differ when the
  runner deduplicates.
- `warnings` on `ScenarioComparison` is per-scenario and distinct from
  the `EngineResult.warnings` on the underlying `engine_result_ref`.
  Unicus UI typically wants both.
- `executed=False` scenarios have KPI fields at their default ZERO
  values — do NOT display those as "0 NPV" to the reviewer. Check
  `executed` first.

### `ConsistencyIssue` schema

```python
@dataclass
class ConsistencyIssue:
    severity: ConsistencyIssueSeverity   # enum: ERROR | WARN
    rule_name: str                       # machine identifier
    message: str                         # human-readable finding
    fields_involved: list[str]           # TaxInput field names
```

ERROR severity causes scenarios to be skipped. WARN severity does not
block execution — the warning is surfaced on every scenario for
display.

---

## 6. Named defaults catalog

The engine has 20 hardcoded economic constants (tax rate fallbacks,
MACRS recovery periods, §197 life, discount rate, bonus depreciation
rate, projection horizon, etc.). These are cataloged in
`app.shared.named_defaults.ENGINE_DEFAULTS` and rendered in every
output artifact. Unicus should expose this catalog in its UI so
reviewers can see every value the engine can fall back on.

### `NamedDefault` schema

```python
@dataclass
class NamedDefault:
    key: str                  # stable identifier, e.g. "federal_corporate_rate_fallback"
    label: str                # UI-facing label
    current_value: Decimal    # the cataloged default
    value_type: str           # "rate" | "period_years" | "period_months" | "proration_fraction"
    description: str          # what the default controls
    source_note: str          # where the value comes from (spec, module, etc.)
    user_editable: bool       # UI metadata — "conceptually editable" marker
```

**Important semantic distinction on `user_editable`.** The
`user_editable` flag is UI metadata indicating whether the engine
treats the default as policy (potentially changeable) vs. regulatory
structure (never changeable). It does NOT imply there is a `TaxInput`
field that overrides it. The authoritative override mapping is a
separate, smaller set — see below.

### Catalog access

```python
from app.shared.named_defaults import ENGINE_DEFAULTS, get_default

ENGINE_DEFAULTS           # list[NamedDefault] — the full catalog, 20 entries
get_default(key)          # lookup by key, raises KeyError if not found
```

### Complete catalog (20 entries)

| key | value_type | user_editable |
|---|---|---|
| `federal_corporate_rate_fallback` | rate | True |
| `federal_ordinary_rate_fallback` | rate | True |
| `federal_capital_gains_rate_fallback` | rate | True |
| `niit_rate_fallback` | rate | True |
| `buyer_da_discount_rate_fallback` | rate | True |
| `buyer_da_projection_horizon_years` | period_years | True |
| `bonus_depreciation_rate` | rate | True |
| `macrs_recovery_3_year_property` | period_years | False |
| `macrs_recovery_5_year_property` | period_years | False |
| `macrs_recovery_7_year_property` | period_years | False |
| `macrs_recovery_10_year_property` | period_years | False |
| `macrs_recovery_15_year_property` | period_years | False |
| `macrs_recovery_20_year_property` | period_years | False |
| `residential_real_property_recovery_period_years` | period_years | False |
| `nonresidential_real_property_recovery_period_years` | period_years | False |
| `section_197_amortization_period_years` | period_years | False |
| `missing_transaction_date_full_year_proration` | proration_fraction | True |
| `mid_month_convention_half_month` | proration_fraction | False |
| `mid_month_convention_months_in_year` | period_months | False |
| `inferred_default_macrs_recovery_period_years` | period_years | True |

Prefer reading from `ENGINE_DEFAULTS` at runtime rather than hardcoding
this list — new entries may be added additively.

### Computing the effective manifest

Use the public helper to get per-run effective values with override
flags:

```python
from app.planning.sufficiency import build_manifest_defaults

manifest = build_manifest_defaults(tax_input)   # list[ManifestDefault]
```

### TaxInput override mapping — only five defaults bind through TaxInput

Despite seven entries being marked `user_editable=True`, only **five**
have a corresponding `TaxInput` field that overrides the cataloged
value at engine runtime. The mapping is in
`app.planning.sufficiency._DEFAULT_TO_TAXINPUT_ATTR`:

| Default key | TaxInput field that overrides it |
|---|---|
| `federal_corporate_rate_fallback` | `TaxInput.federal_corporate_rate` |
| `federal_ordinary_rate_fallback` | `TaxInput.federal_ordinary_rate` |
| `federal_capital_gains_rate_fallback` | `TaxInput.federal_capital_gains_rate` |
| `niit_rate_fallback` | `TaxInput.niit_rate` |
| `buyer_da_discount_rate_fallback` | `TaxInput.discount_rate` |

The other two `user_editable=True` entries —
`buyer_da_projection_horizon_years`, `bonus_depreciation_rate`,
`missing_transaction_date_full_year_proration`, and
`inferred_default_macrs_recovery_period_years` — have no TaxInput
override path today. Unicus can surface them as "editable in the
manifest view" for policy/configuration purposes, but changing the
displayed value will NOT change engine behavior in the current release.

### Structural constants that never override

The 15 `user_editable=False` entries are regulatory-structural
constants (MACRS statutory lives, §197 amortization period, mid-month
convention factors, etc.). These always bind silently; showing them
in the manifest preserves audit-defensibility but they are never
overridable.

---

## 7. Assumption-propagation protocol

Unicus U-1 extracts facts from documents and produces assumption
objects that flow through to output memos. The engine exposes two
dataclass shapes for this, serving different layers. **They are NOT
interchangeable** — populate the correct one for each attach point.

### Two attach points, two shapes

| Attach point | Dataclass | Use when |
|---|---|---|
| `SufficiencyReport.manifest_assumptions` (via `check_sufficiency(applied_assumptions=...)`) | `app.planning.sufficiency_report.ManifestAssumption` | Pre-run manifest UI, single-scenario and planning-mode memos alike. **U-1's primary target.** |
| `ScenarioComparison.assumptions_applied` (populated by planning scenario runner internals) | `app.planning.models.AppliedAssumption` | Per-scenario planning output. Build 3 legacy shape, pre-dates Unicus. |

Unicus U-1 SHOULD populate `ManifestAssumption` via `check_sufficiency`.
The `AppliedAssumption` path is primarily for Build 3 internals; only
populate it directly if Unicus is extending the planning scenario
runner.

### Side-by-side field contract

| Semantic field | `ManifestAssumption` | `AppliedAssumption` |
|---|---|---|
| Field-name it fills | `field_attribute: str` (may be `""`) | `field_name: str` (required) |
| Human label | `label: str` | (none — use `field_name` or derive UI-side) |
| Assumed value | `assumed_value: str` | `assumed_value: str` |
| Source | `source: str` — literals `"extraction"` / `"inference"` / `"defaulted"` / `"user_confirmed"` | `source: AssumptionSource` enum; `.value` is `"extracted"` / `"inferred"` / `"defaulted"` / `"user_confirmed"` |
| Confidence | `confidence: str` — literals `"high"` / `"medium"` / `"low"` / `"confirmed"` | `confidence: Decimal` — 0.0 to 1.0 |
| Editable in UI | `editable: bool` | (no field — renderer defaults to True) |
| Rationale / source refs | (not on the contract object — Unicus-side metadata) | `rationale: str`, `source_refs: list[str]` |

### Critical vocabulary difference

The source-value strings are NOT the same across the two shapes:

- `ManifestAssumption.source == "extraction"` (noun)
- `AppliedAssumption.source.value == "extracted"` (past participle)

This is a legacy divergence. The renderer duck-types across both, but
Unicus code that inspects these fields must match the shape.

### What the engine does with these fields

**None of them affect computation.** `source`, `confidence`, and
`editable` are display and provenance metadata only — they do not
enter routing, sufficiency blocking, or tax math. The engine reads
`assumed_value` indirectly through the `TaxInput` that was validated
before `check_sufficiency` was called; the `ManifestAssumption` object
itself is for UI/audit rendering, not for re-injecting values into
the run.

If Unicus U-1 decides a value with high confidence, it should set the
`TaxInput` field directly AND surface the decision as a
`ManifestAssumption` so the reviewer can see the provenance.

### Source values — semantics

- **`extraction`** / **`extracted`** — value pulled from a document
  (CIM, LOI, SPA, etc.) by U-1's extraction pipeline.
- **`inference`** / **`inferred`** — value derived by U-1 from other
  extracted facts. Example: `percent_acquired=100` inferred from
  "purchaser will acquire all issued and outstanding shares."
- **`defaulted`** — no document signal; U-1 applied a conservative
  fallback.
- **`user_confirmed`** — locked by the reviewer during intake. For
  `ManifestAssumption`, `editable` must be `False` when this is the
  source.

### Reference implementation

The fake assumption producer at
`tests/utils/fake_assumption_producer.py` ships five canonical
patterns (`extracted_high`, `extracted_low`, `defaulted`, `inferred`,
`user_confirmed`) with factories for both dataclass shapes. Unicus
U-1 MUST produce `ManifestAssumption` instances that pass the
rendering round-trip — the easiest way to verify is:

```python
from app.outputs.assumptions_renderer import render_assumptions_markdown
from app.shared.models import TaxInput

# U-1 produces the list
u1_assumptions = unicus_u1.extract(deal_docs)

# Must render cleanly alongside a TaxInput
md = render_assumptions_markdown(
    tax_input,
    applied_assumptions=u1_assumptions,
)
# If this raises or renders "<unknown>" in the label column, U-1 is
# producing non-conforming objects.
```

---

## 8. Output builders

### Memo builders

```python
from app.outputs.memo_builder import build_internal_memo, build_client_memo
from app.outputs.planning_memo_builder import build_planning_memo

def build_internal_memo(engine_result, tax_input) -> str: ...
def build_client_memo(engine_result, tax_input) -> str: ...
def build_planning_memo(comparison, tax_input=None) -> str: ...
```

All three return markdown. The internal memo includes full audit
sections (decision trace, consistency findings, run metadata); the
client memo is a filtered version for external delivery; the planning
memo renders the multi-scenario comparison with aggregated applied
assumptions and a "How This Was Computed" decision-trace section.

### Workbook builder

```python
from app.outputs.workbook_builder import build_workbook

def build_workbook(engine_result, tax_input, output_path: str, *, ...) -> None:
    ...
```

Writes a `.xlsx` to `output_path` with 4-5 tabs:

| Tab | Name | Contents |
|---|---|---|
| 1 | Inputs_Assumptions | TaxInput fields, display values |
| 2 | Buyer_DA | Year-by-year D&A schedule, NPV |
| 3 | Seller_Cost | Character-bucket seller tax computation |
| 4 | Sources_Assumptions_Audit | Decision trace, assumptions used (full catalog), warnings, review reasons |
| 5 | Planning_Comparison (optional) | Only when planning kwargs supplied |

The workbook is the durable audit artifact. Unicus may link to it from
the UI or attach it to the deal record.

### Shared rendering helpers

Two helpers are publicly importable for Unicus code that wants to
build custom surfaces:

```python
from app.outputs.assumptions_renderer import (
    render_assumptions_markdown,
    render_assumptions_rows,
)
from app.outputs.decision_trace_renderer import (
    render_decision_trace_markdown,
    render_decision_trace_rows,
    DecisionTraceRow,
)
```

All four are pure functions accepting the relevant dataclass(es) plus
optional heading/level controls. Returned strings are markdown;
returned rows are tuples or `DecisionTraceRow` instances suitable for
Excel cell rendering.

---

## 9. Stability guarantees

### Stable (will not change without a major-version bump)

- `run_engine(tax_input)` signature
- `EngineResult` top-level field names
- `TaxInput` field names that currently exist
- `RuleID` enum values (new rules may be added; existing values are frozen). Unicus code that branches on `RuleID` MUST handle unknown future values gracefully — e.g. render the raw `rule_id.value` string and surface the deal for human review rather than crashing on an unrecognized enum member.
- `ValidationError.code` values listed in §2 — the set of codes shown
  is stable within a major version. Codes may be ADDED (in which case
  Unicus UI should fall back to a generic "validation error" display
  for unrecognized codes) but existing codes will not be renamed or
  removed without a major-version bump.
- `ManifestAssumption.source` allowed values listed in §7
- Workbook tab names (Tab 1-4 always; Tab 5 when planning is invoked)

### Additive (new fields may appear; existing fields are stable)

- `EngineResult` — new optional fields may be added (as `named_defaults_used`
  was in Package 15). Existing field names and types are frozen.
- `TaxInput` — new optional fields may be added. Existing field names
  and types are frozen.
- `SufficiencyReport` — new optional fields may be added.
- `NamedDefault` catalog — new entries may be added; existing keys and
  values are frozen within a major version except for deliberate
  alignment (e.g. the Package 16 discount-rate 0.10 → 0.08).

### Not stable (internal, subject to change)

- Private helpers prefixed with `_`
- Per-rule computation result dataclasses (`Sec338h10Result`, etc.) —
  structure may evolve; Unicus should read from the memo/workbook
  rather than parsing these directly
- Internal module layout (file paths may change; import paths in this
  document are authoritative)

### How to track changes

- Every package that ships bumps the drafting-brief (`claude-md-drafting-brief.md`)
  with a version number. Unicus should pin against a specific drafting-brief
  version and upgrade intentionally.
- Breaking changes are documented in `CLAUDE.md` §3 build status and
  in the drafting-brief §13 change log.
- The release check script (`scripts/release_check.py`) is the
  machine-readable stability gate — 28 gates today, extending as new
  packages land. A clean run means the contracts in this document hold.

---

## 10. Runtime expectations

- **Determinism** — Given identical `TaxInput`, the engine produces
  identical outputs. No randomness, no clock reads inside computation
  modules.
- **Performance** — A single `run_engine` call completes in under 100ms
  for typical inputs. `run_scenarios` scales linearly with the number
  of available routes (max ~12 today).
- **Memory** — Everything runs in-process. No shared state between
  runs. Safe to parallelize at the deal level.
- **Error handling** — The engine has three tiers of error handling:
  (1) structural problems in the input are surfaced via
  `ValidationError` from `validate_and_normalize`; (2) tax-law
  consistency issues are surfaced via `consistency_issues` on the
  planning path; (3) routing flags are surfaced via
  `review_required_reasons` on `RoutingResult`. Beyond these, Layer 2
  computation modules and the router itself MAY raise — Unicus MUST
  wrap `run_engine` in try/except. Layer 3 (buyer D&A) and Layer 4
  (seller tax) exceptions are caught and downgraded to warnings; see
  §4 "Exception handling" for the precise contract.
- **Python version** — 3.12+. Uses only standard library plus
  openpyxl (workbook) and pytest (tests). No external services.

---

## 11. Where to look for more

- **`CLAUDE.md`** — the app behavior contract, §5 covers each layer in
  narrative form
- **`claude-md-drafting-brief.md`** §13 — the decision log; every
  contract in this document has a corresponding entry explaining why
  it is shaped the way it is
- **`docs/unicus-integration-brief.md`** — narrative companion to this
  spec
- **`tests/utils/fake_assumption_producer.py`** — reference
  implementation for U-1 assumption objects
- **`scripts/release_check.py`** — the source of truth for what passes
  today

---

## 12. Open items (for Unicus team to flag)

This section records known questions and deferred items. Populate as
issues arise during implementation.

- **`AppliedAssumption` vs `ManifestAssumption`** — Unicus U-1 SHOULD
  produce the latter; the former is Build 3 legacy. If U-1 also needs
  to populate `ScenarioComparison.assumptions_applied`, use
  `AppliedAssumption`. Note: `AppliedAssumption` has no `editable`
  field — the renderer defaults to editable when rendering that shape.
- **R_CTB_1 conditional blockers** — the CTB rule has no required
  fields in the Package 15 catalog today; the taxable branch should
  inherit R_331_LIQ blockers but this is deferred to Package 19. For
  now, Unicus can assume CTB will always appear runnable from the
  sufficiency report and will surface branch-specific issues at
  run-time.
- **BlueJ Q4(e) pin test** — one deferred test from Package 14 that
  does not affect Unicus integration.
- **`TaxInput.discount_rate` semantics** — Package 16 aligned the
  fallback 0.10 → 0.08 so the fallback no longer creates a phantom
  override. If Unicus surfaces discount rate in its UI, default to
  0.08 for consistency with the engine.
