"""
Tests for pre-run input validation (Package 15).

Covers:
- Pass-through behavior: an already-assembled TaxInput is range-checked but
  not restructured.
- Dict → TaxInput coercion for Decimals, enums, bools, dates, asset classes,
  shareholders, and integers.
- Range checks for percent fields (0–100), rate fields (0.0–1.0), and
  non-negative economic fields.
- Soft-error semantics: an invalid scalar never raises; it accumulates as a
  structured ValidationError while the best-effort TaxInput comes back.
- Separation of concerns: this module checks structure and ranges, NOT tax-
  law consistency (which belongs to app/planning/consistency.py).
"""
import os
import sys
from datetime import date
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.shared.decimal_utils import ZERO
from app.shared.enums import (
    ElectionType,
    EntityType,
    PartnershipAllocationMethod,
    SellerType,
    TransactionForm,
)
from app.shared.input_validation import (
    ValidationError,
    has_errors,
    validate_and_normalize,
)
from app.shared.models import AssetDetail, ShareholderDetail, TaxInput


# ---------------------------------------------------------------------------
# Pass-through
# ---------------------------------------------------------------------------

def test_taxinput_passthrough_produces_no_errors_for_valid_input():
    ti, errors = validate_and_normalize(
        TaxInput(purchase_price=Decimal("50000000"), percent_acquired=Decimal("100"))
    )
    assert not errors
    assert ti.purchase_price == Decimal("50000000")
    print("  PASS: valid TaxInput passes through with zero errors")


def test_taxinput_passthrough_is_defensive_copy():
    original = TaxInput(purchase_price=Decimal("1"))
    returned, _ = validate_and_normalize(original)
    assert returned is not original, "validate_and_normalize must not return the same instance"
    print("  PASS: validate_and_normalize returns a defensive copy")


def test_invalid_top_level_type_yields_structured_error():
    ti, errors = validate_and_normalize("not a payload")  # type: ignore[arg-type]
    assert any(e.code == "invalid_input_type" for e in errors)
    assert isinstance(ti, TaxInput)  # falls back to default TaxInput
    print("  PASS: non-dict non-TaxInput input yields structured error")


# ---------------------------------------------------------------------------
# Dict coercion
# ---------------------------------------------------------------------------

def test_string_decimals_are_coerced():
    ti, errors = validate_and_normalize(
        {
            "purchase_price": "50000000",
            "liabilities_assumed": "2000000.50",
            "percent_acquired": "75",
        }
    )
    assert not has_errors(errors)
    assert ti.purchase_price == Decimal("50000000")
    assert ti.liabilities_assumed == Decimal("2000000.50")
    assert ti.percent_acquired == Decimal("75")
    print("  PASS: string Decimal values coerce cleanly")


def test_bad_decimal_value_accumulates_error_and_falls_back():
    ti, errors = validate_and_normalize(
        {"purchase_price": "not_a_number", "percent_acquired": Decimal("80")}
    )
    assert any(
        e.attribute == "purchase_price" and e.code == "type_coercion_failed"
        for e in errors
    )
    # purchase_price falls back to default; other fields still coerce.
    assert ti.percent_acquired == Decimal("80")
    print("  PASS: invalid Decimal accumulates error, other fields still coerce")


def test_enum_string_values_coerce_to_members():
    ti, errors = validate_and_normalize(
        {
            "transaction_form": "stock_sale",
            "target_entity_type": "c_corp",
            "buyer_entity_type": "c_corp",
            "seller_type": "individual",
            "election_made": "338h10",
        }
    )
    assert not has_errors(errors)
    assert ti.transaction_form == TransactionForm.STOCK_SALE
    assert ti.target_entity_type == EntityType.C_CORP
    assert ti.seller_type == SellerType.INDIVIDUAL
    assert ti.election_made == ElectionType.SEC_338H10
    print("  PASS: enum string values coerce to enum members")


def test_invalid_enum_value_yields_error_with_valid_choices_listed():
    ti, errors = validate_and_normalize({"transaction_form": "not_a_form"})
    match = next((e for e in errors if e.attribute == "transaction_form"), None)
    assert match is not None
    assert match.code == "invalid_enum_value"
    assert "asset_sale" in match.message or "stock_sale" in match.message
    print("  PASS: invalid enum error message lists valid choices")


def test_bool_coercion_accepts_common_forms():
    ti, errors = validate_and_normalize(
        {
            "related_party_status": "yes",
            "consolidated_group_status": "false",
            "s_corp_all_shareholder_consent": 1,
            "trade_or_business_flag": True,
        }
    )
    assert not has_errors(errors)
    assert ti.related_party_status is True
    assert ti.consolidated_group_status is False
    assert ti.s_corp_all_shareholder_consent is True
    assert ti.trade_or_business_flag is True
    print("  PASS: bool coercion accepts yes/no, true/false, 1/0, and native bool")


def test_bool_rejects_truthy_string_like_maybe():
    ti, errors = validate_and_normalize({"related_party_status": "maybe"})
    assert any(
        e.attribute == "related_party_status" and e.code == "invalid_bool_value"
        for e in errors
    )
    print("  PASS: ambiguous bool values surface as structured errors")


