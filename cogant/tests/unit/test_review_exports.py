"""Post-translation visuals must not invalidate the original export receipt."""

from __future__ import annotations

from pathlib import Path

import pytest

from cogant.api.bundle import _path_record
from cogant.viz._review import diagram_outputs, review_root
from cogant.viz.inspection_dashboard import write_inspection_artifacts
from cogant.viz.png import render_all_pngs


@pytest.mark.parametrize("organized", [True, False])
def test_refresh_preserves_translation_and_reads_new_evidence(
    tmp_path: Path, organized: bool
) -> None:
    data = tmp_path / "data" if organized else tmp_path
    data.mkdir(exist_ok=True)
    (data / "program_graph.json").write_text('{"nodes":[{}],"edges":[]}')
    original = write_inspection_artifacts(tmp_path, layout_output=organized)
    (data / "bundle.json").write_text("{}")
    (tmp_path / "roundtrip").mkdir()
    (tmp_path / "roundtrip/metrics.json").write_text(
        '{"status":"role_preserved","role_preservation_score":0.875}'
    )
    before = {key: _path_record(p) for key, p in original.items()}
    for _ in range(2):
        current = write_inspection_artifacts(tmp_path, layout_output=organized)
        assert current.keys() == original.keys()
        assert all(p.is_relative_to(tmp_path / "review") for p in current.values())
        assert "0.875" in current["inspection_dashboard_html"].read_text()
        assert {key: _path_record(p) for key, p in original.items()} == before
    assert "../review/site/inspection_dashboard.html" in (tmp_path / "site/index.html").read_text()


@pytest.mark.parametrize("organized", [True, False])
def test_visual_refresh_keeps_package_and_graph_intact(tmp_path: Path, organized: bool) -> None:
    data = tmp_path / "data" if organized else tmp_path
    data.mkdir(exist_ok=True)
    (data / "bundle.json").write_text("{}")
    (data / "program_graph.json").write_text('{"nodes":[],"edges":[]}')
    package = tmp_path / "gnn_package"
    package.mkdir()
    (package / "model.gnn.md").write_text("## Model\nA = [1]\n")
    (package / "model_gnn.png").write_bytes(b"original")
    (package / "diagram.mmd").write_text("graph TD\nA --> B\n")
    (package / "diagram.png").write_bytes(b"original diagram")
    (tmp_path / "program_graph.png").write_bytes(b"original graph")
    before = _path_record(package)
    result = render_all_pngs(tmp_path, layout_output=organized)
    assert _path_record(package) == before
    assert (tmp_path / "program_graph.png").read_bytes() == b"original graph"
    assert result["inspection_dashboard"]
    for outputs in result.values():
        for path in outputs:
            assert path.is_relative_to(tmp_path / "review")
            if path.suffix == ".png":
                assert path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


def test_nested_review_never_becomes_a_render_input(tmp_path: Path) -> None:
    (tmp_path / "bundle.json").write_bytes(b"invalid")
    review = review_root(tmp_path)
    (review / "abstract.svg").write_text("<svg/>")
    data = tmp_path / "nested"
    data.mkdir()
    source = data / "abstract.svg"
    source.write_text("<svg/>")
    assert list(diagram_outputs(tmp_path, "*.svg", review)) == [
        (source, review / "nested/abstract.png")
    ]
    assert not (review / "review").exists()


@pytest.mark.parametrize("link", ["root", "nested", "hard"])
def test_review_aliases_do_not_overwrite_originals(tmp_path: Path, link: str) -> None:
    (tmp_path / "bundle.json").write_text("{}")
    review = tmp_path / "review"
    original = tmp_path / "original"
    original.write_bytes(b"unchanged")
    if link == "root":
        review.symlink_to(tmp_path)
    else:
        review.mkdir()
        if link == "nested":
            (review / "figures").symlink_to(tmp_path)
        else:
            (review / "output.png").hardlink_to(original)
    with pytest.raises(ValueError, match="link|Unsafe"):
        write_inspection_artifacts(tmp_path)
    assert original.read_bytes() == b"unchanged"


@pytest.mark.parametrize("hardlink", [True, False])
def test_dashboard_link_cannot_rewrite_a_sealed_file(tmp_path: Path, hardlink: bool) -> None:
    (tmp_path / "bundle.json").write_text("{}")
    site = tmp_path / "site"
    site.mkdir()
    dashboard = site / "inspection_dashboard.html"
    dashboard.write_text("original")
    index = site / "index.html"
    if hardlink:
        index.hardlink_to(dashboard)
    else:
        index.symlink_to(dashboard)
    with pytest.raises(ValueError, match="Unsafe dashboard index"):
        write_inspection_artifacts(tmp_path)
    assert dashboard.read_text() == "original"


def test_saved_diagram_default_preserves_existing_file(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    (tmp_path / "data/bundle.json").write_text("{}")
    package = tmp_path / "gnn_package"
    package.mkdir()
    dot = package / "graph.dot"
    dot.write_text("digraph { a -> b }")
    assert list(diagram_outputs(tmp_path, "*.dot", None)) == [
        (dot, tmp_path / "review/gnn_package/graph.png")
    ]
    # During an explicit translation rerun the new digest covers the original path.
    assert list(diagram_outputs(tmp_path, "*.dot", tmp_path)) == [(dot, package / "graph.png")]


@pytest.mark.parametrize("organized", [True, False])
@pytest.mark.parametrize("target", ["batch", "subdirectory", "alias"])
def test_require_exact_saved_run_root(tmp_path: Path, organized: bool, target: str) -> None:
    run = tmp_path / "batch" / "calculator"
    package = run / "gnn_package"
    package.mkdir(parents=True)
    data = run / "data" if organized else run
    data.mkdir(exist_ok=True)
    (data / "bundle.json").write_text("{}")
    (package / "diagram.mmd").write_text("graph TD\nA --> B\n")
    (package / "diagram.png").write_bytes(b"original")
    before = _path_record(package)
    path = run.parent if target == "batch" else package
    if target == "alias":
        path = tmp_path / "alias"
        path.symlink_to(package)
    with pytest.raises(ValueError, match="saved run directory"):
        list(diagram_outputs(path, "*.mmd", None))
    with pytest.raises(ValueError, match="saved run directory"):
        render_all_pngs(path)
    assert _path_record(package) == before
    assert not (path / "summary_cover.png").exists()
