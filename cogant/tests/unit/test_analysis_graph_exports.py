"""Graph export contracts on a host without Graphviz."""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path
from xml.etree import ElementTree

import pytest

from cogant.api.analysis_commands import run_multi_export, run_visualize
from cogant.export.svg_export import SVGExporter


@pytest.fixture
def source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(SVGExporter, "_check_graphviz", lambda self: False)
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "agent.py").write_text(
        "def observe(value):\n    return value + 1\n\ndef act(value):\n    return observe(value)\n",
        encoding="utf-8",
    )
    return repo


def _assert_graph_png(content: bytes) -> None:
    image = pytest.importorskip("PIL.Image")
    with image.open(io.BytesIO(content)) as png:
        assert png.format == "PNG"
        assert png.width > 2 and png.height > 2
        assert any(low < high for low, high in png.convert("RGB").getextrema())


def _assert_graph_svg(path: Path) -> None:
    root = ElementTree.parse(path).getroot()
    assert root.tag.rsplit("}", 1)[-1] == "svg"
    for image in root.findall(".//{*}image"):
        href = image.get("href") or image.get("{http://www.w3.org/1999/xlink}href", "")
        if href.startswith("data:image/png;base64,"):
            _assert_graph_png(base64.b64decode(href.split(",", 1)[1]))
            return
    # A vector rendering must contain real geometry, not an empty canvas.
    shapes = {"path", "line", "polygon", "circle", "ellipse", "rect", "use"}
    assert sum(element.tag.rsplit("}", 1)[-1] in shapes for element in root.iter()) > 1


@pytest.mark.parametrize("fmt", ["svg", "png", "pdf"])
def test_visualize_renders_graph_without_graphviz(source: Path, tmp_path: Path, fmt: str) -> None:
    pytest.importorskip("matplotlib")
    target = tmp_path / f"graph.{fmt}"
    assert run_visualize(source, output=target, fmt=fmt) == target.resolve()
    if fmt == "svg":
        _assert_graph_svg(target)
    elif fmt == "png":
        _assert_graph_png(target.read_bytes())
    else:
        pdf = target.read_bytes()
        assert pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF")
        assert b"/Contents" in pdf and b"stream" in pdf
        assert b"COGANT graph:" not in pdf


def test_multi_export_keeps_svg_separate_from_dot(source: Path, tmp_path: Path) -> None:
    pytest.importorskip("matplotlib")
    out = tmp_path / "exports"
    manifest = run_multi_export(source, formats=["json", "svg", "dot", "unknown"], output_dir=out)
    assert json.loads((out / "exports_manifest.json").read_text(encoding="utf-8")) == manifest
    assert manifest["unsupported"] == ["unknown"]
    files = {fmt: Path(path) for fmt, path in manifest["files"].items()}
    assert set(files) == {"json", "svg", "dot"}
    assert json.loads(files["json"].read_text(encoding="utf-8"))
    assert files["svg"].name.endswith("graph.svg")
    _assert_graph_svg(files["svg"])
    assert files["dot"].suffix == ".dot"
    assert "digraph" in files["dot"].read_text(encoding="utf-8")


@pytest.mark.parametrize("fmt", ["svg", "png"])
def test_failed_render_preserves_previous_outputs(
    source: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fmt: str
) -> None:
    monkeypatch.setattr("cogant.viz.png.render_program_graph_png", lambda *args, **kwargs: False)
    previous = {tmp_path / "graph.svg": b"previous SVG", tmp_path / "graph.png": b"previous PNG"}
    for path, content in previous.items():
        path.write_bytes(content)

    with pytest.raises(RuntimeError):
        run_visualize(source, output=tmp_path / f"graph.{fmt}", fmt=fmt)

    for path, content in previous.items():
        assert path.read_bytes() == content


def test_unavailable_renderer_is_reported_by_both_commands(
    source: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from typer.testing import CliRunner

    from cogant.cli.main import app

    monkeypatch.setattr("cogant.viz.png.render_program_graph_png", lambda *args, **kwargs: False)
    runner = CliRunner()
    svg = tmp_path / "missing.svg"
    result = runner.invoke(app, ["visualize", str(source), "-f", "svg", "-o", str(svg)])
    assert result.exit_code == 1 and "Visualization failed" in result.output
    assert not svg.exists()

    result = runner.invoke(app, ["export", str(source), "-f", "json,svg", "-o", str(tmp_path)])
    assert result.exit_code == 1
    manifest = json.loads((tmp_path / "exports_manifest.json").read_text(encoding="utf-8"))
    assert set(manifest["files"]) == {"json"}
    assert set(manifest["failed"]) == {"svg"}
    assert not (tmp_path / "cogant_graph.svg").exists()