def test_decimal_rejects_bool():
    # A True/False passed where a Decimal is expected must not silently
    # become Decimal(1)/Decimal(0); this is a common JSON payload gotcha.
    ti, errors = validate_and_normalize({"purchase_price": True})
    assert any(
        e.attribute == "purchase_price" and e.code == "type_coercion_failed"
        for e in errors
    )
    print("  PASS: bool is rejected where Decimal is expected")


def test_iso_date_string_coerces():
    ti, errors = validate_and_normalize({"transaction_date": "2026-06-15"})
    assert not has_errors(errors)
    assert ti.transaction_date == date(2026, 6, 15)
    print("  PASS: ISO date string coerces to date object")


def test_bad_date_yields_error():
    ti, errors = validate_and_normalize({"transaction_date": "not-a-date"})
    assert any(
        e.attribute == "transaction_date" and e.code == "invalid_date_value"
        for e in errors
    )
    print("  PASS: bad date accumulates structured error")


def test_integer_coercion_for_transaction_year():
    ti, errors = validate_and_normalize({"transaction_year": "2026"})
    assert not has_errors(errors)
    assert ti.transaction_year == 2026
    print("  PASS: string integer coerces cleanly for transaction_year")


def test_asset_classes_list_of_dicts_normalizes():
    ti, errors = validate_and_normalize(
        {
            "asset_classes": [
                {
                    "class": "I",
                    "fmv": "1000000",
                    "tax_basis": "500000",
                    "description": "cash",
                },
                {
                    "asset_class": "V",
                    "fmv": "25000000",
                    "tax_basis": "10000000",
                    "macrs_class": "7_year",
                },
            ]
        }
    )
    assert not has_errors(errors)
    assert len(ti.asset_classes) == 2
    assert ti.asset_classes[0].asset_class == "I"
    assert ti.asset_classes[0].fmv == Decimal("1000000")
    assert ti.asset_classes[1].macrs_class == "7_year"
    print("  PASS: asset_classes list of dicts normalizes to AssetDetail")


def test_asset_classes_non_list_yields_structured_error():
    ti, errors = validate_and_normalize({"asset_classes": "not a list"})
    assert any(
        e.attribute == "asset_classes" and e.code == "invalid_structure" for e in errors
    )
    print("  PASS: non-list asset_classes yields structured error")


def test_shareholder_list_of_dicts_normalizes():
    ti, errors = validate_and_normalize(
        {
            "shareholder_list": [
                {"name": "Alice", "pct": "60", "stock_basis": "1000"},
                {"name": "Bob", "pct": "40", "stock_basis": "500"},
            ]
        }
    )
    assert not has_errors(errors)
    assert len(ti.shareholder_list) == 2
    assert ti.shareholder_list[0].name == "Alice"
    assert ti.shareholder_list[0].pct == Decimal("60")
    print("  PASS: shareholder_list of dicts normalizes to ShareholderDetail")


def test_unknown_field_produces_warning_not_error():
    ti, errors = validate_and_normalize(
        {"purchase_price": "100", "totally_made_up_field": "anything"}
    )
    unknown = [e for e in errors if e.attribute == "totally_made_up_field"]
    assert unknown and unknown[0].severity == "warning"
    # purchase_price still coerces.
    assert ti.purchase_price == Decimal("100")
    print("  PASS: unknown field yields warning, not error")


# ---------------------------------------------------------------------------
# Range checks
# ---------------------------------------------------------------------------

def test_percent_field_above_100_is_out_of_range():
    ti, errors = validate_and_normalize({"percent_acquired": "150"})
    match = [e for e in errors if e.attribute == "percent_acquired"]
    assert match and match[0].code == "out_of_range"
    print("  PASS: percent_acquired > 100 flagged as out_of_range")


def test_percent_field_negative_is_out_of_range():
    ti, errors = validate_and_normalize({"seller_rollover_pct": "-5"})
    match = [e for e in errors if e.attribute == "seller_rollover_pct"]
    assert match and match[0].code == "out_of_range"
    print("  PASS: negative percent flagged as out_of_range")


def test_rate_above_one_is_out_of_range():
    # Common mistake: supplying 21 for 21% instead of 0.21.
    ti, errors = validate_and_normalize({"federal_corporate_rate": "21"})
    match = [e for e in errors if e.attribute == "federal_corporate_rate"]
    assert match and match[0].code == "out_of_range"
    assert "decimals" in match[0].message
    print("  PASS: rate > 1.0 flagged with 'supply decimals' guidance")


def test_negative_decimal_for_nonneg_field_is_error():
    ti, errors = validate_and_normalize({"liabilities_assumed": "-100"})
    match = [e for e in errors if e.attribute == "liabilities_assumed"]
    assert match and match[0].code == "out_of_range"
    print("  PASS: negative non-negative-only field flagged as out_of_range")


