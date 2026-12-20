"""Canonical typed defaults for every COGANT entry point."""

from __future__ import annotations

from cogant.pipeline import RUNNER_STAGES

from .pipeline import PipelineConfig
from .presets import PRESETS as PRESETS
from .presets import get_preset as get_preset
from .schema import (
    CogantConfig,
    ExportConfig,
    ExportFormat,
    LanguageConfig,
    ProjectConfig,
    ValidationConfig,
    ValidationLevel,
)

DEFAULT_COGANT_CONFIG = CogantConfig()

DEFAULT_PYTHON_CONFIG = LanguageConfig(
    language="python",
    analyzer_name="python-ast",
    analyzer_config={"follow_imports": True, "analyze_type_hints": True},
)
DEFAULT_JAVASCRIPT_CONFIG = LanguageConfig(
    language="javascript",
    analyzer_name="javascript-structural",
    analyzer_config={"parse_typescript": True},
)
DEFAULT_JAVA_CONFIG = LanguageConfig(
    language="java",
    analyzer_name="java-structural",
    analyzer_config={"follow_imports": True},
)
DEFAULT_LANGUAGE_CONFIGS = {
    "python": DEFAULT_PYTHON_CONFIG,
    "javascript": DEFAULT_JAVASCRIPT_CONFIG,
    "java": DEFAULT_JAVA_CONFIG,
}

DEFAULT_STAGES = list(RUNNER_STAGES)

DEFAULT_PIPELINE_CONFIG = PipelineConfig(
    stages=DEFAULT_STAGES,
    ingest={"follow_symlinks": False},
    graph={"max_nodes": 100_000, "max_edges": 500_000},
    render_visualizations=True,
)
MINIMAL_PIPELINE_CONFIG = get_preset("minimal").pipeline
COMPREHENSIVE_PIPELINE_CONFIG = DEFAULT_PIPELINE_CONFIG.model_copy(deep=True)

DEFAULT_EXPORT_CONFIG = ExportConfig(
    primary_format=ExportFormat.JSON,
    output_dir="output",
    create_bundle=True,
    compression="gzip",
    include_provenance=True,
    include_metadata=True,
    include_statistics=True,
)
MINIMAL_EXPORT_CONFIG = get_preset("minimal").export
GNN_EXPORT_CONFIG = get_preset("gnn-focused").export

DEFAULT_VALIDATION_CONFIG = ValidationConfig(
    level=ValidationLevel.STRICT,
    validate_schema=True,
    validate_references=True,
    validate_graph_structure=True,
    min_provenance_coverage=0.8,
    min_mean_confidence=0.7,
    check_missing_mappings=True,
    check_unobservable_state=True,
    generate_report=True,
    fail_on_error=True,
    use_upstream_gnn_validator=False,
)
STRICT_VALIDATION_CONFIG = DEFAULT_VALIDATION_CONFIG.model_copy(deep=True)
LENIENT_VALIDATION_CONFIG = get_preset("minimal").validation

DEFAULT_PROJECT_CONFIG = ProjectConfig(
    cogant=DEFAULT_COGANT_CONFIG,
    pipeline=DEFAULT_PIPELINE_CONFIG,
    export=DEFAULT_EXPORT_CONFIG,
    validation=DEFAULT_VALIDATION_CONFIG,
)
