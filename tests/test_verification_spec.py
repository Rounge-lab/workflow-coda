from pathlib import Path

import pytest
import yaml

from workflow_coda.errors import SpecError
from workflow_coda.verification.spec import load_verify_spec


def write_spec(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "spec.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_load_verify_spec_expands_values_source_in_declared_order(
    tmp_path: Path,
) -> None:
    spec = write_spec(
        tmp_path,
        """\
producer:
  name: pipeline
  version: "1.0"
artifacts:
  - for_each:
      dimension: sample
      values: [s2, s10, s1]
    file: output/org.example.{sample}.json
    id: "example-{sample}"
    type: "org.example.samples-{sample}"
    format: json
    schema_version: "1.0"
""",
    )

    loaded = load_verify_spec(spec)

    assert [artifact.file for artifact in loaded.artifacts] == [
        "output/org.example.s2.json",
        "output/org.example.s10.json",
        "output/org.example.s1.json",
    ]


def test_load_verify_spec_substitutes_criteria_recursively(tmp_path: Path) -> None:
    spec = write_spec(
        tmp_path,
        """\
producer:
  name: pipeline
  version: "1.0"
artifacts:
  - file: output/{sample}.json
    id: stats
    type: "{sample}"
    format: json
    schema_version: "1.0.0"
    criteria:
      expected:
        sample: "{sample}"
      labels:
        - "{sample}"
    for_each:
      dimension: sample
      values:
        - org.example.s1
""",
    )

    loaded = load_verify_spec(spec)

    assert loaded.artifacts[0].criteria == {
        "expected": {"sample": "org.example.s1"},
        "labels": ["org.example.s1"],
    }


def test_load_verify_spec_glob_source_provides_the_file_path(tmp_path: Path) -> None:
    tables = tmp_path / "tables"
    tables.mkdir()
    (tables / "org.example.s1.tsv").write_text("ok\n", encoding="utf-8")
    (tables / "org.example.s2.tsv").write_text("ok\n", encoding="utf-8")

    spec = write_spec(
        tmp_path,
        """\
producer:
  name: pipeline
  version: "1.0"
artifacts:
  - id: "sample-{sample_id}"
    type: "org.example.sample-{sample_id}"
    format: core.tabular
    schema_version: "1.0"
    for_each:
      dimension: sample_id
      glob: "tables/org.example.{sample_id}.tsv"
""",
    )

    loaded = load_verify_spec(spec)

    assert [artifact.file for artifact in loaded.artifacts] == [
        "tables/org.example.s1.tsv",
        "tables/org.example.s2.tsv",
    ]


def test_load_verify_spec_rejects_plain_block_placeholders(tmp_path: Path) -> None:
    spec = write_spec(
        tmp_path,
        """\
producer:
  name: pipeline
  version: "1.0"
artifacts:
  - file: output/{sample}.json
    id: stats
    type: org.example.stats
    format: json
    schema_version: "1.0.0"
""",
    )

    with pytest.raises(SpecError, match="placeholder"):
        load_verify_spec(spec)


def test_load_verify_spec_requires_for_each_mapping(tmp_path: Path) -> None:
    spec = write_spec(
        tmp_path,
        """\
producer:
  name: pipeline
  version: "1.0"
artifacts:
  - file: output/{sample}.json
    id: stats
    type: "{sample}"
    format: json
    schema_version: "1.0.0"
    for_each: sample
""",
    )

    with pytest.raises(SpecError, match="must be a mapping of 'dimension'"):
        load_verify_spec(spec)


def test_load_verify_spec_rejects_unknown_for_each_keys(tmp_path: Path) -> None:
    spec = write_spec(
        tmp_path,
        """\
producer:
  name: pipeline
  version: "1.0"
artifacts:
  - file: output/{sample}.json
    id: stats
    type: "{sample}"
    format: json
    schema_version: "1.0.0"
    for_each:
      dimension: sample
      values:
        - org.example.s1
      surprise: true
""",
    )

    with pytest.raises(SpecError, match="unknown key 'surprise'"):
        load_verify_spec(spec)


