"""Combination semantics through the driver and real manifest round trips."""

import hashlib
from pathlib import Path

import pytest
from factories import (
    make_artifact_payload,
    make_manifest_payload,
    make_producer_payload,
    write_artifact_bundle,
    write_manifest_file,
)
from helpers import assert_frozen_dataclass, symlink_or_skip

from workflow_coda.artifact_store import ArtifactStore, ResolvedArtifact
from workflow_coda.combination import (
    CombineOutcome,
    OnMissingManifest,
    run_combine,
)
from workflow_coda.errors import ManifestError
from workflow_coda.manifest import ArtifactStatus, load_manifest


def _no_reads(*args: object, **kwargs: object) -> None:
    pytest.fail("combination unexpectedly read artifact contents")


def test_outcome_is_frozen_and_slotted() -> None:
    outcome = CombineOutcome(exit_code=0, out="summary\n")
    assert outcome.warnings == ()
    assert_frozen_dataclass(outcome, "out")
    assert not hasattr(outcome, "__dict__")


def test_merge_rebases_and_preserves_order_and_records(tmp_path: Path) -> None:
    first = write_artifact_bundle(
        tmp_path / "first",
        make_artifact_payload(
            id="z",
            type="org.example.z",
            module_id="quality",
            verification={"opaque": [{"nested": True}]},
        ),
        b"\xff",
    )
    second = write_artifact_bundle(
        tmp_path / "second",
        make_artifact_payload(id="a", type="org.example.a"),
        "not parsed",
    )
    output = tmp_path / "combined.json"
    before = [path.read_bytes() for path in (first.manifest_path, second.manifest_path)]

    outcome = run_combine(
        manifest_paths=[first.manifest_path, second.manifest_path],
        manifest_path=output,
    )

    loaded = load_manifest(output)
    assert [a.id for a in loaded.artifacts] == ["z", "a"]
    assert [a.path for a in loaded.artifacts] == [
        "first/report_data/sample_metrics.tsv",
        "second/report_data/sample_metrics.tsv",
    ]
    assert loaded.artifacts[0].module_id == "quality"
    assert loaded.artifacts[0].verification == {"opaque": [{"nested": True}]}
    assert loaded.producer == load_manifest(first.manifest_path).producer
    assert outcome == CombineOutcome(
        exit_code=0,
        out=(
            f"combined 2 manifests into {output} "
            "— retained 2 artifacts, deduplicated 0, skipped 0 missing artifacts\n"
        ),
    )
    assert [
        path.read_bytes() for path in (first.manifest_path, second.manifest_path)
    ] == before
    data = output.read_bytes()
    assert not data.startswith(b"\xef\xbb\xbf")
    assert data.endswith(b"}\n")
    assert not data.endswith(b"\n\n")
    assert b"\r\n" not in data


def test_duplicates_check_bytes_once_without_parsing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    content = b"\xff{not JSON"
    bundle = write_artifact_bundle(
        tmp_path,
        make_artifact_payload(
            format="json",
            sha256=hashlib.sha256(content).hexdigest(),
            verification={"custom": [1, None]},
        ),
        content,
    )
    other = write_manifest_file(
        tmp_path,
        make_manifest_payload(
            artifacts=[
                make_artifact_payload(
                    path="./report_data/sample_metrics.tsv",
                    format="json",
                    sha256=hashlib.sha256(content).hexdigest(),
                    verification={"custom": [1, None]},
                )
            ]
        ),
        "other.json",
    )
    real_read = ResolvedArtifact.read_bytes
    reads: list[Path] = []

    def record_read(self: ResolvedArtifact) -> bytes:
        reads.append(self.path)
        return real_read(self)

    monkeypatch.setattr(ResolvedArtifact, "read_bytes", record_read)
    monkeypatch.setattr(ResolvedArtifact, "read_json", _no_reads)
    monkeypatch.setattr(ResolvedArtifact, "read_text", _no_reads)
    monkeypatch.setattr(
        "workflow_coda.verification.drivers.verify_artifact_file", _no_reads
    )
    outcome = run_combine(
        manifest_paths=[bundle.manifest_path, other],
        manifest_path=tmp_path / "combined.json",
    )
    assert reads == [bundle.artifact_path.resolve()]
    assert "deduplicated 1" in outcome.out
    assert len(load_manifest(tmp_path / "combined.json").artifacts) == 1


