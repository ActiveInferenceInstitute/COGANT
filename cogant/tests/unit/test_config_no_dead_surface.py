"""The distributed cogant.yaml must work with the same loader as translate."""

from __future__ import annotations

import json
import warnings
from pathlib import Path

import yaml
from typer.testing import CliRunner

from cogant.cli.main import app
from cogant.config import ConfigLoader, ReservedConfigWarning

PACKAGE = Path(__file__).resolve().parents[2]
EXAMPLE = PACKAGE / "cogant.yaml"


def test_example_contains_only_reviewed_translation_options() -> None:
    data = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    assert set(data) == {"schema_version", "pipeline"}
    assert set(data["pipeline"]) == {
        "output_dir",
        "layout_output",
        "skip_dynamic",
        "render_visualizations",
        "upstream_gnn_pipeline",
    }
    with warnings.catch_warnings():
        warnings.simplefilter("error", ReservedConfigWarning)
        config = ConfigLoader.load_project_config(EXAMPLE, environment={})
    assert config.schema_version == data["schema_version"]
    for field, value in data["pipeline"].items():
        assert getattr(config.pipeline, field) == value


def test_gnn_preset_translates_with_shipped_yaml(tmp_path: Path) -> None:
    out = tmp_path / "calculator"
    result = CliRunner().invoke(
        app,
        [
            "translate",
            str(PACKAGE / "examples/control_positive/calculator"),
            "-c",
            str(EXAMPLE),
            "--preset",
            "gnn-focused",
            "-o",
            str(out),
        ],
        env={"COGANT_PIPELINE__RENDER_VISUALIZATIONS": "false"},
    )
    assert result.exit_code == 0, result.output
    bundle = json.loads((out / "bundle.json").read_text(encoding="utf-8"))
    assert "process" in bundle["stage_results"]
    assert (out / "gnn_package").is_dir()
