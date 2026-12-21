"""Public complete-table rendering for core and third-party components."""

import html
from dataclasses import dataclass, field
from decimal import Decimal

from ..context import RenderContext
from ..theme import color_css
from .table_decoration import TableDecoration
from .table_decoration_rendering import decoration_styles
from .table_markup import controls_bar, sort_icons_html
from .table_parameters import TableValuePolicy
from .table_values import (
    TableValue,
    column_type,
    display_value,
    infer_value,
)


@dataclass(frozen=True, slots=True)
class TableColumn:
    """One displayed column.

    ``force_text`` preserves numeric-looking identifiers and literal
    metadata as text, excluding them from rounding and decoration.
    """

    label: str
    force_text: bool = False


@dataclass(frozen=True, slots=True)
class TableCellPresentation:
    """Structured cell presentation without changing its source value.

    Coordinates refer to complete source rows, before browser sorting or
    filtering. Icons come from the context's sanitized icon library.
    Colors are explicit theme references, not arbitrary CSS.
    """

    row_index: int
    column_index: int
    icon_name: str | None = None
    color: str | None = None


@dataclass(frozen=True, slots=True)
class TablePolicy:
    """Presentation policy independent of artifact reading."""

    values: TableValuePolicy = field(default_factory=TableValuePolicy)
    caption: str | None = None
    max_visible_rows: int | None = None
    copy_rows: str = "all"
    decoration: TableDecoration | None = None


def _cell_presentations(
    context: RenderContext,
    entries: tuple[TableCellPresentation, ...],
    row_count: int,
    column_count: int,
) -> dict[tuple[int, int], tuple[str, str | None]]:
    """Validate coordinates and resolve sanitized presentation assets."""
    presentations: dict[tuple[int, int], tuple[str, str | None]] = {}
    for presentation in entries:
        row_index = presentation.row_index
        column_index = presentation.column_index
        for name, index, size in (
            ("row_index", row_index, row_count),
            ("column_index", column_index, column_count),
        ):
            if (
                isinstance(index, bool)
                or not isinstance(index, int)
                or not 0 <= index < size
            ):
                raise ValueError(
                    f"table: cell presentation {name} must be an "
                    f"in-range integer, got {index!r}"
                )

        coordinate = (row_index, column_index)
        if coordinate in presentations:
            raise ValueError(f"table: duplicate cell presentation at {coordinate!r}")

        icon = ""
        if presentation.icon_name is not None:
            if (
                not isinstance(presentation.icon_name, str)
                or not presentation.icon_name.strip()
            ):
                raise ValueError(
                    "table: cell presentation icon_name must be a non-empty string"
                )
            icon = context.icons.load(presentation.icon_name).markup

        color = None
        if presentation.color is not None:
            if (
                not isinstance(presentation.color, str)
                or not presentation.color.strip()
            ):
                raise ValueError(
                    "table: cell presentation color must be a non-empty theme reference"
                )
            color = color_css(
                context.theme,
                "table cell presentation",
                presentation.color,
            )

        presentations[coordinate] = (icon, color)

    return presentations


def _cell_html(
    value: TableValue,
    *,
    column_type: str,
    ranks: dict[Decimal, int],
    round_digits: int | None,
    decoration_kind: str | None,
    decoration_style: str | None,
    presentation: tuple[str, str | None] | None,
) -> str:
    """Render source metadata, independent overlays, and escaped text."""
    attributes = f' data-raw="{html.escape(value.text, quote=True)}"'
    if value.missing:
        attributes += ' data-missing="true"'
    elif column_type == "numeric" and value.number is not None:
        attributes += f' data-sort-rank="{ranks[value.number]}"'

    classes: list[str] = []
    css: list[str] = []
    decoration_html = ""

    style = decoration_style
    if style is not None and decoration_kind is not None:
        classes.extend(
            (
                "coda-table__decorated",
                f"coda-table__decorated--{decoration_kind}",
            )
        )
        css.append(style)
        decoration_html = (
            '<span class="coda-table__decoration" aria-hidden="true"></span>'
        )

    presentation_html = ""
    icon_html = ""
    if presentation is not None:
        icon, color = presentation
        if icon or color is not None:
            classes.append("coda-table__presented")

        if color is not None:
            css.append(f"--coda-table-presentation-color: {color};")
            presentation_html = (
                '<span class="coda-table__presentation-background" '
                'aria-hidden="true"></span>'
            )

        if icon:
            icon_html = (
                '<span class="coda-table__presentation-icon" '
                f'aria-hidden="true">{icon}</span>'
            )

    if classes:
        attributes += f' class="{" ".join(classes)}"'
    if css:
        attributes += f' style="{html.escape(" ".join(css), quote=True)}"'

    text = display_value(value, round_digits)
    return (
        f"<td{attributes}>"
        f"{decoration_html}{presentation_html}"
        f'<span class="coda-table__value">'
        f"{icon_html}{html.escape(text)}</span>"
        "</td>"
    )