def test_no_checksum_means_no_content_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle = write_artifact_bundle(
        tmp_path, make_artifact_payload(format="bio.unknown"), b"\xff"
    )
    monkeypatch.setattr(ResolvedArtifact, "read_bytes", _no_reads)
    assert (
        run_combine(
            manifest_paths=[bundle.manifest_path],
            manifest_path=tmp_path / "combined.json",
        ).exit_code
        == 0
    )


@pytest.mark.parametrize("status", ["partial", "failed", "missing"])
def test_non_complete_declarations_remain_without_store_require(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status: str
) -> None:
    bundle = write_artifact_bundle(
        tmp_path,
        make_artifact_payload(
            status=status,
            sha256="a" * 64,
            verification={"status": status, "opaque": True},
        ),
        None,
    )
    monkeypatch.setattr(ArtifactStore, "require", _no_reads)
    output = tmp_path / "combined.json"
    run_combine(manifest_paths=[bundle.manifest_path], manifest_path=output)
    assert (
        load_manifest(output).artifacts == load_manifest(bundle.manifest_path).artifacts
    )


@pytest.mark.parametrize("policy", ["fail", "notice", "skip"])
def test_missing_manifest_policies(tmp_path: Path, policy: OnMissingManifest) -> None:
    bundle = write_artifact_bundle(tmp_path, make_artifact_payload(), "data")
    missing = tmp_path / "missing.json"
    output = tmp_path / "combined.json"
    if policy == "fail":
        with pytest.raises(ManifestError, match="input manifest .* is missing"):
            run_combine(
                manifest_paths=[missing, bundle.manifest_path],
                manifest_path=output,
                on_missing=policy,
            )
        assert not output.exists()
    else:
        outcome = run_combine(
            manifest_paths=[missing, bundle.manifest_path],
            manifest_path=output,
            on_missing=policy,
        )
        assert len(outcome.warnings) == (1 if policy == "notice" else 0)
        assert "combined 1 manifests" in outcome.out
        if outcome.warnings:
            assert str(missing) in outcome.warnings[0]


@pytest.mark.parametrize("policy", ["notice", "skip"])
def test_all_inputs_missing_refuses(tmp_path: Path, policy: OnMissingManifest) -> None:
    with pytest.raises(ManifestError, match="loaded no input manifests"):
        run_combine(
            manifest_paths=[tmp_path / "missing.json"],
            manifest_path=tmp_path / "combined.json",
            on_missing=policy,
        )
    assert not (tmp_path / "combined.json").exists()


@pytest.mark.parametrize("content", [b"{bad", b"\xff", b"{}"])
def test_malformed_inputs_are_not_missing(tmp_path: Path, content: bytes) -> None:
    source = tmp_path / "source.json"
    source.write_bytes(content)
    output = tmp_path / "combined.json"
    output.write_bytes(b"previous")
    with pytest.raises(ManifestError):
        run_combine(manifest_paths=[source], manifest_path=output, on_missing="skip")
    assert output.read_bytes() == b"previous"


@pytest.mark.parametrize("field", ["name", "version", "run_id"])
def test_producer_agreement_precedes_artifact_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, field: str
) -> None:
    first = write_manifest_file(tmp_path, make_manifest_payload(), "first.json")
    second = write_manifest_file(
        tmp_path,
        make_manifest_payload(producer=make_producer_payload(**{field: "different"})),
        "second.json",
    )
    monkeypatch.setattr(ArtifactStore, "require", _no_reads)
    output = tmp_path / "combined.json"
    with pytest.raises(ManifestError) as raised:
        run_combine(manifest_paths=[first, second], manifest_path=output)
    message = str(raised.value)
    assert f"producer {field}" in message
    assert str(first) in message
    assert str(second) in message
    assert not output.exists()


def test_identity_conflicts_are_aggregated_before_missing_skip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = write_manifest_file(tmp_path, make_manifest_payload(), "first.json")
    second = write_manifest_file(
        tmp_path,
        make_manifest_payload(artifacts=[make_artifact_payload(module_id="other")]),
        "second.json",
    )
    monkeypatch.setattr(ArtifactStore, "require", _no_reads)
    output = tmp_path / "combined.json"
    output.write_bytes(b"previous")
    with pytest.raises(ManifestError) as raised:
        run_combine(
            manifest_paths=[first, second],
            manifest_path=output,
            on_missing_artifact="skip",
        )
    message = str(raised.value)
    assert "2 artifact identity conflicts" in message
    assert "conflicting artifact id 'sample_metrics' x2" in message
    assert "conflicting artifact type 'org.example.sample_metrics' x2" in message
    assert str(first) in message
    assert str(second) in message
    assert output.read_bytes() == b"previous"