def test_load_verify_spec_requires_dimension(tmp_path: Path) -> None:
    spec = write_spec(
        tmp_path,
        """\
producer:
  name: pipeline
  version: "1.0"
artifacts:
  - file: output/{sample}.json
    id: stats
    type: "{sample}"
    format: json
    schema_version: "1.0.0"
    for_each:
      values:
        - org.example.s1
""",
    )

    with pytest.raises(SpecError, match="requires a 'dimension'"):
        load_verify_spec(spec)


def test_load_verify_spec_requires_exactly_one_source_key(tmp_path: Path) -> None:
    none_spec = write_spec(
        tmp_path,
        """\
producer:
  name: pipeline
  version: "1.0"
artifacts:
  - file: output/{sample}.json
    id: stats
    type: "{sample}"
    format: json
    schema_version: "1.0.0"
    for_each:
      dimension: sample
""",
    )
    with pytest.raises(SpecError, match="carries no source"):
        load_verify_spec(none_spec)

    many_spec = write_spec(
        tmp_path,
        """\
producer:
  name: pipeline
  version: "1.0"
artifacts:
  - file: output/{sample}.json
    id: stats
    type: "{sample}"
    format: json
    schema_version: "1.0.0"
    for_each:
      dimension: sample
      values:
        - org.example.s1
      glob: "tables/{sample}.tsv"
""",
    )
    with pytest.raises(SpecError, match="carries multiple sources"):
        load_verify_spec(many_spec)


def test_load_verify_spec_glob_forbids_file_key(tmp_path: Path) -> None:
    spec = write_spec(
        tmp_path,
        """\
producer:
  name: pipeline
  version: "1.0"
artifacts:
  - file: output/{sample}.json
    id: stats
    type: "{sample}"
    format: json
    schema_version: "1.0.0"
    for_each:
      dimension: sample
      glob: "tables/{sample}.tsv"
""",
    )

    with pytest.raises(SpecError, match="carries both 'file:' and 'glob:'"):
        load_verify_spec(spec)


def test_load_verify_spec_non_glob_requires_file_template(tmp_path: Path) -> None:
    spec = write_spec(
        tmp_path,
        """\
producer:
  name: pipeline
  version: "1.0"
artifacts:
  - id: stats
    type: "{sample}"
    format: json
    schema_version: "1.0.0"
    for_each:
      dimension: sample
      values:
        - org.example.s1
""",
    )

    with pytest.raises(SpecError, match="requires a 'file' template"):
        load_verify_spec(spec)


def test_load_verify_spec_requires_boolean_sanitize(tmp_path: Path) -> None:
    spec = write_spec(
        tmp_path,
        """\
producer:
  name: pipeline
  version: "1.0"
artifacts:
  - file: output/{sample}.json
    id: stats
    type: "{sample}"
    format: json
    schema_version: "1.0.0"
    sanitize: "yes"
    for_each:
      dimension: sample
      values:
        - org.example.s1
""",
    )

    with pytest.raises(SpecError, match="'sanitize' must be a boolean"):
        load_verify_spec(spec)


def test_load_verify_spec_requires_criteria_mapping(tmp_path: Path) -> None:
    spec = write_spec(
        tmp_path,
        """\
producer:
  name: pipeline
  version: "1.0"
artifacts:
  - file: output/{sample}.json
    id: stats
    type: "{sample}"
    format: json
    schema_version: "1.0.0"
    criteria: [bad]
    for_each:
      dimension: sample
      values:
        - org.example.s1
""",
    )

    with pytest.raises(SpecError, match="'criteria' must be a mapping"):
        load_verify_spec(spec)


def test_load_verify_spec_family_collisions_teach_both_raws(tmp_path: Path) -> None:
    spec = write_spec(
        tmp_path,
        """\
producer:
  name: pipeline
  version: "1.0"
artifacts:
  - file: output/{sample}.json
    id: sample
    type: org.example.sample
    format: json
    schema_version: "1.0.0"
    sanitize: true
    for_each:
      dimension: sample
      values: [S1, S2]
""",
    )

    with pytest.raises(SpecError) as excinfo:
        load_verify_spec(spec)

    message = str(excinfo.value)
    assert "S1" in message
    assert "S2" in message
    assert "id" in message


