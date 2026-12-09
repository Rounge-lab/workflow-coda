=================
Authoring reports
=================

The :doc:`"hello world" report <../tutorials/hello-report>` taught the
two files and the build. This guide covers composing a multi-tab page,
repeating content across states, deciding what happens when a component
is missing or has no data, giving the report a look of its own, and
reading the build's messages. Each section is a task you can do on its
own; every exact shape links into the
:doc:`reference documentation <../reference/index>`.

The two files and the command
------------------------------

A report combines a manifest written by the pipeline, a layout written
by the report author, and optional custom theme files:

* ``manifest.json`` — the pipeline's claim list of what a run
  produced. You do not usually write it, but you read it: every
  data-backed placement in your layout asks for an artifact *type*
  it declares.
* ``layout.yaml`` — yours: the report's identity and its content,
  tab by tab.
* Custom theme files — optional complete declarations of colors and
  fonts, selected separately for light and dark mode. Bundled themes
  need no additional files.

.. code-block:: console

   $ workflow-coda build manifest.json layout.yaml

Success is silent and writes ``report.html`` in the working
directory (``-o`` chooses another path). A failure prints one
teaching message on stderr, naming the file, the problem, and the
fix; the exit codes are documented in
:doc:`../reference/cli`.

Two path rules keep everything findable: artifact paths in the
manifest resolve against the manifest's directory, and theme, logo,
and favicon paths in the layout resolve against the layout's
directory. Keeping a report's files together in one directory makes
both trivial — the tutorial's structure is the one to copy.

The full grammar of both files — every key, its shape, its meaning —
is the schemas page: :doc:`../reference/schemas/index`. This
guide tells you when to reach for a key; the schemas define it.

Placing components
------------------

A tab's ``components:`` list places content. A placement is three
keys:

* ``id`` — the component, ``<plugin_id>.<component_name>``. What
  ships with the framework is documented component by component in
  :doc:`../reference/core/index`.
* ``title`` — optional; a name for *this instance*, overriding the
  component's default card title.
* ``parameters`` — the component's own configuration. Outside states,
  these pass to its render call as written. Inside states, the framework
  substitutes recognized placeholders for each active layout dimension;
  other brace syntax passes through unchanged. Every component documents
  and validates its own parameter vocabulary.

The same component may be placed any number of times, each with its
own title and parameters.

Composing the page
------------------

Placements sit in composition nodes, and nodes nest: a row, grid,
card, or states node takes a ``children:`` list that speaks the same
grammar as a tab's list.

* ``row`` — children side by side; ``split`` gives width ratios, one
  per child (``[2, 1]`` makes the first child twice the width of the
  second). Omitted, equal widths. Every ratio layout collapses to
  a single column on small screens.
* ``grid`` — children flow into columns given by the required
  ``split``; the last row may be short.
* ``card`` — a titled group of children; ``layout: stack | row |
  grid`` picks the inner arrangement.
* ``diagnostics`` — places the report's diagnostics panel at this
  spot in the page.
* ``states`` — builds its children once per axis value, such as a
  batch or sample. Readers select which state's content is visible;
  every state's content is already embedded.

Two rules worth internalizing early:

* One tab, one panel: each tab becomes one page section, and the
  tab bar appears the moment a second tab exists. A single-tab
  report renders no bar at all.
* Composition collapses honestly: when every child of a row, grid,
  or card resolves to nothing, the container disappears too. A states
  panel whose children all resolve away disappears; if every panel
  disappears, its states node disappears too. A tab left with nothing
  drops from the report. The diagnostics ledger still records why.

While composing, comment freely: YAML comments are the cheap way to
park a placement, and a tab that needs to disappear entirely is
commented out whole (a tab requires at least one node).

Repeating content for batches or samples
----------------------------------------

Use ``states`` when the same report structure should read different
artifacts for each batch, sample, patient, or other dimension. Name
a dimension from the manifest's dimension catalog and move the repeated
placements under ``children``. Normally, omit ``axis``: the builder uses
the catalog's recorded bindings and order.

The tutorial's small layout is a complete example:

.. literalinclude:: ../../../examples/states-report/layout.yaml
   :language: yaml
   :caption: One KPI template expanded for batches a and b

It reads this manifest:

.. literalinclude:: ../../../examples/states-report/manifest.json
   :language: json
   :caption: The two artifact types addressed by the template

The corresponding files contain:

.. literalinclude:: ../../../examples/states-report/depth-a.json
   :language: json
   :caption: depth-a.json

