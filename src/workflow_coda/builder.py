"""The report builder: one manifest, one layout, the loaded plugins →
one report document.

``build_report`` orchestrates the whole report building pipeline:

1. Load the layout file (raising
   :class:`~workflow_coda.errors.LayoutError` on any authoring
   failure).
2. Load the plugin registry — the installed environment by default;
   the ``registry`` parameter injects a fixed one, which is how the
   tests run.
3. Gate plugins by the manifest's schema version.  Excluded plugins do
   not render; placements that reference them are named — with both
   sides' versions — in the failure or diagnostic the ``on_missing``
   policy chooses.  The gated plugins' icon declarations are also
   assembled here, into the build's icon library: a gated-out
   plugin's icons are unaddressable, and its defects must not fail
   an unrelated report. The library is assembled before the declared
   assets are prepared, because the logo's icon-name branch loads
   through it.
4. Resolve the light/dark theme pair and validate declared
   header_color references against both members. Embed declared
   assets under the declared-then-strict rule: omission uses the
   default theme pair or omits logo/favicon, recording informational
   diagnostics; declared selections and assets must load successfully.
   Omitted header_color is a styling default, not a diagnostic.
5. Prepare every tab's complete composition before any component
   renders. Resolve states axes and expand each template once per
   binding, including nested axes and mapping keys. Bare placeholders
   and '.token' select recorded address tokens; '.value' selects
   original source text. Valid markdown artifact variables remain
   opaque in string-valued core.markdown.text. Every expansion and
   axis-validation failure is therefore raised before plugin rendering.

   Walk the prepared tree: resolve placements against gated plugins,
   apply placement policies, render components, and compose their
   document nodes. Panels, compositions, and tabs whose children all
   resolve away collapse under the existing rules.
6. Catch plugin bugs per component and collect them as ``failed``
   entries plus diagnostics; the build itself only fails on
   authoring and environment problems.

The result is a :class:`~workflow_coda.report.ReportDocument`: fully
resolved, registry-free, ready for the rendering layer.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from .artifact_store import ArtifactStore, JsonValue
from .assets import embed_asset, embed_inline_svg
from .components import ComponentStatus, PlacementInfo, ReportComponent
from .context import RenderContext
from .core.markdown_variables import MARKDOWN_VARIABLE_RE
from .errors import ComponentUnavailableError, LayoutError, SpecError
from .expansion import claim_expanded_key
from .icons import IconLibrary, IconSource
from .layout import (
    CardNode,
    ComponentPlacement,
    DiagnosticsNode,
    GridLayout,
    LayoutNode,
    MissingPolicy,
    RowNode,
    StatesNode,
    ThemeSelection,
    UnavailablePolicy,
)
from .layout_loader import load_layout
from .manifest import DimensionAxis, DimensionValue, ManifestSchemaVersion
from .plugins import ReportPlugin
from .registry import PluginRegistry
from .report import (
    CardEntry,
    ChromeContribution,
    ComponentEntry,
    Diagnostic,
    DiagnosticKind,
    DiagnosticsEntry,
    DocumentNode,
    DocumentTab,
    EmbeddedAsset,
    EntryKind,
    GridEntry,
    InlineLogo,
    ReportDocument,
    RowEntry,
    StatePanel,
    StatesEntry,
)
from .states_expansion import expand_template, substitute_binding
from .theme import (
    DEFAULT_THEME_PAIR,
    Theme,
    ThemePair,
    ThemeToken,
    load_bundled_theme,
    load_theme,
)

_DIMENSION_AXIS_CHECK: TypeAdapter[DimensionAxis] = TypeAdapter(DimensionAxis)


def _resolve_theme(layout_path: Path, declared: str) -> Theme:
    """Resolve a bundled name or a layout-relative custom path.

    A dot or path separator selects the file vocabulary. Bare names
    select bundled themes. Neither branch falls back to the other.
    """
    if any(mark in declared for mark in ("/", "\\", ".")):
        theme_path = layout_path.parent / declared
        try:
            return load_theme(theme_path)
        except LayoutError as e:
            raise LayoutError(f"{layout_path}: declares theme {declared!r}: {e}") from e

    try:
        return load_bundled_theme(declared)
    except ValueError as e:
        raise LayoutError(f"{layout_path}: {e}") from e


def _resolve_theme_pair(
    layout_path: Path,
    declared: ThemeSelection,
) -> ThemePair:
    """Resolve both selections, then enforce their compatibility."""
    try:
        light = _resolve_theme(layout_path, declared.light)
    except LayoutError as e:
        raise LayoutError(f"light theme: {e}") from e

    try:
        dark = _resolve_theme(layout_path, declared.dark)
    except LayoutError as e:
        raise LayoutError(f"dark theme: {e}") from e

    try:
        return ThemePair(light=light, dark=dark)
    except ValueError as e:
        raise LayoutError(f"{layout_path}: incompatible theme selections: {e}") from e


def _resolve_header_color(
    theme: ThemePair,
    declared: ThemeToken | tuple[ThemeToken, ThemeToken] | None,
) -> ThemeToken | tuple[ThemeToken, ThemeToken] | None:
    """Validate declared header references in both themes."""
    if declared is None:
        return None

    references = declared if isinstance(declared, tuple) else (declared,)
    for reference in references:
        try:
            theme.resolve_color("the layout's header_color", reference)
        except ValueError as e:
            raise LayoutError(
                f"the layout declares header_color {reference!r}, but "
                f"the report's theme pair cannot resolve it — declare "
                "the token in both themes, or name a shared token "
                f"or valid series entry; {e}"
            ) from e

    return declared


def _logo_from_icon(library: IconLibrary, declared: str) -> InlineLogo:
    """The layout's logo as a bundled icon, by name.

    The declared-then-strict rule's icon branch: the name must be
    one the build's library carries — an unknown name is the
    layout's typo, taught with the roster the environment ships; a
    shipped icon that fails its own validation teaches as the
    broken-installation family, already wrapped by the library.
    The sanitized markup rides the document; the page inlines it
    as a real ``<svg>``, so ``currentColor`` inherits the header's
    ink.
    """
    try:
        icon = library.load(declared)
    except ValueError as e:
        raise LayoutError(str(e)) from e
    return InlineLogo(source=declared, markup=icon.markup)


def _prepare_logo(
    layout_path: Path,
    declared: str | None,
    library: IconLibrary,
    diagnostics: list[Diagnostic],
) -> EmbeddedAsset | InlineLogo | None:
    """The layout's logo: one key, two vocabularies.

    A value carrying a path separator or a dot addresses a file
    next to the layout — an SVG file inlines as sanitized markup
    (so ``currentColor`` inherits the header's ink; raster formats
    embed as a data URI, which cannot inherit and does not pretend
    to).  Anything else addresses the build's icon library by name
    — icon names are ``<plugin_id>-<name>`` stems, no separators
    and no dots, so the branch is law, not guesswork: each typo
    lands in its own vocabulary's teaching.  Omitted, the omission
    diagnostic stands, teaching both vocabularies.
    """
    if declared is None:
        diagnostics.append(
            Diagnostic(
                kind=DiagnosticKind.LOGO_OMITTED,
                subject="logo",
                message=(
                    "no logo declared in the layout — the report "
                    "renders without it; add a 'logo:' image path "
                    "next to the layout file, or a bundled icon's "
                    "name (e.g. 'core-coda'), to embed one"
                ),
            )
        )
        return None
    if any(mark in declared for mark in ("/", "\\", ".")):
        if declared.lower().endswith(".svg"):
            return embed_inline_svg(layout_path, declared, "logo")
        return embed_asset(layout_path, declared, "logo")
    return _logo_from_icon(library, declared)


def _prepare_asset(
    layout_path: Path,
    declared: str | None,
    role: str,
    omitted: DiagnosticKind,
    diagnostics: list[Diagnostic],
) -> EmbeddedAsset | None:
    """Embed the declared asset, or record the omission diagnostic.
    Serves the favicon today; the logo has its own two-vocabulary
    prep (:func:_prepare_logo)."""
    if declared is None:
        diagnostics.append(
            Diagnostic(
                kind=omitted,
                subject=role,
                message=(
                    f"no {role} declared in the layout — the report "
                    f"renders without it; add a '{role}:' path next to "
                    f"the layout file to embed one"
                ),
            )
        )
        return None
    return embed_asset(layout_path, declared, role)


def _render(
    component: ReportComponent,
    placement: ComponentPlacement,
    context: RenderContext,
    diagnostics: list[Diagnostic],
) -> ComponentEntry:
    """Call the component's render and wrap the result.

    The boundary is ``Exception``: plugin bugs are collected, never
    fatal, and ``KeyboardInterrupt``/``SystemExit`` still propagate.
    The entry is constructed inside the ``try`` so a render result
    that violates the entry contract is collected as a plugin bug
    too, not a build crash.  A healthy render's notes merge into the
    diagnostics ledger after the entry guard has validated the
    result — informational, in placement order.  The render call
    receives the resolved instance title through :class:`PlacementInfo` — the placement's
    own when the layout names it, the component declaration's
    default otherwise — so a TILE component can paint it; the entry
    carries the same title plus the component's declared chrome, so
    the renderer knows who painted what.
    """
    title = placement.title if placement.title is not None else component.title
    info = PlacementInfo(title=title)
    try:
        outcome = component.render(context, info, placement.parameters)
        entry = ComponentEntry(
            kind=EntryKind.RENDERED,
            component_id=placement.id,
            title=title,
            chrome=component.chrome,
            outcome=outcome,
        )
        for note in outcome.notes:
            diagnostics.append(
                Diagnostic(
                    kind=DiagnosticKind.COMPONENT_NOTE,
                    subject=placement.id,
                    message=note,
                )
            )
        return entry
    except Exception as e:  # noqa: BLE001 — the plugin-bug boundary
        error = f"{type(e).__name__}: {e}"
        diagnostics.append(
            Diagnostic(
                kind=DiagnosticKind.PLUGIN_BUG,
                subject=placement.id,
                message=(
                    f"rendering component {placement.id!r} raised "
                    f"{error}; the report shows the failure in place"
                ),
            )
        )
        return ComponentEntry(
            kind=EntryKind.FAILED,
            component_id=placement.id,
            title=title,
            chrome=component.chrome,
            error=error,
        )


@dataclass(frozen=True, slots=True)
class _WalkState:
    """Everything the composition walk carries, so each helper takes
    the state plus the node it walks."""

    gated: dict[str, tuple[ReportPlugin, ReportComponent]]
    """Component ids the manifest's schema version admits."""

    full: dict[str, tuple[ReportPlugin, ReportComponent]]
    """Every loaded component id, for the exclusion story."""

    context: RenderContext
    """The shared render context."""

    diagnostics: list[Diagnostic]
    """The builder's growing ledger."""

    ok_component_ids: list[str]
    """Component ids that rendered at least one ``OK`` outcome — the
    chrome channel's collection: first-use order, deduplicated.
    Accumulated during the walk, resolved into the document's chrome
    after it."""

    missing_policy: MissingPolicy
    """The layout-level ``on_missing`` default."""

    unavailable_policy: UnavailablePolicy
    """The layout-level ``on_unavailable`` default."""

    schema_version: ManifestSchemaVersion
    """The manifest's schema version, for the teaching messages."""

    layout_path: Path
    """The layout file's path — the states substitution boundary
    wraps the expansion teachings in :class:`LayoutError`, and it
    rides down to them as their path, so the teaching names the
    author's own file."""


