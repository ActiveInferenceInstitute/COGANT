"""Current GNN schema detection and section declarations."""

from cogant.schema.detector import detect_version
from cogant.schema.versions import (
    COGANT_SCHEMA_ID,
    CURRENT_GNN_VERSION,
    GNN_V2_REQUIRED_SECTIONS,
    UNSUPPORTED_GNN_VERSION,
    UPSTREAM_GNN_VERSION_ID,
)

__all__ = [
    "COGANT_SCHEMA_ID",
    "CURRENT_GNN_VERSION",
    "GNN_V2_REQUIRED_SECTIONS",
    "UNSUPPORTED_GNN_VERSION",
    "UPSTREAM_GNN_VERSION_ID",
    "detect_version",
]