def test_load_verify_spec_values_source_respects_sanitize_for_identity(
    tmp_path: Path,
) -> None:
    spec = write_spec(
        tmp_path,
        """\
producer:
  name: pipeline
  version: "1.0"
artifacts:
  - file: output/{sample}.json
    id: sample-{sample}
    type: org.example.sample-{sample}
    format: json
    schema_version: "1.0.0"
    sanitize: true
    criteria:
      raw_value: "{sample}"
    for_each:
      dimension: sample
      values: ["Sample A"]
""",
    )

    loaded = load_verify_spec(spec)

    artifact = loaded.artifacts[0]
    assert artifact.file == "output/Sample A.json"
    assert artifact.id == "sample-sample-a"
    assert artifact.type == "org.example.sample-sample-a"
    assert artifact.criteria == {"raw_value": "Sample A"}


def test_load_verify_spec_unsanitized_bad_identity_teaches_fix(tmp_path: Path) -> None:
    spec = write_spec(
        tmp_path,
        """\
producer:
  name: pipeline
  version: "1.0"
artifacts:
  - file: output/{sample}.json
    id: sample-{sample}
    type: org.example.sample-{sample}
    format: json
    schema_version: "1.0.0"
    for_each:
      dimension: sample
      values: ["Sample A"]
""",
    )

    with pytest.raises(SpecError, match="sanitize"):
        load_verify_spec(spec)


def test_load_verify_spec_samplesheet_source_expands_values(
    tmp_path: Path,
) -> None:
    sheet = tmp_path / "samples.tsv"
    sheet.write_text(
        "sample_id\tdepth\ns2\t9\ns1\t10\n",
        encoding="utf-8",
    )

    spec = write_spec(
        tmp_path,
        """\
producer:
  name: pipeline
  version: "1.0"
artifacts:
  - file: output/sample-{sample_id}.json
    id: "stats-{sample_id}"
    type: "org.example.sample-{sample_id}"
    format: json
    schema_version: "1.0"
    for_each:
      dimension: sample_id
      samplesheet:
        file: samples.tsv
        column: sample_id
""",
    )

    loaded = load_verify_spec(spec)

    assert [artifact.file for artifact in loaded.artifacts] == [
        "output/sample-s2.json",
        "output/sample-s1.json",
    ]


def test_load_verify_spec_wraps_model_validation_with_file_context(
    tmp_path: Path,
) -> None:
    spec = write_spec(
        tmp_path,
        """\
producer:
  name: pipeline
  version: "1.0"
artifacts:
  - file: output/stats.json
    id: stats
    type: not-a-namespaced-type
    format: json
    schema_version: "1.0.0"
""",
    )

    with pytest.raises(SpecError) as excinfo:
        load_verify_spec(spec)

    message = str(excinfo.value)
    assert str(spec) in message
    assert "not a valid verification spec" in message


def test_load_verify_spec_rejects_non_mapping_top_level(tmp_path: Path) -> None:
    spec = write_spec(tmp_path, "- file: stats.json\n")

    with pytest.raises(SpecError, match="must be a mapping"):
        load_verify_spec(spec)


def test_load_verify_spec_rejects_empty_file(tmp_path: Path) -> None:
    spec = write_spec(tmp_path, "")

    with pytest.raises(SpecError, match="the spec file must be a mapping"):
        load_verify_spec(spec)


@pytest.mark.parametrize(
    ("producer", "name", "version"),
    [
        ("", None, None),
        ("producer: {}\n", None, None),
        ("producer:\n  name: pipeline\n", "pipeline", None),
        ('producer:\n  version: "1"\n', None, "1"),
        ("producer:\n  name: null\n  version: null\n", None, None),
    ],
)
def test_load_verify_spec_accepts_optional_producer_claims(
    tmp_path: Path,
    producer: str,
    name: str | None,
    version: str | None,
) -> None:
    spec = write_spec(
        tmp_path,
        producer
        + """\
artifacts:
  - file: missing.json
    id: stats
    type: org.example.stats
    format: json
    schema_version: "1"
""",
    )
    loaded = load_verify_spec(spec)
    assert loaded.producer.name == name
    assert loaded.producer.version == version


