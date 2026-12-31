from typing import Any, ClassVar, Literal

from _typeshed import Incomplete
from pydantic import BaseModel

class AnalyzeRequest(BaseModel):
    model_config: ClassVar[Incomplete]
    repo_path: str
    stages: list[str] | None = ...
    skip_dynamic: bool = ...

class AnalyzeResponse(BaseModel):
    nodes: int
    edges: int
    mappings: int
    roles: dict[str, int] = ...
    errors: list[str] = ...
    pipeline_status: Literal["success", "partial", "skipped", "failed", "unavailable"] = ...

class ReverseRequest(BaseModel):
    model_config: ClassVar[Incomplete]
    gnn_text: str

class HealthResponse(BaseModel):
    status: str = ...
    version: str
    docs: str = ...

class ExplainResponse(BaseModel):
    model_config: ClassVar[Incomplete]
    node_name: str
    node_id: str
    node_kind: str
    assigned_role: str | None
    rules_fired: list[dict[str, Any]]
    rules_considered: list[dict[str, Any]]
    blanket_role: str
    target: str
    mapping_label: str | None
    mapping_description: str | None
    metadata: dict[str, Any]

class RoundtripRequest(BaseModel):
    model_config: ClassVar[Incomplete]
    repo_path: str
    threshold: float = ...

class RoundtripResponse(BaseModel):
    model_config: ClassVar[Incomplete]
    roundtrip_status: Literal["STRUCTURALLY_ISOMORPHIC", "ROLE_PRESERVED", "DRIFT", "FAILED"] = ...
    role_preservation_score: float = ...
    role_preserved: bool = ...
    structurally_isomorphic: bool = ...
    matrix_preserved: bool = ...
    gnn_sections_preserved: bool = ...
    generated_code_ok: bool = ...
    invariants: dict[str, Any] = ...
    original_roles: dict[str, int] = ...
    synthesized_roles: dict[str, int] = ...
    threshold: float
    errors: list[str] = ...

class GraphNode(BaseModel):
    id: str
    name: str
    kind: str
    role: str | None

class GraphEdge(BaseModel):
    id: str
    source: str
    target: str
    kind: str

class GraphResponse(BaseModel):
    nodes: list[GraphNode]
    edges: list[GraphEdge]

class ErrorResponse(BaseModel):
    model_config: ClassVar[Incomplete]
    detail: str
    error_type: str
    request_id: str | None = ...

class AnalysisRequest(BaseModel):
    model_config: ClassVar[Incomplete]
    repo_path: str
    stages: list[str] | None = ...
    skip_dynamic: bool = ...

class AnalysisResponse(BaseModel):
    model_config: ClassVar[Incomplete]
    request_id: str
    nodes: int
    edges: int
    mappings: int
    roles: dict[str, int] = ...
    errors: list[str] = ...
    pipeline_status: Literal["success", "partial", "skipped", "failed", "unavailable"] = ...
    timing: dict[str, float] = ...

class RoundtripRequestV1(BaseModel):
    model_config: ClassVar[Incomplete]
    repo_path: str
    threshold: float = ...

class RoundtripResponseV1(BaseModel):
    model_config: ClassVar[Incomplete]
    request_id: str
    roundtrip_status: Literal["STRUCTURALLY_ISOMORPHIC", "ROLE_PRESERVED", "DRIFT", "FAILED"] = ...
    role_preservation_score: float = ...
    role_preserved: bool = ...
    structurally_isomorphic: bool = ...
    matrix_preserved: bool = ...
    gnn_sections_preserved: bool = ...
    generated_code_ok: bool = ...
    invariants: dict[str, Any] = ...
    original_roles: dict[str, int] = ...
    synthesized_roles: dict[str, int] = ...
    threshold: float
    errors: list[str] = ...
    timing: dict[str, float] = ...

class RuleMetadata(BaseModel):
    model_config: ClassVar[Incomplete]
    name: str
    family: str
    description: str
    confidence_min: float
    confidence_max: float

class RulesResponse(BaseModel):
    model_config: ClassVar[Incomplete]
    rules: list[RuleMetadata]
    count: int

class VisualizeRequest(BaseModel):
    model_config: ClassVar[Incomplete]
    source_code: str
    language: Literal["python", "javascript", "typescript"]
    format: Literal["mermaid", "json", "graphml"] = ...

class VisualizeResponse(BaseModel):
    model_config: ClassVar[Incomplete]
    request_id: str
    diagram: str
    format: str

class MetricsResponse(BaseModel):
    model_config: ClassVar[Incomplete]
    requests_total: int
    active_sessions: int
    avg_latency_ms: float
