"""Exercise the public API and CLI using real saved runs and isolated exports."""

from __future__ import annotations

import base64
import hashlib
import json
import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from cogant.api import PipelineConfig, PipelineRunner, inspect_run
from cogant.cli.main import app
from cogant.viz.run_inspection import render_inspection

_EXAMPLES = Path(__file__).resolve().parents[2] / "examples/control_positive"


def _generate(root: Path, name: str, layout: bool = False) -> Path:
    cfg = PipelineConfig(
        output_dir=str(root), skip_dynamic=True, render_visualizations=False, layout_output=layout
    )
    bundle = PipelineRunner().run(str(_EXAMPLES / name), cfg)
    assert not bundle.errors
    folder = root / "data" if layout else root
    bundle.save_json(str(folder / "bundle.json"))
    return root


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    root = tmp_path_factory.mktemp("runs")
    return (
        _generate(root / "before", "calculator"),
        _generate(root / "after", "event_pipeline", True),
    )


def _invoke(code: int, *args: Path | str) -> str:
    result = CliRunner().invoke(app, ["inspect-run", *map(str, args)])
    assert result.exit_code == code, (result.output, result.exception)
    return result.stdout


def test_both_layouts_match_json_and_preserve_privacy(runs: tuple[Path, Path]) -> None:
    base, current = runs
    report = inspect_run(
        current, against=base / "bundle.json", baseline_root=base, export_root=current
    )
    stdout = _invoke(
        0,
        current / "data/bundle.json",
        "--against",
        base,
        "--baseline-exports",
        base,
        "--check-exports",
        current,
        "--format",
        "json",
        "--strict",
    )
    assert report == json.loads(stdout)
    assert report["schema_version"] == "1.0"
    assert report["strict_ready"] and report["status"] == "verified"
    assert report["comparison"]["added_nodes"] == 24
    assert report["comparison"]["removed_nodes"] == 12
    assert report["comparison"]["shared_nodes"] == 0
    assert report["baseline"]["dimensions"] == {
        "states": 1,
        "observations": 3,
        "actions": 6,
        "preferences": 1,
    }
    for axis, delta in report["comparison"]["dimension_changes"].items():
        assert (
            delta
            == report["candidate"]["dimensions"][axis] - report["baseline"]["dimensions"][axis]
        )
    assert report["comparison"]["identities"]["source"] == "changed"
    assert report["comparison"]["identities"]["parser"] == "same"
    assert str(base.parent) not in stdout
    assert (
        report["baseline"]["bundle_sha256"]
        == hashlib.sha256((base / "bundle.json").read_bytes()).hexdigest()
    )
    candidate = report["candidate"]
    assert [item["language"] for item in candidate["parsers"]["languages"]] == ["python"]
    assert candidate["integrity"]["checked_exports"] == candidate["integrity"]["export_count"] > 0
    assert [s["name"] for s in candidate["stages"] if s["status"] == "skipped"] == ["dynamic"]


def test_default_does_not_open_exports_and_strict_needs_both_roots(runs: tuple[Path, Path]) -> None:
    base, current = runs
    report = inspect_run(current)
    assert report["status"] == "recorded" and not report["strict_ready"]
    assert report["baseline"] is report["comparison"] is None
    assert report["candidate"]["integrity"]["checked_exports"] == 0
    assert "RECORDED" in _invoke(0, current)
    assert "RECORDED" in _invoke(1, current, "--strict")
    assert "RECORDED" in _invoke(
        1, current, "--against", base, "--check-exports", current, "--strict", "--fail-on-change"
    )
    assert "VERIFIED" in _invoke(0, current, "--check-exports", current, "--strict")


def test_change_detection_runs_after_checks_and_keeps_output(
    runs: tuple[Path, Path], tmp_path: Path
) -> None:
    base, current = runs
    target = tmp_path / "changes.json"
    assert (
        _invoke(3, current, "--against", base, "--fail-on-change", "--format", "json", "-o", target)
        == ""
    )
    delta = json.loads(target.read_text())["comparison"]
    assert delta["changed"] and delta["truncated"] and len(delta["changes"]) == 40
    assert "shared 12" in _invoke(0, base, "--against", base, "--fail-on-change")
    mismatch = _invoke(1, current, "--against", base, "--check-exports", base, "--fail-on-change")
    assert "INVALID" in mismatch and "gnn_package" in mismatch
    assert "INCOMPLETE" in _invoke(1, base, "--check-exports", tmp_path / "missing")
    _invoke(2, current, "--fail-on-change")
    _invoke(2, current, "--baseline-exports", base)
    with pytest.raises(ValueError, match="baseline"):
        inspect_run(current, baseline_root=base)


def test_no_overwrite_and_no_writes_under_either_checked_tree(
    runs: tuple[Path, Path], tmp_path: Path
) -> None:
    base, current = runs
    output = tmp_path / "saved.html"
    _invoke(0, base, "--format", "html", "-o", output)
    original = output.read_bytes()
    _invoke(2, current, "--output", output)
    assert output.read_bytes() == original
    alias = tmp_path / "alias"
    alias.symlink_to(base, target_is_directory=True)
    for path in (alias / "review", base / "review", current / "data/review"):
        _invoke(
            2,
            current,
            "--against",
            base,
            "--check-exports",
            current,
            "--baseline-exports",
            base,
            "-o",
            path,
        )
        assert not path.exists()
    _invoke(2, base, "-o", tmp_path / "missing/child")


