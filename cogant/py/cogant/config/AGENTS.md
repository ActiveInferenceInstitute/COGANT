# Agents — py/cogant/config

## Owner

Infra Lead

## Responsibilities

Provide configuration schemas, loaders, and defaults for the entire COGANT system. Validate canonical sectioned YAML, JSON, and mapping inputs against ProjectConfig with schema version 1.0. Environment configuration uses COGANT_SECTION__FIELD; subsystem runtime toggles remain separate.

## Extending

Add fields to the owning typed model and its stub. Keep presets in the single presets.py registry. Test valid input, rejected input, and defaults < preset < file < environment < CLI precedence whenever changing loader behavior.

## Coordination

Configuration feeds subsystems via typed exports from __init__.py. Access sections as attributes; use model_dump for serialization. Every external layer must pass model validation before execution.

## Files

schema.py: Pydantic v2 BaseModel definitions for all configuration types (CogantConfig, PipelineConfig, ExportConfig, ValidationConfig, LanguageConfig, PipelineStage) and enums (LogLevel, ExportFormat, ValidationLevel). All fields have Field descriptions and validation constraints (ge, gt, default_factory).

- `defaults.py` exports typed defaults and forwards the shared preset registry.
- `presets.py` owns `PRESETS`, `get_preset` and `list_presets`. Use the getter to obtain a private copy of a validated project.
- `loaders.py` validates the layers in `ConfigLoader.load_project_config`. Invalid input raises `ConfigLoadError`.
- `__init__.py` exposes the public configuration API.
