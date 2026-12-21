from decimal import Decimal

import pytest

from workflow_coda.components import ComponentParameters
from workflow_coda.core.table_decoration import (
    TableDecoration,
    parse_table_decoration,
)

_COMPONENT = "core.decorated_table"


def test_bar_defaults() -> None:
    policy = parse_table_decoration(_COMPONENT, {})
    assert policy == TableDecoration()


def test_heatmap_defaults_to_shared_color() -> None:
    policy = parse_table_decoration(
        _COMPONENT,
        {"decoration": "heatmap"},
    )
    assert policy.kind == "heatmap"
    assert policy.color == "series-1"


@pytest.mark.parametrize("scale", ["column", "row", "table"])
def test_normalization_scopes(scale: str) -> None:
    policy = parse_table_decoration(
        _COMPONENT,
        {"decoration_scale": scale},
    )
    assert policy.scale == scale


def test_selected_columns_preserve_names_and_order() -> None:
    policy = parse_table_decoration(
        _COMPONENT,
        {"decorate_columns": ["depth", "completeness"]},
    )
    assert policy.columns == ("depth", "completeness")


def test_scalar_maximum() -> None:
    policy = parse_table_decoration(
        _COMPONENT,
        {"decoration_max": 100},
    )
    assert policy.maximum == Decimal("100")
    assert policy.column_maxima == ()


def test_per_column_maxima() -> None:
    policy = parse_table_decoration(
        _COMPONENT,
        {"decoration_max": {"depth": 30.5, "completeness": 100}},
    )
    assert policy.maximum is None
    assert policy.column_maxima == (
        ("depth", Decimal("30.5")),
        ("completeness", Decimal("100")),
    )


def test_color_overrides() -> None:
    policy = parse_table_decoration(
        _COMPONENT,
        {
            "color": "series",
            "column_colors": {
                "depth": "series-2",
                "completeness": "success",
            },
        },
    )
    assert policy.color == "series"
    assert policy.column_colors == (
        ("depth", "series-2"),
        ("completeness", "success"),
    )


def test_empty_color_mapping_is_allowed() -> None:
    policy = parse_table_decoration(
        _COMPONENT,
        {"column_colors": {}},
    )
    assert policy.column_colors == ()


@pytest.mark.parametrize(
    "parameters",
    [
        {"decoration": None},
        {"decoration": "bars"},
        {"decoration_scale": "global"},
        {"decoration_scale": True},
        {"decorate_columns": []},
        {"decorate_columns": "depth"},
        {"decorate_columns": ["depth", "depth"]},
        {"decorate_columns": [""]},
        {"decorate_columns": [1]},
        {"decoration_max": None},
        {"decoration_max": True},
        {"decoration_max": 0},
        {"decoration_max": -1},
        {"decoration_max": float("inf")},
        {"decoration_max": float("nan")},
        {"decoration_max": "100"},
        {"decoration_max": {}},
        {"decoration_max": {"depth": 0}},
        {"decoration_max": {"": 100}},
        {"color": None},
        {"color": ""},
        {"column_colors": []},
        {"column_colors": {"depth": None}},
        {"column_colors": {"depth": "series"}},
    ],
)
def test_invalid_parameter_shapes(
    parameters: ComponentParameters,
) -> None:
    with pytest.raises(ValueError) as error:
        parse_table_decoration(_COMPONENT, parameters)
    assert str(error.value).startswith(f"{_COMPONENT}:")


def test_theme_resolution_is_deferred() -> None:
    # A parser without a theme cannot decide whether a token exists
    # or whether a specific series entry is in range.
    policy = parse_table_decoration(
        _COMPONENT,
        {"color": "series-99"},
    )
    assert policy.color == "series-99"


def test_other_parameters_are_left_to_adapter() -> None:
    policy = parse_table_decoration(
        _COMPONENT,
        {
            "artifact": "example.metrics",
            "round_digits": 2,
            "decoration": "bar",
        },
    )
    assert policy == TableDecoration()