@pytest.mark.parametrize(
    "producer",
    [
        "producer: null\n",
        "producer: []\n",
        "producer:\n  name: ''\n",
        "producer:\n  version: 1\n",
        "producer:\n  name: true\n",
        "producer:\n  run_id: run7\n",
    ],
)
def test_load_verify_spec_rejects_malformed_producer_claims(
    tmp_path: Path,
    producer: str,
) -> None:
    spec = write_spec(
        tmp_path,
        producer
        + """\
artifacts:
  - file: missing.json
    id: stats
    type: org.example.stats
    format: json
    schema_version: "1"
""",
    )
    with pytest.raises(SpecError) as excinfo:
        load_verify_spec(spec)
    assert str(spec) in str(excinfo.value)


def test_load_verify_spec_requires_artifacts(tmp_path: Path) -> None:
    spec = write_spec(
        tmp_path,
        """\
producer:
  name: pipeline
  version: "1.0"
artifacts: []
""",
    )

    with pytest.raises(SpecError, match="must declare at least one artifact"):
        load_verify_spec(spec)


def test_load_verify_spec_rejects_duplicate_keys(tmp_path: Path) -> None:
    spec = write_spec(
        tmp_path,
        """\
producer:
  name: pipeline
  version: "1.0"
artifacts:
  - file: stats.json
    file: other.json
    id: stats
    type: org.example.stats
    format: json
    schema_version: "1.0.0"
""",
    )

    with pytest.raises(SpecError, match="duplicate key 'file'"):
        load_verify_spec(spec)


def test_load_verify_spec_rejects_invalid_yaml(tmp_path: Path) -> None:
    spec = write_spec(tmp_path, "producer: {name: p\n  version: '1'\n")

    with pytest.raises(SpecError, match="not valid YAML"):
        load_verify_spec(spec)


def test_load_verify_spec_rejects_invalid_utf8(tmp_path: Path) -> None:
    spec = tmp_path / "spec.yaml"
    spec.write_bytes(b"\xff\xfe")

    with pytest.raises(SpecError, match="is not valid UTF-8"):
        load_verify_spec(spec)


def test_load_verify_spec_rejects_unreadable_file(tmp_path: Path) -> None:
    spec = tmp_path / "missing.yaml"

    with pytest.raises(SpecError, match="could not read the spec file"):
        load_verify_spec(spec)


def test_module_id_family_templates_use_raw_values(tmp_path: Path) -> None:
    path = write_spec(
        tmp_path,
        """\
producer:
  name: pipeline
  version: "1"
artifacts:
  - for_each:
      dimension: sample
      values: ["Sample A"]
    sanitize: true
    file: "outputs/{sample}.json"
    id: "sample-{sample}"
    type: "org.example.sample-{sample}"
    module_id: "module/{sample}"
    format: json
    schema_version: "1"
""",
    )
    artifact = load_verify_spec(path).artifacts[0]
    assert artifact.id == "sample-sample-a"
    assert artifact.module_id == "module/Sample A"


def _unique_test_block(
    id_: str,
    type_: str,
    *,
    family: bool = False,
) -> dict[str, object]:
    block: dict[str, object] = {
        "file": "missing.json",
        "id": id_,
        "type": type_,
        "format": "json",
        "schema_version": "1",
        "module_id": "shared-module",
    }
    if family:
        block["file"] = "missing-{sample}.json"
        block["for_each"] = {
            "dimension": "sample",
            "values": ["s1", "s2"],
        }
    return block


def _write_identity_test_spec(
    tmp_path: Path,
    blocks: list[dict[str, object]],
) -> Path:
    return write_spec(
        tmp_path,
        yaml.safe_dump(
            {
                "producer": {"name": "pipeline", "version": "1"},
                "artifacts": blocks,
            },
            sort_keys=False,
        ),
    )