.. literalinclude:: ../../../examples/states-report/depth-b.json
   :language: json
   :caption: depth-b.json

Adapt the artifact type template to the types your manifest actually
declares. Each dimension binding separates an original value from its
recorded address token:

* ``{batch}`` and ``{batch.token}`` substitute the recorded token.
* ``{batch.value}`` substitutes the original source value.

For example, a binding with ``value: "Batch A"`` and ``token: a``
can display ``Batch A`` while addressing
``org.example.sample_metrics-a``:

.. code-block:: yaml

   type: states
   dimension: batch
   children:
     - id: core.kpi
       title: "Mean depth — {batch.value}"
       parameters:
         artifact: "org.example.sample_metrics-{batch.token}"
         key: depth

States placeholders expand at build time in placement titles,
parameter keys and string values, and card titles. Nested parameter
lists and mappings are included. The component id stays literal:
``core.kpi`` is the component for every batch, not a family of component
ids.

Values and tokens are used exactly as recorded. States has no
``sanitize`` option and never recomputes a token from a display value.
A token used in an artifact address must produce the address your
manifest actually declares.

Verification families and report states are separate mechanisms.
Verification uses its own bare-placeholder language and optional
address sanitization; report states consumes recorded value/token
bindings. Inspect the generated manifest's dimension catalog and
artifact declarations when choosing your report's address template.
See :ref:`families-for-each`.

Component-owned parameter syntax
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Parameters may contain syntax belonging to a component, including
single-brace templates, JSON, or CSS. Outside states, parameter keys
and values pass through unchanged.

Inside states, the builder substitutes exact occurrences of
``{dimension}``, ``{dimension.token}``, and ``{dimension.value}``
for the dimension being expanded. This applies recursively to mapping
keys and string values, including those inside lists. Unknown dimension
names, unsupported selectors, and other brace syntax remain unchanged.

For example, inside a ``batch`` states node whose token is ``a``:

.. code-block:: text

   org.example.fastqc.{batch}.{sample}

becomes:

.. code-block:: text

   org.example.fastqc.a.{sample}

The remaining ``{sample}`` may be expanded by a nested sample states
node, or interpreted by the component. If neither owns it, it remains
literal. Passing text through does not guarantee that a component
accepts it: the component still validates its own configuration.

Substitution is exact substring replacement, with no escape syntax.
In ordinary parameter text, ``{{batch}}`` therefore becomes ``{a}``.
Valid markdown variables have the separate protection described under
`Combining states with markdown variables`_.

Replacement text is not scanned again within the same expansion round.
A later nested states round may encounter and substitute placeholders
introduced by an earlier replacement.

Layout-owned titles and explicit-axis templates remain strict.
Malformed placeholders, unsupported selectors, and dimensions outside
their permitted scope are errors in those fields. Component ids remain
literal.

Choosing an axis and its control
--------------------------------

Omit ``axis`` to use the manifest dimension named by ``dimension``.
Catalog order is preserved. A missing catalog dimension is a build
error: states never derives an axis from artifact types, filenames,
or file availability.

Supply a structured ``axis`` when you want a subset or a different
order:

.. code-block:: yaml

   type: states
   dimension: batch
   axis:
     - value: Batch B
       token: b
     - value: Batch A
       token: a
   children:
     - id: core.kpi
       title: "Mean depth — {batch.value}"
       parameters:
         artifact: "org.example.sample_metrics-{batch.token}"
         key: depth

For a catalog-backed dimension, each explicit value/token pair must
match the catalog. The layout may select and reorder bindings, but
cannot introduce an undeclared value or replace its recorded token.

An explicit axis may also define a layout-local dimension absent
from the catalog. Every entry requires visible-text ``value`` and
``token`` strings. Values and tokens must each be unique; an empty
axis is invalid. The removed ``values`` field is not accepted.

Kind is declared independently of the labels:

* Use ``kind: categorical`` (the default) for peers, such as batches.
  The reader gets a dropdown.
* Use ``kind: ordered`` for a sequence, such as processing stages.
  The reader gets a single-position slider. Positions follow axis
  order, not numeric distances between labels.

Numeric-looking values do not automatically make an axis ordered.
Controls appear when the available shared axis has at least two
values and the dimension affects content on the displayed tab.
A genuinely singleton axis needs no control.

Controls, panel headings, and URL selections use original values,
not address tokens.

Sharing a selection across tabs
--------------------------------

Reuse a dimension name when different parts of the report should react
to the same selection. For example, a ``batch`` states node on a Summary
tab and another on a Details tab share one report-wide batch selection.

