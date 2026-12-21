"""Build-time magnitude decoration for complete tables."""

from decimal import Decimal, localcontext

from ..context import RenderContext
from ..theme import color_css
from .table_decoration import TableDecoration
from .table_values import TableValue


def _selected_columns(
    labels: tuple[str, ...],
    types: tuple[str, ...],
    policy: TableDecoration,
) -> tuple[int, ...]:
    """Select numeric columns and validate explicit column references."""
    if policy.columns is None:
        selected = tuple(index for index, kind in enumerate(types) if kind == "numeric")
    else:
        selected_list: list[int] = []
        for name in policy.columns:
            if name not in labels:
                raise ValueError(
                    f"table: 'decorate_columns' names {name!r}, "
                    "but it is not a rendered column"
                )
            index = labels.index(name)
            if types[index] != "numeric":
                raise ValueError(
                    f"table: 'decorate_columns' names {name!r}, "
                    "but it is not a numeric column"
                )
            selected_list.append(index)
        selected = tuple(selected_list)

    selected_names = {labels[index] for index in selected}
    for parameter, entries in (
        ("decoration_max", policy.column_maxima),
        ("column_colors", policy.column_colors),
    ):
        for name, _value in entries:
            if name not in selected_names:
                raise ValueError(
                    f"table: '{parameter}' names {name!r}, "
                    "but it is not a decorated column"
                )
    return selected


def _column_colors(
    context: RenderContext,
    labels: tuple[str, ...],
    selected: tuple[int, ...],
    policy: TableDecoration,
) -> dict[int, str]:
    """Assign palette positions before applying per-column overrides."""
    requester = "table decoration"
    palette_length = len(context.theme.light.series)
    overrides = dict(policy.column_colors)

    # Validate an explicit default even if every column overrides it,
    # or there are no eligible columns.
    default = (
        None
        if policy.color == "series"
        else color_css(context.theme, requester, policy.color)
    )

    colors: dict[int, str] = {}
    for position, index in enumerate(selected):
        reference = overrides.get(labels[index])
        if reference is not None:
            colors[index] = color_css(context.theme, requester, reference)
        elif default is not None:
            colors[index] = default
        else:
            colors[index] = color_css(
                context.theme,
                requester,
                f"series-{position % palette_length + 1}",
            )
    return colors


def _magnitudes(
    values: tuple[tuple[TableValue, ...], ...],
    selected: tuple[int, ...],
) -> dict[tuple[int, int], Decimal]:
    """Preserve exact source magnitudes without Decimal context rounding."""
    magnitudes: dict[tuple[int, int], Decimal] = {}
    for row_index, row in enumerate(values):
        for column_index in selected:
            value = row[column_index]
            if not value.missing and value.number is not None:
                magnitudes[row_index, column_index] = value.number.copy_abs()
    return magnitudes


def _automatic_maxima(
    magnitudes: dict[tuple[int, int], Decimal],
    scale: str,
) -> dict[int, Decimal]:
    maxima: dict[int, Decimal] = {}
    for (row_index, column_index), magnitude in magnitudes.items():
        key = column_index if scale == "column" else row_index if scale == "row" else 0
        maxima[key] = max(maxima.get(key, Decimal(0)), magnitude)
    return maxima


def _row_maxima(
    policy: TableDecoration,
    row_count: int,
) -> dict[int, Decimal]:
    """Validate explicit scales against complete rendered row positions."""
    if policy.row_maxima and policy.scale != "row":
        raise ValueError("table: row maxima require 'row' decoration scale")
    if policy.row_maxima and policy.column_maxima:
        raise ValueError("table: row and column maxima cannot be combined")

    maxima: dict[int, Decimal] = {}
    for index, maximum in policy.row_maxima:
        if (
            isinstance(index, bool)
            or not isinstance(index, int)
            or not 0 <= index < row_count
        ):
            raise ValueError(
                "table: row maxima must use integer row indices "
                f"from 0 to {row_count - 1}, got {index!r}"
            )
        if index in maxima:
            raise ValueError(f"table: row maxima name row {index} twice")
        if not isinstance(maximum, Decimal) or not maximum.is_finite() or maximum <= 0:
            raise ValueError(
                "table: row maxima must be positive, finite Decimal values"
            )
        maxima[index] = maximum
    return maxima


def _fraction(magnitude: Decimal, maximum: Decimal) -> str:
    """Return a bounded CSS fraction without converting source numbers to float."""
    if maximum == 0 or magnitude == 0:
        return "0"
    if magnitude >= maximum:
        return "1"

    with localcontext() as context:
        context.prec = 28
        # Both operands are finite and positive. Expand the exponent
        # range for unusually large or small producer numbers.
        context.Emax = max(
            context.Emax,
            magnitude.adjusted(),
            maximum.adjusted(),
        )
        context.Emin = min(
            context.Emin,
            magnitude.adjusted() - maximum.adjusted() - 28,
        )
        fraction = magnitude / maximum

    # Fixed notation is CSS-friendly; six digits suffice for display.
    return format(fraction, ".6f").rstrip("0").rstrip(".") or "0"


def decoration_styles(
    context: RenderContext,
    labels: tuple[str, ...],
    types: tuple[str, ...],
    values: tuple[tuple[TableValue, ...], ...],
    policy: TableDecoration,
) -> dict[tuple[int, int], str]:
    """Return validated CSS declarations for non-missing numeric cells."""
    if policy.kind not in ("bar", "heatmap"):
        raise ValueError("table: decoration must be 'bar' or 'heatmap'")
    if policy.scale not in ("column", "row", "table"):
        raise ValueError("table: decoration scale must be 'column', 'row', or 'table'")

    selected = _selected_columns(labels, types, policy)
    colors = _column_colors(context, labels, selected, policy)
    magnitudes = _magnitudes(values, selected)
    automatic = _automatic_maxima(magnitudes, policy.scale)
    row_overrides = _row_maxima(policy, len(values))
    overrides = dict(policy.column_maxima)

    explicit = tuple(overrides.values())
    if policy.maximum is not None:
        explicit += (policy.maximum,)
    if any(not maximum.is_finite() or maximum <= 0 for maximum in explicit):
        raise ValueError("table: decoration maxima must be positive and finite")

    styles: dict[tuple[int, int], str] = {}
    for (row_index, column_index), magnitude in magnitudes.items():
        key = (
            column_index
            if policy.scale == "column"
            else row_index
            if policy.scale == "row"
            else 0
        )
        maximum = row_overrides.get(row_index)
        if maximum is None:
            maximum = overrides.get(labels[column_index])
        if maximum is None:
            maximum = policy.maximum if policy.maximum is not None else automatic[key]
        fraction = _fraction(magnitude, maximum)
        styles[row_index, column_index] = (
            f"--coda-table-fraction: {fraction}; "
            f"--coda-table-color: {colors[column_index]};"
        )
    return styles