@dataclass(frozen=True, slots=True)
class _PreparedPanel:
    """One expanded state's original label and render-free children."""

    value: str
    children: tuple[_PreparedNode, ...]


@dataclass(frozen=True, slots=True)
class _PreparedNode:
    """A render-free composition plan.

    Leaves retain their expanded placement or diagnostics marker.
    Ordinary compositions use children; states compositions use panels.
    The source retains structural metadata, never the rendering input
    for children.
    """

    source: LayoutNode
    children: tuple[_PreparedNode, ...] = ()
    panels: tuple[_PreparedPanel, ...] = ()


def _triage_unavailable(
    state: _WalkState, placement: ComponentPlacement, entry: ComponentEntry
) -> ComponentEntry | None:
    """Apply the ``on_unavailable`` policy to an unavailable outcome.

    The second placement gate, post-render: the component resolved,
    its render ran, and the outcome says the data is missing.
    ``notice`` keeps the entry — the renderer paints the notice card
    with the outcome's message; ``skip`` drops the node and records
    the omission as an informational diagnostic, so the ledger
    remembers what the page does not show and a collapsed tab is
    already explained; ``fail`` refuses the build, carrying the
    outcome's own teaching message.  Plugin bugs (``FAILED`` entries)
    and deliberate ``SKIPPED`` outcomes are never governed: bugs are
    always collected in place, and an intentional skip already
    renders nothing.
    """
    if entry.kind is not EntryKind.RENDERED:
        return entry  # a plugin bug, not a data fact
    outcome = entry.outcome
    assert outcome is not None  # the RENDERED pairing
    if outcome.status is not ComponentStatus.UNAVAILABLE:
        return entry
    policy = (
        placement.on_unavailable
        if placement.on_unavailable is not None
        else state.unavailable_policy
    )
    if policy is UnavailablePolicy.NOTICE:
        return entry
    if policy is UnavailablePolicy.SKIP:
        state.diagnostics.append(
            Diagnostic(
                kind=DiagnosticKind.COMPONENT_UNAVAILABLE,
                subject=placement.id,
                message=(
                    f"component {placement.id!r} omitted: its render "
                    f"returned unavailable — {outcome.message}"
                ),
            )
        )
        return None
    raise ComponentUnavailableError(
        f"the layout places component {placement.id!r} with "
        f"on_unavailable: fail, but its render returned unavailable: "
        f"{outcome.message} — this report considers the component "
        f"fundamentally required; rerun the pipeline stage that "
        f"produces its data, or set on_unavailable: notice or skip"
    )