def test_dimensions_merge_in_first_use_order_independent_of_artifacts(
    tmp_path: Path,
) -> None:
    first = write_manifest_file(
        tmp_path,
        make_manifest_payload(
            artifacts=[],
            dimensions={
                "sample": [
                    {"value": " Å ", "token": "a"},
                    {"value": "B", "token": "b"},
                ]
            },
        ),
        "first.json",
    )
    second = write_manifest_file(
        tmp_path,
        make_manifest_payload(
            artifacts=[make_artifact_payload(status="failed")],
            dimensions={
                "batch": [{"value": "Run", "token": "a"}],
                "sample": [
                    {"value": "B", "token": "b"},
                    {"value": "C", "token": "c"},
                ],
            },
        ),
        "second.json",
    )
    output = tmp_path / "combined.json"
    run_combine(manifest_paths=[first, second], manifest_path=output)
    loaded = load_manifest(output)
    assert list(loaded.dimensions) == ["sample", "batch"]
    assert [(e.value, e.token) for e in loaded.dimensions["sample"]] == [
        (" Å ", "a"),
        ("B", "b"),
        ("C", "c"),
    ]


@pytest.mark.parametrize(
    "entry",
    [
        {"value": "A", "token": "other"},
        {"value": "Other", "token": "a"},
    ],
)
def test_dimension_conflicts_precede_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, entry: dict[str, str]
) -> None:
    first = write_manifest_file(
        tmp_path,
        make_manifest_payload(
            artifacts=[],
            dimensions={"sample": [{"value": "A", "token": "a"}]},
        ),
        "first.json",
    )
    second = write_manifest_file(
        tmp_path,
        make_manifest_payload(dimensions={"sample": [entry]}),
        "second.json",
    )
    monkeypatch.setattr(ArtifactStore, "require", _no_reads)
    with pytest.raises(ManifestError) as raised:
        run_combine(
            manifest_paths=[first, second],
            manifest_path=tmp_path / "combined.json",
            on_missing_artifact="skip",
        )
    assert "dimension binding conflicts" in str(raised.value)
    assert str(first) in str(raised.value)
    assert str(second) in str(raised.value)


def test_missing_artifact_skip_retains_dimensions(tmp_path: Path) -> None:
    source = write_manifest_file(
        tmp_path,
        make_manifest_payload(
            artifacts=[
                make_artifact_payload(),
                make_artifact_payload(
                    id="failed", type="org.example.failed", status="failed"
                ),
            ],
            dimensions={"sample": [{"value": "A", "token": "a"}]},
        ),
    )
    output = tmp_path / "combined.json"
    with pytest.raises(ManifestError, match="--on-missing-artifact skip"):
        run_combine(manifest_paths=[source], manifest_path=output)
    assert not output.exists()

    outcome = run_combine(
        manifest_paths=[source],
        manifest_path=output,
        on_missing_artifact="skip",
    )
    loaded = load_manifest(output)
    assert [a.id for a in loaded.artifacts] == ["failed"]
    assert loaded.artifacts[0].status is ArtifactStatus.FAILED
    assert loaded.dimensions["sample"][0].value == "A"
    assert len(outcome.warnings) == 1
    assert str(source) in outcome.warnings[0]
    assert "skipped 1 missing artifacts" in outcome.out


@pytest.mark.parametrize("empty", [False, True])
def test_empty_retained_result_preserves_destination(
    tmp_path: Path, empty: bool
) -> None:
    source = write_manifest_file(
        tmp_path,
        make_manifest_payload(artifacts=[] if empty else [make_artifact_payload()]),
    )
    output = tmp_path / "combined.json"
    output.write_bytes(b"previous")
    with pytest.raises(ManifestError, match="empty manifest"):
        run_combine(
            manifest_paths=[source],
            manifest_path=output,
            on_missing_artifact="skip",
        )
    assert output.read_bytes() == b"previous"


