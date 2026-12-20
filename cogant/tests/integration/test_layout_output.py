"""Integration tests for layout_output pipeline and Session.export_all(layout=)."""

from __future__ import annotations

from pathlib import Path

from cogant.api.pipeline import PipelineConfig, PipelineRunner
from cogant.api.session import Session


def test_pipeline_layout_output_moves_exports(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "mod.py").write_text(
        "def hello():\n    return 1\n",
        encoding="utf-8",
    )

    out = tmp_path / "out"
    out.mkdir()
    previous = ("bundle.json", "inference_trace.json", "comparison.svg")
    for name in previous:
        (out / name).write_text("prior run", encoding="utf-8")
    cfg = PipelineConfig(
        output_dir=str(out),
        layout_output=True,
        skip_stages=["dynamic"],
    )
    runner = PipelineRunner()
    bundle = runner.run(str(repo), cfg)
    assert not bundle.errors
    for name in previous:
        assert (out / name).read_text(encoding="utf-8") == "prior run"
    assert not (out / "data" / "inference_trace.json").exists()
    assert not (out / "figures" / "comparison.svg").exists()
    assert (out / "data" / "program_graph.json").is_file()


def test_session_export_all_layout_moves_json(tmp_path: Path) -> None:
    repo = tmp_path / "repo2"
    repo.mkdir()
    (repo / "a.py").write_text("x = 1\n", encoding="utf-8")

    out = tmp_path / "session_out"
    session = Session.from_target(str(repo))
    session.export_all(str(out), layout=True)

    assert (out / "data" / "program_graph.json").is_file()
    assert session.export_artifacts["program_graph"] == out / "data" / "program_graph.json"
    assert session.export_artifacts["syntax_tree"] == out / "data" / "syntax_tree.json"
    image = out / "figures" / "program_graph.png"
    if image.is_file():
        assert session.export_artifacts["figures/program_graph.png"] == image
    assert all(path.exists() for path in session.export_artifacts.values())
