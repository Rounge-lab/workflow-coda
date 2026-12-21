"""The end-to-end seam test: the core plugin through the real CLI.

One bundle, one layout placing core.kpi twice — one healthy placement
with a title override, a threshold policy, and an icon; one untitled
placement against a failed artifact — core.table twice — one titled
placement with the columns policy and a caption, one default — and
core.chart once — the same samples artifact as a hue-grouped bar
figure, the tabular format's second reader — plus a placed
diagnostics panel, built through the installed environment's entry
point (no injected registry anywhere): CLI → builder → registry →
component → renderer → the written page.  The seam proof:
framework-owned content rendering through the full pipeline, through
the tab grammar, in both chrome modes — the healthy TILE's
self-painted card and the CARD's framework-painted card, the degraded
tile's notice card — with the page-chrome channel census and the
figure channel (Plotly.js plus the figure's own bootstrap) pinned end
to end, and the diagnostics panel placed where the layout chose."""

import html
import json
from pathlib import Path

from factories import (
    make_artifact_payload,
    make_manifest_payload,
    make_producer_payload,
    write_manifest_file,
)
from table_assertions import table_rows

from workflow_coda.cli import main
from workflow_coda.layout import LAYOUT_SCHEMA_VERSION
from workflow_coda.theme import DEFAULT_THEME

_STATS_TYPE = "org.example.stats"
_FAILED_TYPE = "org.example.failed"
_SAMPLES_TYPE = "org.example.samples"


def _write_bundle(tmp_path: Path) -> Path:
    """Write the three-artifact integration bundle.

    Includes complete JSON stats, a declared-but-failed artifact
    whose file need not exist, and a core.tabular samples table with
    depths whose numeric and lexicographic sort orders differ.
    """
    (tmp_path / "stats.json").write_text(
        json.dumps({"depth": 12.4}),
        encoding="utf-8",
    )
    (tmp_path / "samples.tsv").write_text(
        "sample_id\tdepth\tstatus\nS1\t9\tpassed\nS2\t100\tfailed\nS3\t10\tpassed\n",
        encoding="utf-8",
        newline="\n",
    )

    manifest = make_manifest_payload(
        producer=make_producer_payload(name="seam-fixture", version="1.0"),
        artifacts=[
            make_artifact_payload(
                id="stats",
                type=_STATS_TYPE,
                schema_version="0.1.0",
                path="stats.json",
                format="json",
                status="complete",
            ),
            make_artifact_payload(
                id="broken",
                type=_FAILED_TYPE,
                schema_version="0.1.0",
                path="broken.json",
                format="json",
                status="failed",
            ),
            make_artifact_payload(
                id="samples",
                type=_SAMPLES_TYPE,
                schema_version="0.1.0",
                path="samples.tsv",
                format="core.tabular",
                status="complete",
            ),
        ],
    )
    return write_manifest_file(tmp_path, manifest, name="manifest.json")


def _write_layout(tmp_path: Path) -> Path:
    """A tab layout placing core.kpi twice — once titled,
    statused, and iconed; once untitled against the failed artifact —
    core.table twice — once titled with the columns policy and a
    caption, once default — core.chart once — the samples artifact as
    a hue-grouped bar figure beside its table — and the diagnostics
    panel in its own tab: the tab grammar, both chrome modes, and the
    figure channel, end to end."""
    layout = (
        f'schema_version: "{LAYOUT_SCHEMA_VERSION}"\n'
        + """\
title: Sample QC
tabs:
  - title: Headlines
    components:
      - id: core.kpi
        title: Mean depth
        parameters:
          artifact: org.example.stats
          key: depth
          unit: x
          caption: All samples above 10x.
          icon: core-check
          thresholds:
            ok: {above: 10}
      - id: core.kpi
        parameters:
          artifact: org.example.failed
          key: depth
  - title: Samples
    components:
      - id: core.table
        title: Sample status
        parameters:
          artifact: org.example.samples
          columns: [status, sample_id]
          column_widths: [1, 2]
          max_visible_rows: 2
          copy_rows: visible
          caption: Per-sample status.
      - id: core.table
        parameters:
          artifact: org.example.samples
      - id: core.chart
        title: Depth by sample
        parameters:
          artifact: org.example.samples
          chart: bar
          x: sample_id
          y: depth
          hue: status
  - title: Diagnostics
    components:
      - type: diagnostics
"""
    )
    path = tmp_path / "layout.yaml"
    path.write_text(layout, encoding="utf-8")
    return path


