"""Rendering must not combine stale flat and organized exports in the same run."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from cogant.cli.main import app
from cogant.viz import inspection_dashboard, png
from cogant.viz.png import discovery, orchestrator, summary


def _write_models(directory: Path, label: str) -> None:
    directory.mkdir(exist_ok=True)
    for name in ("program_graph", "state_space", "process_model", "model.gnn", "semantic_mappings"):
        (directory / f"{name}.json").write_text(
            json.dumps({"model_id": label, "process_id": label}), encoding="utf-8"
        )


@pytest.mark.parametrize("organized", [True, False])
def test_viz_uses_one_layout_through_inspection(
    tmp_path: Path, monkeypatch, organized: bool
) -> None:
    selected = tmp_path / "data" if organized else tmp_path
    _write_models(tmp_path, "flat")
    _write_models(tmp_path / "data", "organized")
    label = "organized" if organized else "flat"
    graphs: list[Path] = []
    seen = {}

    def graph(path, *args, **kwargs):
        graphs.append(path)
        return False

    def state_space(model, *args, **kwargs):
        seen["state"] = model.model_id
        return False

    def process_model(model, *args, **kwargs):
        seen["process"] = model.process_id
        return False

    def matrices(*args, matrix_source_json, **kwargs):
        seen["matrix"] = matrix_source_json
        return False

    def summary_render(run_dir, output, *, cfg, layout_output):
        seen[output.stem] = layout_output
        return False

    def inspection(run_dir, *, layout_output):
        seen["inspection"] = layout_output
        return {}

    monkeypatch.setattr(orchestrator, "render_program_graph_png", graph)
    monkeypatch.setattr(orchestrator, "render_state_space_factor_png", state_space)
    monkeypatch.setattr(orchestrator, "render_process_gantt_png", process_model)
    monkeypatch.setattr(orchestrator, "render_connections_matrix_png", matrices)
    monkeypatch.setattr(orchestrator, "render_summary_cover_png", summary_render)
    monkeypatch.setattr(orchestrator, "render_interpretability_overview_png", summary_render)
    monkeypatch.setattr(inspection_dashboard, "write_inspection_artifacts", inspection)

    flag = "--layout-output" if organized else "--no-layout-output"
    result = CliRunner().invoke(app, ["viz", str(tmp_path), flag])
    assert result.exit_code == 0, result.output
    assert set(graphs) == {selected.resolve() / "program_graph.json"}
    assert seen == {
        "state": label,
        "process": label,
        "matrix": selected.resolve() / "model.gnn.json",
        "summary_cover": organized,
        "interpretability_overview": organized,
        "inspection": organized,
    }


@pytest.mark.parametrize("organized", [True, False])
def test_missing_layout_never_falls_back_to_opposite_layout(
    tmp_path: Path, organized: bool
) -> None:
    selected = tmp_path / "data" if organized else tmp_path
    opposite = tmp_path if organized else tmp_path / "data"
    _write_models(opposite, "old")
    assert discovery.discover_state_space_json(tmp_path, layout_output=organized) is None
    assert discovery.discover_process_model_json(tmp_path, layout_output=organized) is None
    for name in ("program_graph.json", "model.gnn.json", "semantic_mappings.json"):
        assert discovery.discover_layout_json(tmp_path, name, layout_output=organized) is None
        assert summary._read_summary_input(tmp_path, name, organized) is None

    package = tmp_path / "gnn_package"
    _write_models(package, "package")
    for name in ("program_graph.json", "state_space.json", "process_model.json", "model.gnn.json"):
        actual = discovery.discover_layout_json(tmp_path, name, layout_output=organized)
        assert actual == package / name
    _write_models(selected, "current")
    assert (
        summary._read_summary_input(tmp_path, "program_graph.json", organized)["model_id"]
        == "current"
    )
    assert (
        summary._read_summary_input(tmp_path, "model.gnn.json", organized)["model_id"] == "package"
    )


def test_viz_without_layout_preserves_single_argument_call(tmp_path: Path, monkeypatch) -> None:
    calls = []

    def render(path):
        calls.append(path)
        return {}

    monkeypatch.setattr(png, "render_all_pngs", render)
    result = CliRunner().invoke(app, ["viz", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert calls == [tmp_path.resolve()]
