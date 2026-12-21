"""Decoration policies shared by table adapters and the public renderer."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from ..components import ComponentParameters

DECORATION_PARAMETERS: Final[frozenset[str]] = frozenset(
    {
        "decoration",
        "decorate_columns",
        "decoration_scale",
        "decoration_max",
        "color",
        "column_colors",
    }
)


@dataclass(frozen=True, slots=True)
class TableDecoration:
    """Magnitude-decoration policy, independent of artifact reading.

    None for columns selects eligible numeric columns automatically.
    Column maxima and colors are immutable name/value pairs.
    Row maxima use zero-based rendered row indices and require row scale.
    Color references are resolved against the theme by the renderer.
    """

    kind: str = "bar"
    columns: tuple[str, ...] | None = None
    scale: str = "column"
    maximum: Decimal | None = None
    column_maxima: tuple[tuple[str, Decimal], ...] = ()
    color: str = "series"
    column_colors: tuple[tuple[str, str], ...] = ()
    row_maxima: tuple[tuple[int, Decimal], ...] = ()


def _positive_maximum(
    component_id: str,
    value: object,
) -> Decimal:
    """Accept finite, strictly positive JSON numbers without coercion."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(
            f"{component_id}: 'decoration_max' must contain "
            f"positive, finite numbers, got {value!r}"
        )

    maximum = Decimal(str(value))
    if not maximum.is_finite() or maximum <= 0:
        raise ValueError(
            f"{component_id}: 'decoration_max' must contain "
            f"positive, finite numbers, got {value!r}"
        )
    return maximum


def _column_name(component_id: str, parameter: str, value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(
            f"{component_id}: '{parameter}' must use non-empty "
            f"column names, got {value!r}"
        )
    return value


def _color_reference(
    component_id: str,
    parameter: str,
    value: object,
) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(
            f"{component_id}: '{parameter}' must use non-empty "
            f"theme color references, got {value!r}"
        )
    return value


def _decoration_columns(
    component_id: str,
    parameters: ComponentParameters,
) -> tuple[str, ...] | None:
    if "decorate_columns" not in parameters:
        return None

    raw_columns = parameters["decorate_columns"]
    if not isinstance(raw_columns, list) or not raw_columns:
        raise ValueError(
            f"{component_id}: 'decorate_columns' must be a "
            "non-empty list of unique column names"
        )

    names: list[str] = []
    for value in raw_columns:
        name = _column_name(component_id, "decorate_columns", value)
        if name in names:
            raise ValueError(f"{component_id}: 'decorate_columns' names {name!r} twice")
        names.append(name)
    return tuple(names)


def _decoration_maxima(
    component_id: str,
    parameters: ComponentParameters,
) -> tuple[Decimal | None, tuple[tuple[str, Decimal], ...]]:
    if "decoration_max" not in parameters:
        return None, ()

    raw_maximum = parameters["decoration_max"]
    if not isinstance(raw_maximum, dict):
        return _positive_maximum(component_id, raw_maximum), ()

    if not raw_maximum:
        raise ValueError(f"{component_id}: 'decoration_max' mapping must not be empty")

    maxima: list[tuple[str, Decimal]] = []
    for key, value in raw_maximum.items():
        name = _column_name(component_id, "decoration_max", key)
        maxima.append((name, _positive_maximum(component_id, value)))
    return None, tuple(maxima)


def _decoration_colors(
    component_id: str,
    parameters: ComponentParameters,
) -> tuple[tuple[str, str], ...]:
    if "column_colors" not in parameters:
        return ()

    raw_colors = parameters["column_colors"]
    if not isinstance(raw_colors, dict):
        raise ValueError(
            f"{component_id}: 'column_colors' must be a "
            "mapping of column names to theme color references"
        )

    colors: list[tuple[str, str]] = []
    for key, value in raw_colors.items():
        name = _column_name(component_id, "column_colors", key)
        reference = _color_reference(component_id, "column_colors", value)
        if reference == "series":
            raise ValueError(
                f"{component_id}: 'column_colors' requires a specific "
                "color; use a theme token or 'series-N', not 'series'"
            )
        colors.append((name, reference))
    return tuple(colors)


def parse_table_decoration(
    component_id: str,
    parameters: ComponentParameters,
) -> TableDecoration:
    """Validate decoration shapes before artifact access.

    Column membership and theme reference validity require render-time
    context and are checked later. Unknown keys remain the adapter's
    responsibility.
    """
    kind = parameters.get("decoration", "bar")
    if not isinstance(kind, str) or kind not in ("bar", "heatmap"):
        raise ValueError(
            f"{component_id}: 'decoration' must be 'bar' or 'heatmap', got {kind!r}"
        )

    scale = parameters.get("decoration_scale", "column")
    if not isinstance(scale, str) or scale not in ("column", "row", "table"):
        raise ValueError(
            f"{component_id}: 'decoration_scale' must be "
            f"'column', 'row', or 'table', got {scale!r}"
        )

    columns = _decoration_columns(component_id, parameters)
    maximum, column_maxima = _decoration_maxima(component_id, parameters)

    default_color = "series" if kind == "bar" else "series-1"
    color = _color_reference(
        component_id,
        "color",
        parameters.get("color", default_color),
    )
    column_colors = _decoration_colors(component_id, parameters)

    return TableDecoration(
        kind=kind,
        columns=columns,
        scale=scale,
        maximum=maximum,
        column_maxima=column_maxima,
        color=color,
        column_colors=column_colors,
    )