def table_html(
    context: RenderContext,
    columns: tuple[TableColumn, ...],
    rows: tuple[tuple[str, ...], ...],
    *,
    policy: TablePolicy | None = None,
    column_group: str = "",
    fixed_widths: bool = False,
    cell_presentations: tuple[TableCellPresentation, ...] = (),
) -> str:
    """Render complete source rows with optional display rounding.

    Numeric sorting ranks are calculated using exact decimal values.
    Copy metadata preserves source text, including whitespace.

    ``column_group`` is trusted core-generated markup, not user HTML.
    Core's artifact adapter owns width-ratio validation.
    """
    if policy is None:
        policy = TablePolicy()

    if not columns:
        raise ValueError("table: at least one column is required")

    if any(len(row) != len(columns) for row in rows):
        raise ValueError("table: every row must match the column count")

    limit = policy.max_visible_rows
    if limit is not None and (
        isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0
    ):
        raise ValueError("table: 'max_visible_rows' must be a positive integer or null")

    if policy.copy_rows not in ("all", "visible"):
        raise ValueError("table: 'copy_rows' must be 'all' or 'visible'")

    presentations = _cell_presentations(
        context,
        cell_presentations,
        len(rows),
        len(columns),
    )

    tokens = policy.values.na_tokens
    values = tuple(
        tuple(
            TableValue(
                text=cell,
                number=None,
                missing=False,
            )
            if columns[index].force_text
            else infer_value(cell, na_tokens=tokens)
            for index, cell in enumerate(row)
        )
        for row in rows
    )

    column_values = tuple(
        tuple(row[index] for row in values) for index in range(len(columns))
    )
    types = tuple(column_type(cells) for cells in column_values)

    decoration = policy.decoration
    styles = (
        decoration_styles(
            context,
            tuple(column.label for column in columns),
            types,
            values,
            decoration,
        )
        if decoration is not None
        else {}
    )

    # Equal source numbers receive equal ranks. Numeric columns with
    # missing values still get a rank for every non-missing value.
    ranks = tuple(
        {
            number: rank
            for rank, number in enumerate(
                sorted({cell.number for cell in cells if cell.number is not None})
            )
        }
        if types[index] == "numeric"
        else {}
        for index, cells in enumerate(column_values)
    )

    icons = sort_icons_html(context)
    headers = "".join(
        f'<th scope="col" data-key="{html.escape(column.label, quote=True)}"'
        f' data-type="{types[index]}">'
        f"{html.escape(column.label)}{icons}</th>"
        for index, column in enumerate(columns)
    )

    body = "".join(
        "<tr>"
        + "".join(
            _cell_html(
                value,
                column_type=types[column_index],
                ranks=ranks[column_index],
                round_digits=policy.values.round_digits,
                decoration_kind=decoration.kind if decoration is not None else None,
                decoration_style=styles.get((row_index, column_index)),
                presentation=presentations.get((row_index, column_index)),
            )
            for column_index, value in enumerate(row)
        )
        + "</tr>"
        for row_index, row in enumerate(values)
    )

    caption = (
        f'<p class="coda-table__caption">{html.escape(policy.caption)}</p>'
        if policy.caption is not None
        else ""
    )
    classes = "coda-table"
    if fixed_widths:
        classes += " coda-table--fixed-widths"

    limit_attribute = f' data-max-visible-rows="{limit}"' if limit is not None else ""

    return (
        f'<div class="{classes}" data-copy-rows="{policy.copy_rows}"'
        f"{limit_attribute}>"
        f"{controls_bar(context)}"
        '<div class="coda-table__viewport">'
        f"<table>{column_group}<thead><tr>{headers}</tr></thead>"
        f"<tbody>{body}</tbody></table>"
        f"</div>{caption}</div>"
    )
