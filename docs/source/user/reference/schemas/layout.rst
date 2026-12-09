=============
Report layout
=============

The layout is a YAML file describing report identity and an ordered
list of tabs. Tabs contain component placements and composition nodes.
Its schema version is independent of the
:doc:`manifest <manifest>` version.

Identity
--------

.. list-table::
   :header-rows: 1

   * - Key
     - Required
     - Shape and meaning
   * - ``schema_version``
     - yes
     - The literal ``"0.5.0"``.
   * - ``title``
     - yes
     - Visible text displayed in the page header.
   * - ``subtitle``
     - no
     - Visible text displayed under the title.
   * - ``author``
     - no
     - Visible text displayed in the footer.
   * - ``version``
     - no
     - Visible report revision displayed in the header.
   * - ``theme``
     - no
     - Mapping with required ``light`` and ``dark`` selections.
       Each selects a bundled theme name or a custom
       :doc:`theme <theme>` file relative to the layout.
       Omission uses the bundled default pair and records a diagnostic.
   * - ``logo``
     - no
     - Relative image path or bundled icon name. Omission renders
       without a logo and records a diagnostic.
   * - ``favicon``
     - no
     - Relative image path. Omission renders without a favicon and
       records a diagnostic.
   * - ``header_variant``
     - no
     - ``fill`` (default) or ``gradient``. Selects a solid or
       two-color gradient header background.
   * - ``header_color``
     - no
     - For ``fill``, a theme color token or ``series-N`` entry;
       omission uses ``primary``. For ``gradient``, a required
       two-entry list of color references. Declared references must
       resolve against both members of the report's theme pair.
   * - ``on_missing``
     - no
     - ``fail`` (default), ``notice``, or ``skip``: the layout-wide
       policy for an unresolved component.
   * - ``on_unavailable``
     - no
     - ``notice`` (default), ``skip``, or ``fail``: the layout-wide
       policy for an unavailable component outcome.
   * - ``tabs``
     - yes
     - A non-empty list of tabs, in display order.


Declared theme, logo, and favicon files must load. Assets are embedded
at build time; the written report is self-contained. Header text color
is selected for contrast against the header background.

Header styling
--------------

The header uses a token declared in both members of the report's
:doc:`theme pair <theme>`, such as ``primary`` or ``accent``, or a
categorical palette entry such as ``series-1``. Series indices start
at 1 and must be within both palettes. Color literals are not
accepted in the layout; declare them in the theme files and reference
their tokens.

Header backgrounds and contrast-selected inks are derived
independently for each mode.
By default, the header has a solid ``primary`` background. To choose
another solid color:

.. code-block:: yaml

   header_color: accent

``header_variant: fill`` may be written explicitly, but is the
default. Omitted or ``null`` ``header_color`` uses ``primary`` and
does not produce an omission diagnostic.

A gradient requires ``header_variant: gradient`` and exactly two
color references, in written order:

.. code-block:: yaml

   header_variant: gradient
   header_color: [primary, accent]

Token and series references may be mixed:

.. code-block:: yaml

   header_variant: gradient
   header_color: [primary, series-2]

A single color or omitted color is invalid for
``gradient``; a color list is invalid for ``fill``.
Header ink is selected from the theme's ``text-light`` and
``text-dark`` colors. For a solid background, selection compares
contrast against that color. For a gradient, it compares contrast
against the mean relative luminance of both stops. This is a
heuristic, not a guarantee of sufficient contrast at every point
along the gradient.

A theme-declared ``header-background`` token overrides the requested
header background, including a gradient, with its solid color. Ink
is then selected against that effective background. A theme-declared
``header-text`` token overrides the selected ink independently.
Declared layout color references must still resolve, even when a
theme override takes precedence.

Tabs and placements
-------------------

A tab has a ``title`` and a non-empty ``components`` list. A report
with one tab renders no tab bar.

A node with ``id`` is a placement; a node with ``type`` is a
composition. A node with both or neither is invalid.

.. list-table::
   :header-rows: 1

   * - Placement key
     - Required
     - Shape and meaning
   * - ``id``
     - yes
     - Component id: ``<plugin_id>.<component_name>``.
   * - ``title``
     - no
     - Visible text overriding the component's default title.
   * - ``parameters``
     - no
     - Object, default ``{}``. Its keys and JSON-compatible values
       belong to the component.
   * - ``on_missing``
     - no
     - Per-placement override of the layout policy.
   * - ``on_unavailable``
     - no
     - Per-placement override of the layout policy.

Composition nodes
-----------------

Composition nodes may nest. Their children use the same placement and
composition grammar as a tab's ``components`` list.

.. list-table::
   :header-rows: 1

   * - ``type``
     - Other keys
     - Meaning
   * - ``row``
     - ``children``; optional ``split``
     - Non-empty children displayed side by side.
   * - ``grid``
     - ``children``; required ``split``
     - Non-empty children flowing row-major into columns.
   * - ``card``
     - ``children``; optional ``title``, ``layout``, ``split``
     - A titled grouping. ``layout`` is ``stack`` (default), ``row``,
       or ``grid``. A stack rejects ``split``.
   * - ``diagnostics``
     - none
     - Places the report's complete diagnostics ledger.
   * - ``states``
     - ``dimension``, ``children``; optional ``kind``, ``axis``
     - Expands its children for each recorded value/token binding.

``split`` is a list of at least two positive numeric ratios. A row
takes one ratio per child; without ``split``, its children have equal
widths. A grid requires column ratios. Booleans and non-positive
values are rejected.

States
------