def test_core_components_render_through_the_cli(tmp_path: Path) -> None:
    manifest = _write_bundle(tmp_path)
    layout = _write_layout(tmp_path)
    output = tmp_path / "report.html"

    main(["build", str(manifest), str(layout), "-o", str(output)])

    page = output.read_text(encoding="utf-8")
    # The tab grammar end to end: a bar of three buttons driving three
    # panels, and the tab script inlined to wire them.
    assert '<nav class="coda-tabs" role="tablist"' in page
    assert 'id="tabbtn-1-headlines"' in page
    assert 'id="tabbtn-2-samples"' in page
    assert 'id="tabbtn-3-diagnostics"' in page
    assert '<section class="coda-tabpanel" id="1-headlines" role="tabpanel"' in page
    assert '<section class="coda-tabpanel" id="2-samples" role="tabpanel"' in page
    assert '<section class="coda-tabpanel" id="3-diagnostics" role="tabpanel"' in page
    assert 'document.documentElement.classList.add("coda-js")' in page
    # The healthy KPI placement: a TILE that painted its own card —
    # the resolved title, the value, the status ink and class, the icon.
    assert '<article class="coda-tile" data-component="core.kpi">' in page
    assert '<p class="coda-kpi__title">Mean depth</p>' in page
    assert ">12.4" in page
    success = DEFAULT_THEME.colors["success"]
    assert 'style="color: var(--coda-success);"' in page
    assert f"--coda-success: {success};" in page
    assert "coda-kpi--ok" in page
    assert 'class="coda-icon"' in page
    assert 'aria-hidden="true"' in page
    # The degraded placement: an unavailable TILE teaches in the
    # framework's notice card, the declaration's default title its
    # heading — chrome mode is independent of degradation.
    assert "coda-card--notice" in page
    assert "<h3>Key metric</h3>" in page
    # The message's quoting renders as &#39; on disk — the pin
    # unescapes first: content, not bytes.
    assert "declared with status 'failed'" in html.unescape(page)
    # Both KPI placements name their component: a placement is an instance.
    assert page.count('data-component="core.kpi"') == 2
    # The table placements: CARD bodies — the framework paints the
    # card and the resolved title (the TILE above paints its own); one
    # placement carries the columns policy and a caption, the other
    # the header's own order; the build-time stamps ride along.
    assert page.count('data-component="core.table"') == 2
    # Knowing shift: bare table roots now carry copy policy metadata.
    # One placement declares widths, a row limit, and visible copying;
    # the second retains automatic widths and default all-match copying.
    assert (
        page.count(
            '<div class="coda-table coda-table--fixed-widths"'
            ' data-copy-rows="visible" data-max-visible-rows="2">'
        )
        == 1
    )
    assert page.count('<div class="coda-table" data-copy-rows="all">') == 1
    assert page.count('<div class="coda-table__viewport">') == 2
    assert (
        '<colgroup><col style="width: 33.3333333333%">'
        '<col style="width: 66.6666666667%"></colgroup>' in page
    )
    # The row limit is enhancement metadata, never build-time truncation.
    # Cell attributes and presentation spans do not change row content.
    rows = table_rows(page)
    assert ("passed", "S1") in rows
    assert ("failed", "S2") in rows
    assert ("passed", "S3") in rows
    assert "<h3>Sample status</h3>" in page  # the placement's resolved title
    assert "<h3>Table</h3>" in page  # the untitled placement: the declaration default
    # Knowing shift (sort-state icons): was — the two header cells
    # pinned byte-adjacent, adjacency carrying the columns policy's
    # order; now — every column label carries the sort-state stamp
    # before its </th>, so each label pins against the stamp's
    # opening and an index assert carries the order.  Everything
    # else in this census survives: substring pins.
    assert (
        '<th scope="col" data-key="status" data-type="text">status'
        '<span class="coda-table__sort-icon coda-table__sort-icon--idle">' in page
    )
    assert (
        '<th scope="col" data-key="sample_id" data-type="text">sample_id'
        '<span class="coda-table__sort-icon coda-table__sort-icon--idle">' in page
    )
    assert page.index('data-key="status"') < page.index('data-key="sample_id"')
    # Knowing shift (iconed controls): "Filter rows" survives at 2 —
    # the name moved from a label element to the field's aria-label;
    # "Copy as TSV" was 3 and is now 2 — the two buttons' aria-labels
    # — because the js feedback constant that carried the third
    # retired: feedback is a live region now, not a label restore.
    assert page.count("Filter rows") == 2
    assert page.count("Copy as TSV") == 2
    assert "coda-table--filtered" in page
    assert "navigator.clipboard" in page
    # The chart placement: the tabular format's second reader — the
    # same samples artifact as a bar figure, hue-grouped by status
    # (first-appearance order: passed, then failed — two series-
    # colored traces), inside the framework's CARD chrome: the
    # framework painted the card, the placement's resolved title its
    # heading, and the inferred accessibility label rides the
    # figure's marker div.
    assert '<article class="coda-card" data-component="core.chart">' in page
    assert "<h3>Depth by sample</h3>" in page
    assert 'class="coda-figure"' in page
    assert (
        'aria-label="Bar chart of depth by sample_id, 3 bars, '
        'colored by status"' in page
    )
    assert '"passed"' in page  # the hue groups reached the figure's JSON
    assert '"failed"' in page
    # The placed diagnostics panel: the build's informational notes,
    # rendered in the tab the layout chose for them.
    assert '<section class="coda-diagnostics"' in page
    assert "no theme declared in the layout" in page
    # The channel census, end to end, from the settled model: the
    # framework stylesheet and one merged component block inline as
    # two <style> elements (core.chart declares no chrome), and four
    # <script tags in all — the tab wiring, the merged component
    # script, the inlined Plotly.js (bare tags), and the figure's own
    # bootstrap (its own tag shape).  The channel stamps each
    # contribution with its component id — /* id */ for css, // id
    # for js — once per report however many placements.  No figures,
    # so no Plotly.js — that was the census before charts shipped.
    assert page.count("<style>") == 2
    assert (
        page.count("<script>") == 5
    )  # bare tags: tab, component block, Plotly.js, plus the figure's own bootstrap tag
    assert page.count("/* core.kpi */") == 1
    assert page.count("/* core.table */") == 1
    assert page.count("// core.table") == 1
    assert ".coda-kpi__title {" in page
    # The icon census, both authors counted.  The svgs: the two
    # tables stamp 15 sort-state icons — three states × five columns
    # (2 where the columns policy selects, 3 in the default) — plus
    # 3 controls icons per table (filter, copy, check) × 2 tables,
    # and the healthy KPI adds its own core-check: 22.  The state
    # class names: 15 in the markup plus 4 in the stylesheet (three
    # in the visibility selector group, one in the opacity rule) —
    # so a missing stylesheet reads 15 and the pin teaches.
    assert page.count('class="coda-icon"') == 22
    assert page.count("coda-table__sort-icon--") == 19
    # The controls chrome census — both markup and shipped source
    # authors are held. The check face appears twice in markup and
    # twice in CSS: 4. Knowing shift: the success-state class was 4
    # (two CSS sites and two JS sites), now 5 — feedback first clears
    # the preceding state, then adds success or reports refusal, and
    # the timer clears success afterward. The screen-reader utility
    # remains two markup spans plus one CSS rule: 3.
    assert page.count("coda-table__copy-check") == 4
    assert page.count("coda-table__copy--copied") == 5
    assert page.count("coda-table__sr") == 3