@pytest.mark.parametrize("problem", ["checksum", "directory"])
def test_integrity_failures_cannot_be_skipped(tmp_path: Path, problem: str) -> None:
    declaration = make_artifact_payload(
        sha256="a" * 64 if problem == "checksum" else None
    )
    bundle = write_artifact_bundle(
        tmp_path, declaration, "tampered" if problem == "checksum" else None
    )
    if problem == "directory":
        bundle.artifact_path.mkdir()
    output = tmp_path / "combined.json"
    output.write_bytes(b"previous")
    with pytest.raises(ManifestError, match="failed combination checks"):
        run_combine(
            manifest_paths=[bundle.manifest_path],
            manifest_path=output,
            on_missing_artifact="skip",
        )
    assert output.read_bytes() == b"previous"


def test_source_symlink_escape_refuses_even_inside_destination(tmp_path: Path) -> None:
    bundle = write_artifact_bundle(tmp_path / "stage", make_artifact_payload(), None)
    target = tmp_path / "outside.txt"
    target.write_text("outside", encoding="utf-8")
    symlink_or_skip(target, bundle.artifact_path)
    with pytest.raises(ManifestError, match="outside its source manifest root"):
        run_combine(
            manifest_paths=[bundle.manifest_path],
            manifest_path=tmp_path / "combined.json",
            on_missing_artifact="skip",
        )


def test_internal_artifact_and_manifest_symlinks_use_real_locations(
    tmp_path: Path,
) -> None:
    bundle = write_artifact_bundle(tmp_path / "stage", make_artifact_payload(), None)
    target = bundle.artifact_path.parent / "real.tsv"
    target.write_text("data", encoding="utf-8")
    symlink_or_skip(target, bundle.artifact_path)
    source_link = tmp_path / "source.json"
    symlink_or_skip(bundle.manifest_path, source_link)
    output = tmp_path / "combined.json"
    run_combine(manifest_paths=[source_link], manifest_path=output)
    assert load_manifest(output).artifacts[0].path == "stage/report_data/real.tsv"


def test_late_geometry_failure_prevents_earlier_checksum_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inside = write_artifact_bundle(
        tmp_path / "inside",
        make_artifact_payload(sha256="a" * 64),
        "data",
    )
    outside = write_artifact_bundle(
        tmp_path / "outside",
        make_artifact_payload(id="other", type="org.example.other"),
        "data",
    )
    monkeypatch.setattr(ResolvedArtifact, "read_bytes", _no_reads)
    with pytest.raises(ManifestError, match="outside combined manifest root"):
        run_combine(
            manifest_paths=[inside.manifest_path, outside.manifest_path],
            manifest_path=tmp_path / "inside" / "combined.json",
        )


@pytest.mark.parametrize("alias", ["same", "symlink", "hardlink"])
def test_output_aliases_refuse_without_overwriting(tmp_path: Path, alias: str) -> None:
    source = write_manifest_file(tmp_path, make_manifest_payload())
    before = source.read_bytes()
    output = source
    if alias != "same":
        output = tmp_path / "combined.json"
        if alias == "symlink":
            symlink_or_skip(source, output)
        else:
            try:
                output.hardlink_to(source)
            except OSError:
                pytest.skip("hard link creation not permitted")
    with pytest.raises(ManifestError, match="aliases input manifest"):
        run_combine(manifest_paths=[source], manifest_path=output)
    assert source.read_bytes() == before


def test_no_inputs_refuses(tmp_path: Path) -> None:
    with pytest.raises(ManifestError, match="at least one input manifest"):
        run_combine(manifest_paths=[], manifest_path=tmp_path / "combined.json")


def test_atomic_replace_failure_preserves_bytes_and_removes_temporary_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle = write_artifact_bundle(tmp_path, make_artifact_payload(), "data")
    output = tmp_path / "combined.json"
    output.write_bytes(b"previous")

    def refuse_replace(*args: object, **kwargs: object) -> None:
        raise OSError("simulated replace failure")

    monkeypatch.setattr(
        "workflow_coda.verification.declarations.os.replace", refuse_replace
    )
    with pytest.raises(OSError, match="simulated replace failure"):
        run_combine(manifest_paths=[bundle.manifest_path], manifest_path=output)
    assert output.read_bytes() == b"previous"
    assert not list(tmp_path.glob(".combined.json.*.tmp"))
