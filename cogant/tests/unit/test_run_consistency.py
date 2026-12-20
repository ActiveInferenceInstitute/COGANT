"""Saved stage summaries must agree with their independently hashed artifact tables."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from cogant.api import PipelineConfig, PipelineRunner, inspect_run
from cogant.api._run_consistency import check_summaries, quality_gaps
from cogant.api._run_integrity import audit_integrity

type _Record = dict[str, Any]

_EXAMPLE = Path(__file__).resolve().parents[2] / "examples/control_positive/calculator"


@pytest.fixture(scope="module")
def saved(tmp_path_factory: pytest.TempPathFactory) -> tuple[str, Path]:
    root = tmp_path_factory.mktemp("summary-exports")
    config = PipelineConfig(output_dir=str(root), skip_dynamic=True, render_visualizations=False)
    bundle = PipelineRunner().run(str(_EXAMPLE), config)
    assert not bundle.errors
    return bundle.to_json(), root


@pytest.fixture
def data(saved: tuple[str, Path]) -> _Record:
    return json.loads(saved[0])


def _statuses(data: _Record) -> dict[str, str]:
    rows = check_summaries(data["stage_results"], data["artifacts"], data["metadata"]["config"])
    return {key: status for key, status, _ in rows}


def test_core_run_accepts_optional_upstream_absence(data: _Record) -> None:
    gnn = data["stage_results"]["validate"]["gnn_validation"]
    gnn["upstream_parse_summary"] = {"available": False, "error": "optional parser absent"}
    data["stage_results"]["translate"]["node_features"].reverse()
    assert set(_statuses(data).values()) == {"pass"}
    assert not quality_gaps(data["stage_results"], data["artifacts"])


@pytest.mark.parametrize(
    ("stage", "field", "value", "code"),
    [
        ("ingest", "type", "unrelated", "types"),
        ("static", "modules", [], "static"),
        ("static", "symbols", {"python_modules_parsed": True}, "static"),
        ("normalize", "fact_count", -1, "normalize"),
        ("normalize", "nodes", [], "normalize"),
        ("translate", "node_features", [], "translate"),
        ("translate", "filtered_out_count", False, "translate"),
        ("translate", "min_confidence", 1.5, "translate"),
    ],
)
def test_conflicting_stage_fields_fail_even_with_valid_export_bytes(
    saved: tuple[str, Path], data: _Record, stage: str, field: str, value: Any, code: str
) -> None:
    data["stage_results"][stage][field] = value
    audit = audit_integrity(data, export_root=saved[1])
    assert audit["status"] == "invalid"
    checks = {row["code"]: row["status"] for row in audit["checks"]}
    assert checks[code] == "fail"
    assert checks["artifacts"] == checks["disk"] == "pass"


@pytest.mark.parametrize(
    ("stage", "field"),
    [("static", "modules"), ("normalize", "fact_count"), ("translate", "node_features")],
)
def test_missing_result_is_distinct_from_conflict(data: _Record, stage: str, field: str) -> None:
    data["stage_results"][stage].pop(field)
    assert _statuses(data)[stage] == "missing"
    assert audit_integrity(data)["status"] == "incomplete"


def test_even_consistent_module_copies_must_cover_python_inputs(data: _Record) -> None:
    stage = data["stage_results"]["static"]
    modules = data["artifacts"]["parsed_modules_detail"]
    stage["modules"] = modules
    modules[0]["errors"] = ["unreported parse failure"]
    assert _statuses(data)["static"] == "fail"
    modules.clear()
    stage["symbols"]["python_modules_parsed"] = 0
    assert _statuses(data)["static"] == "fail"


def test_feature_roles_confidence_and_unique_identities(data: _Record) -> None:
    features = data["stage_results"]["translate"]["node_features"]
    row = features[0]
    role = row["kind"]
    row["kind"] = "wrong"
    assert _statuses(data)["translate"] == "fail"
    row["kind"] = role
    features[1] = row
    assert _statuses(data)["translate"] == "fail"


def test_mapping_below_the_configured_threshold_is_rejected(data: _Record) -> None:
    mapping = next(iter(data["artifacts"]["_semantic_mappings"].values()))
    data["stage_results"]["translate"]["min_confidence"] = 0.5
    data["metadata"]["config"]["min_confidence"] = 0.5
    mapping["confidence_score"] = 0.1
    assert _statuses(data)["translate"] == "fail"


def test_package_manifest_matches_the_validator_and_the_underlying_model(data: _Record) -> None:
    details = data["stage_results"]["validate"]["gnn_validation"]["details"]
    details["manifest"]["graph_stats"]["nodes"] = 0
    assert _statuses(data)["package"] == "fail"
    data["artifacts"]["_gnn_package_manifest"] = details["manifest"]
    assert _statuses(data)["package"] == "fail"


@pytest.mark.parametrize(
    ("field", "value"),
    [("validation_errors", ["dimension mismatch"]), ("present", False)],
)
def test_matrix_failures_override_a_positive_gnn_verdict(
    data: _Record, field: str, value: Any
) -> None:
    data["stage_results"]["validate"]["gnn_validation"]["details"]["matrices"][field] = value
    assert audit_integrity(data)["status"] == "invalid"


def test_placeholder_is_visible_to_strict_review_without_leaking_diagnostics(
    saved: tuple[str, Path], data: _Record, tmp_path: Path
) -> None:
    details = data["stage_results"]["validate"]["gnn_validation"]["details"]
    details["artifact_status"]["markov_blanket"] = "unavailable"
    details["matrices"]["validation_warnings"] = ["/sensitive/file"]
    data["stage_results"]["validate"]["gnn_validation"]["warning_count"] = 2
    bundle = tmp_path / "bundle.json"
    bundle.write_text(json.dumps(data))
    report = inspect_run(bundle, export_root=saved[1])
    assert report["status"] == "verified" and not report["strict_ready"]
    assert {"placeholder_artifacts", "matrix_warnings"} <= set(report["candidate"]["gaps"])
    assert "/sensitive" not in json.dumps(report)
    data["artifacts"]["export_warnings"] = ["private rendering error"]
    data["artifacts"]["_gnn_package_manifest"]["warnings"] = ["private package warning"]
    assert {"export_warnings", "package_warnings"} <= set(
        quality_gaps(data["stage_results"], data["artifacts"])
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("available", False),
        ("ok", False),
        ("errors", ["rejected"]),
        ("source_qualification", {"ok": False}),
        ("source_qualification", {"imports_verified": False}),
    ],
)
def test_requested_upstream_syntax_needs_an_actual_verdict(
    data: _Record, field: str, value: Any
) -> None:
    data["metadata"]["config"]["upstream_gnn_validation"] = True
    details = data["stage_results"]["validate"]["gnn_validation"]["details"]
    assert _statuses(data)["syntax"] == "missing"
    details["upstream_gnn"] = {"available": True, "ok": True, "errors": []}
    assert _statuses(data)["syntax"] == "pass"
    details["upstream_gnn"][field] = value
    assert _statuses(data)["syntax"] == "fail"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("step_index", True),
        ("step_index", 25),
        ("script", "different.py"),
        ("error", "unexpected failure"),
        ("status", "TIMEOUT"),
        ("status", []),
        ("success", False),
    ],
)
def test_upstream_step_evidence_is_checked_without_running_an_external_worker(
    data: _Record, field: str, value: Any
) -> None:
    step = {"step_index": 3, "script": "3_gnn.py", "status": "SUCCESS", "success": True}
    summary = {"steps": [step], "executed": [3], "source_qualification": {"ok": True}}
    data["stage_results"]["validate"]["upstream_pipeline"] = summary
    assert _statuses(data)["steps"] == "pass"
    step[field] = value
    assert _statuses(data)["steps"] == "fail"


@pytest.mark.parametrize("executed", [[3, 3], [4], [3, 4], [False], [None]])
def test_executed_step_inventory_is_exact(data: _Record, executed: list[Any]) -> None:
    step = {"step_index": 3, "status": "SUCCESS_WITH_WARNINGS", "success": True}
    validation = data["stage_results"]["validate"]
    validation["upstream_pipeline"] = {"steps": [step], "executed": executed}
    assert _statuses(data)["steps"] == "fail"
    validation["upstream_pipeline"] = {"steps": [step, step]}
    assert _statuses(data)["steps"] == "fail"
    validation["upstream_pipeline"] = {
        "steps": [step],
        "source_qualification": {"ok": True, "main": {"imports_verified": False}},
    }
    assert _statuses(data)["steps"] == "fail"


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("dimensions", {"n_states": True, "n_actions": 6, "n_obs": 3}),
        ("effective_dimensions", {}),
        ("state_space_dimensions", []),
        ("matrix_keys", ["A", "C", "D"]),
        ("validation_warnings", "not a list"),
        ("truncation", {"applied": True}),
    ],
)
def test_inconsistent_matrix_summaries_cannot_verify(
    data: _Record, saved: tuple[str, Path], field: str, bad: Any
) -> None:
    matrices = data["stage_results"]["validate"]["gnn_validation"]["details"]["matrices"]
    matrices[field] = bad
    audit = audit_integrity(data, export_root=saved[1])
    assert audit["status"] == "invalid"
    assert audit["checked_exports"] == audit["export_count"] > 0


@pytest.mark.parametrize("key", ["A", "B", "C", "D"])
def test_each_matrix_axis_is_checked(data: _Record, key: str) -> None:
    matrices = data["stage_results"]["validate"]["gnn_validation"]["details"]["matrices"]
    matrices["shapes"][key][-1] += 1
    assert _statuses(data)["package"] == "fail"


def test_matrix_alignment_and_missing_shapes_are_distinct(data: _Record) -> None:
    matrices = data["stage_results"]["validate"]["gnn_validation"]["details"]["matrices"]
    matrices["dimension_alignment"]["n_actions_match"] = False
    assert _statuses(data)["package"] == "fail"
    matrices["dimension_alignment"]["n_actions_match"] = True
    del matrices["shapes"]
    assert _statuses(data)["package"] == "missing"


def test_count_only_warning_is_a_gap(data: _Record) -> None:
    gnn = data["stage_results"]["validate"]["gnn_validation"]
    gnn["warning_count"] = 1
    assert "validation_warnings" in quality_gaps(data["stage_results"], data["artifacts"])
    gnn["warning_count"] = True
    assert _statuses(data)["package"] == "fail"


def test_truncated_b_uses_retained_indices_and_full_a_d_axes(data: _Record) -> None:
    from cogant.api._run_consistency import _matrix_summary

    m = data["stage_results"]["validate"]["gnn_validation"]["details"]["matrices"]
    state = {
        "variables": {"third": {}, "first": {}, "second": {}},
        "observations": {"obs": {}},
        "actions": {"action": {}},
    }
    alignment = m["dimension_alignment"]
    for table in (
        m["dimensions"],
        m["state_space_dimensions"],
        m["effective_dimensions"],
        alignment["state_space_dimensions"],
        alignment["matrix_dimensions"],
    ):
        table.update(n_states=3, n_obs=1, n_actions=1)
    m["shapes"] = {"A": [1, 3], "B": [2, 2, 1], "C": [1], "D": [3]}
    m["truncation"] = {
        "applied": True,
        "n_states_full": 3,
        "n_states_kept": 2,
        "kept_state_indices": [0, 2],
        "kept_state_ids": ["first", "third"],
    }
    assert _matrix_summary(m, state, 0) == "pass"
    for key, bad in (
        ("applied", 1),
        ("n_states_full", 2),
        ("n_states_kept", 1),
        ("kept_state_indices", [2, 0]),
        ("kept_state_indices", [0, 0]),
        ("kept_state_indices", [0, 3]),
        ("kept_state_ids", ["first", "unknown"]),
        ("kept_state_ids", ["first", "first"]),
    ):
        changed = {**m, "truncation": {**m["truncation"], key: bad}}
        assert _matrix_summary(changed, state, 0) == "fail"
    m["shapes"]["D"] = [2]
    assert _matrix_summary(m, state, 0) == "fail"
