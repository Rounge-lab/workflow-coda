"""Shared table-value inference and presentation.

Missing-value classification and rounding never replace source text.
Numeric inference accepts finite decimal numbers only: no units,
percent suffixes, thousands separators, or numeric prefixes.
"""

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from typing import Final

DEFAULT_NA_VALUES: Final[frozenset[str]] = frozenset(
    {
        "",
        "#N/A",
        "#N/A N/A",
        "#NA",
        "-1.#IND",
        "-1.#QNAN",
        "-NaN",
        "-nan",
        "1.#IND",
        "1.#QNAN",
        "<NA>",
        "N/A",
        "NA",
        "NULL",
        "NaN",
        "None",
        "n/a",
        "nan",
        "null",
    }
)
"""Core's fixed pandas-like missing-value convention.

Matching is case-sensitive after stripping surrounding whitespace.
Whitespace-only fields are always missing, independently of this set.
"""


_NUMBER: Final[re.Pattern[str]] = re.compile(
    r"^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)"
    r"(?:[eE][+-]?[0-9]+)?$"
)


@dataclass(frozen=True, slots=True)
class TableValue:
    """One source cell and its inferred numeric/missing metadata."""

    text: str
    number: Decimal | None
    missing: bool


def missing_tokens(
    na_values: tuple[str, ...] = (),
    *,
    keep_default_na: bool = True,
) -> frozenset[str]:
    """Build the inference vocabulary without changing source cells."""
    custom = frozenset(value.strip() for value in na_values)
    return custom | DEFAULT_NA_VALUES if keep_default_na else custom


def infer_value(
    text: str,
    *,
    na_tokens: frozenset[str] = DEFAULT_NA_VALUES,
) -> TableValue:
    """Classify source text without coercing non-numeric content."""
    stripped = text.strip()
    if not stripped or stripped in na_tokens:
        return TableValue(text=text, number=None, missing=True)

    if _NUMBER.fullmatch(stripped) is None:
        return TableValue(text=text, number=None, missing=False)

    number = Decimal(stripped)
    return TableValue(
        text=text,
        number=number if number.is_finite() else None,
        missing=False,
    )


def column_type(values: tuple[TableValue, ...]) -> str:
    """Numeric only with finite evidence and no non-missing text."""
    seen_number = False
    for value in values:
        if value.missing:
            continue
        if value.number is None:
            return "text"
        seen_number = True
    return "numeric" if seen_number else "text"


def display_value(
    value: TableValue,
    round_digits: int | None = None,
) -> str:
    """Optionally round numeric display using decimal half-even rounding.

    Explicit rounding emits at most the requested decimal places,
    without exceeding the source number's decimal precision.
    Missing values and non-numeric text remain verbatim.
    """
    if round_digits is not None and (
        isinstance(round_digits, bool)
        or not isinstance(round_digits, int)
        or round_digits < 0
    ):
        raise ValueError("table: 'round_digits' must be a non-negative integer or null")

    if round_digits is None or value.number is None:
        return value.text

    number = value.number
    source_digits = max(0, -int(number.as_tuple().exponent))
    display_digits = min(round_digits, source_digits)
    quantum = Decimal((0, (1,), -display_digits))

    # Quantization may need more precision than the ambient decimal
    # context, especially for large integer source values.
    with localcontext() as context:
        context.prec = (
            max(
                len(number.as_tuple().digits),
                number.adjusted() + 1,
                1,
            )
            + display_digits
            + 2
        )
        rounded = number.quantize(quantum, rounding=ROUND_HALF_EVEN)

    # Do not display a negative zero introduced by rounding.
    if rounded.is_zero():
        rounded = rounded.copy_abs()

    return format(rounded, f".{display_digits}f")
