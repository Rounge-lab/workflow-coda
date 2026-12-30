"""Build the visual inspection report with the installed CLI."""

from __future__ import annotations

import csv
import io
import json
import shutil
import subprocess
from pathlib import Path

from workflow_coda.manifest import load_manifest

HERE = Path(__file__).resolve().parent
BUILD = HERE / "build"


def write_text(path: str, content: str) -> None:
    destination = BUILD / path
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(content, encoding="utf-8", newline="\n")


def run(*args: str) -> None:
    """Run the CLI, preserving diagnostics and stopping cleanly on failure."""
    command = ["workflow-coda", *args]
    print("+", " ".join(command), flush=True)

    completed = subprocess.run(command, cwd=BUILD, check=False)
    if completed.returncode != 0:
        raise SystemExit(completed.returncode)


def main() -> None:
    if shutil.which("workflow-coda") is None:
        raise SystemExit("workflow-coda was not found; run this through pixi.")

    shutil.rmtree(BUILD, ignore_errors=True)
    BUILD.mkdir()

    for filename in ("spec.yaml", "layout.yaml", "favicon.svg"):
        source = HERE / filename
        if not source.is_file():
            raise SystemExit(f"Required demo file is missing: {source}")
        shutil.copy2(source, BUILD / filename)

    write_text(
        "stats.json",
        json.dumps(
            {
                "depth": 42.345,
                "rate": 92.5,
                "low": 4,
                "verdict": "Review *literal stars* and <literal tags>.",
                "nested": {"count": 4},
                "empty": None,
            },
            indent=2,
        )
        + "\n",
    )

    write_text(
        "samples.tsv",
        "sample_id\tdepth\tbatch\tstatus\n"
        "S1\t9\tb1\tpassed\n"
        "S2\t100\tb2\tfailed\n"
        "S3\t10\tb1\tpassed\n"
        "S4\t40\tb3\tpending\n",
    )
    # Dedicated table-enhancement fixture: enough rows to scroll, numeric
    # values whose lexical and numeric orders differ, and varying text
    # lengths to exercise measured row heights at narrow widths.
    inspection_rows = (
        ("T01", "9", "keep", "Short note."),
        (
            "T02",
            "100",
            "keep",
            "A longer note that should wrap across multiple lines "
            "when the browser is narrow.",
        ),
        ("T03", "10", "keep", "Review *literal stars* and <literal tags>."),
        ("T04", "40", "drop", "Excluded by the group filter."),
        (
            "T05",
            "2",
            "keep",
            "Unbroken_identifier_abcdefghijklmnopqrstuvwxyz_0123456789"
            "_abcdefghijklmnopqrstuvwxyz",
        ),
        ("T06", "80", "keep", "A note with a tab\tinside the cell."),
        ("T07", "3", "drop", "Another excluded group row."),
        ("T08", "25", "keep", 'A note with "quoted text".'),
        ("T09", "60", "keep", "First line.\nSecond line inside the same cell."),
        (
            "T10",
            "7",
            "drop",
            "Another longer note for checking row heights after sorting "
            "changes which rows occupy the top of the viewport.",
        ),
        ("T11", "12", "keep", "Near the end of the table."),
        ("T12", "1", "keep", "Final row in original file order."),
    )
    inspection_buffer = io.StringIO(newline="")
    inspection_writer = csv.writer(
        inspection_buffer, delimiter="\t", lineterminator="\n"
    )
    inspection_writer.writerow(("sample_id", "depth", "group", "note"))
    inspection_writer.writerows(inspection_rows)
    write_text("table_inspection.tsv", inspection_buffer.getvalue())
    wide_columns = (
        "sample_id",
        *(f"measurement_{i:02d}_long_unbroken_column_label" for i in range(1, 13)),
    )
    wide_buffer = io.StringIO(newline="")
    wide_writer = csv.writer(wide_buffer, delimiter="\t", lineterminator="\n")
    wide_writer.writerow(wide_columns)
    wide_writer.writerows(
        (
            f"W{row:02d}",
            *(str(row * 100 + column) for column in range(1, 13)),
        )
        for row in range(1, 13)
    )
    write_text("wide_table.tsv", wide_buffer.getvalue())
    # Decoration fixture: different numeric ranges, negative values,
    # zeros, missing cells, and source precision retained for copying.
    write_text(
        "decoration.tsv",
        "sample_id\tdepth\tcompleteness\tscore\tnote\n"
        "D01\t10.125\t25\t-5\tNegative score uses absolute magnitude.\n"
        "D02\t20.875\t50\t10\tCompare column and row scales.\n"
        "D03\t40.250\t100\t20\tLargest ordinary values.\n"
        "D04\t0\t0\t0\tZero values have no visible magnitude.\n"
        "D05\t\t75\t\tMissing depth and score have no decoration.\n"
        "D06\t80.500\t125\t-40\tExceeds explicit maxima; decoration clamps.\n",
    )
    write_text(
        "counts.tsv",
        "\tA\tB\nS1\t9\t100\nS2\t10\t3\nS3\t2\t45\n",
    )
    write_text(
        "measurements.csv",
        "sample,value,group\nS1,1,alpha\nS2,10,beta\nS3,100,alpha\n",
    )
    write_text("headerless.csv", "red,1\nblue,2\ngreen,3\n")
    write_text("samplesheet.tsv", "sample_id\nSheet A\nSheet B\n")

    for name, value in (("List A", 11), ("List B", 22)):
        write_text(
            f"list/{name}.json",
            json.dumps({"value": value}) + "\n",
        )

    for name, value in (("Sheet A", 33), ("Sheet B", 44)):
        write_text(
            f"sheet/{name}.json",
            json.dumps({"value": value}) + "\n",
        )

    for name, value in (("Sample 2", 2), ("Sample 10", 10)):
        write_text(
            f"glob/{name}.json",
            json.dumps({"value": value}) + "\n",
        )

    write_text("note.txt", "A UTF-8 artifact verified in flags mode.\n")
    (BUILD / "payload.bin").write_bytes(bytes((0, 1, 127, 255)))

    # Create the flags-stage manifest and establish its run identity.
    run(
        "verify",
        "flags-manifest.json",
        "stats.json",
        "--id",
        "stats",
        "--type",
        "org.example.stats",
        "--format",
        "json",
        "--schema-version",
        "1.0",
        "--producer-name",
        "visual-demo",
        "--producer-version",
        "1.0",
        "--run-id",
        "visual-demo",
        "--criteria",
        "keys=depth,rate,verdict",
    )

    # The spec intentionally names one missing artifact. Its warning and
    # failed manifest declaration are part of the visual fixture.
    # A separate stage manifest must record the same producer and run.
    run(
        "verify",
        "spec-manifest.json",
        "--spec",
        "spec.yaml",
        "--run-id",
        "visual-demo",
        "--on-failure",
        "write",
    )

    # Repeat the flags-stage input deliberately: identical declarations
    # should deduplicate, not create duplicate report artifacts.
    run(
        "combine",
        "manifest.json",
        "flags-manifest.json",
        "spec-manifest.json",
        "flags-manifest.json",
        "--on-missing",
        "fail",
    )

    # Validate the actual CLI output before rendering. These manifests
    # share a root, so rebasing should leave every declaration unchanged.
    flags_manifest = load_manifest(BUILD / "flags-manifest.json")
    spec_manifest = load_manifest(BUILD / "spec-manifest.json")
    combined_manifest = load_manifest(BUILD / "manifest.json")
    if (
        combined_manifest.producer != flags_manifest.producer
        or combined_manifest.producer != spec_manifest.producer
        or combined_manifest.artifacts
        != flags_manifest.artifacts + spec_manifest.artifacts
        or combined_manifest.dimensions != spec_manifest.dimensions
    ):
        raise SystemExit(
            "Demo combination did not preserve producer, ordered declarations, "
            "verification records, or dimension catalogs."
        )

    run("build", "manifest.json", "layout.yaml", "-o", "report.html")
    print(f"\nOpen: {(BUILD / 'report.html').as_uri()}")
    print(f"Inspect combined manifest: {BUILD / 'manifest.json'}")
    print(
        "Inspect stage manifests: "
        f"{BUILD / 'flags-manifest.json'}, {BUILD / 'spec-manifest.json'}"
    )


if __name__ == "__main__":
    main()
