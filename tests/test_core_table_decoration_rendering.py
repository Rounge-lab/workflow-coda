"""Tests for build-time table magnitude decoration."""

from decimal import Decimal
from pathlib import Path

import pytest
from factories import make_artifact_payload, write_artifact_bundle

from workflow_coda.artifact_store import ArtifactStore
from workflow_coda.context import RenderContext
from workflow_coda.core.assets import read_core_asset
from workflow_coda.core.table_decoration import TableDecoration
from workflow_coda.core.table_decoration_rendering import decoration_styles
from workflow_coda.core.table_values import TableValue, infer_value
from workflow_coda.theme import DEFAULT_THEME_PAIR


def _context(tmp_path: Path) -> RenderContext:
    bundle = write_artifact_bundle(
        tmp_path,
        make_artifact_payload(
            id="metrics",
            type="org.example.metrics",
            path="metrics.tsv",
            format="core.tabular",
        ),
        content="depth\n1\n",
    )
    return RenderContext(
        store=ArtifactStore.from_manifest_file(bundle.manifest_path),
        theme=DEFAULT_THEME_PAIR,
    )


def _values(
    rows: tuple[tuple[str, ...], ...],
) -> tuple[tuple[TableValue, ...], ...]:
    return tuple(
        tuple(infer_value(cell, na_tokens=frozenset({"NA"})) for cell in row)
        for row in rows
    )


@pytest.mark.parametrize(
    ("scale", "expected"),
    [
        ("column", "0.5"),
        ("row", "0.25"),
        ("table", "0.125"),
    ],
)
def test_normalization_scopes(
    tmp_path: Path,
    scale: str,
    expected: str,
) -> None:
    styles = decoration_styles(
        _context(tmp_path),
        ("a", "b"),
        ("numeric", "numeric"),
        _values((("2", "8"), ("4", "16"))),
        TableDecoration(scale=scale),
    )

    assert f"--coda-table-fraction: {expected};" in styles[0, 0]


def test_absolute_magnitudes_clamping_and_missing_values(
    tmp_path: Path,
) -> None:
    styles = decoration_styles(
        _context(tmp_path),
        ("depth",),
        ("numeric",),
        _values((("-5",), ("20",), ("NA",))),
        TableDecoration(maximum=Decimal("10")),
    )

    assert "--coda-table-fraction: 0.5;" in styles[0, 0]
    assert "--coda-table-fraction: 1;" in styles[1, 0]
    assert (2, 0) not in styles


def test_color_override_does_not_shift_palette(tmp_path: Path) -> None:
    context = _context(tmp_path)
    styles = decoration_styles(
        context,
        ("a", "b", "c"),
        ("numeric", "numeric", "numeric"),
        _values((("1", "1", "1"),)),
        TableDecoration(column_colors=(("b", "success"),)),
    )

    assert "var(--coda-series-1)" in styles[0, 0]
    assert "var(--coda-success)" in styles[0, 1]
    palette_length = len(context.theme.light.series)
    assert f"var(--coda-series-{2 % palette_length + 1})" in styles[0, 2]


def test_palette_cycles(tmp_path: Path) -> None:
    context = _context(tmp_path)
    count = len(context.theme.light.series) + 1
    labels = tuple(f"column-{index}" for index in range(count))

    styles = decoration_styles(
        context,
        labels,
        ("numeric",) * count,
        _values((("1",) * count,)),
        TableDecoration(),
    )

    assert "var(--coda-series-1)" in styles[0, 0]
    assert "var(--coda-series-1)" in styles[0, count - 1]


def test_column_maximum_overrides_automatic_scale(tmp_path: Path) -> None:
    styles = decoration_styles(
        _context(tmp_path),
        ("a", "b"),
        ("numeric", "numeric"),
        _values((("2", "8"),)),
        TableDecoration(
            scale="table",
            column_maxima=(("a", Decimal("4")),),
        ),
    )

    assert "--coda-table-fraction: 0.5;" in styles[0, 0]
    assert "--coda-table-fraction: 1;" in styles[0, 1]