def test_plain_and_decorated_tables_render_together_through_cli(
    tmp_path: Path,
) -> None:
    """Both adapters share enhancement assets and preserve complete data."""
    manifest = _write_bundle(tmp_path)

    # Source precision, negative magnitudes, and missing cells exercise
    # the decoration and original-value metadata through the real CLI.
    (tmp_path / "samples.tsv").write_text(
        "sample_id\tdepth\tstatus\n"
        "S1\t10.125\tpassed\n"
        "S2\t-20.875\tfailed\n"
        "S3\t\tpending\n",
        encoding="utf-8",
        newline="\n",
    )

    layout = tmp_path / "mixed-layout.yaml"
    layout.write_text(
        f'schema_version: "{LAYOUT_SCHEMA_VERSION}"\n'
        + """\
title: Mixed table seam
tabs:
  - title: Tables
    components:
      - id: core.table
        title: Plain baseline
        parameters:
          artifact: org.example.samples
          columns: [sample_id, depth]
      - id: core.decorated_table
        title: Decorated comparison
        parameters:
          artifact: org.example.samples
          columns: [sample_id, depth]
          decoration: bar
          decorate_columns: [depth]
          decoration_max: 20
          color: success
          round_digits: 1
          max_visible_rows: 1
          copy_rows: visible
          caption: Rounded display with original source values retained.
""",
        encoding="utf-8",
        newline="\n",
    )
    output = tmp_path / "mixed-report.html"

    main(["build", str(manifest), str(layout), "-o", str(output)])

    page = output.read_text(encoding="utf-8")

    # Both registered adapters reach the written page as CARD components.
    assert '<article class="coda-card" data-component="core.table">' in page
    assert '<article class="coda-card" data-component="core.decorated_table">' in page
    assert "<h3>Plain baseline</h3>" in page
    assert "<h3>Decorated comparison</h3>" in page
    assert page.count('<div class="coda-table__viewport">') == 2

    # A one-row viewport never truncates the source rows at build time.
    rows = table_rows(page)
    assert len(rows) == 6
    assert ("S1", "10.125") in rows
    assert ("S2", "-20.875") in rows
    assert ("S1", "10.1") in rows
    assert ("S2", "-20.9") in rows
    assert rows.count(("S3", "")) == 2
    assert 'data-copy-rows="visible" data-max-visible-rows="1"' in page

    # Only the two non-missing numeric cells receive overlays.
    assert page.count('class="coda-table__decoration"') == 2
    assert page.count('class="coda-table__decorated coda-table__decorated--bar"') == 2
    assert "--coda-table-fraction: 0.50625;" in page
    assert "--coda-table-fraction: 1;" in page
    assert "--coda-table-color: var(--coda-success);" in page

    # Sorting and copying retain source values despite display rounding.
    assert page.count('data-raw="10.125" data-sort-rank="1"') == 2
    assert page.count('data-raw="-20.875" data-sort-rank="0"') == 2
    assert page.count('data-raw="" data-missing="true"') == 2
    assert "Rounded display with original source values retained." in page

    # Each component contributes its shared assets once. The merged
    # script therefore contains two copies of the table implementation.
    assert page.count("/* core.table */") == 1
    assert page.count("/* core.decorated_table */") == 1
    assert page.count("// core.table") == 1
    assert page.count("// core.decorated_table") == 1
    assert page.count('var HIDDEN = "coda-table--filtered";') == 2

    # Pin the guard and its ordering in each shipped implementation.
    # This is a source contract, not a browser execution test.
    guard = 'if (root.getAttribute("data-coda-table-enhanced") === "true")'
    marker = 'root.setAttribute("data-coda-table-enhanced", "true");'
    listener = 'button.addEventListener("click", function () {'

    assert page.count(guard) == 2
    assert page.count(marker) == 2
    assert page.count(listener) == 3

    implementations = page.split('var HIDDEN = "coda-table--filtered";')[1:]
    assert len(implementations) == 2
    for implementation in implementations:
        assert (
            implementation.index(guard)
            < implementation.index(marker)
            < implementation.index(listener)
        )

    # Both components carry print suppression for the shared overlay.
    assert (
        page.count(".coda-table__decoration {\n    display: none !important;\n  }") == 2
    )
