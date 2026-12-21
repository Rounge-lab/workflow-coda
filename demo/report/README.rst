========================
Visual inspection report
========================

Build the report from the repository root::

   pixi run demo

Open the file URL printed by the command. The build directory contains
the generated artifacts, verification spec, two stage manifests, their
combined manifest, layout, and self-contained HTML report. Rebuilding
replaces that directory.

Remove the generated files with::

   pixi run demo-clean

The verification warning for ``missing.json`` is intentional. The
report's Outcomes tab also contains intentional missing-component and
unavailable-artifact examples.

Combination smoke test
----------------------

The script verifies flags-mode artifacts into ``flags-manifest.json``
and spec-mode artifacts into ``spec-manifest.json``, with the same
producer and run identity. It then combines them into ``manifest.json``
and builds the report from that combined output.

The flags manifest is supplied twice deliberately. The combination
summary should report three loaded manifests, three deduplicated
declarations, and zero skipped missing artifacts. The intentional
missing output is already declared failed, so its declaration remains.

Before rendering, the script checks that combination preserved the
producer, ordered declarations, verification records, checksums, and
dimension catalogs. A mismatch stops the demo.

The stage manifests share the artifact root. This smoke test exercises
combination and deduplication without relocating the visual fixtures;
the automated tests cover cross-directory rebasing and failure cases.

Inspection checklist
--------------------

* Check header, logo, favicon, theme, footer, and tab navigation.
* Inspect KPI variants, threshold colors, icons, units, and captions.
* Sort, filter, and copy tables; inspect their captions and column order.
* Interact with each chart and resize the browser.
* Change both state selectors and reload the selected URL.
* Inspect markdown formatting and literal substituted data.
* On the Prose tab, check that single-brace templates, JSON/CSS braces,
  and an unclosed double brace remain literal outside states.
* In the categorical States example, check that sample placeholders
  expand and artifact-backed markdown values show 11 or 22. The unknown
  batch dimension, unsupported sample selector, and JSON/CSS braces
  should remain literal without unexpected failures.
* Open and close notices with pointer and keyboard.
* Check responsive layout, print preview, and behavior without JavaScript.
* Inspect the diagnostics ledger for unexpected failures.
* Inspect ``build/manifest.json`` for complete and failed verification
  records, family expansion, and checksums.
* On Decorated tables, compare bar and heatmap decoration, column/row/table
  normalization, explicit maxima, missing and negative values, rounded
  display, original-value copying, and light/dark theme switching.