.. list-table::
   :header-rows: 1

   * - Key
     - Required
     - Shape and meaning
   * - ``type``
     - yes
     - The literal ``states``.
   * - ``dimension``
     - yes
     - Name matching ``[a-z][a-z0-9_-]*``. It is both the placeholder
       name and the report-wide selection key.
       Nested titles may use enclosing states bindings, but not the
       group's own binding.
   * - ``title``
     - no
     - Visible-text label for this group's local selector. Omitted or
       ``null`` uses the dimension name. Titles are presentation only
       and do not change shared selection identity.
   * - ``kind``
     - no
     - ``categorical`` (default) or ``ordered``. Kind is declared,
       not inferred from labels.
   * - ``axis``
     - no
     - Non-empty list of mappings containing ``value`` and ``token``.
       Both fields are visible-text strings. Values and tokens must
       each be unique. Omitted or ``null`` selects the manifest
       dimension named by ``dimension``.
   * - ``children``
     - yes
     - Non-empty list of nodes expanded for each value.

Unknown states keys are rejected.
Axis order is preserved; values and tokens are not normalized.
An omitted axis requires the named dimension in the manifest's dimension
catalog. A missing dimension is a build error; artifact types and file
discovery are never fallback sources.

An explicit axis may define a layout-local dimension absent from the
catalog. For a catalog-backed dimension, it may select a subset and
change its order, but each value must retain its recorded token.
Undeclared values and conflicting tokens are errors.

Catalog membership describes producer declarations, not artifact-file
availability. Axis resolution does not read artifact files.

Expansion
~~~~~~~~~

For each binding, placeholders select:

.. list-table::
   :header-rows: 1

   * - Placeholder
     - Replacement
   * - ``{sample}``
     - Recorded token.
   * - ``{sample.token}``
     - Recorded token.
   * - ``{sample.value}``
     - Original source value.

Use the owning dimension's name in place of ``sample``. Panel headings
and read-time selections use original values, not tokens. States never
sanitizes or recomputes a token.

Layout-owned templates
......................

Placement titles, card titles, and both fields of nested explicit-axis
entries use strict placeholder validation. Placeholders must have valid
syntax, use a supported selector, and name a dimension in the permitted
scope.

A states group's own title may reference enclosing states dimensions,
but not its own binding. A root states title therefore cannot contain
placeholders.

Only an opening ``{`` starts a strict placeholder; a lone ``}`` is
literal. There is no escape for a literal opening brace in these
layout-owned templates.

Component parameters
....................

Outside states, parameter mapping keys and values pass through
unchanged. Inside states, exact occurrences of ``{dimension}``,
``{dimension.token}``, and ``{dimension.value}`` are substituted for
the dimension being expanded.

Substitution applies recursively to mapping keys and string values,
including those inside lists. Unknown dimensions, unsupported selectors,
and arbitrary brace syntax remain unchanged for component
interpretation. Numbers, booleans, and null remain unchanged.

Substitution uses exact substring matching, not an additional escaping
grammar. Ordinary parameter text ``{{sample}}`` becomes ``{sample-a}``
when the sample token is ``sample-a``.

Valid ``{{ variable }}`` expressions in string-valued
``core.markdown.text`` are opaque to states expansion; the markdown
component resolves them instead. This protection applies only when
the placement id is ``core.markdown`` and the original parameter key
is ``text``. A key that expands into ``text`` does not gain protection
during that round. Other parameters use ordinary permissive substitution.

Expansion order and validation
..............................

Placement ids, policies, splits, dimension names, and kinds remain
literal. Expanded mapping-key collisions are rejected at every nesting
level; expansion never overwrites data.

All tabs and panels are expanded before any component renders.
Missing catalog dimensions, conflicting bindings, invalid expanded
axes, strict title or axis-template errors, and expanded mapping-key
collisions therefore fail before the first component render.
Component parameter validation, plugin availability policies, and
render-dependent unavailable outcomes are handled separately.

Nested outer placeholders substitute before inner expansion.
Replacement text is not scanned again within the same round, but later
nested rounds may encounter it. If a nested node reuses an outer
dimension name, recognized occurrences in the original parameter text
have already received the outer binding.

Each expanded placement follows the ordinary resolution and
unavailable-data policies. Empty panels and states nodes collapse
upward through enclosing compositions and tabs. Diagnostics markers
repeat with the template but each displays the complete build ledger.

All surviving states are embedded in the report. Expansion therefore
increases build work and HTML size; nested axes can multiply the
number of instances. Read-time controls select visibility, not build
work. See :doc:`selection-fragments` for selection and degradation.

YAML authoring and loading
--------------------------

* Text fields require visible text; whitespace-only text is rejected.
* Duplicate mapping keys are rejected, with the key and line reported.
* YAML booleans are booleans: quote words such as ``"no"`` where a
  string is intended.
* Unknown model keys are rejected.
* An opening brace outside states is rejected in placement and card
  titles. Component parameters may contain arbitrary brace syntax and
  pass through unchanged outside states.
* Report identity strings and tab titles cannot be bound by states.
  Placement ids cannot contain placeholders.
* Theme, logo, and favicon paths are resolution strings, not states
  templates.

Layouts at versions ``<0.5.0`` are not supported by the current
``workflow-coda`` version. Layout and manifest versions are independent. See the
:doc:`layout loader API <../framework/api/layout_loader>`.

Example
-------

.. code-block:: yaml

   schema_version: "0.5.0"
   title: Run summary
   theme:
     light: default
     dark: default-dark
   header_variant: gradient
   header_color: [primary, accent]
   tabs:
     - title: Headlines
       components:
         - id: core.kpi
           title: Mean depth
           parameters:
             artifact: org.example.sample_metrics
             key: depth
             unit: x
         - type: diagnostics