Use different dimension names when selections should be independent.

Each relevant states group has a local selector. Groups sharing a
dimension use the same selection and available shared axis, so changing
any selector updates the others and the URL.

Use an optional ``title`` to label a group's selector; otherwise it
uses the dimension name. Titles do not change selection identity, and
shared groups may use different titles.

Selectors in inactive tabs or outer contexts are hidden without
resetting the dimension's selection or removing its URL directive.

.. code-block:: yaml

   type: states
   dimension: batch
   title: Choose a batch
   children:
     - id: core.kpi
       title: "Mean depth — {batch.value}"
       parameters:
         artifact: "org.example.sample_metrics-{batch.token}"
         key: depth

Shared categorical choices are the union of surviving panel values,
in first-occurrence order across the document. If one node contains only
batch ``a`` and another also contains ``b``, selecting ``b`` does not
make the first node quietly display ``a``. It shows a message explaining
that this node has no content for ``b``. Its selector remains available
so the reader can choose ``a`` to restore that content.

Keep shared nodes consistent:

* Declare the same ``kind`` for the dimension everywhere.
* For ordered axes, use compatible sequences. Partial sequences can
  merge, but do not declare ``a`` before ``b`` in one node and ``b``
  before ``a`` in another.

Conflicting kinds or contradictory ordered sequences disable selection
for that dimension, show feedback, and leave its panels stacked.

Nesting selections
-------------------

Nest a states node when one dimension's content belongs inside another,
such as processing steps within each batch. Use distinct dimension names
for the two levels.

The builder expands the outer binding first, then the inner binding.
Both dimensions' selectors can occur in a child title or artifact
address. Both fields of a nested explicit axis entry can also use
outer placeholders:

.. code-block:: yaml

   axis:
     - value: "{batch.value} / Final"
       token: "{batch.token}-final"

For a binding with ``value: "Batch A"`` and ``token: a``, this becomes
``value: "Batch A / Final"`` and ``token: a-final``. The expanded
inner axis is then checked for valid fields, unique values and tokens,
and agreement with any catalog dimension it names.

At read time, inner choices come from nodes in the selected outer
context. Changing the batch can therefore change the available step
choices. With no explicit step directive, the default is the first
available value in first-occurrence order. An explicit step value that
does not exist in the new context is retained in the URL; feedback
explains the mismatch and the affected dimension remains stacked.

Avoid nesting a dimension inside itself. Although build-time substitution
uses the outer round's binding for a shadowed placeholder, read-time
selection still treats the dimension as one global key. It cannot provide
two independent selections for that name.

Also avoid making dimensions depend on one another in opposite nesting
orders in different parts of the report. Cyclic dependencies degrade to
stacked content with feedback instead of inventing a resolution order.

Combining states with markdown variables
----------------------------------------

States placeholders and ``core.markdown`` variables have different jobs:

* ``{batch}`` and ``{batch.token}`` receive the recorded address token
  during report building.
* ``{batch.value}`` receives the original source value during report
  building.
* ``{{ depth }}`` receives a value from the markdown component's JSON
  artifact during component rendering.

In string-valued ``core.markdown.text``, valid double-brace variables
survive every states expansion round. You can combine the languages
in ``Batch {batch.value}: **{{ depth }}**``, backed by an artifact
address such as ``org.example.sample_metrics-{batch.token}``.

This protection belongs only to the component's original ``text``
string parameter. Parameter keys, artifact addresses, other components'
parameters, and non-string ``text`` values use ordinary permissive
parameter substitution. A parameter key that expands into ``text``
does not gain protection during that expansion round.

Without this protection, a recognized single-brace occurrence inside
double braces can still be substituted. For example, ordinary parameter
text ``{{batch}}`` becomes ``{a}`` when the batch token is ``a``.
Other brace syntax remains unchanged. The markdown component itself
still validates and resolves its variables during rendering.

Titles remain strict layout-owned templates; markdown-variable syntax
does not exempt them from states validation.

Linking to a selected report view
---------------------------------

Use the URL fragment to address a tab and state values together. For the
two-batch example, append this fragment to the report's URL:

.. code-block:: text

   #tab=1-headlines&state.batch=b

The tab id is the generated panel id. Tab navigation writes it for you;
you can also inspect the panel's ``id`` in the HTML. A fragment containing
only ``#state.batch=b`` selects the batch and uses the default tab.

Original values are percent-encoded, not slugified. For example,
``Run A`` is addressed as ``Run%20A``; ``Run A`` and ``run-a`` remain
distinct. A binding's address token is not its URL selection value.
The simplest way to obtain a valid link is to select the desired view
with the controls and copy the resulting URL.

