"""Report states expansion using recorded value/token bindings.

Verification retains its separate bare-placeholder language.
Only opening braces introduce placeholders; lone closing braces
remain literal. Replacement text is not scanned again in this round.
"""

import re
from collections.abc import Sequence
from pathlib import Path

from .artifact_store import JsonValue
from .errors import SpecError
from .manifest import DimensionValue
from .text import DIMENSION_NAME_RE

_PLACEHOLDER = re.compile(
    r"\{(" + DIMENSION_NAME_RE.pattern + r")(?:\.([a-z_][a-z0-9_-]*))?\}"
)


def validate_template_scope(
    text: str,
    *,
    path: Path,
    scope: Sequence[str],
) -> None:
    """Validate an original template without substituting any binding.

    Uses the expansion engine's grammar and teaching errors. Every
    placeholder must name an available dimension. Replacement text is
    never inspected because this function performs no substitution.
    """
    expand_template(
        text,
        dimension="",
        binding=DimensionValue(value="unused", token="unused"),
        path=path,
        scope=scope,
    )


def expand_template(
    text: str,
    *,
    dimension: str,
    binding: DimensionValue,
    path: Path,
    scope: Sequence[str],
) -> str:
    """Expand this dimension; preserve other in-scope placeholders."""
    out: list[str] = []
    cursor = 0

    while (start := text.find("{", cursor)) != -1:
        match = _PLACEHOLDER.match(text, start)
        if match is None:
            raise SpecError(
                f"{path}: the template {text!r} carries a malformed "
                "states placeholder — use '{sample}', "
                "'{sample.token}', or '{sample.value}' with the "
                "owning states dimension's name"
            )

        name, selector = match.groups()
        if selector not in {None, "token", "value"}:
            raise SpecError(
                f"{path}: the template {text!r} carries unknown "
                f"states selector {selector!r} in {match.group(0)!r} "
                "— use '.token' for the recorded address token or "
                "'.value' for the original source value"
            )

        out.append(text[cursor:start])
        if name == dimension:
            out.append(binding.value if selector == "value" else binding.token)
        elif name in scope:
            out.append(match.group(0))
        else:
            raise SpecError(
                f"{path}: the template {text!r} names the placeholder "
                f"{match.group(0)}, but no states dimension {name!r} "
                "is in scope — correct the name or add its owning "
                "states node"
            )
        cursor = match.end()

    out.append(text[cursor:])
    return "".join(out)


def substitute_binding(
    value: JsonValue,
    *,
    dimension: str,
    binding: DimensionValue,
    path: Path,
    scope: Sequence[str],
) -> JsonValue:
    """Expand JSON strings and mapping keys, rejecting key collisions."""
    if isinstance(value, str):
        return expand_template(
            value,
            dimension=dimension,
            binding=binding,
            path=path,
            scope=scope,
        )
    if isinstance(value, list):
        return [
            substitute_binding(
                item,
                dimension=dimension,
                binding=binding,
                path=path,
                scope=scope,
            )
            for item in value
        ]
    if isinstance(value, dict):
        # Verification imports layout-loader helpers during package
        # initialization. Defer this dependency until JSON expansion,
        # after layout_loader has finished importing.
        from .verification.expansion import claim_expanded_key

        expanded: dict[str, JsonValue] = {}
        originals: dict[str, str] = {}
        for key, item in value.items():
            expanded_key = expand_template(
                key,
                dimension=dimension,
                binding=binding,
                path=path,
                scope=scope,
            )
            claim_expanded_key(
                originals,
                key=key,
                expanded=expanded_key,
                dimension=dimension,
                raw=binding.value,
                path=path,
            )
            expanded[expanded_key] = substitute_binding(
                item,
                dimension=dimension,
                binding=binding,
                path=path,
                scope=scope,
            )
        return expanded
    return value
