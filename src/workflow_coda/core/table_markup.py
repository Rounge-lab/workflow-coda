"""Shared enhancement chrome for core and third-party table renderers."""

from typing import Final

from ..context import RenderContext

_SORT_ICONS: Final[tuple[tuple[str, str], ...]] = (
    ("idle", "core-table"),
    ("ascending", "core-ascending"),
    ("descending", "core-descending"),
)


def sort_icons_html(context: RenderContext) -> str:
    """Return all sort-state icons, hidden until scripting is active."""
    return "".join(
        f'<span class="coda-table__sort-icon coda-table__sort-icon--{state}">'
        f"{context.icons.load(name).markup}</span>"
        for state, name in _SORT_ICONS
    )


def controls_bar(context: RenderContext) -> str:
    """Return filter and copy controls with build-time icon markup.

    Controls remain hidden until scripting is active. Copy success
    and refusal feedback use separate live regions.
    """
    filter_icon = context.icons.load("core-filter").markup
    copy_icon = context.icons.load("core-copy").markup
    check_icon = context.icons.load("core-check").markup

    return (
        '<div class="coda-table__controls">'
        '<span class="coda-table__filter-wrap">'
        '<input type="search" class="coda-table__filter" aria-label="Filter rows">'
        f'<span class="coda-table__filter-icon">{filter_icon}</span>'
        "</span>"
        '<button type="button" class="coda-table__copy" aria-label="Copy as TSV">'
        f'<span class="coda-table__copy-icon">{copy_icon}</span>'
        f'<span class="coda-table__copy-check">{check_icon}</span>'
        '<span class="coda-table__copy-feedback" aria-live="polite"></span>'
        '<span class="coda-table__copy-count coda-table__sr" aria-live="polite">'
        "</span>"
        "</button>"
        "</div>"
    )
