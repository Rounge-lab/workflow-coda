"""Immutable dimension catalogs carried by report manifests.

Original values and replacement tokens preserve their spelling.
Catalog membership describes declarations, not artifact availability.

Dimension insertion order is preserved for presentation and JSON.
Mapping equality ignores that insertion order; hashing sorts dimension
names accordingly. Axis order remains significant for both equality
and hashing.
"""

from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    GetCoreSchemaHandler,
    StringConstraints,
)
from pydantic_core import CoreSchema, core_schema

from ..text import DIMENSION_NAME_RE, has_visible_text


def _require_dimension_name(value: str) -> str:
    if DIMENSION_NAME_RE.fullmatch(value) is None:
        raise ValueError(
            f"not a dimension name: {value!r} — expected a lowercase "
            "placeholder name such as 'sample' or 'sample_id'"
        )
    return value


def _require_visible_text(value: str) -> str:
    if not has_visible_text(value):
        raise ValueError("must contain visible text, not only whitespace")
    return value


type DimensionName = Annotated[
    str,
    StringConstraints(strict=True),
    AfterValidator(_require_dimension_name),
]

type DimensionText = Annotated[
    str,
    StringConstraints(strict=True),
    AfterValidator(_require_visible_text),
]


class DimensionValue(BaseModel):
    """One original source value and its replacement token."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    value: DimensionText
    """Original source spelling, used for report labels."""

    token: DimensionText
    """Replacement token used for artifact identity expansion.

    A token is a template fragment, not necessarily a valid standalone
    artifact ID. The surrounding template supplies the final grammar.
    """


def _require_unique_axis(
    axis: tuple[DimensionValue, ...],
) -> tuple[DimensionValue, ...]:
    problems: list[str] = []
    for field in ("value", "token"):
        counts = Counter(getattr(entry, field) for entry in axis)
        duplicated = [
            f"{text!r} x{count}" for text, count in counts.items() if count > 1
        ]
        if duplicated:
            problems.append(f"duplicate dimension {field}s: {', '.join(duplicated)}")
    if problems:
        raise ValueError("; ".join(problems))
    return axis


type DimensionAxis = Annotated[
    tuple[DimensionValue, ...],
    Field(min_length=1),
    AfterValidator(_require_unique_axis),
]


@dataclass(frozen=True, slots=True, init=False, eq=False)
class DimensionCatalog(Mapping[str, tuple[DimensionValue, ...]]):
    """An immutable, hashable mapping of dimension names to axes.

    Construction validates names and axes through pydantic, including
    when called directly from Python. Input mappings and sequences
    are copied into immutable tuples.

    Mapping's equality semantics deliberately ignore dimension
    insertion order. Axis tuple equality deliberately preserves it.
    """

    _entries: tuple[tuple[str, tuple[DimensionValue, ...]], ...]

    def __init__(
        self,
        dimensions: Mapping[str, tuple[DimensionValue, ...]],
    ) -> None:
        # Direct Python construction takes the same validation path
        # as envelope loading. The schema's after-validator creates
        # its result through _from_validated, avoiding recursion.
        from pydantic import TypeAdapter

        validated = TypeAdapter(DimensionCatalog).validate_python(dimensions)
        object.__setattr__(self, "_entries", validated._entries)

    @classmethod
    def _from_validated(
        cls,
        dimensions: dict[str, tuple[DimensionValue, ...]],
    ) -> DimensionCatalog:
        catalog = object.__new__(cls)
        object.__setattr__(catalog, "_entries", tuple(dimensions.items()))
        return catalog

    def __getitem__(self, name: str) -> tuple[DimensionValue, ...]:
        for dimension, axis in self._entries:
            if dimension == name:
                return axis
        raise KeyError(name)

    def __iter__(self) -> Iterator[str]:
        return (name for name, _axis in self._entries)

    def __len__(self) -> int:
        return len(self._entries)

    def __hash__(self) -> int:
        return hash(tuple(sorted(self._entries, key=lambda entry: entry[0])))

    def _serialize(self) -> dict[str, tuple[DimensionValue, ...]]:
        return dict(self._entries)

    @classmethod
    def __get_pydantic_core_schema__(
        cls,
        _source_type: object,
        handler: GetCoreSchemaHandler,
    ) -> CoreSchema:
        dictionary_schema = handler.generate_schema(dict[DimensionName, DimensionAxis])
        return core_schema.no_info_after_validator_function(
            cls._from_validated,
            dictionary_schema,
            serialization=core_schema.plain_serializer_function_ser_schema(
                cls._serialize,
                return_schema=dictionary_schema,
            ),
        )
