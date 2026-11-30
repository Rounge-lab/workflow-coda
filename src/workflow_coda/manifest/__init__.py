"""Manifest data models for the workflow-coda report framework.

The manifest is the stable interface between an artifact producer (e.g.
workflow manager) and the report framework. Import models from this package
directly. The submodule layout is an implementation detail and may change
without notice.
"""

from .artifact import ArtifactDeclaration, ArtifactFormat, ArtifactStatus
from .dimensions import (
    DimensionAxis,
    DimensionCatalog,
    DimensionName,
    DimensionValue,
)
from .envelope import (
    MANIFEST_SCHEMA_VERSION,
    ManifestSchemaVersion,
    ProducerMetadata,
    ReportManifest,
)
from .loader import load_manifest
from .types import (
    ArtifactId,
    ArtifactSchemaVersion,
    ArtifactType,
    JsonValue,
    ManifestRelativePath,
    NamespacedArtifactFormat,
    NonEmptyStr,
    Sha256Hex,
)

__all__ = [
    "ArtifactDeclaration",
    "ArtifactFormat",
    "ArtifactId",
    "ArtifactSchemaVersion",
    "ArtifactStatus",
    "ArtifactType",
    "DimensionAxis",
    "DimensionCatalog",
    "DimensionName",
    "DimensionValue",
    "JsonValue",
    "MANIFEST_SCHEMA_VERSION",
    "ManifestRelativePath",
    "ManifestSchemaVersion",
    "NamespacedArtifactFormat",
    "NonEmptyStr",
    "ProducerMetadata",
    "ReportManifest",
    "Sha256Hex",
    "load_manifest",
]
