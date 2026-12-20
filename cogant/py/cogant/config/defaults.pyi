from .pipeline import PipelineConfig
from .presets import PRESETS as PRESETS
from .presets import get_preset as get_preset
from .schema import CogantConfig, ExportConfig, LanguageConfig, ProjectConfig, ValidationConfig

DEFAULT_COGANT_CONFIG: CogantConfig
DEFAULT_PYTHON_CONFIG: LanguageConfig
DEFAULT_JAVASCRIPT_CONFIG: LanguageConfig
DEFAULT_JAVA_CONFIG: LanguageConfig
DEFAULT_LANGUAGE_CONFIGS: dict[str, LanguageConfig]
DEFAULT_STAGES: list[str]
DEFAULT_PIPELINE_CONFIG: PipelineConfig
MINIMAL_PIPELINE_CONFIG: PipelineConfig
COMPREHENSIVE_PIPELINE_CONFIG: PipelineConfig
DEFAULT_EXPORT_CONFIG: ExportConfig
MINIMAL_EXPORT_CONFIG: ExportConfig
GNN_EXPORT_CONFIG: ExportConfig
DEFAULT_VALIDATION_CONFIG: ValidationConfig
STRICT_VALIDATION_CONFIG: ValidationConfig
LENIENT_VALIDATION_CONFIG: ValidationConfig
DEFAULT_PROJECT_CONFIG: ProjectConfig
