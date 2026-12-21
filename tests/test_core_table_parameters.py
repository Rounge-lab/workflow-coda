import pytest

from workflow_coda.components import ComponentParameters
from workflow_coda.core.table_parameters import (
    TableValuePolicy,
    parse_table_value_policy,
)


def test_default_value_policy() -> None:
    policy = parse_table_value_policy("core.table", {})

    assert policy == TableValuePolicy()
    assert policy.round_digits is None
    assert "NA" in policy.na_tokens


@pytest.mark.parametrize("digits", [0, 2, 12])
def test_round_digits_accepts_non_negative_integer(digits: int) -> None:
    policy = parse_table_value_policy(
        "core.table",
        {"round_digits": digits},
    )
    assert policy.round_digits == digits


def test_round_digits_accepts_explicit_null() -> None:
    policy = parse_table_value_policy(
        "core.table",
        {"round_digits": None},
    )
    assert policy.round_digits is None


@pytest.mark.parametrize(
    "parameters",
    [
        {"round_digits": True},
        {"round_digits": -1},
        {"round_digits": 1.5},
        {"round_digits": "2"},
    ],
)
def test_round_digits_rejects_invalid_shape(
    parameters: ComponentParameters,
) -> None:
    with pytest.raises(ValueError, match="round_digits"):
        parse_table_value_policy("core.table", parameters)


def test_custom_na_values_extend_defaults() -> None:
    policy = parse_table_value_policy(
        "core.table",
        {"na_values": ["Unavailable", " Not reported "]},
    )

    assert policy.na_values == ("Unavailable", " Not reported ")
    assert "Unavailable" in policy.na_tokens
    assert "Not reported" in policy.na_tokens
    assert "NA" in policy.na_tokens


def test_custom_na_values_can_replace_defaults() -> None:
    policy = parse_table_value_policy(
        "core.table",
        {
            "na_values": ["Unavailable"],
            "keep_default_na": False,
        },
    )

    assert policy.na_tokens == frozenset({"Unavailable"})


def test_empty_custom_na_values_can_disable_default_tokens() -> None:
    policy = parse_table_value_policy(
        "core.table",
        {
            "na_values": [],
            "keep_default_na": False,
        },
    )

    assert policy.na_tokens == frozenset()


def test_empty_and_duplicate_na_markers_are_accepted() -> None:
    policy = parse_table_value_policy(
        "core.table",
        {"na_values": ["", "NA", "NA"]},
    )

    assert policy.na_values == ("", "NA", "NA")
    assert "" in policy.na_tokens
    assert "NA" in policy.na_tokens


@pytest.mark.parametrize(
    "parameters",
    [
        {"na_values": None},
        {"na_values": "NA"},
        {"na_values": [1]},
        {"na_values": [True]},
        {"na_values": ["NA", None]},
    ],
)
def test_na_values_rejects_invalid_shape(
    parameters: ComponentParameters,
) -> None:
    with pytest.raises(ValueError, match="na_values"):
        parse_table_value_policy("core.table", parameters)


@pytest.mark.parametrize(
    "parameters",
    [
        {"keep_default_na": None},
        {"keep_default_na": "false"},
        {"keep_default_na": 0},
        {"keep_default_na": 1},
    ],
)
def test_keep_default_na_requires_boolean(
    parameters: ComponentParameters,
) -> None:
    with pytest.raises(ValueError, match="keep_default_na"):
        parse_table_value_policy("core.table", parameters)


@pytest.mark.parametrize(
    "component_id",
    ["core.table", "core.decorated_table"],
)
def test_errors_identify_the_component(component_id: str) -> None:
    with pytest.raises(ValueError) as error:
        parse_table_value_policy(
            component_id,
            {"round_digits": -1},
        )

    assert str(error.value).startswith(f"{component_id}:")


def test_shared_parser_leaves_other_parameters_to_adapter() -> None:
    policy = parse_table_value_policy(
        "core.table",
        {
            "artifact": "example.metrics",
            "caption": "Example",
            "round_digits": 2,
        },
    )

    assert policy.round_digits == 2
