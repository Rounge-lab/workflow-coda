"""Validation, serialization, and value semantics of dimension catalogs."""

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest
from factories import make_manifest_payload, omit, write_manifest_file
from helpers import assert_frozen
from pydantic import TypeAdapter, ValidationError

from workflow_coda.errors import ManifestError
from workflow_coda.manifest import (
    DimensionCatalog,
    DimensionName,
    DimensionValue,
    ReportManifest,
    load_manifest,
)


def _sample_axis() -> tuple[DimensionValue, ...]:
    return (
        DimensionValue(value="S2", token="s2"),
        DimensionValue(value="S1", token="s1"),
    )


def test_dimension_value_preserves_both_spellings() -> None:
    entry = DimensionValue(value=" Sample Å ", token="sample-a")
    assert entry.value == " Sample Å "
    assert entry.token == "sample-a"
    assert_frozen(entry, "value")


@pytest.mark.parametrize("field", ["value", "token"])
@pytest.mark.parametrize("value", ["", " \t\n", 1, True, None])
def test_dimension_text_is_strict_and_visible(
    field: str,
    value: object,
) -> None:
    payload: dict[str, object] = {
        "value": "Sample A",
        "token": "sample-a",
    }
    payload[field] = value
    with pytest.raises(ValidationError):
        DimensionValue.model_validate(payload)


def test_dimension_value_requires_both_fields_and_forbids_extras() -> None:
    with pytest.raises(ValidationError):
        DimensionValue.model_validate({"value": "Sample A"})
    with pytest.raises(ValidationError):
        DimensionValue.model_validate(
            {"value": "Sample A", "token": "sample-a", "label": "A"}
        )


def test_token_is_a_fragment_not_an_artifact_id() -> None:
    assert DimensionValue(value="1", token="1").token == "1"


@pytest.mark.parametrize("name", ["sample", "sample_id", "batch-2"])
def test_dimension_name_uses_shared_grammar(name: str) -> None:
    assert TypeAdapter(DimensionName).validate_python(name) == name


@pytest.mark.parametrize(
    "name",
    ["", "Sample", "sample.value", "{sample}", " sample", "sample ", "1sample"],
)
def test_dimension_name_rejects_invalid_spellings(name: str) -> None:
    with pytest.raises(ValidationError):
        TypeAdapter(DimensionName).validate_python(name)


def test_dimensions_are_required_but_may_be_empty() -> None:
    manifest = ReportManifest.model_validate(make_manifest_payload())
    assert manifest.dimensions == {}
    assert isinstance(manifest.dimensions, DimensionCatalog)

    with pytest.raises(ValidationError, match="dimensions"):
        ReportManifest.model_validate(omit(make_manifest_payload(), "dimensions"))


@pytest.mark.parametrize("dimensions", [None, [], "sample", 1])
def test_dimensions_require_a_mapping(dimensions: object) -> None:
    with pytest.raises(ValidationError):
        ReportManifest.model_validate(make_manifest_payload(dimensions=dimensions))


def test_present_dimension_requires_nonempty_axis() -> None:
    with pytest.raises(ValidationError):
        ReportManifest.model_validate(make_manifest_payload(dimensions={"sample": []}))


@pytest.mark.parametrize(
    ("entries", "finding"),
    [
        (
            [
                {"value": "A", "token": "a"},
                {"value": "A", "token": "other"},
            ],
            "duplicate dimension values",
        ),
        (
            [
                {"value": "A", "token": "a"},
                {"value": "Other", "token": "a"},
            ],
            "duplicate dimension tokens",
        ),
    ],
)
def test_axis_rejects_ambiguous_bindings(
    entries: list[dict[str, str]],
    finding: str,
) -> None:
    with pytest.raises(ValidationError, match=finding):
        ReportManifest.model_validate(
            make_manifest_payload(dimensions={"sample": entries})
        )


def test_axis_collects_value_and_token_duplicates() -> None:
    with pytest.raises(ValidationError) as excinfo:
        ReportManifest.model_validate(
            make_manifest_payload(
                dimensions={
                    "sample": [
                        {"value": "A", "token": "a"},
                        {"value": "A", "token": "a"},
                    ]
                }
            )
        )
    message = str(excinfo.value)
    assert "duplicate dimension values" in message
    assert "duplicate dimension tokens" in message


def test_tokens_are_scoped_by_dimension() -> None:
    catalog = DimensionCatalog(
        {
            "sample": (DimensionValue(value="A", token="a"),),
            "batch": (DimensionValue(value="A", token="a"),),
        }
    )
    assert len(catalog) == 2


def test_catalog_preserves_dimension_and_axis_order() -> None:
    catalog = DimensionCatalog(
        {
            "sample": _sample_axis(),
            "batch": (DimensionValue(value="Run A", token="run-a"),),
        }
    )
    assert list(catalog) == ["sample", "batch"]
    assert [entry.value for entry in catalog["sample"]] == ["S2", "S1"]