def _note_ok_component(
    state: _WalkState, placement: ComponentPlacement, entry: ComponentEntry
) -> None:
    """Record the placement's component in the chrome collection when
    its outcome rendered ``OK`` — first-use order, deduplicated.

    The chrome channel's predicate: a component contributes its
    declared css and js to the report exactly when at least one of
    its placements rendered content.  Degraded instances —
    unavailable outcomes, plugin bugs — never record: the
    framework's notice and failure cards need no plugin chrome.
    """
    if (
        entry.kind is EntryKind.RENDERED
        and entry.outcome is not None
        and entry.outcome.status is ComponentStatus.OK
        and placement.id not in state.ok_component_ids
    ):
        state.ok_component_ids.append(placement.id)


def _resolve_placement(
    state: _WalkState, placement: ComponentPlacement
) -> ComponentEntry | None:
    """Resolve and render one placement, or ``None`` when it resolves
    away under the policy.

    ``fail`` raises with the full story; ``notice`` records the
    diagnostic; ``skip`` is silent.  The teaching messages are the
    contract the CLI's exit-1 family pins — unchanged in wording.
    A gated placement's OK outcome is also recorded in the chrome collection — see
    :func:_note_ok_component.
    """
    if placement.id in state.gated:
        _, component = state.gated[placement.id]
        entry = _render(component, placement, state.context, state.diagnostics)
        _note_ok_component(state, placement, entry)
        return _triage_unavailable(state, placement, entry)
    if placement.id in state.full:
        plugin, _ = state.full[placement.id]
        versions = ", ".join(sorted(plugin.metadata.supported_schema_versions))
        reason = (
            f"its plugin {plugin.metadata.id!r} does not support "
            f"this manifest's schema version "
            f"{state.schema_version!r} (it supports: {versions})"
        )
        subject = plugin.metadata.id
        kind = DiagnosticKind.PLUGIN_EXCLUDED
    else:
        available = ", ".join(sorted(state.gated)) or "none"
        reason = (
            f"no loaded plugin supporting manifest schema "
            f"version {state.schema_version!r} offers it "
            f"(available: {available})"
        )
        subject = placement.id
        kind = DiagnosticKind.COMPONENT_MISSING
    missing_policy = (
        placement.on_missing
        if placement.on_missing is not None
        else state.missing_policy
    )
    if missing_policy is MissingPolicy.FAIL:
        raise ComponentUnavailableError(
            f"the layout places component {placement.id!r}, "
            f"but {reason} — correct the id, install a plugin "
            f"that offers it, or set on_missing: notice or skip"
        )
    if missing_policy is MissingPolicy.NOTICE:
        state.diagnostics.append(
            Diagnostic(
                kind=kind,
                subject=subject,
                message=f"component {placement.id!r} omitted: {reason}",
            )
        )
    return None


