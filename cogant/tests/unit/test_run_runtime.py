"""Exercise saved-run invariants across actual cache and filesystem boundaries."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from cogant.api import PipelineConfig, PipelineRunner, inspect_run
from cogant.api._run_integrity import audit_integrity
from cogant.api._run_runtime import dynamic_inputs, full_cache_hit, graph_records, mapping_records
from cogant.cli.commands.inspect_run import _write

_EXAMPLE = Path(__file__).resolve().parents[2] / "examples/control_positive/calculator"


@pytest.fixture(scope="module")
def saved(tmp_path_factory: pytest.TempPathFactory) -> str:
    root = tmp_path_factory.mktemp("runtime")
    bundle = PipelineRunner().run(
        str(_EXAMPLE),
        PipelineConfig(output_dir=str(root), skip_dynamic=True, render_visualizations=False),
    )
    assert not bundle.errors
    return bundle.to_json()


def test_real_cache_hits_retain_the_same_export_and_graph_evidence(tmp_path: Path) -> None:
    source = shutil.copytree(_EXAMPLE, tmp_path / "target")
    for args in (
        ("init", "-q"),
        ("add", "calculator.py"),
        (
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-qm",
            "Initial fixture",
        ),
    ):
        subprocess.run(["git", *args], cwd=source, check=True, capture_output=True)
    out = tmp_path / "out"
    cfg = PipelineConfig(
        skip_dynamic=True,
        render_visualizations=False,
        output_dir=str(out),
        incremental_since="HEAD",
        cache_dir=str(tmp_path / "cache"),
    )
    runner = PipelineRunner()
    before, after = tmp_path / "before.json", tmp_path / "after.json"
    runner.run(str(source), cfg).save_json(str(before))
    runner.run(str(source), cfg).save_json(str(after))
    data = json.loads(after.read_bytes())
    meta = data["metadata"]
    assert full_cache_hit(meta, meta["config"])
    report = inspect_run(after, against=before, export_root=out, baseline_root=out)
    assert report["strict_ready"] and not report["comparison"]["changed"]
    assert report["comparison"]["identities"] == dict.fromkeys(
        ("source", "configuration", "parser", "rules"), "same"
    )
    meta["graph_capability_report"] = {"unrelated": True}
    assert audit_integrity(data)["status"] == "invalid"
    del meta["graph_capability_report"]
    meta["incremental_stats"]["files_reparsed"] = False
    assert audit_integrity(data)["status"] == "invalid"
    del meta["incremental_stats"]["files_reparsed"]
    assert audit_integrity(data)["status"] == "incomplete"


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("trace_path", "private"),
        ("status", "failed"),
        ("coverage_path", "unused"),
        ("error", "failed"),
        ("evidence_sources", ["dynamic_trace"]),
        ("coverage_nodes_enriched", 2),
    ],
)
def test_skipped_stage_cannot_report_consumed_inputs(saved: str, key: str, value: Any) -> None:
    data = json.loads(saved)
    data["stage_results"]["dynamic"][key] = value
    report = audit_integrity(data)
    assert report["status"] == "invalid" and report["dynamic"] == "unknown"


def test_configured_omissions_and_unplanned_absence() -> None:
    assert dynamic_inputs({"dynamic_evidence": {}}, {}, {}, {"skip_stages": []}) == (
        "pass",
        "not_requested",
    )
    assert dynamic_inputs(
        {"dynamic_evidence": {}}, {}, {"dynamic": "skipped"}, {"skip_stages": ["dynamic"]}
    ) == ("pass", "disabled")
    meta = {
        "dynamic_evidence": dict.fromkeys(("coverage", "trace"), {"state": "absent", "path": None})
    }
    results = {"dynamic": {"reason": "no dynamic data available", "skipped": True}}
    assert dynamic_inputs(meta, results, {"dynamic": "skipped"}, {"skip_stages": []}) == (
        "pass",
        "no_data",
    )
    for cfg in ({"coverage_path": "a.xml"}, {"plugins": {"dynamic": {"trace_path": "a.json"}}}):
        assert (
            dynamic_inputs(meta, results, {"dynamic": "skipped"}, {"skip_stages": [], **cfg})[0]
            == "fail"
        )


@pytest.mark.parametrize(
    ("wal", "expected"),
    [
        (None, "missing"),
        ({"state": "unavailable"}, "missing"),
        ({"state": "present", "path": "db-wal"}, "missing"),
        ({"state": "absent", "path": "other-wal"}, "fail"),
        ({"state": "absent", "path": "db-wal", "sha256": "a" * 64}, "fail"),
        ({"state": "absent", "path": "db-wal"}, "pass"),
        ({"state": "present", "path": "db-wal", "sha256": "a" * 64}, "pass"),
    ],
)
def test_sqlite_evidence_covers_the_write_ahead_log(wal: Any, expected: str) -> None:
    meta = {
        "dynamic_evidence": {
            "trace": {"state": "absent", "path": None},
            "coverage": {
                "state": "present",
                "path": "db",
                "resolved_path": "db",
                "sha256": "b" * 64,
                "wal": wal,
            },
        }
    }
    stage = {"dynamic": {"coverage_path": "db", "evidence_sources": ["dynamic_coverage"]}}
    assert dynamic_inputs(meta, stage, {"dynamic": "success"}, {"skip_stages": []})[0] == expected


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("nodes_by_kind", {}),
        ("edges_by_kind", None),
        ("connected_components", True),
        ("connected_components", 99),
        ("total_edges", False),
    ],
)
def test_graph_statistics_are_checked_in_the_original_stage(
    saved: str, field: str, value: Any
) -> None:
    data = json.loads(saved)
    data["stage_results"]["graph"]["statistics"][field] = value
    assert audit_integrity(data)["status"] != "recorded"


def test_trace_additions_cannot_rewrite_the_original_graph_statistics(saved: str) -> None:
    data = json.loads(saved)
    stage, artifacts = data["stage_results"]["graph"], data["artifacts"]
    edges = artifacts["_program_graph"]["edges"]
    functions = [
        key for key, node in stage["nodes"].items() if node["kind"] in ("function", "method")
    ]
    edge = dict(
        next(iter(edges.values())),
        metadata={"source": "dynamic_trace"},
        source_id=functions[0],
        target_id=functions[1],
        id="additional",
        kind="calls",
        evidence_sources=["dynamic_trace"],
    )
    edges["additional"] = edge
    assert graph_records(stage, artifacts, "trace") == "pass"
    assert graph_records(stage, artifacts, "disabled") == "fail"
    edge["evidence_sources"] = "dynamic_trace"
    assert graph_records(stage, artifacts, "trace") == "fail"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("id", None),
        ("confidence_score", True),
        ("confidence_score", -0.1),
        ("confidence_score", 1.1),
        ("graph_fragment_node_ids", []),
    ],
)
def test_native_mapping_requirements(saved: str, field: str, value: Any) -> None:
    data = json.loads(saved)
    artifacts = data["artifacts"]
    next(iter(artifacts["_semantic_mappings"].values()))[field] = value
    assert mapping_records(artifacts) == "fail"


def test_bundle_size_special_files_and_parent_aliases(tmp_path: Path) -> None:
    large = tmp_path / "large"
    with large.open("wb") as stream:
        stream.truncate(64 * 1024 * 1024 + 1)
    with pytest.raises(ValueError, match="64 MiB"):
        inspect_run(large)
    alias = tmp_path / "link"
    alias.symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(ValueError, match="symlinks"):
        inspect_run(alias / "large")
    if hasattr(os, "mkfifo"):
        special = tmp_path / "fifo"
        os.mkfifo(special)
        with pytest.raises(ValueError, match="regular"):
            inspect_run(special)


def test_reports_respect_case_insensitive_volume_aliases(tmp_path: Path) -> None:
    root = tmp_path / "Checked"
    root.mkdir()
    alternate = tmp_path / "checked"
    if not alternate.exists():
        alternate.symlink_to(root, target_is_directory=True)
    with pytest.raises(ValueError, match="outside"):
        _write(alternate / "report.html", "report", root)
    assert not list(root.iterdir())


@pytest.mark.parametrize(
    ("table", "field", "value"),
    [
        ("nodes", "name", "different"),
        ("nodes", "language", "other"),
        ("nodes", "source_range", {"start_line": 99, "end_line": 105}),
        ("nodes", "metadata", {"is_test": True}),
        ("edges", "metadata", {"source": "dynamic_trace"}),
        ("edges", "weight", False),
        ("edges", "evidence_sources", ["dynamic_trace"]),
    ],
)
def test_static_graph_rows_must_agree_with_artifacts(
    saved: str, table: str, field: str, value: Any
) -> None:
    data = json.loads(saved)
    next(iter(data["stage_results"]["graph"][table].values()))[field] = value
    assert audit_integrity(data)["status"] == "invalid"


def test_rule_trace_missing_even_if_export_inventories_match(saved: str) -> None:
    import hashlib

    data = json.loads(saved)
    manifest = data["metadata"]["artifact_manifest"]
    paths = data["artifacts"]["export_paths"]
    trace = next(path for path in paths if path.endswith("/rule_evidence_trace.json"))
    paths.remove(trace)
    data["stage_results"]["export"]["artifacts"].remove(trace)
    del manifest["export_digests"][trace]
    row = next(row for row in manifest["artifact_digests"] if row["key"] == "export_paths")
    row["sha256"] = hashlib.sha256(json.dumps(paths, sort_keys=True).encode()).hexdigest()
    audit = audit_integrity(data)
    assert audit["status"] == "incomplete"
    failures = {row["code"] for row in audit["checks"] if row["status"] in ("fail", "missing")}
    assert failures == {"layout"}


def test_combined_dynamic_evidence_survives_relocation(tmp_path: Path) -> None:
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    coverage, trace = inputs / "coverage.xml", inputs / "trace.json"
    coverage.write_text(
        '<coverage><packages><package name="fixture"><classes>'
        '<class name="calculator" filename="calculator.py"><lines>'
        '<line number="27" hits="1"/></lines></class></classes>'
        "</package></packages></coverage>"
    )
    trace.write_text(
        json.dumps(
            {
                "traceEvents": [
                    {"name": "input_digit", "ph": "B", "ts": 10, "pid": 1, "tid": 1},
                    {"name": "get_display", "ph": "B", "ts": 12, "pid": 1, "tid": 1},
                    {"name": "get_display", "ph": "E", "ts": 15, "pid": 1, "tid": 1},
                    {"name": "input_digit", "ph": "E", "ts": 17, "pid": 1, "tid": 1},
                ]
            }
        )
    )
    out = tmp_path / "outputs"
    config = PipelineConfig(
        output_dir=str(out),
        render_visualizations=False,
        coverage_path=str(coverage),
        trace_path=str(trace),
    )
    saved = tmp_path / "bundle.json"
    bundle = PipelineRunner().run(str(_EXAMPLE), config)
    assert not bundle.errors
    bundle.save_json(str(saved))
    inputs.rename(tmp_path / "offline")
    relocated = out.rename(tmp_path / "moved")
    data = json.loads(saved.read_bytes())
    observation = data["stage_results"]["dynamic"]
    assert observation["trace_nodes_enriched"] == 2
    assert observation["coverage_nodes_enriched"] > 0
    report = inspect_run(saved, export_root=relocated)
    assert report["candidate"]["integrity"]["dynamic"] == "coverage_and_trace"
    assert report["status"] == "verified"
    observation["coverage_nodes_enriched"] = True
    assert audit_integrity(data)["status"] == "invalid"


@pytest.mark.parametrize("copy", ["artifact_manifest", "graph_capability_report", "stage"])
def test_boolean_capabilities_must_not_be_integers(saved: str, copy: str) -> None:
    data = json.loads(saved)
    meta = data["metadata"]
    tables = {
        "artifact_manifest": meta["artifact_manifest"]["parser_capabilities"],
        "graph_capability_report": meta["graph_capability_report"],
        "stage": data["stage_results"]["graph"]["parser_capabilities"],
    }
    language = next(iter(tables[copy].values()))
    flag = next(k for k, v in language.items() if type(v) is bool)
    language[flag] = int(language[flag])
    assert audit_integrity(data)["status"] == "invalid"


@pytest.mark.parametrize("table", ["nodes", "edges"])
def test_copies_of_graph_timestamps_cannot_disagree(saved: str, table: str) -> None:
    data = json.loads(saved)
    next(iter(data["stage_results"]["graph"][table].values()))["created_at"] = (
        "2001-01-01T00:00:00+00:00"
    )
    assert audit_integrity(data)["status"] == "invalid"


def test_metadata_requires_typed_equality(saved: str) -> None:
    data = json.loads(saved)
    node = next(iter(data["stage_results"]["graph"]["nodes"].values()))
    node["metadata"]["is_test"] = int(node["metadata"]["is_test"])
    assert audit_integrity(data)["status"] == "invalid"


@pytest.mark.parametrize("key", ["kind", "sha256", "size_bytes"])
def test_directory_record_fields_cannot_be_wrong_types(saved: str, key: str) -> None:
    data = json.loads(saved)
    record = next(
        row
        for row in data["metadata"]["artifact_manifest"]["artifact_digests"]
        if row["key"] == "_gnn_package_dir"
    )
    record[key] = True
    assert audit_integrity(data)["status"] == "invalid"


@pytest.mark.parametrize("field", ["version", "cogant_version"])
def test_producer_version_disagreement(saved: str, field: str) -> None:
    data = json.loads(saved)
    meta = data["metadata"]
    source = meta if field == "version" else meta["artifact_manifest"]["reproducibility"]
    source[field] = "wrong"
    assert audit_integrity(data)["status"] == "invalid"


def test_incremental_reanalysis_and_reported_cache_misses(tmp_path: Path) -> None:
    # A non-Git input legitimately misses the cache before asking Git for a diff.
    source = shutil.copytree(_EXAMPLE, tmp_path / "source")
    cfg = PipelineConfig(
        output_dir=str(tmp_path / "out"),
        cache_dir=str(tmp_path / "cache"),
        incremental_since="HEAD",
        skip_dynamic=True,
        render_visualizations=False,
    )
    data = json.loads(PipelineRunner().run(str(source), cfg).to_json())
    meta = data["metadata"]
    stats = meta["incremental_stats"]
    assert stats["cache_hit"] is False
    assert audit_integrity(data)["status"] == "recorded"
    stats.update(files_total=1, files_reparsed=1, files_changed=2)
    assert audit_integrity(data)["status"] == "recorded"
    for key, bad in (
        ("enabled", False),
        ("since", "wrong"),
        ("cache_hit", 0),
        ("cache_hit", True),
        ("files_reparsed", 0),
        ("files_total", -1),
        ("files_changed", False),
    ):
        meta["incremental_stats"] = {**stats, key: bad}
        assert audit_integrity(data)["status"] == "invalid"
    del meta["incremental_stats"]
    assert audit_integrity(data)["status"] == "incomplete"