def test_catalog_equality_and_hash_ignore_dimension_insertion_order() -> None:
    sample = _sample_axis()
    batch = (DimensionValue(value="Run A", token="run-a"),)
    first = DimensionCatalog({"sample": sample, "batch": batch})
    second = DimensionCatalog({"batch": batch, "sample": sample})

    assert list(first) != list(second)
    assert first == second
    assert hash(first) == hash(second)
    assert len({first, second}) == 1
    assert first == {"sample": sample, "batch": batch}


def test_axis_order_remains_significant() -> None:
    axis = _sample_axis()
    first = DimensionCatalog({"sample": axis})
    second = DimensionCatalog({"sample": tuple(reversed(axis))})

    assert first != second
    # Unequal values need not have different hashes; set membership
    # tests the required equality/hash behavior without assuming that.
    assert len({first, second}) == 2


def test_catalog_owns_a_defensive_copy() -> None:
    original = {"sample": _sample_axis()}
    catalog = DimensionCatalog(original)
    original.clear()

    assert list(catalog) == ["sample"]
    assert catalog["sample"] == _sample_axis()


def test_validation_copies_mutable_axis_sequences() -> None:
    entries = [{"value": "A", "token": "a"}]
    payload = {"sample": entries}
    catalog = TypeAdapter(DimensionCatalog).validate_python(payload)

    entries[0]["value"] = "changed"
    entries.clear()
    payload.clear()

    assert catalog["sample"] == (DimensionValue(value="A", token="a"),)


def test_catalog_has_no_item_assignment() -> None:
    catalog = DimensionCatalog({"sample": _sample_axis()})
    assert not hasattr(catalog, "__setitem__")


def test_catalog_storage_is_frozen() -> None:
    catalog = DimensionCatalog({})
    field = "_entries"
    with pytest.raises(FrozenInstanceError):
        setattr(catalog, field, ())


def test_direct_catalog_construction_validates_names_and_axes() -> None:
    with pytest.raises(ValidationError):
        DimensionCatalog({"Sample": _sample_axis()})
    with pytest.raises(ValidationError):
        DimensionCatalog({"sample": ()})


def test_missing_dimension_raises_key_error() -> None:
    catalog = DimensionCatalog({})
    with pytest.raises(KeyError, match="sample"):
        catalog["sample"]


def test_catalog_round_trips_through_json_in_original_order() -> None:
    manifest = ReportManifest.model_validate(
        make_manifest_payload(
            dimensions={
                "sample": [
                    {"value": 'Å & "A"', "token": "a"},
                    {"value": "B", "token": "b"},
                ],
                "batch": [{"value": "Run A", "token": "run-a"}],
            }
        )
    )
    again = ReportManifest.model_validate_json(manifest.model_dump_json())

    assert again == manifest
    assert hash(again) == hash(manifest)
    assert list(again.dimensions) == ["sample", "batch"]
    assert [entry.value for entry in again.dimensions["sample"]] == ['Å & "A"', "B"]
    assert again.model_dump(mode="json")["dimensions"] == {
        "sample": [
            {"value": 'Å & "A"', "token": "a"},
            {"value": "B", "token": "b"},
        ],
        "batch": [{"value": "Run A", "token": "run-a"}],
    }


def test_manifest_hash_ignores_dimension_insertion_order() -> None:
    sample = [{"value": "A", "token": "a"}]
    batch = [{"value": "Run A", "token": "run-a"}]
    first = ReportManifest.model_validate(
        make_manifest_payload(dimensions={"sample": sample, "batch": batch})
    )
    second = ReportManifest.model_validate(
        make_manifest_payload(dimensions={"batch": batch, "sample": sample})
    )

    assert first == second
    assert hash(first) == hash(second)
    assert len({first, second}) == 1


def test_empty_and_populated_manifests_are_set_members() -> None:
    empty = ReportManifest.model_validate(make_manifest_payload())
    populated = ReportManifest.model_validate(
        make_manifest_payload(dimensions={"sample": [{"value": "A", "token": "a"}]})
    )
    assert len({empty, populated}) == 2


def test_catalog_json_schema_exposes_object_and_array_transport() -> None:
    schema = TypeAdapter(DimensionCatalog).json_schema()
    assert schema["type"] == "object"

    axis_schema = schema["additionalProperties"]
    while "$ref" in axis_schema:
        reference = axis_schema["$ref"]
        assert reference.startswith("#/$defs/")
        definition = reference.removeprefix("#/$defs/")
        axis_schema = schema["$defs"][definition]

    assert axis_schema["type"] == "array"
    assert axis_schema["minItems"] == 1


def test_catalog_validation_errors_are_wrapped_by_loader(
    tmp_path: Path,
) -> None:
    path = write_manifest_file(
        tmp_path,
        make_manifest_payload(dimensions={"sample": []}),
    )
    with pytest.raises(ManifestError) as excinfo:
        load_manifest(path)

    assert str(path) in str(excinfo.value)
    assert "dimensions" in str(excinfo.value)
    assert isinstance(excinfo.value.__cause__, ValidationError)
