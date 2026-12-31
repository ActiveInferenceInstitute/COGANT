"""Verify the information consumers receive from real compiled and packaged models."""

import json
from dataclasses import asdict
from importlib import metadata
from pathlib import Path

import pytest

import cogant
from cogant.api.bundle import ArtifactKey
from cogant.api.pipeline import PipelineConfig, PipelineRunner
from cogant.cli.diff import _scoring_state_space, diff_command, load_bundle
from cogant.gnn.formatter import GNNMarkdownFormatter
from cogant.gnn.json_export import GNNJSONExporter, export_for_pymdp, export_summary
from cogant.gnn.package import GNNPackageBuilder
from cogant.graph.builder import ProgramGraphBuilder
from cogant.process.extractor import ProcessExtractor
from cogant.schemas.core import EdgeKind, NodeKind
from cogant.schemas.semantic import MappingKind, SemanticMapping
from cogant.scoring.metrics import CodebaseMetrics
from cogant.statespace.compiler import StateSpaceCompiler
from cogant.statespace.temporal import TimeRegime
from cogant.viz.png.discovery import load_process_model_from_json
from cogant.viz.png.process_gantt import _stage_bar, render_process_gantt_png

pytestmark = pytest.mark.integration


def test_diff_scores_observation_reads_in_saved_pipeline_output(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "counter.py").write_text(
        "class Counter:\n"
        "    def __init__(self):\n"
        "        self.count = 0\n"
        "    def get_count(self):\n"
        "        return self.count\n"
        "    def increment(self):\n"
        "        self.count += 1\n",
        encoding="utf-8",
    )
    config = PipelineConfig(
        stages=["ingest", "static", "normalize", "graph", "translate", "statespace", "process"],
        output_dir=str(tmp_path / "run"),
        render_visualizations=False,
        skip_dynamic=True,
    )
    bundle = PipelineRunner().run(str(repo), config)
    assert not bundle.errors
    package = tmp_path / "gnn_package"
    GNNPackageBuilder(
        bundle.get_artifact(ArtifactKey.PROGRAM_GRAPH),
        bundle.get_artifact(ArtifactKey.STATE_SPACE_MODEL),
        bundle.get_artifact(ArtifactKey.PROCESS_MODEL),
        bundle.get_artifact(ArtifactKey.SEMANTIC_MAPPINGS),
    ).build(str(package))

    loaded = load_bundle(tmp_path)
    state = loaded["state_space"]
    assert state["metadata"]["step_unit"] == "discrete"
    assert len(state["variables"]) == len(state["observations"]) == 1
    assert state["variables"][0]["node_id"] != state["observations"][0]["source_node_id"]
    normalized = _scoring_state_space(state)
    assert CodebaseMetrics(loaded["graph"], normalized, {}).observability_score() == 1.0
    assert CodebaseMetrics(loaded["graph"], state, {}).observability_score() == 1.0

    # The standalone model has id-keyed collections and an embedded program graph.
    standalone = tmp_path / "standalone"
    standalone.mkdir()
    model = (package / "model.gnn.json").read_text(encoding="utf-8")
    (standalone / "model.gnn.json").write_text(model, encoding="utf-8")
    report = diff_command(str(tmp_path), str(standalone))
    assert report.count("1/1 state variables observable.") == 2
    assert report.count("**Observability Score**: 100.00%") == 2

    exported = json.loads(model)
    assert "**Step Unit**: discrete" in (package / "model.gnn.md").read_text(encoding="utf-8")
    assert exported["time_settings"]["time_scale"] == "discrete"
    assert export_summary(exported)["dimensions"] == exported["matrices"]["dimensions"]
    assert "b_truncation" not in export_for_pymdp(exported)["metadata"]


def test_observation_links_respect_explicit_lists_and_require_direct_evidence() -> None:
    state = {
        "variables": {
            "x": {"node_id": "n1"},
            "y": {"node_id": "n2"},
            "z": {"node_id": "n3"},
            "unknown": {},
        },
        "observations": {
            "same": {"source_node_id": "n1"},
            "explicit": {"source_node_id": "n3", "observes_state_vars": []},
            "unknown": {},
        },
    }
    graph = {
        "edges": [
            {"source": "n2", "target": "n1", "kind": "observes"},
            {"source": "n2", "target": "n3", "kind": "reads"},
            {"source": "n1", "target": "n3", "kind": "writes"},
        ]
    }
    assert CodebaseMetrics({}, state, {}).observability_score() == 0.25
    assert CodebaseMetrics(graph, state, {}).observability_score() == 0.5
    state["observations"]["explicit"]["observes_state_vars"] = ["z"]
    assert CodebaseMetrics(graph, state, {}).observability_score() == 0.75


def test_coverage_and_version_agree_across_export_sections(monkeypatch: pytest.MonkeyPatch) -> None:
    builder = ProgramGraphBuilder(repo_uri="example")
    node = builder.add_node(NodeKind.FUNCTION, "f", "m.f", path="m.py")
    builder.add_node(NodeKind.FUNCTION, "g", "m.g", path="m.py")
    graph = builder.finalize()
    graph.metadata.custom_metadata["total_lines"] = 12
    mappings = {
        "first": SemanticMapping("first", MappingKind.OBSERVATION, [node.id, "missing"]),
        "second": SemanticMapping("second", MappingKind.HIDDEN_STATE, [node.id]),
    }
    model = StateSpaceCompiler(graph, "m").compile(mappings)
    process = ProcessExtractor(graph, "m").extract()
    assert GNNJSONExporter(graph, model, process, {})._compute_coverage() == 0.0

    def unavailable(name: str) -> str:
        raise metadata.PackageNotFoundError(name)

    monkeypatch.setattr(metadata, "version", unavailable)
    exported = GNNJSONExporter(graph, model, process, mappings).export()
    coverage = exported["source_coverage"]
    assert coverage["coverage_percentage"] == 50.0
    assert coverage["total_files"] == coverage["analyzed_files"] == 1
    assert coverage["total_lines"] == 12
    markdown = GNNMarkdownFormatter(graph, model, process, mappings)._format_source_coverage()
    assert "**Semantic Coverage**: 50.0% (1/2 nodes" in markdown
    assert exported["model_metadata"]["cogant_version"] == cogant.__version__
    assert exported["validation_notes"]["cogant_version"] == cogant.__version__