@pytest.mark.parametrize(
    "invalid",
    [
        b"[1]",
        b"{}",
        b"null",
        b"bad-json",
        b"\xff",
        b'{"artifacts":{},"artifacts":{}}',
        b'{"artifacts":{"x":NaN}}',
        b'{"artifacts":{"x":1e999}}',
        b'{"artifacts":{"x":1,"x":1}}',
    ],
)
def test_rejects_unsafe_or_non_bundle_json(tmp_path: Path, invalid: bytes) -> None:
    raw = tmp_path / "bundle.json"
    raw.write_bytes(invalid)
    with pytest.raises(ValueError):
        inspect_run(raw)
    assert _invoke(2, raw, "--format", "json") == ""


def test_ambiguous_directory_and_symlink_are_not_guessed(tmp_path: Path) -> None:
    _invoke(2, tmp_path)
    (tmp_path / "data").mkdir()
    for path in (tmp_path / "bundle.json", tmp_path / "data/bundle.json"):
        path.write_text('{"stage_results":{}}')
    _invoke(2, tmp_path)
    link = tmp_path / "selected.json"
    link.symlink_to(tmp_path / "bundle.json")
    _invoke(2, link)
    assert "INCOMPLETE" in _invoke(1, tmp_path / "bundle.json")


def test_partial_evidence_does_not_invent_a_comparison(
    tmp_path: Path, runs: tuple[Path, Path]
) -> None:
    base, _ = runs
    (tmp_path / "bundle.json").write_text('{"artifacts":{},"stage_results":{"graph":null}}')
    report = inspect_run(tmp_path, against=base)
    assert report["status"] == "incomplete" and not report["strict_ready"]
    assert not report["comparison"]["available"]
    assert report["comparison"]["shared_nodes"] is None
    assert report["candidate"]["dimensions"]["states"] is None
    assert "No graph preview" in _invoke(1, tmp_path, "--against", base, "--format", "html")
    assert "No comparable graphs" in _invoke(1, tmp_path, "--against", base, "--fail-on-change")


def test_unknown_relationships_never_pass_as_unchanged(
    tmp_path: Path, runs: tuple[Path, Path]
) -> None:
    base, _ = runs
    data = json.loads((base / "bundle.json").read_bytes())
    graph = data["artifacts"]["_program_graph"]
    next(iter(graph["edges"].values()))["kind"] = "future_kind"
    for row in data["metadata"]["artifact_manifest"]["artifact_digests"]:
        if row["key"] == "_program_graph":
            row["sha256"] = hashlib.sha256(json.dumps(graph, sort_keys=True).encode()).hexdigest()
    (tmp_path / "bundle.json").write_text(json.dumps(data))
    report = inspect_run(tmp_path, against=tmp_path)
    assert "unknown_edge_kinds" in report["candidate"]["gaps"]
    assert not report["strict_ready"] and not report["comparison"]["edges_complete"]
    _invoke(1, tmp_path, "--against", tmp_path, "--fail-on-change")


def test_html_is_portable_hash_bound_and_label_safe(runs: tuple[Path, Path]) -> None:
    base, current = runs
    report = inspect_run(current, against=base)
    html = render_inspection(report)
    assert html == _invoke(0, current, "--against", base, "--format", "html").rstrip("\n")
    assert "default-src 'none'" in html and "unsafe-inline" not in html
    assert str(base.parent) not in html
    assert all(
        text not in html
        for text in ("<script src", "<iframe", "innerHTML", "fetch(", "http://", "https://")
    )
    assert "40 ranked changes" in html
    assert html.count("data-vertex=") == 18 and html.count("data-pick=") == 18
    for tag in ("style", "script"):
        (code,) = re.findall(f"<{tag}>(.*?)</{tag}>", html, re.S)
        digest = base64.b64encode(hashlib.sha256(code.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{digest}'" in html
    assert all(f'id="{ref}"' in html for ref in re.findall('href="#([^"]+)"', html))
    injection = '"><script>alert(1)</script>'
    report["candidate"]["graph"]["preview"]["nodes"][0]["symbol"] = injection
    report["comparison"]["changes"][0]["symbol"] = injection
    rendered = render_inspection(report)
    assert rendered.count("<script>") == 1 and "&lt;script&gt;" in rendered
    assert injection not in rendered


def test_unknown_frontend_and_omitted_files_are_visible(
    tmp_path: Path, runs: tuple[Path, Path]
) -> None:
    base, _ = runs
    data = json.loads((base / "bundle.json").read_bytes())
    data["stage_results"]["ingest"]["language_distribution"] = {"newlang": 1}
    data["stage_results"]["graph"]["skipped_files"] = [
        {"language": "newlang", "path": "/sensitive/repo"}
    ]
    (tmp_path / "bundle.json").write_text(json.dumps(data))
    report = inspect_run(tmp_path, export_root=base)
    assert report["status"] == "invalid" and not report["strict_ready"]
    assert {"unknown_frontend", "skipped_files"} <= set(report["candidate"]["gaps"])
    assert "/sensitive/repo" not in json.dumps(report)


def test_export_inventory_identifies_nested_mismatch_without_opening_other_roots(
    tmp_path: Path,
) -> None:
    root = _generate(tmp_path / "original", "calculator")
    (root / "gnn_package" / "unexpected.txt").write_text("extra")
    result = inspect_run(root, export_root=root)
    audit = result["candidate"]["integrity"]
    mismatched = [e for e in audit["export_checks"] if e["status"] != "pass"]
    assert len(mismatched) == 1 and mismatched[0]["name"] == "gnn_package"
    assert mismatched[0]["observed_sha256"] != mismatched[0]["expected_sha256"]
    assert audit["checked_exports"] == audit["export_count"] and result["status"] == "invalid"
    alias = tmp_path / "alias"
    alias.symlink_to(tmp_path, target_is_directory=True)
    denied = inspect_run(root, export_root=alias / "original")
    assert denied["status"] == "invalid"
    assert denied["candidate"]["integrity"]["checked_exports"] == 0