def _states_axis(state: _WalkState, node: StatesNode) -> DimensionAxis:
    """Resolve the named catalog axis or validate an explicit override.

    Catalog order is preserved unless the layout supplies an explicit
    subset/order. Explicit bindings for catalog-backed dimensions must
    match the producer's recorded value/token pairs.
    """
    catalog = state.context.store.manifest.dimensions

    if node.axis is None:
        if node.dimension not in catalog:
            available = ", ".join(catalog) or "none"
            raise LayoutError(
                f"{state.layout_path}: states dimension "
                f"{node.dimension!r} is absent from the manifest's "
                f"dimension catalog (available: {available}) — "
                "name a declared dimension, or supply an explicit "
                "'axis:' containing 'value:' and 'token:' entries"
            )
        return catalog[node.dimension]

    # model_copy during nested expansion skips validation. Revalidate
    # here so expansion cannot introduce duplicate values or tokens.

    try:
        axis = _DIMENSION_AXIS_CHECK.validate_python(node.axis)
    except ValidationError as e:
        raise LayoutError(
            f"{state.layout_path}: states dimension "
            f"{node.dimension!r} has an invalid expanded axis: {e}"
        ) from e

    if node.dimension not in catalog:
        return axis

    declared = {entry.value: entry.token for entry in catalog[node.dimension]}
    problems: list[str] = []
    for entry in axis:
        if entry.value not in declared:
            problems.append(f"value {entry.value!r} is not declared in the catalog")
        elif entry.token != declared[entry.value]:
            problems.append(
                f"value {entry.value!r} uses token {entry.token!r}, "
                f"but the catalog records {declared[entry.value]!r}"
            )

    if problems:
        raise LayoutError(
            f"{state.layout_path}: states dimension "
            f"{node.dimension!r} conflicts with the manifest catalog:\n"
            + "\n".join(f"  - {problem}" for problem in problems)
            + "\nexplicit axes may select and reorder catalog entries, "
            "but must preserve their recorded value/token bindings"
        )

    return axis


