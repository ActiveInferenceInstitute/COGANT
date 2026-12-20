"""Executable contract tests for the canonical project configuration."""

from __future__ import annotations

import pytest

from cogant.config import ProjectConfig
from cogant.config import defaults as defaults_module
from cogant.config import presets as presets_module
from cogant.config.loaders import ConfigLoader, ConfigLoadError
from cogant.config.pipeline import PipelineConfig


def test_default_pipeline_config_is_typed_and_has_all_stages() -> None:
    config = ConfigLoader.build_pipeline_config()
    assert isinstance(config, PipelineConfig)
    assert config.stages == [
        "ingest",
        "static",
        "normalize",
        "graph",
        "dynamic",
        "translate",
        "statespace",
        "process",
        "export",
        "validate",
    ]


@pytest.mark.parametrize("preset", sorted(presets_module.PRESETS))
def test_each_preset_is_a_complete_project_model(preset: str) -> None:
    config = ConfigLoader.load_preset(preset)
    assert isinstance(config, ProjectConfig)
    assert isinstance(config.pipeline, PipelineConfig)
    assert config.model_dump()["pipeline"]["stages"]


def test_defaults_and_preset_registries_are_the_same_registry() -> None:
    assert defaults_module.PRESETS is presets_module.PRESETS
    assert set(defaults_module.PRESETS) == {
        "default",
        "minimal",
        "standard",
        "comprehensive",
        "gnn-focused",
        "security",
    }


