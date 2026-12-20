"""Graphviz subprocess contracts, including failure cases independent of installed tools."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from cogant.export.svg_export import SVGExporter
from cogant.viz.png import render_graphviz_dot_to_png


@pytest.mark.parametrize("content", [None, b"truncated"])
def test_dot_success_without_valid_output_preserves_previous_png(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, content: bytes | None
) -> None:
    source = tmp_path / "original input.dot"
    source.write_text("digraph { a -> b }", encoding="utf-8")
    out = tmp_path / "last good.png"
    out.write_bytes(b"previous render")
    monkeypatch.setattr(shutil, "which", lambda _: "/tools/dot")

    def run(cmd, **kwargs):
        assert cmd[0] == "/tools/dot"
        assert "-Tpng" in cmd
        assert kwargs["timeout"] == 7 and kwargs["check"]
        if content is not None:
            Path(cmd[cmd.index("-o") + 1]).write_bytes(content)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(subprocess, "run", run)
    assert not render_graphviz_dot_to_png(source, out, timeout=7)
    assert out.read_bytes() == b"previous render"
    assert set(tmp_path.iterdir()) == {source, out}


def test_failed_svg_render_keeps_previous_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "diagram.svg"
    output.write_text("<svg/>", encoding="utf-8")
    exporter = SVGExporter()
    monkeypatch.setattr(shutil, "which", lambda _: "/tools/dot")

    def timeout(cmd, **kwargs):
        assert cmd[0] == "/tools/dot" and "-Tsvg" in cmd
        assert kwargs["input"] == b"digraph {}"
        Path(cmd[cmd.index("-o") + 1]).write_bytes(b"partial")
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", timeout)
    with pytest.raises(RuntimeError, match="timed out"):
        exporter._render_dot_to_svg("digraph {}", str(output))
    assert output.read_text(encoding="utf-8") == "<svg/>"
    assert list(tmp_path.iterdir()) == [output]


def test_program_graph_ids_and_labels_survive_dot_parsing(tmp_path: Path) -> None:
    """A numeric prefix must not become an extra node, or a collision merge two nodes."""
    from xml.etree import ElementTree

    from cogant.export.typed_export import TypedExporter
    from cogant.schemas.core import Edge, EdgeKind, Node, NodeKind
    from cogant.schemas.graph import GraphMetadata, ProgramGraph

    graph = ProgramGraph(metadata=GraphMetadata(repo_uri="test://dot"))
    ids = ["874a227cecee0aef", "node", "a-b", "a_b"]
    for value in ids:
        graph.add_node(
            Node(
                id=value,
                kind=NodeKind.FUNCTION,
                name=f'function "{value}"',
                qualified_name=value,
                path="m.py",
            )
        )
    graph.add_edge(Edge(id="e", kind=EdgeKind.CALLS, source_id=ids[0], target_id=ids[1]))
    svg = SVGExporter()
    for index, dot in enumerate(
        [svg.graph_to_dot(graph), TypedExporter().export_graphviz_dot(graph)]
    ):
        assert '"874a227cecee0aef" -> "node"' in dot
        assert r'label="function \"node\""' in dot
        assert '"a-b" [label=' in dot and '"a_b" [label=' in dot
        if svg._graphviz_available:
            dest = tmp_path / f"graph-{index}.svg"
            svg._render_dot_to_svg(dot, str(dest))
            root = ElementTree.parse(dest)
            nodes = root.findall('.//{*}g[@class="node"]')
            assert len(nodes) == len(ids)
            assert {n.findtext("{*}title") for n in nodes} == set(ids)
            edges = root.findall('.//{*}g[@class="edge"]')
            assert [e.findtext("{*}title") for e in edges] == [f"{ids[0]}->{ids[1]}"]


def test_blanket_dot_uses_real_partition_roles() -> None:
    from cogant.markov.blanket import BlanketRole, MarkovBlanket

    blanket = MarkovBlanket(
        roles={"12a": BlanketRole.INTERNAL, "event": BlanketRole.SENSORY},
        seeds={"12a"},
        internal_ids={"12a"},
        sensory_ids={"event"},
    )
    dot = SVGExporter().blanket_to_dot(blanket)
    assert 'label="internal"' in dot and 'label="sensory"' in dot
    assert '"12a";' in dot and '"event";' in dot


def test_pygraphviz_discovery_ignores_working_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys

    from cogant import _graphviz

    package = tmp_path / "pygraphviz"
    package.mkdir()
    (package / "__init__.py").write_text(
        "raise AssertionError('unexpected import')", encoding="utf-8"
    )
    info = tmp_path / "pygraphviz-2.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text("Name: pygraphviz\nVersion: 2.0\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "path", ["", ".", str(tmp_path)])
    monkeypatch.setattr(shutil, "which", lambda _: None)
    assert not _graphviz.available()


def test_invalid_svg_output_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    output = tmp_path / "diagram.svg"
    monkeypatch.setattr(shutil, "which", lambda _: "/tools/dot")

    def invalid(cmd, **kwargs):
        Path(cmd[cmd.index("-o") + 1]).write_text("<svg>", encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(subprocess, "run", invalid)
    with pytest.raises(RuntimeError, match="valid svg"):
        SVGExporter()._render_dot_to_svg("digraph {}", str(output))
    assert not output.exists()