def _pending_dimensions(node: LayoutNode) -> tuple[str, ...]:
    """The dimensions states nodes inside *node*'s subtree will bind,
    in traversal order, deduplicated.

    One substitution round passes these placeholders through
    untouched: they belong to inner rounds, which substitute them
    when the walk reaches their owning nodes.  A states node binds
    its own dimension, so the node itself counts.
    """
    if isinstance(node, StatesNode):
        pending = [node.dimension]
        for child in node.children:
            pending.extend(_pending_dimensions(child))
        return tuple(dict.fromkeys(pending))
    if isinstance(node, (RowNode, GridLayout, CardNode)):
        nested: list[str] = []
        for child in node.children:
            nested.extend(_pending_dimensions(child))
        return tuple(dict.fromkeys(nested))
    return ()


def _expand_all(
    nodes: tuple[LayoutNode, ...],
    *,
    dimension: str,
    binding: DimensionValue,
    bound: tuple[str, ...],
    path: Path,
) -> tuple[LayoutNode, ...]:
    """One substitution round over every child, in order."""
    return tuple(
        _expand_node(
            child, dimension=dimension, binding=binding, bound=bound, path=path
        )
        for child in nodes
    )


def _expand_markdown_text(
    text: str,
    *,
    dimension: str,
    binding: DimensionValue,
    bound: tuple[str, ...],
    path: Path,
) -> str:
    """Expand states text between valid markdown artifact variables.

    Valid markdown variables are opaque only within string-valued
    ``core.markdown.text``. This helper preserves their exact spelling;
    malformed braces and unbound states placeholders still reach the
    strict expansion engine. The joined result is never re-expanded.
    """
    parts: list[str] = []
    cursor = 0
    for match in MARKDOWN_VARIABLE_RE.finditer(text):
        parts.append(
            expand_template(
                text[cursor : match.start()],
                dimension=dimension,
                binding=binding,
                path=path,
                scope=bound,
            )
        )
        parts.append(match.group(0))
        cursor = match.end()
    parts.append(
        expand_template(
            text[cursor:],
            dimension=dimension,
            binding=binding,
            path=path,
            scope=bound,
        )
    )
    return "".join(parts)


