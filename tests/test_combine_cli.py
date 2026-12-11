"""The combine command's parser, orchestration, and shell boundaries."""

from pathlib import Path

import pytest
from factories import make_artifact_payload, write_artifact_bundle

from workflow_coda import cli
from workflow_coda.cli import main
from workflow_coda.combination import CombineOutcome
from workflow_coda.manifest import load_manifest


def test_combine_help_and_root_listing(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as raised:
        main(["--help"])
    assert raised.value.code == 0
    assert "combine" in capsys.readouterr().out

    with pytest.raises(SystemExit) as raised:
        main(["combine", "--help"])
    assert raised.value.code == 0
    out, err = capsys.readouterr()
    assert "Usage: workflow-coda combine" in out
    assert "MANIFEST" in out
    assert "INPUT" in out
    assert "--on-missing-artifact" in out
    normalized = " ".join(out.split())
    assert "(Default: notice)" in normalized
    assert "(Default: fail)" in normalized
    assert err == ""


@pytest.mark.parametrize(
    "args",
    [
        ["combine"],
        ["combine", "combined.json"],
        ["combine", "combined.txt", "input.json"],
        ["combine", "combined.json", "input.yaml"],
        ["combine", "combined.json", "input.json", "--on-missing", "write"],
        [
            "combine",
            "combined.json",
            "input.json",
            "--on-missing-artifact",
            "notice",
        ],
        ["combine", "combined.json", "input.json", "--version"],
    ],
)
def test_usage_errors(capsys: pytest.CaptureFixture[str], args: list[str]) -> None:
    with pytest.raises(SystemExit) as raised:
        main(args)
    assert raised.value.code == 2
    out, err = capsys.readouterr()
    assert out == ""
    assert "Usage:" in err


def test_handler_threads_arguments_and_prints_outcome(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    output = tmp_path / "combined.json"
    first = tmp_path / "missing-first.json"
    second = tmp_path / "missing-second.json"
    seen: dict[str, object] = {}

    def fake_combine(**kwargs: object) -> CombineOutcome:
        seen.update(kwargs)
        return CombineOutcome(
            exit_code=0, out="summary\n", warnings=("first warning", "second warning")
        )

    monkeypatch.setattr(cli, "run_combine", fake_combine)
    assert (
        main(
            [
                "combine",
                str(output),
                str(first),
                str(second),
                "--on-missing",
                "skip",
                "--on-missing-artifact",
                "skip",
            ]
        )
        == 0
    )
    assert seen == {
        "manifest_paths": [first, second],
        "manifest_path": output,
        "on_missing": "skip",
        "on_missing_artifact": "skip",
    }
    out, err = capsys.readouterr()
    assert out == "summary\n"
    assert err == "first warning\nsecond warning\n"


def test_defaults_and_real_round_trip(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bundle = write_artifact_bundle(tmp_path / "stage", make_artifact_payload(), "data")
    output = tmp_path / "combined.json"
    missing = tmp_path / "missing.json"
    assert main(["combine", str(output), str(missing), str(bundle.manifest_path)]) == 0
    out, err = capsys.readouterr()
    assert out == (
        f"combined 1 manifests into {output} "
        "— retained 1 artifacts, deduplicated 0, skipped 0 missing artifacts\n"
    )
    assert str(missing) in err
    assert "omitted from combination" in err
    assert load_manifest(output).artifacts[0].path == (
        "stage/report_data/sample_metrics.tsv"
    )


def test_missing_fail_is_runtime_not_usage_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "combined.json"
    assert (
        main(
            [
                "combine",
                str(output),
                str(tmp_path / "missing.json"),
                "--on-missing",
                "fail",
            ]
        )
        == 1
    )
    out, err = capsys.readouterr()
    assert out == ""
    assert "is missing" in err
    assert "Traceback" not in err
    assert not output.exists()


def test_directory_input_is_loader_failure(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "source.json"
    source.mkdir()
    assert main(["combine", str(tmp_path / "combined.json"), str(source)]) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert "could not read manifest" in err
    assert "Traceback" not in err


def test_destination_preflight_precedes_driver(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def unexpected_driver(**kwargs: object) -> CombineOutcome:
        pytest.fail("destination refusal reached driver")

    monkeypatch.setattr(cli, "run_combine", unexpected_driver)
    output = tmp_path / "absent" / "combined.json"
    assert main(["combine", str(output), str(tmp_path / "missing.json")]) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert "could not write the manifest to" in err
    assert "does not exist" in err


def test_write_failure_is_clean_and_preserves_destination(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    bundle = write_artifact_bundle(tmp_path, make_artifact_payload(), "data")
    output = tmp_path / "combined.json"
    output.write_bytes(b"previous")

    def refuse_write(*args: object, **kwargs: object) -> None:
        raise OSError("simulated write failure")

    monkeypatch.setattr(
        "workflow_coda.combination.write_manifest_atomically", refuse_write
    )
    assert main(["combine", str(output), str(bundle.manifest_path)]) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert "could not write the manifest to" in err
    assert "simulated write failure" in err
    assert "Traceback" not in err
    assert output.read_bytes() == b"previous"