def test_file_environment_and_cli_precedence(tmp_path, monkeypatch) -> None:
    path = tmp_path / "project.yaml"
    path.write_text(
        "pipeline:\n  output_dir: file-output\n  min_confidence: 0.4\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("COGANT_PIPELINE__OUTPUT_DIR", "environment-output")
    config = ConfigLoader.load_project_config(
        path,
        preset="minimal",
        cli={"pipeline": {"output_dir": "cli-output"}},
    )
    assert config.pipeline.output_dir == "cli-output"
    assert config.pipeline.min_confidence == 0.4


def test_component_builder_accepts_canonical_nested_overlay() -> None:
    config = ConfigLoader.build_pipeline_config(
        config_dict={"pipeline": {"stages": ["ingest", "validate"]}}
    )
    assert config.stages == ["ingest", "validate"]


def test_load_project_config_returns_one_project_model() -> None:
    config = ConfigLoader.load_project_config(preset="default")
    assert isinstance(config, ProjectConfig)
    assert config.cogant is not None
    assert config.export is not None
    assert config.validation is not None
    assert config.server is not None
    assert config.batch is not None


@pytest.mark.parametrize("version", ["0.9", "1.1", "1.bad", "1.0\n", "2.0", 1, None])
def test_unsupported_schema_version_is_rejected(version) -> None:
    with pytest.raises(ConfigLoadError, match="schema_version"):
        ConfigLoader.load_project_config(overrides={"schema_version": version}, environment={})


def test_flat_fields_are_rejected() -> None:
    with pytest.raises(ConfigLoadError, match="Extra inputs"):
        ConfigLoader.load_project_config(
            overrides={"output_dir": "old", "max_workers": 2}, environment={}
        )


def test_single_segment_environment_does_not_override_config() -> None:
    config = ConfigLoader.load_project_config(
        environment={"COGANT_OUTPUT_DIR": "ignored"},
        overrides={"pipeline": {"output_dir": "canonical"}},
    )
    assert config.pipeline.output_dir == "canonical"


def test_server_resource_controls_are_in_the_canonical_model() -> None:
    config = ConfigLoader.load_from_dict(
        {
            "server": {
                "max_concurrent_requests": 2,
                "request_timeout_seconds": 12.5,
            }
        }
    )
    assert config.server.max_concurrent_requests == 2
    assert config.server.request_timeout_seconds == 12.5


@pytest.mark.parametrize(
    "lookup", [ConfigLoader.load_preset, defaults_module.get_preset, presets_module.get_preset]
)
def test_preset_mutations_do_not_leak_between_runs(lookup) -> None:
    original = presets_module.PRESETS["minimal"].model_dump()
    run = lookup("minimal")
    run.pipeline.stages.clear()
    run.pipeline.ingest.include_extensions.append(".local")
    run.cogant.max_workers = 19
    assert lookup("minimal").model_dump() == original
    assert (
        ConfigLoader.load_project_config(preset="minimal", environment={}).model_dump() == original
    )


def test_earlier_layers_survive_only_where_later_layers_are_silent(tmp_path) -> None:
    source = tmp_path / "project.json"
    source.write_text(
        '{"cogant": {"max_workers": 5, "timeout_seconds": 21, "max_graph_nodes": 3000}}',
        encoding="utf-8",
    )
    environment = {"COGANT_COGANT__MAX_WORKERS": "6", "COGANT_COGANT__TIMEOUT_SECONDS": "33"}
    base = ConfigLoader.load_project_config(preset="minimal", environment={})
    assert base.cogant.max_workers == 2
    assert base.cogant.cache_ttl_hours == ProjectConfig().cogant.cache_ttl_hours
    config = ConfigLoader.load_project_config(source, preset="minimal", environment=environment)
    assert config.cogant.max_workers == 6
    assert config.cogant.max_graph_nodes == 3000
    assert config.cogant.max_memory_mb == base.cogant.max_memory_mb
    config = ConfigLoader.load_project_config(
        source,
        preset="minimal",
        environment=environment,
        overrides={"cogant": {"max_workers": 7, "timeout_seconds": 44}},
        cli={"cogant": {"max_workers": 8}},
    )
    assert config.cogant.max_workers == 8
    assert config.cogant.timeout_seconds == 44


@pytest.mark.parametrize(
    ("payload", "field"),
    [
        ('{"schema_version": "2.0"}', "schema_version"),
        ('{"pipeline": {"output_dir": "../outside"}}', "output_dir"),
        ('{"pipeline": {"stages": ["unknown"]}}', "stages"),
    ],
)
def test_higher_precedence_cannot_mask_an_invalid_file(tmp_path, payload, field) -> None:
    path = tmp_path / "project.json"
    path.write_text(payload, encoding="utf-8")
    with pytest.raises(ConfigLoadError, match=field) as error:
        ConfigLoader.load_project_config(
            path,
            environment={"COGANT_PIPELINE__OUTPUT_DIR": "ok"},
            cli={"schema_version": "1.0", "pipeline": {"stages": ["ingest"]}},
        )
    assert str(path) in str(error.value)


def test_invalid_environment_or_mapping_cannot_be_masked_by_cli() -> None:
    cli = {"pipeline": {"min_confidence": 0.5}}
    with pytest.raises(ConfigLoadError, match="environment.*min_confidence"):
        ConfigLoader.load_project_config(
            environment={"COGANT_PIPELINE__MIN_CONFIDENCE": "1.5"}, cli=cli
        )
    with pytest.raises(ConfigLoadError, match="overrides.*min_confidence"):
        ConfigLoader.load_project_config(
            overrides={"pipeline": {"min_confidence": -1}}, environment={}, cli=cli
        )
    with pytest.raises(ConfigLoadError, match="mapping/object"):
        ConfigLoader.load_project_config(cli=[], environment={})


def test_credentials_can_be_supplied_separately_but_are_required_on_merge(tmp_path) -> None:
    source = tmp_path / "project.json"
    source.write_text('{"server": {"host": "0.0.0.0"}}', encoding="utf-8")
    environment = {"COGANT_SERVER__AUTH_TOKEN": "fixture-token"}
    config = ConfigLoader.load_project_config(source, environment=environment)
    assert config.server.auth_token == "fixture-token"
    with pytest.raises(ConfigLoadError, match="auth_token is required"):
        ConfigLoader.load_project_config(source, environment={})
    with pytest.raises(ConfigLoadError, match="auth_token is required"):
        ConfigLoader.load_project_config(
            source, environment=environment, cli={"server": {"auth_token": None}}
        )


def test_invalid_token_value_excluded_from_validation_diagnostic() -> None:
    with pytest.raises(ConfigLoadError, match="server.auth_token") as error:
        ConfigLoader.load_project_config(environment={"COGANT_SERVER__AUTH_TOKEN": "bad\x00token"})
    assert "bad" not in str(error.value)