The page reads the fragment on initial load and whenever it changes.
Tab interactions preserve state directives, and state interactions
preserve the selected tab and other valid state directives. With the
History API available, interactions replace the current URL rather than
adding a browser-history entry for every selection.

Existing ``#panel-id`` tab links remain accepted.

If an explicit value is unavailable, remove its state directive to use
the default, or choose an available value with the control. Initial load
and fragment changes do not silently repair the URL. Unknown tabs,
malformed directives, and axis conflicts produce visible feedback;
the exact degradation rules are in
:doc:`../reference/schemas/index`.

Handling missing state content
-------------------------------

Choose placement policies before deciding how missing panels should look.
The usual ``on_missing`` and ``on_unavailable`` rules apply independently
to every expanded placement.

* ``on_unavailable: notice`` keeps a notice card in the affected state.
* ``on_unavailable: skip`` drops the unavailable placement and records
  a note. If no child survives, that state's panel disappears.
* ``on_unavailable: fail`` refuses the build if the required data is absent.

A missing selection at read time is different from an unavailable
artifact at build time. The selector only knows panels that survived
building; it cannot fetch or rebuild a missing panel.

Place ``type: diagnostics`` outside the repeated states subtree if you
want one copy of the build ledger. A marker inside states is repeated
with the template, and every copy shows the same complete ledger.

Expansion errors fail before rendering
---------------------------------------

The builder prepares every tab and every states panel before the
first component render. A problem in a later tab, panel, or nested
axis therefore cannot follow an earlier component render.

Preparation checks catalog lookup and agreement, expanded axes,
strict placeholder syntax and scope in layout-owned titles and axis
templates, and expanded parameter keys. Parameter text uses permissive
substitution rather than strict placeholder validation.

Distinct mapping keys must remain distinct after expansion at every
nesting level; collisions are rejected, never silently overwritten.

This is an expansion boundary, not a preflight of plugin behavior.
Component resolution policies still apply during the subsequent
walk, and ``on_unavailable`` depends on the component's rendered
outcome.

Budgeting and checking the complete report
------------------------------------------

States trade report size for self-contained reading. For N values, the
builder expands and renders the repeated template N times. Nested axes
can multiply the content: two batches with three steps each build six
step-content instances. Large tables and figures are embedded for every
instance that renders.

Selection reduces what is visible, not the HTML file's size or build
work. There is no runtime artifact fetching. Keep static content outside
states where possible, and choose a deliberate subset of values in the
layout when a full run would produce an impractically large report.

Before distributing a report, check it in the readers' browser:

* Change tabs and confirm that shared selections remain consistent.
* Change outer states and check nested choices and unavailable-selection
  feedback.
* Operate dropdowns and sliders with the keyboard. If a focused selector
  disappears after a context change, focus should move to the active tab
  button, or to the tab panel when there is no tab bar.
* Disable JavaScript: every tab and state should remain readable, with
  no selection controls.
* Inspect print preview: all tabs and states should appear, with controls
  and selection feedback hidden.
* Reveal figures in different states and confirm that they resize.
* Change a local selector and confirm that other selectors for the
  same dimension show the same selection. Focus should remain in the
  group where you made the change.

Build tests and the framework's minimal-DOM JavaScript tests do not
replace native browser, accessibility, or print checks.

When a component cannot render
------------------------------

Two independent gates, each with its own policy:

* ``on_missing`` — the component id resolves to nothing: the plugin
  is not installed, or the id is a typo. The default ``fail``
  refuses the build, because a dead id is probably an authoring
  mistake; ``notice`` renders the report without it and records the
  omission; ``skip`` drops it silently.
* ``on_unavailable`` — the component resolved, but its data is
  missing: the manifest declares the artifact ``partial``,
  ``failed``, or ``missing``, or does not declare it at all.
  The default ``notice`` renders a card saying so; ``skip`` omits
  the card and records a note; ``fail`` refuses the build.

Both can be set layout-wide or per placement; the placement wins. A
working pattern: keep ``on_missing: fail`` while authoring, so
typos surface immediately, then decide placement by placement which
absences are expected pipeline behavior and mark those ``notice`` or
``skip``.

The two gates are orthogonal: a missing *component* never falls
under ``on_unavailable``, and missing *data* never falls under
``on_missing``.

The diagnostics ledger
-----------------------

