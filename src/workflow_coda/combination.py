"""Combine existing manifests without re-verifying artifact contents.

The combination driver never prints. It loads manifests through the
manifest loader, checks complete artifacts through the artifact store,
and returns a summary and warnings for the CLI to print.

Producer metadata must agree exactly. Identical declarations deduplicate
after path rebasing; conflicting ids, types, or dimension bindings fail
with their source manifests named. Declaration data otherwise rides
unchanged, including statuses and opaque verification records.

The destination must contain every retained artifact location beneath
its root. Paths remain relative, POSIX-spelled, and free of '..'.
Combination writes atomically only after all checks have succeeded.
"""

import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import ValidationError

from .artifact_store import ArtifactStore
from .errors import (
    ArtifactStoreError,
    ArtifactUnavailableError,
    ManifestError,
)
from .manifest import (
    MANIFEST_SCHEMA_VERSION,
    ArtifactDeclaration,
    ArtifactStatus,
    DimensionCatalog,
    DimensionValue,
    ReportManifest,
    load_manifest,
)
from .verification.declarations import write_manifest_atomically

type OnMissingManifest = Literal["fail", "notice", "skip"]
type OnMissingArtifact = Literal["fail", "skip"]


@dataclass(frozen=True, slots=True)
class CombineOutcome:
    """A successful combination's summary and ordered warnings."""

    exit_code: int
    out: str
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class _Source:
    """One loaded manifest and its source-root artifact store."""

    path: Path
    store: ArtifactStore


@dataclass(frozen=True, slots=True)
class _Contribution:
    """A rebased declaration and its source manifest."""

    declaration: ArtifactDeclaration
    source: Path


def _refuse(message: str) -> None:
    """Raise a semantic manifest failure with its cause attached."""
    cause = ValueError(message)
    raise ManifestError(message) from cause


def _validate_invocation(
    paths: Sequence[Path],
    destination: Path,
    on_missing: OnMissingManifest,
    on_missing_artifact: OnMissingArtifact,
) -> None:
    if not paths:
        _refuse(
            "combination requires at least one input manifest — "
            "pass the manifests produced by this pipeline run"
        )
    if on_missing not in ("fail", "notice", "skip"):
        _refuse(
            f"unknown missing-manifest policy {on_missing!r} — "
            "use 'fail', 'notice', or 'skip'"
        )
    if on_missing_artifact not in ("fail", "skip"):
        _refuse(
            f"unknown missing-artifact policy {on_missing_artifact!r} — "
            "use 'fail' or 'skip'"
        )

    for path in paths:
        aliases = path.resolve() == destination.resolve()
        if path.exists() and destination.exists():
            aliases = aliases or os.path.samefile(path, destination)
        if aliases:
            _refuse(
                f"combined manifest '{destination}' aliases input "
                f"manifest '{path}' — choose a separate output file; "
                "combination must not overwrite an input manifest"
            )


def _load_sources(
    paths: Sequence[Path],
    policy: OnMissingManifest,
    warnings: list[str],
) -> list[_Source]:
    sources: list[_Source] = []
    for path in paths:
        try:
            manifest = load_manifest(path)
        except ManifestError as error:
            if not isinstance(error.__cause__, FileNotFoundError):
                raise
            message = (
                f"input manifest '{path}' is missing — check the pipeline's "
                "stage outputs, or omit this input if its stage was skipped"
            )
            if policy == "fail":
                raise ManifestError(
                    message + "; use --on-missing notice or skip to omit it"
                ) from error
            if policy == "notice":
                warnings.append(message + "; omitted from combination")
            continue

        sources.append(
            _Source(
                path=path,
                store=ArtifactStore(manifest, path.resolve().parent),
            )
        )

    if not sources:
        _refuse(
            "combination loaded no input manifests — all supplied inputs "
            "were missing; supply at least one existing manifest from "
            "this pipeline run"
        )
    return sources


def _check_producers(sources: Sequence[_Source]) -> None:
    first = sources[0]
    expected = first.store.manifest.producer
    problems: list[str] = []
    for source in sources[1:]:
        actual = source.store.manifest.producer
        for field in ("name", "version", "run_id"):
            recorded = getattr(expected, field)
            incoming = getattr(actual, field)
            if recorded != incoming:
                problems.append(
                    f"producer {field}: '{first.path}' declares "
                    f"{recorded!r}, but '{source.path}' declares {incoming!r}"
                )

    if problems:
        _refuse(
            "input manifests do not describe the same producer and run:\n"
            + "\n".join(f"  - {problem}" for problem in sorted(problems))
            + "\nCombine only manifests with identical producer name, "
            "version, and run_id; generate separate manifests for "
            "different runs."
        )