@pytest.mark.parametrize(
    ("left_family", "right_family"),
    [(False, False), (False, True), (True, False), (True, True)],
)
@pytest.mark.parametrize("kind", ["id", "type", "both"])
def test_whole_spec_rejects_cross_block_identity_collisions(
    tmp_path: Path,
    left_family: bool,
    right_family: bool,
    kind: str,
) -> None:
    left_id = "stats-{sample}" if left_family else "stats-s1"
    left_type = "org.example.stats-{sample}" if left_family else "org.example.stats-s1"
    right_id = (
        ("stats-{sample}" if right_family else "stats-s1")
        if kind in ("id", "both")
        else ("other-{sample}" if right_family else "other-s1")
    )
    right_type = (
        ("org.example.stats-{sample}" if right_family else "org.example.stats-s1")
        if kind in ("type", "both")
        else ("org.example.other-{sample}" if right_family else "org.example.other-s1")
    )
    path = _write_identity_test_spec(
        tmp_path,
        [
            _unique_test_block(left_id, left_type, family=left_family),
            _unique_test_block(right_id, right_type, family=right_family),
        ],
    )

    with pytest.raises(SpecError) as excinfo:
        load_verify_spec(path)

    message = str(excinfo.value)
    assert str(path) in message
    assert "whole spec after family expansion" in message
    if kind in ("id", "both"):
        assert "duplicate artifact id 'stats-s1'" in message
    else:
        assert "duplicate artifact id " not in message
    if kind in ("type", "both"):
        assert "duplicate artifact type 'org.example.stats-s1'" in message
    else:
        assert "duplicate artifact type " not in message
    right_position = 3 if left_family else 2
    assert f"expanded blocks 1, {right_position}" in message


def test_whole_spec_collects_all_collisions_in_deterministic_order(
    tmp_path: Path,
) -> None:
    path = _write_identity_test_spec(
        tmp_path,
        [
            _unique_test_block("alpha", "org.example.first"),
            _unique_test_block("beta", "org.example.second"),
            _unique_test_block("alpha", "org.example.second"),
            _unique_test_block("beta", "org.example.first"),
            _unique_test_block("alpha", "org.example.third"),
        ],
    )

    with pytest.raises(SpecError) as excinfo:
        load_verify_spec(path)

    message = str(excinfo.value)
    findings = [
        "duplicate artifact id 'alpha' in expanded blocks 1, 3, 5",
        "duplicate artifact id 'beta' in expanded blocks 2, 4",
        "duplicate artifact type 'org.example.first' in expanded blocks 1, 4",
        "duplicate artifact type 'org.example.second' in expanded blocks 2, 3",
    ]
    positions = [message.index(finding) for finding in findings]
    assert positions == sorted(positions)


def test_unique_spec_preserves_order_and_allows_shared_module(
    tmp_path: Path,
) -> None:
    path = _write_identity_test_spec(
        tmp_path,
        [
            _unique_test_block(
                "stats-{sample}",
                "org.example.stats-{sample}",
                family=True,
            ),
            _unique_test_block("summary", "org.example.summary"),
        ],
    )

    loaded = load_verify_spec(path)
    assert [artifact.id for artifact in loaded.artifacts] == [
        "stats-s1",
        "stats-s2",
        "summary",
    ]
    assert [artifact.module_id for artifact in loaded.artifacts] == [
        "shared-module",
        "shared-module",
        "shared-module",
    ]


@pytest.mark.parametrize("nested", [False, True])
def test_spec_rejects_expanded_criteria_key_collisions(
    tmp_path: Path,
    nested: bool,
) -> None:
    criteria: dict[str, object] = {"{sample}": 1, "s1": 1}
    if nested:
        criteria = {"nested": [criteria]}
    path = write_spec(
        tmp_path,
        yaml.safe_dump(
            {
                "artifacts": [
                    {
                        "file": "{sample}.json",
                        "id": "stats-{sample}",
                        "type": "org.example.stats-{sample}",
                        "format": "json",
                        "schema_version": "1",
                        "criteria": criteria,
                        "for_each": {
                            "dimension": "sample",
                            "values": ["s1"],
                        },
                    }
                ]
            },
            sort_keys=False,
        ),
    )

    with pytest.raises(SpecError) as excinfo:
        load_verify_spec(path)
    message = str(excinfo.value)
    assert str(path) in message
    assert "mapping keys '{sample}' and 's1'" in message
    assert "both expand to 's1'" in message