def _expand_parameters(
    placement: ComponentPlacement,
    *,
    dimension: str,
    binding: DimensionValue,
    bound: tuple[str, ...],
    path: Path,
) -> dict[str, JsonValue]:
    """Expand parameter keys and values in their declared order.

    Valid markdown variables are opaque only within string-valued
    ``core.markdown.text``. Eligibility uses the original placement id
    and parameter key, never the expanded key. Other values recurse
    through the ordinary states engine. Expanded keys must be unique
    at every mapping level; collisions never overwrite parameters.
    """
    parameters: dict[str, JsonValue] = {}
    originals: dict[str, str] = {}
    for key, value in placement.parameters.items():
        expanded_key = expand_template(
            key, dimension=dimension, binding=binding, path=path, scope=bound
        )
        claim_expanded_key(
            originals,
            key=key,
            expanded=expanded_key,
            dimension=dimension,
            raw=binding.value,
            path=path,
        )
        if placement.id == "core.markdown" and key == "text" and isinstance(value, str):
            expanded_value: JsonValue = _expand_markdown_text(
                value, dimension=dimension, binding=binding, bound=bound, path=path
            )
        else:
            expanded_value = substitute_binding(
                value, dimension=dimension, binding=binding, path=path, scope=bound
            )
        parameters[expanded_key] = expanded_value
    return parameters


def _expand_placement(
    placement: ComponentPlacement,
    *,
    dimension: str,
    binding: DimensionValue,
    bound: tuple[str, ...],
    path: Path,
) -> ComponentPlacement:
    """One substitution round over a placement: the free string
    leaves take the round's value; the addressing and policy fields
    ride untouched — ``id`` refuses placeholders at load, and the
    policies are enums. Valid markdown variables in string-valued
    ``core.markdown.text`` remain opaque for component resolution.
    """
    title = (
        expand_template(
            placement.title,
            dimension=dimension,
            binding=binding,
            path=path,
            scope=bound,
        )
        if placement.title is not None
        else None
    )
    parameters = _expand_parameters(
        placement, dimension=dimension, binding=binding, bound=bound, path=path
    )
    return placement.model_copy(update={"title": title, "parameters": parameters})


def _expand_states_node(
    node: StatesNode,
    *,
    dimension: str,
    binding: DimensionValue,
    bound: tuple[str, ...],
    path: Path,
) -> StatesNode:
    """Expand a nested group's title and explicit axis binding fields.

    The title labels the group, not an individual panel. Enclosing
    rounds substitute their bindings here. Axis uniqueness and catalog
    agreement are checked when the expanded node resolves its axis.
    """
    title = (
        expand_template(
            node.title,
            dimension=dimension,
            binding=binding,
            path=path,
            scope=bound,
        )
        if node.title is not None
        else None
    )
    axis = (
        tuple(
            DimensionValue(
                value=expand_template(
                    entry.value,
                    dimension=dimension,
                    binding=binding,
                    path=path,
                    scope=bound,
                ),
                token=expand_template(
                    entry.token,
                    dimension=dimension,
                    binding=binding,
                    path=path,
                    scope=bound,
                ),
            )
            for entry in node.axis
        )
        if node.axis is not None
        else None
    )
    return node.model_copy(
        update={
            "title": title,
            "axis": axis,
            "children": _expand_all(
                node.children,
                dimension=dimension,
                binding=binding,
                bound=bound,
                path=path,
            ),
        }
    )


def _expand_node(
    node: LayoutNode,
    *,
    dimension: str,
    binding: DimensionValue,
    bound: tuple[str, ...],
    path: Path,
) -> LayoutNode:
    """One substitution round over this dimension's free strings.

    Bare placeholders and '.token' select the recorded token;
    '.value' selects the original source value.
    The decided architecture, one round per states node: this round
    substitutes exactly its own dimension across the whole subtree
    — placement titles, parameter keys and values, card titles,
    and nested states nodes' explicit axis entries included — while
    placeholders naming a dimension in *bound* pass through
    untouched, because their owning node's round substitutes them
    when the walk reaches it. Valid markdown variables in
    string-valued ``core.markdown.text`` are opaque to every round.
    Nesting resolves by round order, and a shadowed dimension means
    the outer round wins: its round has already replaced every
    occurrence before the inner node's round runs.
    """
    if isinstance(node, ComponentPlacement):
        return _expand_placement(
            node, dimension=dimension, binding=binding, bound=bound, path=path
        )
    if isinstance(node, (RowNode, GridLayout)):
        return node.model_copy(
            update={
                "children": _expand_all(
                    node.children,
                    dimension=dimension,
                    binding=binding,
                    bound=bound,
                    path=path,
                )
            }
        )
    if isinstance(node, CardNode):
        title = (
            expand_template(
                node.title, dimension=dimension, binding=binding, path=path, scope=bound
            )
            if node.title is not None
            else None
        )
        return node.model_copy(
            update={
                "title": title,
                "children": _expand_all(
                    node.children,
                    dimension=dimension,
                    binding=binding,
                    bound=bound,
                    path=path,
                ),
            }
        )
    if isinstance(node, StatesNode):
        return _expand_states_node(
            node, dimension=dimension, binding=binding, bound=bound, path=path
        )
    assert isinstance(node, DiagnosticsNode)  # the node union is exhausted
    return node


