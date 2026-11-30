"""The verify drivers: one invocation, one mode, one outcome.

Flags mode (:func:`run_flags_verify`) verifies the single FILE,
identity from the four declaration flags; spec mode
(:func:`run_spec_verify`) verifies every artifact the spec
declares.  :func:`run_verify` is the command's one door — it
resolves the mode from the invocation and routes to the driver.
The drivers return a :class:`VerifyOutcome`; they never print and
never touch the process — the CLI is the only printer: *out* to
stdout, warnings to stderr, *exit_code* last.

Each driver composes the package's layers, and the composition
order is the teachings' order: identity and verifier availability
are checked before the manifest is touched, so an invocation's
own mistake is never blamed on the manifest.  The
``--on-failure`` toggle owns only the artifact's own verification
failures — availability and geometry abort regardless of it.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import TypeAdapter, ValidationError

from ..errors import VerificationError, VerifyError
from ..manifest import (
    MANIFEST_SCHEMA_VERSION,
    JsonValue,
    NonEmptyStr,
)
from ..plugins import ArtifactVerifier
from ..registry import PluginRegistry
from .declarations import (
    _manifest_relative_path,
    _validate_producer_claims,
    apply_artifact_declaration,
    build_failed_declaration,
    build_verified_declaration,
    check_artifact_agreement,
    check_producer_agreement,
    load_or_init_manifest,
    write_manifest_atomically,
)
from .engine import _format_key, _require_verifier, verify_artifact_file
from .reconciliation import OnRetained, check_retained, reconcile_dimensions
from .spec import SpecArtifact, load_verify_spec


@dataclass(frozen=True, slots=True)
class VerifyOutcome:
    """A verify run's result: exit code, stdout summary, warnings.

    The drivers return; they never print.  The CLI is the only
    printer: *out* to stdout, each warning to stderr, then
    *exit_code* as the process exit.  The exit is 0 under
    ``--on-failure write`` even when failures were recorded — the
    recording is the command's success — and the warnings carry
    each recorded failure's teaching, one line apiece.
    """

    exit_code: int
    """The process exit code the CLI returns."""

    out: str
    """The stdout summary, newline-terminated."""

    warnings: tuple[str, ...] = ()
    """One line per recorded failure, printed to stderr."""


def parse_criteria(pairs: Sequence[str]) -> dict[str, JsonValue]:
    """Flag criteria pairs (``--criteria KEY=VALUE``) into the
    verifier's criteria mapping.

    Values ride verbatim as one string each — the string transport
    the verifiers accept: ``--criteria keys=depth,rate`` is the
    single value ``"depth,rate"``, and the format's verifier owns
    the comma grammar.  Two mistakes are taught here, at the
    invocation's edge: a pair without ``=``, and one key passed
    twice — silent last-wins is the trap the framework refuses
    everywhere.
    """
    criteria: dict[str, JsonValue] = {}
    for pair in pairs:
        if "=" not in pair:
            raise VerifyError(
                f"criterion {pair!r} must be KEY=VALUE — pass one "
                "criterion per --criteria flag, e.g. --criteria "
                "keys=depth"
            )
        key, _, value = pair.partition("=")
        key = key.strip()
        if not key:
            raise VerifyError(
                f"criterion {pair!r} must be KEY=VALUE — the key is "
                "empty; pass one criterion per --criteria flag, e.g. "
                "--criteria keys=depth"
            )
        if key in criteria:
            raise VerifyError(
                f"criterion {key!r} is passed twice — pass each key "
                "once; a list-shaped value is one comma-separated "
                "string (e.g. --criteria keys=depth,rate)"
            )
        criteria[key] = value
    return criteria


def _verifier_index() -> dict[str, ArtifactVerifier]:
    """The dispatch index for one invocation: every verifier usable
    when writing the manifest schema version — the framework's trio
    unconditionally, plus the claims of the plugins that understand
    the version, keyed by format spelling."""
    registry = PluginRegistry.load()
    return {
        verifier.format: verifier
        for verifier in registry.verifiers_supporting(MANIFEST_SCHEMA_VERSION)
    }


_MODULE_ID_CHECK: TypeAdapter[NonEmptyStr] = TypeAdapter(NonEmptyStr)


def _validate_module_id(module_id: str | None) -> str | None:
    """Validate CLI/API module attribution before reading artifacts."""
    if module_id is None:
        return None
    try:
        return _MODULE_ID_CHECK.validate_python(module_id)
    except ValidationError as e:
        raise VerifyError(
            "--module-id must be a non-empty string identifying the "
            "producing workflow module"
        ) from e


def _resolve_spec_producer_claim(
    *,
    flag: str,
    declared: str | None,
    specified: str | None,
) -> str | None:
    """Merge one CLI/spec claim; duplication must agree."""
    if declared is not None and specified is not None and declared != specified:
        raise VerifyError(
            f"{flag} declares {declared!r}, but the verification spec "
            f"declares {specified!r} — CLI and spec producer declarations "
            "must agree; omit the flag, or use the same value"
        )
    return declared if declared is not None else specified


def _resolve_spec_module_id(
    *,
    artifact_id: str,
    declared: str | None,
    specified: str | None,
) -> str | None:
    """Resolve an invocation-wide module claim against an artifact claim."""
    if declared is not None and specified is not None and declared != specified:
        raise VerifyError(
            f"--module-id declares {declared!r}, but spec artifact "
            f"{artifact_id!r} declares module {specified!r} — CLI and "
            "spec module declarations must agree; omit the flag for "
            "a multi-module spec"
        )
    return declared if declared is not None else specified


def _validate_flags_artifact(
    *,
    file: Path,
    id: str,
    type: str,
    fmt: str,
    schema_version: str,
    module_id: str | None,
) -> SpecArtifact:
    """Validate flags through the same declaration fields as spec mode.

    This does not expand templates or read artifact bytes. Criteria
    remain flag transport, parsed separately by the driver.
    """
    try:
        return SpecArtifact(
            file=str(file),
            id=id,
            type=type,
            format=fmt,
            schema_version=schema_version,
            module_id=module_id,
        )
    except ValidationError as e:
        flags = {
            "file": "FILE",
            "id": "--id",
            "type": "--type",
            "format": "--format",
            "schema_version": "--schema-version",
            "module_id": "--module-id",
        }
        findings: list[str] = []
        for error in e.errors():
            field = str(error["loc"][0])
            flag = flags.get(field, field)
            finding = f"  - {flag}: {error['msg']}"
            if finding not in findings:
                findings.append(finding)
        raise VerifyError(
            "invalid flags-mode artifact declaration — use the same "
            "field grammars as a verification spec:\n" + "\n".join(findings)
        ) from e


def run_flags_verify(
    *,
    file: Path,
    manifest_path: Path,
    id: str | None,
    type: str | None,
    fmt: str | None,
    schema_version: str | None,
    producer_name: str | None,
    producer_version: str | None,
    run_id: str | None,
    criteria_pairs: Sequence[str],
    on_failure: Literal["fail", "write"],
    module_id: str | None = None,
) -> VerifyOutcome:
    """Flags mode: verify one artifact, place its declaration, write.

    One invocation, one artifact: the FILE positional's bytes are
    verified under the declared identity, the declaration lands in
    the manifest — created, appended, or updated in place — and the
    manifest is written once, atomically, after the placement.

    The identity check fires first, before the manifest is touched:
    a spec file declares id, type, format, and schema_version per
    artifact, but flags mode has no spec, so the four flags are the
    declaration's identity — and their absence is the invocation's
    mistake, taught before the create path's producer requirement
    could claim it.

    A verification failure is the toggle's business: under ``fail``
    it aborts the run with the teaching and nothing is written;
    under ``write`` it is recorded — the failed declaration rides
    the manifest, the teaching rides stderr as a warning, and the
    exit is 0.  Every other failure — an artifact outside the
    manifest's tree, an unavailable verifier, a manifest conflict —
    aborts regardless of the toggle: those are the invocation's or
    the environment's facts, not the artifact's.

    Supplied identity fields validate through the spec artifact model
    before verifier lookup or artifact reads. Recordable path geometry
    is checked before loading or initializing the manifest.
    """
    if id is None or type is None or fmt is None or schema_version is None:
        raise VerifyError(
            "flags mode requires the artifact's identity — pass --id, "
            "--type, --format, and --schema-version; a spec file declares "
            "these per artifact, but flags mode has no spec"
        )
    module_id = _validate_module_id(module_id)
    artifact = _validate_flags_artifact(
        file=file,
        id=id,
        type=type,
        fmt=fmt,
        schema_version=schema_version,
        module_id=module_id,
    )
    _validate_producer_claims(producer_name, producer_version, run_id)
    id = artifact.id
    type = artifact.type
    schema_version = artifact.schema_version
    fmt_value = artifact.format
    criteria = parse_criteria(criteria_pairs)
    verifiers = _verifier_index()
    _require_verifier(verifiers, _format_key(fmt_value))
    _manifest_relative_path(file, manifest_path)
    manifest, created = load_or_init_manifest(
        manifest_path,
        producer_name=producer_name,
        producer_version=producer_version,
        run_id=run_id,
    )
    check_producer_agreement(manifest, producer_name, producer_version, run_id)
    check_artifact_agreement(
        manifest,
        id=artifact.id,
        type=artifact.type,
        module_id=module_id,
    )
    run_clause = (
        f", run {manifest.producer.run_id}"
        if manifest.producer.run_id is not None
        else ""
    )
    created_prefix = (
        f"created {manifest_path} (producer {manifest.producer.name} "
        f"{manifest.producer.version}{run_clause})"
    )
    try:
        record, sha256 = verify_artifact_file(verifiers, file, fmt_value, criteria)
    except VerificationError as e:
        if on_failure == "fail":
            raise
        declaration = build_failed_declaration(
            id=id,
            type=type,
            fmt=fmt_value,
            schema_version=schema_version,
            file=file,
            manifest=manifest_path,
            message=str(e),
            module_id=module_id,
        )
        manifest, _ = apply_artifact_declaration(manifest, declaration)
        write_manifest_atomically(manifest, manifest_path)
        if created:
            out = f"{created_prefix} — recorded artifact {id} as failed\n"
        else:
            out = f"recorded artifact {id} as failed in {manifest_path}\n"
        return VerifyOutcome(
            exit_code=0,
            out=out,
            warnings=(f"artifact {id} recorded as failed: {e}",),
        )
    declaration = build_verified_declaration(
        id=id,
        type=type,
        fmt=fmt_value,
        schema_version=schema_version,
        file=file,
        manifest=manifest_path,
        record=record,
        sha256=sha256,
        module_id=module_id,
    )
    manifest, placement = apply_artifact_declaration(manifest, declaration)
    write_manifest_atomically(manifest, manifest_path)
    if created:
        out = f"{created_prefix} — verified and appended artifact {id}\n"
    elif placement == "appended":
        out = f"verified {file} — appended artifact {id} to {manifest_path}\n"
    else:
        out = f"verified {file} — updated artifact {id} in {manifest_path}\n"
    return VerifyOutcome(exit_code=0, out=out)


def run_spec_verify(
    *,
    spec_path: Path,
    manifest_path: Path,
    on_failure: Literal["fail", "write"],
    producer_name: str | None = None,
    producer_version: str | None = None,
    run_id: str | None = None,
    module_id: str | None = None,
    on_retained: OnRetained | None = None,
) -> VerifyOutcome:
    """Spec mode: verify every artifact the spec declares, place,
    write once.

    CLI and spec producer claims merge field by field; duplicate claims
    must agree. Creating requires a resolved name and version. Updating
    may omit either claim, retaining the resident producer; supplied
    claims must match it. The invocation's run ID initializes a create
    or must match the recorded run.

    Module attribution belongs to each artifact: a CLI module claim
    supplies omitted values and must agree with explicit spec values.
    Each file resolves against the spec directory, and the manifest is
    written once, atomically, after placement succeeds.

    Under ``fail``, every artifact is attempted even after a
    failure, and the failures are raised together — one line each,
    the loader's collect-and-list law — with nothing written: the
    manifest file stays byte-identical.  Under ``write``, a failure
    is recorded — the failed declaration placed, the teaching
    carried to stderr as a warning, the exit 0.  Availability and
    geometry abort in both modes: a missing verifier or an artifact
    outside the manifest's tree is not the artifact's fact, and the
    toggle does not reach it.

    All concrete artifact paths undergo geometry preflight before
    loading or initializing the manifest and before verifying any
    artifact. A late out-of-tree path cannot trigger earlier artifact
    reads, even under ``--on-failure fail``.
    """
    module_id = _validate_module_id(module_id)
    _validate_producer_claims(producer_name, producer_version, run_id)
    spec = load_verify_spec(spec_path)
    producer_name = _resolve_spec_producer_claim(
        flag="--producer-name",
        declared=producer_name,
        specified=spec.producer.name,
    )
    producer_version = _resolve_spec_producer_claim(
        flag="--producer-version",
        declared=producer_version,
        specified=spec.producer.version,
    )
    module_ids = tuple(
        _resolve_spec_module_id(
            artifact_id=block.id,
            declared=module_id,
            specified=block.module_id,
        )
        for block in spec.artifacts
    )
    verifiers = _verifier_index()
    for block in spec.artifacts:
        _require_verifier(verifiers, _format_key(block.format))
    files = tuple(spec_path.parent / block.file for block in spec.artifacts)
    for file in files:
        _manifest_relative_path(file, manifest_path)
    manifest, created = load_or_init_manifest(
        manifest_path,
        producer_name=producer_name,
        producer_version=producer_version,
        run_id=run_id,
    )
    check_producer_agreement(
        manifest,
        producer_name,
        producer_version,
        run_id,
    )
    policy: OnRetained = "keep" if on_retained is None else on_retained

    dimensions = reconcile_dimensions(manifest.dimensions, spec.dimensions)

    for block, resolved_module_id in zip(spec.artifacts, module_ids, strict=True):
        check_artifact_agreement(
            manifest,
            id=block.id,
            type=block.type,
            module_id=resolved_module_id,
        )

    retention_warnings = check_retained(
        manifest,
        artifact_ids={block.id for block in spec.artifacts},
        dimensions=spec.dimensions,
        policy=policy,
    )
    manifest = manifest.model_copy(update={"dimensions": dimensions})
    successes = 0
    appended = 0
    updated = 0
    warnings: list[str] = []
    failures: list[tuple[str, str]] = []
    for block, resolved_module_id, file in zip(
        spec.artifacts, module_ids, files, strict=True
    ):
        try:
            record, sha256 = verify_artifact_file(
                verifiers, file, block.format, block.criteria
            )
        except VerificationError as e:
            if on_failure == "fail":
                failures.append((block.id, str(e)))
                continue
            declaration = build_failed_declaration(
                id=block.id,
                type=block.type,
                fmt=block.format,
                schema_version=block.schema_version,
                file=file,
                manifest=manifest_path,
                message=str(e),
                module_id=resolved_module_id,
            )
            manifest, _ = apply_artifact_declaration(manifest, declaration)
            warnings.append(f"artifact {block.id} recorded as failed: {e}")
            continue
        declaration = build_verified_declaration(
            id=block.id,
            type=block.type,
            fmt=block.format,
            schema_version=block.schema_version,
            file=file,
            manifest=manifest_path,
            record=record,
            sha256=sha256,
            module_id=resolved_module_id,
        )
        manifest, placement = apply_artifact_declaration(manifest, declaration)
        if placement == "appended":
            appended += 1
        else:
            updated += 1
        successes += 1
    if failures:
        lines = "\n".join(
            f"  - artifact {artifact_id}: {message}"
            for artifact_id, message in failures
        )
        raise VerifyError(
            f"the spec verification failed for {len(failures)} of "
            f"{len(spec.artifacts)} declared artifacts, and nothing was "
            f"written to {manifest_path}:\n{lines}"
        )
    write_manifest_atomically(manifest, manifest_path)
    word = f"{successes} artifact" if successes == 1 else f"{successes} artifacts"
    core = f"verified {word} — appended {appended}, updated {updated}"
    recorded = len(warnings)
    if recorded:
        out = f"{core}, {recorded} recorded as failed in {manifest_path}\n"
    elif created:
        run_clause = (
            f", run {manifest.producer.run_id}"
            if manifest.producer.run_id is not None
            else ""
        )
        out = (
            f"created {manifest_path} (producer {manifest.producer.name} "
            f"{manifest.producer.version}{run_clause}) — {core}\n"
        )
    else:
        out = f"{core} in {manifest_path}\n"
    return VerifyOutcome(
        exit_code=0,
        out=out,
        warnings=retention_warnings + tuple(warnings),
    )


def run_verify(
    *,
    file: Path | None,
    spec_path: Path | None,
    manifest_path: Path,
    id: str | None,
    type: str | None,
    fmt: str | None,
    schema_version: str | None,
    producer_name: str | None,
    producer_version: str | None,
    run_id: str | None,
    criteria_pairs: Sequence[str],
    on_failure: Literal["fail", "write"],
    module_id: str | None = None,
    on_retained: OnRetained | None = None,
) -> VerifyOutcome:
    """The verify command's library door: one invocation, one mode.

    FILE is flags mode — one artifact, identity from the four
    declaration flags; ``--spec`` is spec mode — every artifact the
    spec declares.  Both is a contradiction in terms; neither is no
    invocation at all.  Both are taught here, with the modes named,
    exit 1 through the handler ``main`` already owns — mode
    resolution belongs with the library's teachings, not argparse's.
    """
    if spec_path is not None:
        if file is not None:
            raise VerifyError(
                "pass either a FILE or --spec, not both — flags mode "
                "verifies the one FILE, spec mode verifies every "
                "artifact the spec declares"
            )
        artifact_flags = [
            flag
            for flag, value in (
                ("--id", id),
                ("--type", type),
                ("--format", fmt),
                ("--schema-version", schema_version),
            )
            if value is not None
        ]

        if criteria_pairs:
            artifact_flags.append("--criteria")
        if artifact_flags:
            raise VerifyError(
                f"spec mode does not accept {', '.join(artifact_flags)} — "
                "declare artifact identity and criteria in the spec; "
                "CLI artifact flags belong to flags mode"
            )
        return run_spec_verify(
            spec_path=spec_path,
            manifest_path=manifest_path,
            on_failure=on_failure,
            producer_name=producer_name,
            producer_version=producer_version,
            run_id=run_id,
            module_id=module_id,
            on_retained=on_retained,
        )
    if file is None:
        raise VerifyError(
            "pass a FILE (flags mode verifies one artifact) or --spec "
            "(spec mode verifies every artifact the spec declares) — "
            "one mode per invocation"
        )
    if on_retained is not None:
        raise VerifyError(
            "--on-retained belongs to spec mode — flags mode updates "
            "one artifact and necessarily leaves other declarations "
            "untouched; omit --on-retained, or pass --spec"
        )
    return run_flags_verify(
        file=file,
        manifest_path=manifest_path,
        id=id,
        type=type,
        fmt=fmt,
        schema_version=schema_version,
        producer_name=producer_name,
        producer_version=producer_version,
        run_id=run_id,
        criteria_pairs=criteria_pairs,
        on_failure=on_failure,
        module_id=module_id,
    )