@pytest.mark.parametrize("nested", [False, True])
def test_plain_spec_rejects_placeholders_in_criteria_keys(
    tmp_path: Path,
    nested: bool,
) -> None:
    criteria: dict[str, object] = {"{sample}": "literal"}
    if nested:
        criteria = {"nested": [criteria]}
    path = write_spec(
        tmp_path,
        yaml.safe_dump(
            {
                "artifacts": [
                    {
                        "file": "stats.json",
                        "id": "stats",
                        "type": "org.example.stats",
                        "format": "json",
                        "schema_version": "1",
                        "criteria": criteria,
                    }
                ]
            }
        ),
    )

    with pytest.raises(SpecError, match="declares no for_each"):
        load_verify_spec(path)


def _catalog_family(
    prefix: str,
    values: list[str],
    *,
    dimension: str = "sample",
    sanitize: bool = True,
) -> dict[str, object]:
    return {
        "for_each": {"dimension": dimension, "values": values},
        "sanitize": sanitize,
        "file": f"outputs/{prefix}-{{{dimension}}}.json",
        "id": f"{prefix}-{{{dimension}}}",
        "type": f"org.example.{prefix}-{{{dimension}}}",
        "format": "json",
        "schema_version": "1",
    }


def test_families_contribute_ordered_union_not_repeated_states(
    tmp_path: Path,
) -> None:
    path = _write_identity_test_spec(
        tmp_path,
        [
            _catalog_family("r1", ["S2", "S1"]),
            _catalog_family("r2", ["S1", "S3"]),
        ],
    )

    loaded = load_verify_spec(path)

    assert [(entry.value, entry.token) for entry in loaded.dimensions["sample"]] == [
        ("S2", "s2"),
        ("S1", "s1"),
        ("S3", "s3"),
    ]
    assert len(loaded.artifacts) == 4


def test_catalog_preserves_raw_value_and_identity_token(tmp_path: Path) -> None:
    path = _write_identity_test_spec(
        tmp_path,
        [_catalog_family("stats", [" Sample A "])],
    )
    loaded = load_verify_spec(path)

    entry = loaded.dimensions["sample"][0]
    assert entry.value == " Sample A "
    assert entry.token == "sample-a"
    assert loaded.artifacts[0].file == "outputs/stats- Sample A .json"
    assert loaded.artifacts[0].id == "stats-sample-a"


def test_unsanitized_catalog_preserves_literal_token(tmp_path: Path) -> None:
    path = _write_identity_test_spec(
        tmp_path,
        [_catalog_family("stats", ["s_2"], sanitize=False)],
    )
    loaded = load_verify_spec(path)
    entry = loaded.dimensions["sample"][0]
    assert entry.value == entry.token == "s_2"


def test_plain_blocks_contribute_no_dimensions(tmp_path: Path) -> None:
    path = _write_identity_test_spec(
        tmp_path,
        [_unique_test_block("stats", "org.example.stats")],
    )
    assert load_verify_spec(path).dimensions == {}


def test_catalog_dimension_order_is_first_seen(tmp_path: Path) -> None:
    path = _write_identity_test_spec(
        tmp_path,
        [
            _catalog_family("stats", ["s1"]),
            _catalog_family("batch", ["run1"], dimension="batch"),
        ],
    )
    assert list(load_verify_spec(path).dimensions) == ["sample", "batch"]


