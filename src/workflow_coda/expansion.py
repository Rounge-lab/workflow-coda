"""Shared infrastructure for strict template expansion.

Report states and verification use separate placeholder languages.
This module owns only language-independent expansion invariants:
expanded mapping keys must remain unique and must never silently
overwrite another entry.

It must not depend on layout loading, report building, or verification.
"""

from pathlib import Path

from .errors import SpecError


def claim_expanded_key(
    originals: dict[str, str],
    *,
    key: str,
    expanded: str,
    dimension: str,
    raw: str,
    path: Path,
) -> None:
    """Reserve one expanded mapping key; never silently overwrite."""
    if expanded in originals:
        previous = originals[expanded]
        raise SpecError(
            f"{path}: mapping keys {previous!r} and {key!r} both expand "
            f"to {expanded!r} for dimension {dimension!r} with value "
            f"{raw!r} — expanded mapping keys must be unique; "
            "rename a key or fix its template"
        )
    originals[expanded] = key