def test_zero_purchase_price_is_warning_not_error():
    ti, errors = validate_and_normalize({})
    match = [e for e in errors if e.attribute == "purchase_price"]
    assert match and match[0].severity == "warning"
    assert match[0].code == "zero_value_suspicious"
    print("  PASS: zero purchase_price is a warning, not an error")


def test_valid_full_payload_round_trips_with_no_errors():
    # A fully-valid deal payload should come out with zero errors, zero
    # warnings, and every expected field populated.
    ti, errors = validate_and_normalize(
        {
            "transaction_form": "stock_sale",
            "target_entity_type": "c_corp",
            "buyer_entity_type": "c_corp",
            "seller_type": "individual",
            "percent_acquired": "100",
            "election_made": "338h10",
            "purchase_price": "50000000",
            "liabilities_assumed": "2000000",
            "transaction_costs_buyer": "500000",
            "discount_rate": "0.08",
            "federal_corporate_rate": "0.21",
            "transaction_year": "2026",
            "asset_classes": [
                {"class": "I", "fmv": "100000", "tax_basis": "100000"},
                {"class": "V", "fmv": "30000000", "tax_basis": "10000000"},
            ],
            "shareholder_list": [
                {"name": "Alpha LLC", "pct": "100", "stock_basis": "5000000"}
            ],
            "related_party_status": False,
        }
    )
    assert not errors, f"unexpected errors: {[(e.attribute, e.code) for e in errors]}"
    assert ti.purchase_price == Decimal("50000000")
    assert ti.election_made == ElectionType.SEC_338H10
    assert len(ti.asset_classes) == 2
    assert ti.shareholder_list[0].name == "Alpha LLC"
    print("  PASS: full valid payload round-trips with zero errors")


# ---------------------------------------------------------------------------
# Error reporter helper
# ---------------------------------------------------------------------------

def test_has_errors_partitions_on_severity():
    errs = [
        ValidationError("a", "error", "x", "m", "v"),
        ValidationError("b", "warning", "y", "m", "v"),
    ]
    assert has_errors(errs) is True
    assert has_errors([errs[1]]) is False
    assert has_errors([]) is False
    print("  PASS: has_errors partitions on severity correctly")


# ---------------------------------------------------------------------------
# Separation of concerns
# ---------------------------------------------------------------------------

def test_does_not_duplicate_consistency_validator():
    # §338(h)(10) on a partnership target is a tax-law inconsistency, not a
    # structural/range error. This module should accept the structurally-
    # valid payload without complaint — the consistency validator is
    # responsible for flagging the regime mismatch.
    ti, errors = validate_and_normalize(
        {
            "transaction_form": "stock_sale",
            "target_entity_type": "partnership",  # structurally valid enum
            "buyer_entity_type": "c_corp",
            "election_made": "338h10",  # regime mismatch — not this module's job
            "purchase_price": "1000000",
        }
    )
    assert not has_errors(errors), (
        "Regime mismatches must be deferred to app/planning/consistency.py, "
        "not flagged as structural errors here."
    )
    print("  PASS: tax-law consistency is deferred to the consistency validator")


# ---------------------------------------------------------------------------
# Test runner
# ---------------------------------------------------------------------------

def main():
    print("\n=== PACKAGE 15 — INPUT VALIDATION TESTS ===\n")
    tests = [
        test_taxinput_passthrough_produces_no_errors_for_valid_input,
        test_taxinput_passthrough_is_defensive_copy,
        test_invalid_top_level_type_yields_structured_error,
        test_string_decimals_are_coerced,
        test_bad_decimal_value_accumulates_error_and_falls_back,
        test_enum_string_values_coerce_to_members,
        test_invalid_enum_value_yields_error_with_valid_choices_listed,
        test_bool_coercion_accepts_common_forms,
        test_bool_rejects_truthy_string_like_maybe,
        test_decimal_rejects_bool,
        test_iso_date_string_coerces,
        test_bad_date_yields_error,
        test_integer_coercion_for_transaction_year,
        test_asset_classes_list_of_dicts_normalizes,
        test_asset_classes_non_list_yields_structured_error,
        test_shareholder_list_of_dicts_normalizes,
        test_unknown_field_produces_warning_not_error,
        test_percent_field_above_100_is_out_of_range,
        test_percent_field_negative_is_out_of_range,
        test_rate_above_one_is_out_of_range,
        test_negative_decimal_for_nonneg_field_is_error,
        test_zero_purchase_price_is_warning_not_error,
        test_valid_full_payload_round_trips_with_no_errors,
        test_has_errors_partitions_on_severity,
        test_does_not_duplicate_consistency_validator,
    ]
    passed = failed = 0
    for t in tests:
        try:
            t()
            passed += 1
        except AssertionError as e:
            print(f"  FAIL: {t.__name__}: {e}")
            failed += 1
        except Exception as e:
            print(f"  ERROR: {t.__name__}: {type(e).__name__}: {e}")
            failed += 1
    print(f"\n=== RESULTS: {passed} passed, {failed} failed out of {len(tests)} ===")
    if failed == 0:
        print("ALL PACKAGE 15 INPUT VALIDATION TESTS PASSED ✅")
    return failed == 0


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
