"""Artifact-backed tables with build-time magnitude decoration."""

from typing import Final

from ..components import (
    ComponentParameters,
    PlacementInfo,
    RenderedComponent,
    reject_unknown_parameters,
)
from ..context import RenderContext
from ..errors import ArtifactUnavailableError
from .table import (
    _TABLE_PARAMETERS,
    _apply_columns,
    _column_group,
    _parse_spec,
    _read_table,
)
from .table_decoration import (
    DECORATION_PARAMETERS,
    parse_table_decoration,
)
from .table_rendering import TableColumn, TablePolicy, table_html

_COMPONENT: Final[str] = "core.decorated_table"
_PARAMETERS: Final[frozenset[str]] = _TABLE_PARAMETERS | DECORATION_PARAMETERS


def _render(
    context: RenderContext,
    parameters: ComponentParameters,
) -> RenderedComponent:
    """Reuse core's artifact grammar with an additional decoration policy."""
    reject_unknown_parameters(_COMPONENT, parameters, _PARAMETERS)

    # Both policies are shape-validated before artifact access.
    decoration = parse_table_decoration(_COMPONENT, parameters)
    table_parameters: ComponentParameters = {
        name: value for name, value in parameters.items() if name in _TABLE_PARAMETERS
    }
    spec = _parse_spec(table_parameters)

    try:
        parsed = _read_table(context, spec)
    except ArtifactUnavailableError as error:
        return RenderedComponent.unavailable(str(error))

    rendered = _apply_columns(parsed, spec)
    column_group = _column_group(rendered, spec)

    return RenderedComponent.from_html(
        table_html(
            context,
            tuple(TableColumn(label) for label in rendered.labels),
            rendered.rows,
            policy=TablePolicy(
                values=spec.values,
                caption=spec.caption,
                max_visible_rows=spec.max_visible_rows,
                copy_rows=spec.copy_rows,
                decoration=decoration,
            ),
            column_group=column_group,
            fixed_widths=spec.column_widths is not None,
        )
    )


def render_decorated_table(
    context: RenderContext,
    _info: PlacementInfo,
    parameters: ComponentParameters,
) -> RenderedComponent:
    """Render complete source data with supplemental magnitude decoration."""
    try:
        return _render(context, parameters)
    except ValueError as error:
        # Shared artifact helpers currently identify themselves as
        # core.table; public renderer validation identifies itself as
        # table. Attribute those teaching errors to this adapter.
        message = str(error)
        for prefix in ("core.table:", "table:"):
            if message.startswith(prefix):
                message = f"{_COMPONENT}:{message[len(prefix) :]}"
                break
        raise ValueError(message) from error