def _prepare_states(
    state: _WalkState,
    node: StatesNode,
    scope_prefix: tuple[str, ...],
) -> _PreparedNode:
    """Resolve an axis and prepare every panel without rendering."""
    axis = _states_axis(state, node)
    scope = scope_prefix + (node.dimension,)
    panels: list[_PreparedPanel] = []

    for binding in axis:
        children: list[_PreparedNode] = []
        for child in node.children:
            bound = scope + _pending_dimensions(child)
            try:
                expanded = _expand_node(
                    child,
                    dimension=node.dimension,
                    binding=binding,
                    bound=bound,
                    path=state.layout_path,
                )
            except SpecError as e:
                # Expansion messages already include the layout path.
                raise LayoutError(str(e)) from e
            except ValidationError as e:
                # Nested explicit DimensionValue construction validates
                # its expanded fields before axis-level validation.
                raise LayoutError(
                    f"{state.layout_path}: states dimension "
                    f"{node.dimension!r} produced an invalid expanded "
                    f"binding for value {binding.value!r}: {e}"
                ) from e

            children.append(_prepare(state, expanded, scope_prefix=scope))

        panels.append(_PreparedPanel(value=binding.value, children=tuple(children)))

    return _PreparedNode(source=node, panels=tuple(panels))


def _prepare(
    state: _WalkState,
    node: LayoutNode,
    scope_prefix: tuple[str, ...] = (),
) -> _PreparedNode:
    """Prepare a complete subtree without resolving or rendering plugins."""
    if isinstance(node, (ComponentPlacement, DiagnosticsNode)):
        return _PreparedNode(source=node)
    if isinstance(node, StatesNode):
        return _prepare_states(state, node, scope_prefix)

    return _PreparedNode(
        source=node,
        children=_prepare_all(state, node.children, scope_prefix),
    )


def _prepare_all(
    state: _WalkState,
    nodes: tuple[LayoutNode, ...],
    scope_prefix: tuple[str, ...] = (),
) -> tuple[_PreparedNode, ...]:
    """Eagerly prepare every child in declaration order."""
    return tuple(_prepare(state, node, scope_prefix) for node in nodes)


def _walk_states(
    state: _WalkState,
    prepared: _PreparedNode,
) -> StatesEntry | None:
    """Render prepared panels, dropping only those whose children collapse."""
    node = prepared.source
    assert isinstance(node, StatesNode)

    panels: list[StatePanel] = []
    for panel in prepared.panels:
        children = _walk_all(state, panel.children)
        if children:
            panels.append(StatePanel(value=panel.value, children=children))

    if not panels:
        return None

    return StatesEntry(
        dimension=node.dimension,
        kind=node.kind,
        panels=tuple(panels),
        title=node.title,
    )


def _walk(
    state: _WalkState,
    prepared: _PreparedNode,
) -> DocumentNode | None:
    """Render one prepared node; expansion never runs in this phase."""
    node = prepared.source

    if isinstance(node, ComponentPlacement):
        return _resolve_placement(state, node)
    if isinstance(node, DiagnosticsNode):
        return DiagnosticsEntry()
    if isinstance(node, StatesNode):
        return _walk_states(state, prepared)

    children = _walk_all(state, prepared.children)
    if not children:
        return None

    if isinstance(node, RowNode):
        return RowEntry(split=node.split, children=children)
    if isinstance(node, GridLayout):
        return GridEntry(split=node.split, children=children)

    assert isinstance(node, CardNode)
    return CardEntry(
        title=node.title,
        layout=node.layout,
        split=node.split,
        children=children,
    )