def test_same_value_with_different_tokens_teaches_original_blocks(
    tmp_path: Path,
) -> None:
    first = _catalog_family("first", ["Sample A"], sanitize=False)
    first["id"] = "first"
    first["type"] = "org.example.first"

    second = _catalog_family("second", ["Sample A"], sanitize=True)
    second["id"] = "second"
    second["type"] = "org.example.second"

    path = _write_identity_test_spec(
        tmp_path,
        [
            first,
            _unique_test_block("summary", "org.example.summary"),
            second,
        ],
    )

    with pytest.raises(SpecError) as excinfo:
        load_verify_spec(path)

    message = str(excinfo.value)
    assert str(path) in message
    assert "value 'Sample A'" in message
    assert "token 'Sample A' in artifact block 1" in message
    assert "token 'sample-a' in artifact block 3" in message


def test_different_values_with_same_token_fail_despite_unique_artifacts(
    tmp_path: Path,
) -> None:
    path = _write_identity_test_spec(
        tmp_path,
        [
            _catalog_family("first", ["Sample A"]),
            _catalog_family("second", ["Sample-A"]),
        ],
    )
    with pytest.raises(SpecError) as excinfo:
        load_verify_spec(path)

    message = str(excinfo.value)
    assert "token 'sample-a'" in message
    assert "value 'Sample A' in artifact block 1" in message
    assert "value 'Sample-A' in artifact block 2" in message


@pytest.mark.parametrize("dimension", ["Sample", "sample.value", " sample"])
def test_family_requires_shared_dimension_name_grammar(
    tmp_path: Path,
    dimension: str,
) -> None:
    path = _write_identity_test_spec(
        tmp_path,
        [_catalog_family("stats", ["s1"], dimension=dimension)],
    )
    with pytest.raises(SpecError, match="not a dimension name"):
        load_verify_spec(path)


@pytest.mark.parametrize("key", ["dimensions", "surprise"])
def test_generated_metadata_is_not_author_yaml(
    tmp_path: Path,
    key: str,
) -> None:
    path = write_spec(
        tmp_path,
        yaml.safe_dump(
            {
                "artifacts": [_unique_test_block("stats", "org.example.stats")],
                key: {},
            },
            sort_keys=False,
        ),
    )
    with pytest.raises(SpecError) as excinfo:
        load_verify_spec(path)
    assert f"unknown key {key!r}" in str(excinfo.value)


def test_samplesheet_contributes_original_values_and_tokens(
    tmp_path: Path,
) -> None:
    (tmp_path / "samples.tsv").write_text(
        "sample\nSample B\nSample A\n",
        encoding="utf-8",
    )
    family = _catalog_family("stats", [])
    family["for_each"] = {
        "dimension": "sample",
        "samplesheet": {"file": "samples.tsv", "column": "sample"},
    }
    path = _write_identity_test_spec(tmp_path, [family])

    assert [
        (entry.value, entry.token)
        for entry in load_verify_spec(path).dimensions["sample"]
    ] == [("Sample B", "sample-b"), ("Sample A", "sample-a")]


def test_glob_contributes_original_values_and_tokens(tmp_path: Path) -> None:
    tables = tmp_path / "tables"
    tables.mkdir()
    for value in ("S10", "S2"):
        (tables / f"{value}.json").write_text("{}", encoding="utf-8")

    family = _catalog_family("stats", [])
    del family["file"]
    family["for_each"] = {
        "dimension": "sample",
        "glob": "tables/{sample}.json",
    }
    path = _write_identity_test_spec(tmp_path, [family])

    loaded = load_verify_spec(path)
    assert [(entry.value, entry.token) for entry in loaded.dimensions["sample"]] == [
        ("S2", "s2"),
        ("S10", "s10"),
    ]
    assert [artifact.file for artifact in loaded.artifacts] == [
        "tables/S2.json",
        "tables/S10.json",
    ]


@pytest.mark.parametrize("placeholder", ["{sample.value}", "{sample.token}"])
def test_member_placeholders_remain_report_only(
    tmp_path: Path,
    placeholder: str,
) -> None:
    family = _catalog_family("stats", ["s1"])
    family["file"] = f"outputs/{placeholder}.json"
    path = _write_identity_test_spec(tmp_path, [family])

    with pytest.raises(SpecError, match="malformed placeholder"):
        load_verify_spec(path)
