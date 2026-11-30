"""Resident catalog reconciliation and spec-only retention policy.

Omission is not deletion. Conflicting identity bindings abort before
retention coverage is considered or artifact verification begins.
"""

from collections.abc import Collection
from typing import Literal

from ..errors import ManifestError, VerifyError
from ..manifest import DimensionCatalog, DimensionValue, ReportManifest

type OnRetained = Literal["keep", "notice", "fail"]


def reconcile_dimensions(
    resident: DimensionCatalog,
    incoming: DimensionCatalog,
) -> DimensionCatalog:
    """Return the ordered union, refusing value/token reassignment."""
    axes: dict[str, tuple[DimensionValue, ...]] = dict(resident.items())
    problems: list[str] = []

    for dimension, entries in incoming.items():
        previous = resident.get(dimension, ())
        by_value = {entry.value: entry.token for entry in previous}
        by_token = {entry.token: entry.value for entry in previous}

        for entry in entries:
            previous_token = by_value.get(entry.value)
            previous_value = by_token.get(entry.token)

            if previous_token is not None and previous_token != entry.token:
                problems.append(
                    f"dimension {dimension!r}, value {entry.value!r}: "
                    f"resident token {previous_token!r}, incoming token "
                    f"{entry.token!r}"
                )
            if previous_value is not None and previous_value != entry.value:
                problems.append(
                    f"dimension {dimension!r}, token {entry.token!r}: "
                    f"resident value {previous_value!r}, incoming value "
                    f"{entry.value!r}"
                )

        existing = set(previous)
        axes[dimension] = previous + tuple(
            entry for entry in entries if entry not in existing
        )

    if problems:
        raise ManifestError(
            "conflicting resident/incoming dimension declarations — "
            "a run cannot reassign dimension identity:\n"
            + "\n".join(f"  - {problem}" for problem in problems)
            + "\nUse consistent values and sanitize settings, or create "
            "a fresh manifest for a different run."
        )

    return DimensionCatalog(axes)


def check_retained(
    manifest: ReportManifest,
    *,
    artifact_ids: Collection[str],
    dimensions: DimensionCatalog,
    policy: OnRetained,
) -> tuple[str, ...]:
    """Enforce retention policy against the original resident manifest.

    Call only after mapping and artifact identity conflicts are checked.
    """
    retained_artifacts = [
        artifact.id
        for artifact in manifest.artifacts
        if artifact.id not in artifact_ids
    ]
    retained_entries = [
        (dimension, entry)
        for dimension, axis in manifest.dimensions.items()
        for entry in axis
        if entry not in dimensions.get(dimension, ())
    ]

    if not retained_artifacts and not retained_entries:
        return ()
    if policy == "keep":
        return ()

    details: list[str] = []
    if retained_artifacts:
        details.append(
            "  - artifact declarations: "
            + ", ".join(repr(id) for id in retained_artifacts)
        )
    details.extend(
        f"  - dimension {dimension!r}: value {entry.value!r}, token {entry.token!r}"
        for dimension, entry in retained_entries
    )
    message = (
        f"Retained {len(retained_artifacts)} artifact declarations and "
        f"{len(retained_entries)} dimension entries not present in this spec.\n"
        + "\n".join(details)
        + "\nVerification updates accumulate within one run; omission is "
        "not deletion. Create a fresh manifest if this spec is intended "
        "to replace the full run declaration."
    )
    if policy == "fail":
        raise VerifyError(
            "--on-retained fail refuses this update before artifact "
            "verification; nothing was written.\n" + message
        )
    return (message,)
