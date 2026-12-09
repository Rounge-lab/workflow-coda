from pathlib import Path

import pytest

from workflow_coda.artifact_store import JsonValue
from workflow_coda.errors import SpecError
from workflow_coda.manifest import DimensionValue
from workflow_coda.states_expansion import (
    expand_parameter_template,
    expand_template,
    substitute_binding,
    substitute_parameter_binding,
    validate_template_scope,
)

_BINDING = DimensionValue(value="Sample A", token="sample-a")


def _expand(text: str) -> str:
    return expand_template(
        text,
        dimension="sample",
        binding=_BINDING,
        path=Path("layout.yaml"),
        scope=("sample", "batch"),
    )


def test_selectors_use_recorded_binding() -> None:
    assert _expand("{sample}|{sample.token}|{sample.value}") == (
        "sample-a|sample-a|Sample A"
    )


def test_other_scoped_dimension_preserves_all_selectors() -> None:
    text = "{batch}|{batch.token}|{batch.value}"
    assert _expand(text) == text


def test_lone_closing_brace_is_literal() -> None:
    assert _expand("Sample }") == "Sample }"


@pytest.mark.parametrize(
    "text",
    [
        "{",
        "{sample",
        "{sample.}",
        "{sample.value.extra}",
        "{{sample}}",
    ],
)
def test_malformed_placeholder_is_rejected(text: str) -> None:
    with pytest.raises(SpecError, match="malformed states placeholder"):
        _expand(text)


@pytest.mark.parametrize("text", ["{sample.slug}", "{batch.slug}"])
def test_unknown_selector_is_rejected_even_for_pending_dimension(text: str) -> None:
    with pytest.raises(SpecError, match="unknown states selector"):
        _expand(text)


def test_unbound_dimension_is_rejected() -> None:
    with pytest.raises(SpecError, match="no states dimension 'other'"):
        _expand("{other.value}")


def test_replacement_text_is_not_reexpanded_in_same_round() -> None:
    binding = DimensionValue(value="{other}", token="sample-a")
    assert (
        expand_template(
            "{sample.value}",
            dimension="sample",
            binding=binding,
            path=Path("layout.yaml"),
            scope=("sample",),
        )
        == "{other}"
    )


def test_json_expansion_preserves_non_string_leaves() -> None:
    assert substitute_binding(
        {
            "{sample.token}": [
                "{sample.value}",
                {"label": "{sample}"},
                12,
                True,
                None,
            ]
        },
        dimension="sample",
        binding=_BINDING,
        path=Path("layout.yaml"),
        scope=("sample",),
    ) == {
        "sample-a": [
            "Sample A",
            {"label": "sample-a"},
            12,
            True,
            None,
        ]
    }


def test_selectors_cannot_overwrite_mapping_keys() -> None:
    with pytest.raises(SpecError, match="both expand to 'sample-a'"):
        substitute_binding(
            {"nested": [{"{sample}": 1, "{sample.token}": 2}]},
            dimension="sample",
            binding=_BINDING,
            path=Path("layout.yaml"),
            scope=("sample",),
        )


def test_scope_validation_preserves_original_template() -> None:
    text = "{batch}|{batch.token}|{batch.value}"
    validate_template_scope(
        text,
        path=Path("layout.yaml"),
        scope=("batch",),
    )
    assert text == "{batch}|{batch.token}|{batch.value}"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("Malformed {", "malformed states placeholder"),
        ("{batch.slug}", "unknown states selector"),
        ("{sample.value}", "no states dimension 'sample'"),
    ],
)
def test_scope_validation_uses_existing_placeholder_errors(
    text: str, message: str
) -> None:
    with pytest.raises(SpecError, match=message):
        validate_template_scope(
            text,
            path=Path("layout.yaml"),
            scope=("batch",),
        )


def test_scope_validation_accepts_literal_text_without_bindings() -> None:
    validate_template_scope(
        "Choose a batch }",
        path=Path("layout.yaml"),
        scope=(),
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "{sample}|{sample.token}|{sample.value}",
            "sample-a|sample-a|Sample A",
        ),
        (
            "qc.{sample}.{batch}",
            "qc.sample-a.{batch}",
        ),
        (
            "{sample.slug}|{batch.value}|{sample.value.extra}",
            "{sample.slug}|{batch.value}|{sample.value.extra}",
        ),
        (
            '{"literal": true} / .example { color: red; } / malformed {',
            '{"literal": true} / .example { color: red; } / malformed {',
        ),
        (
            "{{sample}}",
            "{sample-a}",
        ),
    ],
)
def test_parameter_templates_substitute_only_recognized_occurrences(
    text: str, expected: str
) -> None:
    assert (
        expand_parameter_template(
            text,
            dimension="sample",
            binding=_BINDING,
        )
        == expected
    )


def test_parameter_replacement_text_is_not_reparsed_in_same_round() -> None:
    assert (
        expand_parameter_template(
            "{sample.value}",
            dimension="sample",
            binding=DimensionValue(value="{sample.token}", token="sample-a"),
        )
        == "{sample.token}"
    )


def test_parameter_binding_recurses_without_interpreting_other_braces() -> None:
    assert substitute_parameter_binding(
        {
            "{sample.token}": [
                "{sample.value}",
                {"{sample}": "qc.{sample}.{batch}"},
                "{sample.slug}",
                '{"literal": true}',
                12,
                1.5,
                True,
                None,
            ]
        },
        dimension="sample",
        binding=_BINDING,
        path=Path("layout.yaml"),
    ) == {
        "sample-a": [
            "Sample A",
            {"sample-a": "qc.sample-a.{batch}"},
            "{sample.slug}",
            '{"literal": true}',
            12,
            1.5,
            True,
            None,
        ]
    }


@pytest.mark.parametrize("nested", [False, True])
def test_parameter_selectors_cannot_overwrite_mapping_keys(nested: bool) -> None:
    value: JsonValue = {"{sample}": 1, "{sample.token}": 2}
    if nested:
        value = {"nested": [value]}

    with pytest.raises(SpecError, match="both expand to 'sample-a'"):
        substitute_parameter_binding(
            value,
            dimension="sample",
            binding=_BINDING,
            path=Path("layout.yaml"),
        )