def test_empty_coverage_is_zero_and_does_not_estimate_source_lines() -> None:
    graph = ProgramGraphBuilder(repo_uri="empty").finalize()
    model = StateSpaceCompiler(graph, "empty").compile({})
    process = ProcessExtractor(graph, "empty").extract()
    coverage = GNNJSONExporter(graph, model, process, {})._export_source_coverage()
    assert coverage["coverage_percentage"] == 0.0
    assert coverage["analyzed_files"] == coverage["total_files"] == 0
    assert "total_lines" not in coverage
    markdown = GNNMarkdownFormatter(graph, model, process, {})._format_source_coverage()
    assert "**Semantic Coverage**: 0.0% (0/0 nodes" in markdown


def test_time_scale_is_independent_of_execution_regime() -> None:
    builder = ProgramGraphBuilder(repo_uri="example")
    counter = builder.add_node(NodeKind.VARIABLE, "counter", "m.counter", path="m.py")
    update = builder.add_node(NodeKind.FUNCTION, "update", "m.update", path="m.py")
    builder.add_edge(update.id, counter.id, EdgeKind.WRITES)
    mappings = {
        "state": SemanticMapping("state", MappingKind.HIDDEN_STATE, [counter.id]),
        "action": SemanticMapping("action", MappingKind.ACTION, [update.id]),
    }
    graph = builder.finalize()
    compiler = StateSpaceCompiler(graph, "m")
    model = compiler.compile(mappings)
    assert model.time_regime == TimeRegime.SYNCHRONOUS
    assert model.metadata["step_unit"] == "discrete"
    fresh = StateSpaceCompiler(graph, "m").compile_incremental(mappings, model)
    assert fresh.metadata["step_unit"] == "discrete"
    metrics = compiler.temporal_analyzer.get_metrics()
    assert metrics is not None
    metrics.is_discrete = False
    continuous = compiler.compile_incremental(mappings, model)
    restored = StateSpaceCompiler(graph, "m").compile_incremental(mappings, continuous)
    assert restored.metadata["step_unit"] == "continuous"
    process = ProcessExtractor(graph, "m").extract()
    for compiled, scale, scalar in (
        (model, "discrete", "int"),
        (continuous, "continuous", "float"),
    ):
        assert compiled.transitions
        assert compiled.metadata["step_unit"] == scale
        exported = GNNJSONExporter(graph, compiled, process, mappings).export()
        assert exported["time_settings"]["time_scale"] == scale
        markdown = GNNMarkdownFormatter(graph, compiled, process, mappings).format()
        header = markdown.split("## Time\n", 1)[1].split("\n## ", 1)[0]
        assert header.strip().splitlines() == [
            "Dynamic",
            scale.capitalize(),
            "Time=t",
            "ModelTimeHorizon=Unbounded",
        ]
        assert f"t[1,1,type={scalar}]" in markdown.splitlines()
        assert f"**Step Unit**: {scale}" in markdown


def test_process_sidecar_keeps_extracted_workflow_and_fractional_durations(tmp_path: Path) -> None:
    builder = ProgramGraphBuilder(repo_uri="example")
    start = builder.add_node(NodeKind.FUNCTION, "start", "start", path="first.py")
    finish = builder.add_node(NodeKind.FUNCTION, "finish", "finish", path="second.py")
    builder.add_edge(start.id, finish.id, EdgeKind.CALLS)
    builder.add_edge(start.id, finish.id, EdgeKind.WRITES)
    graph = builder.finalize()
    model = StateSpaceCompiler(graph, "flow").compile({})
    process = ProcessExtractor(graph, "flow").extract()
    assert len(process.stages) == 2 and process.connections
    first = next(stage for stage in process.stages.values() if start.id in stage.node_ids)
    first.expected_duration = 0.375
    assert first.side_effects

    GNNPackageBuilder(graph, model, process, {})._generate_process_model_json(tmp_path)
    sidecar = tmp_path / "process_model.json"
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    assert data["stages"] == [asdict(stage) for stage in process.stages.values()]
    assert data["connections"] == [asdict(conn) for conn in process.connections.values()]
    loaded = load_process_model_from_json(sidecar)
    assert loaded.process_id == process.id
    assert loaded.entry_stage_id == process.entry_stage_id
    assert loaded.connections == data["connections"]
    stage = next(record for record in loaded.stages if record["id"] == first.id)
    assert _stage_bar(stage, 0) == _stage_bar(first, 0)
    name, _, duration, _, effects = _stage_bar(stage, 0)
    assert name == first.name and duration == 0.375 and effects == len(first.side_effects)
    assert _stage_bar("legacy_stage", 1)[0] == "legacy_stage"
    assert _stage_bar({"name": "other", "start": 0, "duration": 0}, 1)[1:3] == (0, 0)

    pytest.importorskip("matplotlib")
    output = tmp_path / "process.png"
    assert render_process_gantt_png(loaded, output, dpi=60)
    assert output.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
