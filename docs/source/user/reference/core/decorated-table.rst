====================
core.decorated_table
====================

One complete artifact-backed table with supplemental bar or heatmap
magnitude decoration.

The table retains every source row. Decoration is calculated at build
time from original numeric values, independently of display rounding.
Sorting, filtering, and copying remain enhancements of content already
present in the page.

Identity
--------

* **Id:** ``core.decorated_table``
* **Default title:** ``Decorated table``
* **Chrome mode:** ``CARD`` — the framework paints the card and the
  placement's resolved title; the component paints the body.

Placing it
----------

.. code-block:: yaml

   - id: core.decorated_table
     title: Sample metrics
     parameters:
       artifact: org.example.samples
       decoration: bar
       decorate_columns: [depth, completeness]
       decoration_scale: column
       caption: Magnitudes relative to each column's maximum.

The artifact must declare ``format: core.tabular``. Placement gates
and ordinary table parameters have the same meaning as for
:doc:`core.table <table>`.

Parameters
----------

All :doc:`core.table parameters <table>` are accepted, including column
selection, widths, scrolling, copy policy, display rounding, missing-value
tokens, and captions.

Additional parameters form a closed vocabulary:

.. list-table::
   :header-rows: 1

   * - Key
     - Default
     - Shape and meaning
   * - ``decoration``
     - ``bar``
     - ``bar`` or ``heatmap``.
   * - ``decorate_columns``
     - Automatic numeric-column selection
     - Non-empty list of unique, non-empty rendered column names.
       Explicitly selected columns must be numeric.
   * - ``decoration_scale``
     - ``column``
     - ``column``, ``row``, or ``table``; chooses the scope of the
       automatic maximum.
   * - ``decoration_max``
     - Automatic maxima
     - A positive, finite number applied to all decorated columns,
       or a non-empty mapping of decorated column names to positive,
       finite numbers. Mapping entries override automatic maxima for
       those columns.
   * - ``color``
     - ``series`` for bars; ``series-1`` for heatmaps
     - ``series`` cycles the theme palette across decorated columns.
       Otherwise, use a theme token such as ``primary`` or ``success``,
       or a specific palette reference such as ``series-2``.
   * - ``column_colors``
     - No overrides
     - Mapping of decorated column names to specific theme tokens or
       ``series-N`` references. An empty mapping is allowed.
       Per-column values cannot be ``series``.

Column references address the final rendered table, after ``columns``
selection. A maximum or color override must name a decorated column,
not merely a column present in the artifact.

Automatic selection follows numeric column inference, including declared
missing-value tokens. A text column or a column with no numeric data is
not selected automatically.

Magnitude and normalization
---------------------------

Decoration uses the absolute magnitude of each original finite numeric
value. Negative values retain their signs in displayed and copied text;
the decoration is not a diverging positive/negative chart.

Automatic normalization considers only decorated, non-missing cells:

``column``
    Each decorated column uses its own maximum magnitude.

``row``
    Each row uses the maximum magnitude across its decorated columns.

``table``
    One maximum magnitude is used across all decorated cells.

Explicit maxima override automatic normalization. Values above an explicit
maximum receive full visual extent without changing their displayed or copied
values. Zero values have zero extent; missing cells receive no decoration.
Missing-value classification follows ``na_values`` and ``keep_default_na``;
whitespace-only fields are always missing.

Normalization happens at build time over the complete rendered table.
Sorting and filtering do not recalculate maxima.

Colors and appearance
---------------------

Theme references are validated against both light and dark themes.
The generated markup uses CSS custom properties, so decoration follows
the browser's active appearance.

With ``color: series``, decorated columns receive palette positions in
selection order, cycling when necessary. Per-column overrides replace
the assigned color without shifting other columns' palette positions.

Heatmaps default to a shared ``series-1`` color. Use ``color: series``
explicitly to assign successive palette colors instead.

Decoration is supplemental and hidden from assistive technology. The
visible number remains the data. Translucent decoration does not guarantee
that every custom theme meets a contrast threshold.

Examples
--------

Bars with explicit maxima and a color override:

.. code-block:: yaml

   - id: core.decorated_table
     title: Depth and completeness
     parameters:
       artifact: org.example.samples
       columns: [sample_id, depth, completeness]
       decoration: bar
       decorate_columns: [depth, completeness]
       decoration_max:
         depth: 40
         completeness: 100
       color: series
       column_colors:
         completeness: success
       round_digits: 1

Heatmap using a shared color and table-wide normalization:

.. code-block:: yaml

   - id: core.decorated_table
     title: Comparable magnitudes
     parameters:
       artifact: org.example.measurements
       decoration: heatmap
       decorate_columns: [value, reference]
       decoration_scale: table
       color: primary
       max_visible_rows: 12
       copy_rows: all

Controls, print, and outcomes
-----------------------------

Sort, filter, copy, width ratios, and scroll viewports behave as documented
for :doc:`core.table <table>`. Copying preserves original source text even
when display rounding is enabled.

Without JavaScript, all rows and their decoration remain available;
enhancement controls stay hidden. Printing removes decoration, controls,
and viewport restrictions, and restores filter-hidden rows in current
sort order.

Malformed decoration parameters raise ``ValueError`` before artifact
access. Column membership, numeric eligibility, and theme references are
validated when rendering. Missing artifacts retain the ordinary
unavailable outcome; malformed artifact shape retains the ordinary
artifact-read failure.

The component declares the same stylesheet and enhancement script as
``core.table``, under its own component banners. A report containing both
components may therefore carry both contributions. The enhancement script
guards each table against repeated initialization.
