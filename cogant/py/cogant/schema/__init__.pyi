from cogant.schema.detector import detect_version as detect_version
from cogant.schema.versions import COGANT_SCHEMA_ID as COGANT_SCHEMA_ID
from cogant.schema.versions import CURRENT_GNN_VERSION as CURRENT_GNN_VERSION
from cogant.schema.versions import GNN_V2_REQUIRED_SECTIONS as GNN_V2_REQUIRED_SECTIONS
from cogant.schema.versions import UNSUPPORTED_GNN_VERSION as UNSUPPORTED_GNN_VERSION
from cogant.schema.versions import UPSTREAM_GNN_VERSION_ID as UPSTREAM_GNN_VERSION_ID

__all__ = [
    "COGANT_SCHEMA_ID",
    "CURRENT_GNN_VERSION",
    "GNN_V2_REQUIRED_SECTIONS",
    "UNSUPPORTED_GNN_VERSION",
    "UPSTREAM_GNN_VERSION_ID",
    "detect_version",
]
