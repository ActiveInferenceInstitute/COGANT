"""Saved-bundle checks use real exports, with the analyzer disabled during audit."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from cogant.api._run_integrity import audit_integrity
from cogant.api.pipeline import PipelineConfig, PipelineRunner

_EXAMPLES = Path(__file__).resolve().parents[2] / "examples/control_positive"


def _run(root: Path, example: str = "calculator", **options: Any) -> dict[str, Any]:
    config = PipelineConfig(
        skip_dynamic=True, render_visualizations=False, output_dir=str(root), **options
    )
    bundle = PipelineRunner().run(str(_EXAMPLES / example), config)
    return json.loads(bundle.to_json())


@pytest.fixture(scope="module")
def saved(tmp_path_factory: pytest.TempPathFactory) -> str:
    return json.dumps(_run(tmp_path_factory.mktemp("exports")))


@pytest.mark.parametrize(("example", "layout"), [("calculator", False), ("event_pipeline", True)])
def test_saved_export_can_be_verified_after_relocation(
    tmp_path: Path, example: str, layout: bool
) -> None:
    produced = tmp_path / "original"
    bundle = _run(produced, example, layout_output=layout)
    relocated = produced.rename(tmp_path / "relocated")
    internal = audit_integrity(bundle)
    assert internal["status"] == "recorded", internal
    assert internal["checked_exports"] == 0
    report = audit_integrity(bundle, export_root=relocated)
    assert report["status"] == "verified", report
    assert report["artifact_count"] == len(bundle["artifacts"]) > 0
    assert report["checked_exports"] == report["export_count"] > 0
    assert all(row["status"] == "pass" for row in report["checks"])
    assert str(tmp_path) not in json.dumps(report)
    graph = relocated / ("data" if layout else ".") / "program_graph.json"
    graph.write_bytes(b"replaced")
    assert audit_integrity(bundle, export_root=relocated)["status"] == "invalid"


@pytest.mark.parametrize(
    "case",
    [
        "configuration",
        "parser",
        "rules",
        "source",
        "stage",
        "validation",
        "errors",
        "artifact",
        "digest",
        "duplicate",
    ],
)
def test_conflicting_saved_evidence_never_verifies(saved: str, case: str) -> None:
    bundle = json.loads(saved)
    meta = bundle["metadata"]
    manifest = meta["artifact_manifest"]
    if case == "configuration":
        meta["config"]["skip_dynamic"] = False
    elif case == "parser":
        meta["parser_digest"] = manifest["parser_digest"] = "a" * 64
    elif case == "rules":
        manifest["rule_digest"] = "f" * 64
    elif case == "source":
        manifest["source_identity"]["content_digest"] = "a" * 64
    elif case == "stage":
        bundle["stage_outcomes"]["export"] = "failed"
    elif case == "validation":
        bundle["stage_results"]["validate"]["gnn_validation"]["valid"] = False
    elif case == "errors":
        bundle["errors"] = ["sensitive private message"]
    elif case == "artifact":
        bundle["artifacts"]["_program_graph"] = {}
    elif case == "digest":
        manifest["artifact_digests"][0]["sha256"] = "0" * 64
    else:
        manifest["artifact_digests"].append(manifest["artifact_digests"][0])
    report = audit_integrity(bundle)
    assert report["status"] == "invalid", report
    assert "sensitive" not in json.dumps(report)


def test_mixed_source_omissions_must_match_the_snapshot(tmp_path: Path) -> None:
    target = shutil.copytree(_EXAMPLES / "calculator", tmp_path / "mixed")
    (target / "app.js").write_text("export const answer = 42;\n")
    bundle = _run(tmp_path / "exports", str(target))
    stages = bundle["stage_results"]
    ingest, graph = stages["ingest"], stages["graph"]
    assert ingest["language_distribution"] == {"python": 1, "javascript": 1}
    assert audit_integrity(bundle)["status"] == "recorded"

    omitted = graph["skipped_files"].pop()
    assert audit_integrity(bundle)["status"] == "invalid"
    ingest["language_distribution"] = {"python": 2}
    assert audit_integrity(bundle)["status"] == "invalid"
    graph["skipped_files"] = [omitted]
    assert audit_integrity(bundle)["status"] == "invalid"
    ingest["language_distribution"] = {"javascript": 1, "python": 1}
    omitted["path"] = "unrelated.js"
    assert audit_integrity(bundle)["status"] == "invalid"


@pytest.mark.parametrize(
    ("stage", "field"),
    [
        ("translate", "mapping_ids"),
        ("statespace", "states"),
        ("statespace", "observations"),
        ("statespace", "actions"),
        ("statespace", "policies"),
        ("process", "stages"),
        ("process", "dependencies"),
    ],
)
def test_model_ids_must_match_saved_tables(saved: str, stage: str, field: str) -> None:
    bundle = json.loads(saved)
    ids = bundle["stage_results"][stage][field]
    ids.reverse()
    assert audit_integrity(bundle)["status"] == "recorded"
    ids[:1] = ["unrecorded"]
    report = audit_integrity(bundle)
    assert report["status"] == "invalid"
    assert any(row["code"] == "models" and row["status"] == "fail" for row in report["checks"])


@pytest.mark.parametrize(
    ("stage", "field", "value"),
    [
        ("ingest", "language_distribution", {"python": True}),
        ("translate", "mapping_count", True),
        ("process", "stage_count", -1),
    ],
)
def test_summary_counts_are_exact(saved: str, stage: str, field: str, value: Any) -> None:
    bundle = json.loads(saved)
    bundle["stage_results"][stage][field] = value
    assert audit_integrity(bundle)["status"] == "invalid"


@pytest.mark.parametrize(
    ("stage", "field"),
    [
        ("ingest", "language_distribution"),
        ("graph", "skipped_files"),
        ("statespace", "states"),
        ("validate", "checks"),
        ("validate", "issues"),
    ],
)
def test_absent_summaries_are_incomplete(saved: str, stage: str, field: str) -> None:
    bundle = json.loads(saved)
    del bundle["stage_results"][stage][field]
    assert audit_integrity(bundle)["status"] == "incomplete"


def test_validation_counters_and_issue_sample_must_agree(saved: str) -> None:
    bundle = json.loads(saved)
    validation = bundle["stage_results"]["validate"]
    validation["checks"] = {"issue_count": 51, "error_count": 0}
    validation["issues"] = [{"severity": "warning"} for _ in range(50)]
    assert audit_integrity(bundle)["status"] == "recorded"
    validation["issues"][0]["severity"] = "unrecognized"
    assert audit_integrity(bundle)["status"] == "incomplete"
    validation["issues"][0]["severity"] = "error"
    assert audit_integrity(bundle)["status"] == "invalid"
    validation["issues"].pop(0)
    assert audit_integrity(bundle)["status"] == "invalid"


def test_validation_must_reconcile_upstream_steps(saved: str) -> None:
    # Extend a real bundle with the optional upstream evidence without calling upstream.
    def digest(value: Any) -> str:
        return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()

    bundle = json.loads(saved)
    metadata = bundle["metadata"]
    manifest = metadata["artifact_manifest"]
    metadata["config"]["upstream_gnn_pipeline"] = True
    manifest["configuration_digest"] = digest(metadata["config"])
    assert audit_integrity(bundle)["status"] == "incomplete"
    steps = [{"step_index": 1, "success": True}]
    summary = {"available": True, "failure_count": 0, "success_count": 1, "steps": steps}
    bundle["stage_results"]["validate"]["upstream_pipeline"] = summary
    assert audit_integrity(bundle)["status"] == "incomplete"
    for key, value in (("upstream_pipeline_summary", summary), ("upstream_pipeline_steps", steps)):
        bundle["artifacts"][key] = value
        manifest["artifact_digests"].append(
            {"key": key, "kind": type(value).__name__, "sha256": digest(value)}
        )
    assert audit_integrity(bundle)["status"] == "recorded"
    altered = json.loads(json.dumps(bundle))
    altered["stage_results"]["validate"]["upstream_pipeline"]["steps"][0]["step_index"] = 2
    assert audit_integrity(altered)["status"] == "invalid"

    # Matching artifact digests cannot excuse a failed step described as a success.
    steps[0]["success"] = False
    for row in manifest["artifact_digests"][-2:]:
        row["sha256"] = digest(bundle["artifacts"][row["key"]])
    report = audit_integrity(bundle)
    statuses = {row["code"]: row["status"] for row in report["checks"]}
    assert statuses["artifacts"] == "pass"
    assert statuses["validation"] == "fail"
    assert report["status"] == "invalid"


def test_missing_partial_and_dry_runs_are_incomplete(tmp_path: Path, saved: str) -> None:
    partial = _run(tmp_path / "partial", stages=["ingest", "static"])
    dry = _run(tmp_path / "dry", dry_run=True)
    unsupported = json.loads(saved)
    unsupported["metadata"]["artifact_manifest"]["schema_version"] = "99"
    for bundle in ({}, partial, dry, unsupported):
        assert audit_integrity(bundle)["status"] == "incomplete"
    missing = audit_integrity(json.loads(saved), export_root=tmp_path)
    assert missing["status"] == "incomplete"
    assert missing["checked_exports"] == 0


@pytest.mark.parametrize("entry", ["extra", "directory-link", "parent-link", "file-link"])
def test_directory_members_and_symlinks_are_checked(tmp_path: Path, entry: str) -> None:
    root = tmp_path / "exports"
    bundle = _run(root, layout_output=True)
    package = root / "gnn_package"
    if entry == "extra":
        (package / "extra-member").write_text("unexpected evidence")
    else:
        # Leave all bytes unchanged so only the link can cause rejection.
        path = {
            "directory-link": package,
            "parent-link": root / "data",
            "file-link": root / "data/program_graph.json",
        }[entry]
        external = path.rename(tmp_path / "retained")
        path.symlink_to(external, target_is_directory=external.is_dir())
    assert audit_integrity(bundle, export_root=root)["status"] == "invalid"


@pytest.mark.parametrize("escape", ["../other.json", "/unrelated/file.json", "data/../../escape"])
def test_unsafe_inventory_cannot_select_files(saved: str, tmp_path: Path, escape: str) -> None:
    bundle = json.loads(saved)
    stage = bundle["stage_results"]["export"]
    manifest = bundle["metadata"]["artifact_manifest"]
    original = stage["artifacts"][0]
    unsafe = str(Path(stage["output_dir"]) / escape)
    stage["artifacts"][0] = bundle["artifacts"]["export_paths"][0] = unsafe
    manifest["export_digests"][unsafe] = manifest["export_digests"].pop(original)
    report = audit_integrity(bundle, export_root=tmp_path)
    assert report["status"] == "invalid"
    assert report["checked_exports"] == 0
    assert any(row["code"] == "exports" and row["status"] == "fail" for row in report["checks"])
    assert escape not in json.dumps(report)


@pytest.mark.parametrize("with_trace", [False, True])
def test_automatic_dynamic_stage_distinguishes_absence_from_observation(
    tmp_path: Path, with_trace: bool
) -> None:
    options = {}
    if with_trace:
        trace = tmp_path / "trace.json"
        trace.write_text(
            json.dumps(
                {
                    "traceEvents": [
                        {"name": "input_digit", "ph": "X", "ts": 12, "dur": 3, "pid": 1, "tid": 1}
                    ]
                }
            )
        )
        options["trace_path"] = str(trace)
    out = tmp_path / "outputs"
    config = PipelineConfig(output_dir=str(out), render_visualizations=False, **options)
    data = json.loads(PipelineRunner().run(str(_EXAMPLES / "calculator"), config).to_json())
    audit = audit_integrity(data, export_root=out)
    assert audit["status"] == "verified", audit
    assert audit["dynamic"] == ("trace" if with_trace else "no_data")
    if with_trace:
        observation = data["stage_results"]["dynamic"]
        observation["trace_nodes_enriched"] += 1
        assert audit_integrity(data)["status"] == "invalid"
        observation["trace_nodes_enriched"] -= 1
        observation["graph"]["edges"] = {}
        assert audit_integrity(data)["status"] == "invalid"
        observation["graph"] = data["artifacts"]["_program_graph"]
    data["stage_results"]["dynamic"]["trace_path"] = "different"
    assert audit_integrity(data)["status"] == "invalid"


def test_stage_graph_cannot_contradict_saved_graph(saved: str) -> None:
    data = json.loads(saved)
    graph = data["stage_results"]["graph"]
    graph["statistics"]["total_edges"] += 1
    assert audit_integrity(data)["status"] == "invalid"
    graph["statistics"]["total_edges"] -= 1
    next(iter(graph["nodes"].values()))["qualified_name"] = "different"
    assert audit_integrity(data)["status"] == "invalid"