The framework records everything noteworthy about a build:
informational notes (the default theme or an omitted logo or favicon),
problems (a missing component or a plugin excluded over schema
versions), and per-component facts (an unavailable outcome under
``skip``). The ledger always records; the panel renders only where
the layout places ``type: diagnostics``.

Place the marker while constructing the report — it is where the
framework talks to you about your own report — and drop it when the
report is final, if your readers do not need it. A placed panel
always renders, and an empty ledger shows "No issues", so it never
leaves a blank.

Read-time selection feedback is separate from this build ledger.
It explains the current URL or shared-axis selection; it does not
rewrite the manifest or add build diagnostics.

Giving the report a look
------------------------

Theme tokens and fonts live in two selected theme declarations. The
layout chooses one for light mode and one for dark mode:

.. code-block:: yaml

   theme:
     light: default
     dark: default-dark

Use custom file paths for either or both members:

.. code-block:: yaml

   theme:
     light: themes/daylight.yaml
     dark: themes/midnight.yaml

Each custom file is a complete declaration, not an override of the
other member. Both must declare matching token names and categorical
palette lengths, apart from the independently optional derivation
overrides documented in the
:doc:`theme reference <../reference/schemas/theme>`.

A theme is a small vocabulary: the required core color tokens, a
categorical ``series`` palette for figures, and two font stacks.

Two layout keys finish the look:

* ``header_color`` — the header bar's background, named as a token
  the theme declares; never a color literal. Omitted means the
  theme's ``primary``. The bar's text color is picked automatically
  for contrast, on any theme. By default, the header is a solid color
  (``header_variant: fill``).
* ``logo`` — two vocabularies. A path addresses an image file next
  to the layout: raster formats embed as data, and an SVG file
  inlines as markup, so a logo authored with ``"currentColor"``
  follows the header's text color. Anything else is a bundled
  icon's name; the shipped vocabulary is documented in
  :doc:`../reference/framework/api/icons`.

``favicon`` takes a path, under the same declared-then-strict rule
as ``logo``: omitted is a recorded note; declared, the file must
exist and be what its extension claims.

When the build fails
--------------------

A refusal means one message that names the file, the problem, and
the fix — the message is the documentation. The families you will
meet:

* A manifest or layout that does not validate — an unknown key (a
  typo), a value of the wrong shape, a duplicated mapping key.
  The message identifies the offending location; duplicate-key
  messages also name the line.
* A layout-owned title or explicit-axis template with a malformed or
  unbound placeholder or an unknown selector, or parameter keys that
  collide after expansion. The error names the layout and offending
  template or keys. Other brace syntax in parameters passes through
  for component interpretation.
* A missing manifest dimension, an explicit axis that disagrees with
  its catalog, or an invalid expanded nested axis. These are
  authoring errors, not missing-data outcomes, and fail before any
  component renders.
* A theme or asset that will not load — a missing file, an
  unsupported extension, an image that does not match its
  extension, or a color literal where a token belongs
  (``header_color: "#ff0000"`` is taught: colors live in the theme).
* A component id that resolves to nothing under the default
  ``on_missing: fail`` — the message lists what *is* available.

An exit code of ``2`` is different: the command itself was wrong —
a missing argument, an unknown flag, a nonexistent path
(:doc:`../reference/cli`).

When the page renders, but...
-----------------------------

* **A quiet notice card** where a component should be: the
  component's data is missing. Check that the manifest declares
  the artifact type with ``status: complete``, and that the file is
  where the manifest says it is.
* **A red failure card**: the component raised while rendering.
  Read the quoted error: it may identify invalid component parameters,
  malformed artifact content, or a plugin bug. Correct the named input,
  or report an unexpected exception to the plugin author.
* **A placement missing, with the panel saying so**:
  ``on_missing: notice`` did its job — a typo'd id, or a plugin not
  installed. A ``plugin_excluded`` diagnostic means a version mismatch:
  the plugin does not support the manifest's ``schema_version``,
  and the diagnostic names both versions.
* **A whole section vanished**: every child resolved away, so the
  composition collapsed. The ledger's notes explain — place the
  panel to read them.
* **A selector disappeared after changing tabs**: its dimension does
  not affect the displayed tab or outer context. The shared selection
  remains in effect elsewhere.
* **States remain stacked with selection feedback**: inspect the URL
  and shared dimension declarations. The page is preserving content
  rather than guessing a replacement selection.

Where next
----------

* :doc:`plugin-development` — writing components of your own,
  beyond what ships.
* :doc:`../reference/core/index` — the components the framework
  ships, parameter by parameter.
* :doc:`../reference/schemas/index` — every key of every file
  and the read-time selection grammar.