def _rebase(
    declaration: ArtifactDeclaration,
    source: _Source,
    destination_root: Path,
) -> ArtifactDeclaration:
    location = (source.store.root / declaration.path).resolve()
    if not location.is_relative_to(source.store.root):
        _refuse(
            f"artifact {declaration.id!r} in '{source.path}' resolves "
            f"outside its source manifest root: '{location}' — "
            "replace the escaping symbolic link with a location inside "
            "the source bundle"
        )
    try:
        relative = location.relative_to(destination_root).as_posix()
    except ValueError as error:
        raise ManifestError(
            f"artifact {declaration.id!r} in '{source.path}' resolves to "
            f"'{location}', outside combined manifest root "
            f"'{destination_root}' — write the combined manifest at a "
            "common ancestor of the stage outputs; artifact paths "
            "cannot contain '..'"
        ) from error

    try:
        return ArtifactDeclaration.model_validate(
            {**declaration.model_dump(), "path": relative}
        )
    except ValidationError as error:
        raise ManifestError(
            f"artifact {declaration.id!r} in '{source.path}' cannot be "
            f"recorded with rebased path {relative!r}: {error} — "
            "choose an output root beneath which the artifact has "
            "a valid relative file path"
        ) from error


def _contributions(
    sources: Sequence[_Source],
    destination_root: Path,
) -> list[_Contribution]:
    return [
        _Contribution(
            declaration=_rebase(declaration, source, destination_root),
            source=source.path,
        )
        for source in sources
        for declaration in source.store.manifest.artifacts
    ]


def _merge_artifacts(
    contributions: Sequence[_Contribution],
) -> tuple[ArtifactDeclaration, ...]:
    problems: list[str] = []
    for field in ("id", "type"):
        groups: dict[str, list[_Contribution]] = {}
        for contribution in contributions:
            key = getattr(contribution.declaration, field)
            groups.setdefault(key, []).append(contribution)
        for key, group in sorted(groups.items()):
            first = group[0].declaration
            if any(item.declaration != first for item in group[1:]):
                locations = ", ".join(
                    f"'{item.source}' (artifact {item.declaration.id!r})"
                    for item in group
                )
                problems.append(
                    f"conflicting artifact {field} {key!r} x{len(group)}: {locations}"
                )

    if problems:
        _refuse(
            f"combination found {len(problems)} artifact identity conflicts:\n"
            + "\n".join(f"  - {problem}" for problem in problems)
            + "\nRepeated ids and types must carry identical declarations "
            "after path rebasing; correct the declarations, or assign "
            "distinct ids and types to distinct artifacts."
        )

    # Declarations contain opaque dictionaries, so equality rather than
    # hashing determines deduplication. Unique ids make the index safe
    # once the merged conflict check above has succeeded.
    by_id: dict[str, ArtifactDeclaration] = {}
    for contribution in contributions:
        declaration = contribution.declaration
        by_id.setdefault(declaration.id, declaration)
    return tuple(by_id.values())


def _merge_dimensions(sources: Sequence[_Source]) -> DimensionCatalog:
    axes: dict[str, list[DimensionValue]] = {}
    values: dict[str, dict[str, tuple[str, Path]]] = {}
    tokens: dict[str, dict[str, tuple[str, Path]]] = {}
    problems: list[str] = []

    for source in sources:
        for dimension, entries in source.store.manifest.dimensions.items():
            axis = axes.setdefault(dimension, [])
            value_claims = values.setdefault(dimension, {})
            token_claims = tokens.setdefault(dimension, {})
            for entry in entries:
                previous_token = value_claims.get(entry.value)
                previous_value = token_claims.get(entry.token)
                if previous_token is not None and previous_token[0] != entry.token:
                    problems.append(
                        f"dimension {dimension!r}, value {entry.value!r}: "
                        f"token {previous_token[0]!r} in "
                        f"'{previous_token[1]}', token {entry.token!r} "
                        f"in '{source.path}'"
                    )
                if previous_value is not None and previous_value[0] != entry.value:
                    problems.append(
                        f"dimension {dimension!r}, token {entry.token!r}: "
                        f"value {previous_value[0]!r} in "
                        f"'{previous_value[1]}', value {entry.value!r} "
                        f"in '{source.path}'"
                    )
                if previous_token is None:
                    axis.append(entry)
                    value_claims[entry.value] = (entry.token, source.path)
                token_claims.setdefault(entry.token, (entry.value, source.path))

    if problems:
        _refuse(
            f"combination found {len(problems)} dimension binding conflicts:\n"
            + "\n".join(f"  - {problem}" for problem in sorted(problems))
            + "\nUse consistent values and replacement tokens across "
            "stage manifests; each value must have one token, and each "
            "token must identify one value within its dimension."
        )
    return DimensionCatalog(
        {dimension: tuple(axis) for dimension, axis in axes.items()}
    )