def _walk_all(
    state: _WalkState,
    nodes: tuple[_PreparedNode, ...],
) -> tuple[DocumentNode, ...]:
    """Render in declaration order, dropping nodes that collapse."""
    walked = (_walk(state, node) for node in nodes)
    return tuple(entry for entry in walked if entry is not None)


def _component_map(
    plugins: Iterable[ReportPlugin],
) -> dict[str, tuple[ReportPlugin, ReportComponent]]:
    """Index a plugin set's components by id, in declaration order.

    The registry guarantees id uniqueness across plugins, so this is
    an index build, not a re-check — the one shape both of the walk's
    maps (gated and full) share."""
    return {
        component.id: (plugin, component)
        for plugin in plugins
        for component in plugin.components
    }


def build_report(
    layout_path: Path,
    store: ArtifactStore,
    registry: PluginRegistry | None = None,
) -> ReportDocument:
    """Build one report document: a layout, a manifest's artifact
    store, and the loaded plugins in, one registry-free document out.

    *registry* injects a fixed plugin set — the tests' door — and
    defaults to the installed environment.  Authoring failures raise
    :class:`~workflow_coda.errors.LayoutError` (layout, theme, and
    states-expansion problems), a policy-``fail`` placement raises
    :class:`~workflow_coda.errors.ComponentUnavailableError`, and a
    plugin's own bug never fails the build: it renders in place, the
    ledger carrying the details.  See the module docstring for the
    pipeline's steps.
    """
    layout = load_layout(layout_path)
    if registry is None:
        registry = PluginRegistry.load()
    schema_version = store.manifest.schema_version
    supporting = registry.plugins_supporting(schema_version)
    gated = _component_map(supporting)
    full = _component_map(registry.plugins)
    library = IconLibrary(
        IconSource.for_plugin(plugin.metadata.id, plugin.metadata.icons_package)
        for plugin in supporting
        if plugin.metadata.icons_package is not None
    )
    diagnostics: list[Diagnostic] = []
    if layout.theme is None:
        theme = DEFAULT_THEME_PAIR
        diagnostics.append(
            Diagnostic(
                kind=DiagnosticKind.DEFAULT_THEME,
                subject="theme",
                message=(
                    "no theme declared in the layout — the report "
                    "uses the built-in light/dark theme pair; add "
                    "'theme: {light: default, dark: default-dark}' "
                    "to select it explicitly, or give a custom "
                    "theme file path for each mode"
                ),
            )
        )
    else:
        theme = _resolve_theme_pair(layout_path, layout.theme)
    header_color = _resolve_header_color(theme, layout.header_color)
    logo = _prepare_logo(layout_path, layout.logo, library, diagnostics)
    favicon = _prepare_asset(
        layout_path,
        layout.favicon,
        "favicon",
        DiagnosticKind.FAVICON_OMITTED,
        diagnostics,
    )
    context = RenderContext(store=store, theme=theme, icons=library)
    state = _WalkState(
        gated=gated,
        full=full,
        context=context,
        diagnostics=diagnostics,
        ok_component_ids=[],
        missing_policy=layout.on_missing,
        unavailable_policy=layout.on_unavailable,
        schema_version=schema_version,
        layout_path=layout_path,
    )

    # Materialize every tab before the first component render.
    # A generator here would interleave preparation and rendering.
    prepared_tabs = tuple(
        (tab.title, _prepare_all(state, tab.components)) for tab in layout.tabs
    )

    tabs: list[DocumentTab] = []
    for title, prepared_nodes in prepared_tabs:
        nodes = _walk_all(state, prepared_nodes)
        if nodes:
            tabs.append(DocumentTab(title=title, nodes=nodes))

    chrome: list[ChromeContribution] = []
    for component_id in state.ok_component_ids:
        _, component = gated[component_id]
        if component.css is not None or component.js is not None:
            chrome.append(
                ChromeContribution(
                    component_id=component_id,
                    css=component.css,
                    js=component.js,
                )
            )
    return ReportDocument(
        title=layout.title,
        subtitle=layout.subtitle,
        author=layout.author,
        version=layout.version,
        theme=theme,
        logo=logo,
        favicon=favicon,
        manifest=store.manifest,
        tabs=tuple(tabs),
        diagnostics=tuple(diagnostics),
        chrome=tuple(chrome),
        header_color=header_color,
        header_variant=layout.header_variant,
    )