def test_all_zero_column_has_zero_fraction(tmp_path: Path) -> None:
    styles = decoration_styles(
        _context(tmp_path),
        ("depth",),
        ("numeric",),
        _values((("0",), ("0",))),
        TableDecoration(),
    )

    assert "--coda-table-fraction: 0;" in styles[0, 0]
    assert "--coda-table-fraction: 0;" in styles[1, 0]


def test_explicit_non_numeric_column_teaches(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="not a numeric column"):
        decoration_styles(
            _context(tmp_path),
            ("sample",),
            ("text",),
            _values((("S1",),)),
            TableDecoration(columns=("sample",)),
        )


def test_unknown_color_is_validated(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="light theme"):
        decoration_styles(
            _context(tmp_path),
            ("depth",),
            ("numeric",),
            _values((("1",),)),
            TableDecoration(color="unknown-color"),
        )


def test_print_suppresses_visual_overlay() -> None:
    css = read_core_asset("table.css")
    _, print_rules = css.split("@media print {", 1)

    assert (
        ".coda-table__decoration {\n    display: none !important;\n  }"
    ) in print_rules


def test_row_maximum_preserves_mixed_count_and_percentage_scales(
    tmp_path: Path,
) -> None:
    styles = decoration_styles(
        _context(tmp_path),
        ("a", "b"),
        ("numeric", "numeric"),
        _values((("1", "3"), ("25", "75"))),
        TableDecoration(
            scale="row",
            row_maxima=((1, Decimal("100")),),
        ),
    )

    assert "--coda-table-fraction: 0.333333;" in styles[0, 0]
    assert "--coda-table-fraction: 1;" in styles[0, 1]
    assert "--coda-table-fraction: 0.25;" in styles[1, 0]
    assert "--coda-table-fraction: 0.75;" in styles[1, 1]


def test_row_maximum_overrides_scalar_maximum(tmp_path: Path) -> None:
    styles = decoration_styles(
        _context(tmp_path),
        ("a",),
        ("numeric",),
        _values((("10",), ("10",))),
        TableDecoration(
            scale="row",
            maximum=Decimal("20"),
            row_maxima=((1, Decimal("100")),),
        ),
    )

    assert "--coda-table-fraction: 0.5;" in styles[0, 0]
    assert "--coda-table-fraction: 0.1;" in styles[1, 0]


def test_row_maximum_allows_missing_percentage_row(tmp_path: Path) -> None:
    styles = decoration_styles(
        _context(tmp_path),
        ("a", "b"),
        ("numeric", "numeric"),
        _values((("0", "0"), ("NA", "NA"))),
        TableDecoration(
            scale="row",
            row_maxima=((1, Decimal("100")),),
        ),
    )

    assert "--coda-table-fraction: 0;" in styles[0, 0]
    assert "--coda-table-fraction: 0;" in styles[0, 1]
    assert (1, 0) not in styles
    assert (1, 1) not in styles


@pytest.mark.parametrize(
    "policy",
    [
        TableDecoration(row_maxima=((0, Decimal("100")),)),
        TableDecoration(
            scale="row",
            row_maxima=((0, Decimal("100")),),
            column_maxima=(("a", Decimal("100")),),
        ),
        TableDecoration(scale="row", row_maxima=((True, Decimal("100")),)),
        TableDecoration(scale="row", row_maxima=((-1, Decimal("100")),)),
        TableDecoration(scale="row", row_maxima=((2, Decimal("100")),)),
        TableDecoration(
            scale="row",
            row_maxima=((0, Decimal("100")), (0, Decimal("50"))),
        ),
        TableDecoration(scale="row", row_maxima=((0, Decimal("0")),)),
        TableDecoration(scale="row", row_maxima=((0, Decimal("-1")),)),
        TableDecoration(scale="row", row_maxima=((0, Decimal("Infinity")),)),
        TableDecoration(scale="row", row_maxima=((0, Decimal("NaN")),)),
    ],
)
def test_invalid_row_maxima_teach(
    tmp_path: Path,
    policy: TableDecoration,
) -> None:
    with pytest.raises(ValueError, match="table: row"):
        decoration_styles(
            _context(tmp_path),
            ("a",),
            ("numeric",),
            _values((("1",), ("2",))),
            policy,
        )