def _check_artifact(
    store: ArtifactStore,
    declaration: ArtifactDeclaration,
    source: Path,
    policy: OnMissingArtifact,
    warnings: list[str],
) -> bool:
    if declaration.status is not ArtifactStatus.COMPLETE:
        return True
    try:
        resolved = store.require(declaration.type)
        if declaration.sha256 is not None:
            resolved.read_bytes()
    except ArtifactUnavailableError as error:
        message = (
            f"artifact {declaration.id!r} from '{source}' is missing: "
            f"{error} — restore the pipeline output or correct its "
            "declared path"
        )
        if policy == "fail":
            raise ManifestError(
                message + "; use --on-missing-artifact skip to omit it"
            ) from error
        warnings.append(message + "; omitted from combination")
        return False
    except ArtifactStoreError as error:
        raise ManifestError(
            f"artifact {declaration.id!r} from '{source}' failed "
            f"combination checks: {error} — restore the verified artifact "
            "and its declared checksum, or regenerate its stage manifest "
            "with 'workflow-coda verify'; missing policies do not "
            "suppress integrity or read failures"
        ) from error
    return True


def run_combine(
    *,
    manifest_paths: Sequence[Path],
    manifest_path: Path,
    on_missing: OnMissingManifest = "notice",
    on_missing_artifact: OnMissingArtifact = "fail",
) -> CombineOutcome:
    """Combine stage manifests, check retained artifacts, write once.

    Missing manifests may fail, warn and omit, or silently omit.
    Missing complete artifacts may fail or warn and omit. Existing
    malformed manifests and artifact integrity failures always fail.

    Non-complete declarations remain intact without file reads.
    Dimension membership remains independent of artifact availability.
    Identical artifact declarations deduplicate before artifact checks.
    An empty retained declaration list fails without writing.

    Destination OSErrors propagate for the CLI's destination handler.
    Other raw filesystem failures are wrapped with their cause attached.
    """
    warnings: list[str] = []
    try:
        _validate_invocation(
            manifest_paths, manifest_path, on_missing, on_missing_artifact
        )
        destination_root = manifest_path.parent.resolve()
        sources = _load_sources(manifest_paths, on_missing, warnings)
        _check_producers(sources)
        contributions = _contributions(sources, destination_root)
        artifacts = _merge_artifacts(contributions)
        dimensions = _merge_dimensions(sources)

        manifest = ReportManifest(
            schema_version=MANIFEST_SCHEMA_VERSION,
            producer=sources[0].store.manifest.producer,
            artifacts=artifacts,
            dimensions=dimensions,
        )
        origins: dict[str, Path] = {}
        for contribution in contributions:
            origins.setdefault(contribution.declaration.id, contribution.source)
        store = ArtifactStore(manifest, destination_root)
        retained = tuple(
            declaration
            for declaration in artifacts
            if _check_artifact(
                store,
                declaration,
                origins[declaration.id],
                on_missing_artifact,
                warnings,
            )
        )
        if not retained:
            _refuse(
                f"combination would write an empty manifest to "
                f"'{manifest_path}' — no artifact declarations remain; "
                "supply manifests declaring artifacts, or restore "
                "the missing outputs"
            )
        manifest = ReportManifest(
            schema_version=manifest.schema_version,
            producer=manifest.producer,
            artifacts=retained,
            dimensions=manifest.dimensions,
        )
    except OSError as error:
        raise ManifestError(
            f"could not prepare combined manifest '{manifest_path}': "
            f"{error} — check input paths, symbolic links, and filesystem "
            "permissions before combining again"
        ) from error

    write_manifest_atomically(manifest, manifest_path)
    duplicates = len(contributions) - len(artifacts)
    skipped = len(artifacts) - len(retained)
    return CombineOutcome(
        exit_code=0,
        out=(
            f"combined {len(sources)} manifests into {manifest_path} "
            f"— retained {len(retained)} artifacts, deduplicated "
            f"{duplicates}, skipped {skipped} missing artifacts\n"
        ),
        warnings=tuple(warnings),
    )
