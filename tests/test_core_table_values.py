from decimal import Decimal
from typing import cast

import pytest

from workflow_coda.core.table_values import (
    column_type,
    display_value,
    infer_value,
    missing_tokens,
)


@pytest.mark.parametrize(
    "text",
    ["", "   ", "NA", " NaN ", "NULL", "<NA>", "#N/A"],
)
def test_default_missing_values_preserve_text(text: str) -> None:
    value = infer_value(text)
    assert value.missing
    assert value.number is None
    assert value.text == text
    assert display_value(value, 2) == text


def test_numeric_column_ignores_missing_values() -> None:
    values = tuple(infer_value(text) for text in ("1", "NA", "2.5"))
    assert column_type(values) == "numeric"


def test_all_missing_column_has_no_numeric_evidence() -> None:
    values = tuple(infer_value(text) for text in ("", "NaN", "NULL"))
    assert column_type(values) == "text"


@pytest.mark.parametrize(
    "text",
    ["unknown", "inf", "-inf", "95%", "1,000", "10 bp", "1_000"],
)
def test_non_numeric_text_prevents_numeric_column(text: str) -> None:
    values = tuple(infer_value(cell) for cell in ("1", text, "2"))
    assert column_type(values) == "text"


def test_custom_missing_values() -> None:
    tokens = missing_tokens(("Unavailable", "Not reported"))
    value = infer_value("Unavailable", na_tokens=tokens)
    assert value.missing
    assert value.text == "Unavailable"


def test_default_na_can_be_disabled() -> None:
    tokens = missing_tokens(keep_default_na=False)
    assert not infer_value("NA", na_tokens=tokens).missing
    assert infer_value("   ", na_tokens=tokens).missing


def test_missing_matching_is_case_sensitive() -> None:
    assert infer_value("NA").missing
    assert not infer_value("na").missing


def test_zero_is_numeric_not_missing() -> None:
    value = infer_value("0")
    assert not value.missing
    assert value.number == Decimal(0)


def test_rounding_preserves_original_numeric_value() -> None:
    value = infer_value("1.23456")
    assert display_value(value, 2) == "1.23"
    assert value.text == "1.23456"
    assert value.number == Decimal("1.23456")


def test_rounding_uses_half_even() -> None:
    assert display_value(infer_value("1.225"), 2) == "1.22"
    assert display_value(infer_value("1.235"), 2) == "1.24"


def test_rounding_preserves_large_integer_precision() -> None:
    value = infer_value("9007199254740993")
    assert display_value(value, 0) == "9007199254740993"


def test_rounding_scientific_notation() -> None:
    assert display_value(infer_value("1.25e-3"), 4) == "0.0012"


def test_rounding_normalizes_negative_zero() -> None:
    assert display_value(infer_value("-0.001"), 2) == "0.00"


def test_omitted_rounding_preserves_formatting() -> None:
    assert display_value(infer_value(" 1.2300 ")) == " 1.2300 "


@pytest.mark.parametrize("digits", [True, -1, 1.5, "2"])
def test_invalid_round_digits(digits: object) -> None:
    # Deliberately bypass static typing to test runtime validation.
    # cast does not convert the value at runtime.
    with pytest.raises(ValueError, match="round_digits"):
        display_value(infer_value("1"), cast(int | None, digits))


@pytest.mark.parametrize(
    ("source", "round_digits", "expected"),
    [
        ("12", 3, "12"),
        ("12.3", 3, "12.3"),
        ("12.30", 3, "12.30"),
        ("12.3000", 3, "12.300"),
        ("12.3456", 2, "12.35"),
        ("12.345", 2, "12.34"),  # Half-even rounding.
        ("12.355", 2, "12.36"),
        ("9.999", 2, "10.00"),  # Carry into the integer part.
        ("12.3", 0, "12"),
        ("-0.004", 2, "0.00"),
        ("0", 3, "0"),
        ("0.0", 3, "0.0"),
        ("1.2e-3", 4, "0.0012"),
        ("1.2e-3", 3, "0.001"),
        ("1.2e3", 3, "1200"),
        (" 12.3000 ", None, " 12.3000 "),
        ("NA", 2, "NA"),
        ("text", 2, "text"),
    ],
)
def test_display_value_caps_decimal_places(
    source: str,
    round_digits: int | None,
    expected: str,
) -> None:
    value = infer_value(source)

    assert display_value(value, round_digits) == expected
    assert value.text == source
