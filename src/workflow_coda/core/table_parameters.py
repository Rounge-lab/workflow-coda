"""Shared inference and formatting parameters for core tables."""

from dataclasses import dataclass

from ..components import ComponentParameters
from .table_values import missing_tokens

TABLE_VALUE_PARAMETERS: frozenset[str] = frozenset(
    {
        "round_digits",
        "na_values",
        "keep_default_na",
    }
)


@dataclass(frozen=True, slots=True)
class TableValuePolicy:
    """Formatting and missing-value inference shared by both tables.

    Source cell text is preserved independently of these policies.
    Whitespace-only fields are always classified as missing.
    """

    round_digits: int | None = None
    na_values: tuple[str, ...] = ()
    keep_default_na: bool = True

    @property
    def na_tokens(self) -> frozenset[str]:
        """The effective, normalized missing-value vocabulary."""
        return missing_tokens(
            self.na_values,
            keep_default_na=self.keep_default_na,
        )


def parse_table_value_policy(
    component_id: str,
    parameters: ComponentParameters,
) -> TableValuePolicy:
    """Validate shared parameters before reading artifact data.

    This parser handles only its own vocabulary. The component adapter
    remains responsible for rejecting unknown parameter keys.
    """
    round_digits = parameters.get("round_digits")
    if round_digits is not None and (
        isinstance(round_digits, bool)
        or not isinstance(round_digits, int)
        or round_digits < 0
    ):
        raise ValueError(
            f"{component_id}: parameter 'round_digits' must be a "
            f"non-negative integer or null, got {round_digits!r} — "
            "use e.g. 2, or omit it to preserve source formatting"
        )

    keep_default_na = parameters.get("keep_default_na", True)
    if not isinstance(keep_default_na, bool):
        raise ValueError(
            f"{component_id}: parameter 'keep_default_na' must be "
            f"a boolean, got {keep_default_na!r} — "
            "use true or false"
        )

    raw_na_values = parameters.get("na_values", [])
    if not isinstance(raw_na_values, list):
        raise ValueError(
            f"{component_id}: parameter 'na_values' must be a list "
            f"of strings, got {raw_na_values!r} — "
            "use e.g. ['Unavailable', 'Not reported']"
        )

    na_values: list[str] = []
    for position, value in enumerate(raw_na_values, start=1):
        if not isinstance(value, str):
            raise ValueError(
                f"{component_id}: parameter 'na_values' item "
                f"{position} must be a string, got {value!r} — "
                "missing-value markers are compared with cell text"
            )
        na_values.append(value)

    return TableValuePolicy(
        round_digits=round_digits,
        na_values=tuple(na_values),
        keep_default_na=keep_default_na,
    )
