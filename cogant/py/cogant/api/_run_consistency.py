"""Reconcile saved producer summaries with their recorded artifact tables.

This module consumes plain JSON values. It never follows a recorded path or
calls an external validator. The parent audit checks the artifact digests.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Literal

from cogant.api._run_diagnostics import obj, same_json

type _Record = dict[str, Any]
type _Status = Literal["pass", "fail", "missing"]

_STAGE_TYPES = {
    "ingest": "ingest",
    "static": "static_analysis",
    "normalize": "normalized",
    "graph": "program_graph",
    "dynamic": "dynamic_enrichment",
    "translate": "gnn_model",
    "statespace": "state_space_model",
    "process": "process_model",
    "export": "export",
    "validate": "validation",
}


def _types(results: _Record) -> _Status:
    incomplete = not results
    for name, result in results.items():
        label = obj(result).get("type")
        if label is None:
            incomplete = True
        elif label != _STAGE_TYPES.get(name):
            return "fail"
    return "missing" if incomplete else "pass"


def _static(stage: _Record, artifacts: _Record) -> _Status:
    files = obj(artifacts.get("repo_snapshot")).get("files")
    modules = artifacts.get("parsed_modules_detail")
    count = obj(stage.get("symbols")).get("python_modules_parsed")
    if not isinstance(modules, list) or not isinstance(files, list):
        return "missing"
    if "modules" not in stage or count is None or "errors" not in stage:
        return "missing"
    if type(count) is not int or count != len(modules) or not same_json(stage["modules"], modules):
        return "fail"
    expected = [obj(f).get("relative_path") for f in files if obj(f).get("language") == "python"]
    actual = [obj(m).get("relative_path") for m in modules]
    if any(not isinstance(path, str) or not path for path in expected + actual):
        return "missing"
    if Counter(expected) != Counter(actual):
        return "fail"
    if stage["errors"] != [] or any(obj(m).get("errors") for m in modules):
        return "fail"
    if any(obj(m).get("errors") != [] for m in modules):
        return "missing"
    return "pass"


def _normalized(stage: _Record, artifacts: _Record) -> _Status:
    facts = artifacts.get("normalized_facts")
    count = stage.get("fact_count")
    if not isinstance(facts, list) or "nodes" not in stage or count is None:
        return "missing"
    if type(count) is not int or count != len(facts) or not same_json(facts, stage["nodes"]):
        return "fail"
    return "pass"


def _translated(stage: _Record, artifacts: _Record, config: _Record) -> _Status:
    mappings = artifacts.get("_semantic_mappings")
    features = stage.get("node_features")
    threshold = stage.get("min_confidence")
    removed = stage.get("filtered_out_count")
    if not isinstance(mappings, dict) or not isinstance(features, list):
        return "missing"
    if threshold is None or removed is None or "min_confidence" not in config:
        return "missing"
    if type(removed) is not int or removed < 0 or type(threshold) not in (int, float):
        return "fail"
    if threshold != config["min_confidence"] or len(features) != len(mappings):
        return "fail"
    seen: set[str] = set()
    for item in features:
        feature = obj(item)
        key = feature.get("id")
        if not isinstance(key, str) or key in seen or key not in mappings:
            return "fail"
        seen.add(key)
        mapping = obj(mappings[key])
        score = mapping.get("confidence_score")
        if not feature.get("kind") or score is None:
            return "missing"
        if mapping.get("kind") != feature["kind"] or type(score) not in (int, float):
            return "fail"
        if not threshold <= score <= 1:
            return "fail"
    return "pass"


def _transition_size(matrix: _Record, variables: _Record) -> int | None:
    """Only B can be truncated. Its indices still refer to the full A/D axis."""
    full = len(variables)
    if matrix.get("truncation") is None:
        return full
    info = obj(matrix["truncation"])
    kept = info.get("n_states_kept")
    indices = info.get("kept_state_indices")
    if (
        info.get("applied") is not True
        or type(info.get("n_states_full")) is not int
        or info["n_states_full"] != full
        or type(kept) is not int
        or not 0 < kept <= full
        or not isinstance(indices, list)
        or len(indices) != kept
        or any(type(i) is not int or not 0 <= i < full for i in indices)
        or indices != sorted(set(indices))
    ):
        return None
    if "kept_state_ids" in info:
        ids = info["kept_state_ids"]
        if (
            not isinstance(ids, list)
            or len(ids) != kept
            or any(not isinstance(i, str) or i not in variables for i in ids)
            or len(set(ids)) != kept
        ):
            return None
    return kept


def _matrix_summary(matrix: _Record, state: _Record, warnings: object) -> _Status:
    """Reconcile the validator's axis counts with the saved model without loading tensors."""
    required = {
        "matrix_keys",
        "dimensions",
        "shapes",
        "effective_dimensions",
        "state_space_dimensions",
        "dimension_alignment",
        "validation_warnings",
        "truncation",
    }
    if not required <= matrix.keys() or warnings is None:
        return "missing"
    messages = matrix["validation_warnings"]
    if (
        type(warnings) is not int
        or not isinstance(messages, list)
        or warnings < len(messages)
        or any(not isinstance(w, str) for w in messages)
    ):
        return "fail"
    if matrix["matrix_keys"] != ["A", "B", "C", "D"]:
        return "fail"
    states = len(state["variables"])
    observations = len(state["observations"])
    actions = len(state["actions"])
    dimensions = {"n_states": states, "n_obs": observations, "n_actions": actions}
    alignment = obj(matrix["dimension_alignment"])
    for key in ("dimensions", "effective_dimensions", "state_space_dimensions"):
        if not same_json(matrix[key], dimensions):
            return "fail"
    for key in ("matrix_dimensions", "state_space_dimensions"):
        if not same_json(alignment.get(key), dimensions):
            return "fail"
    if any(alignment.get(key + "_match") is not True for key in dimensions):
        return "fail"
    kept = _transition_size(matrix, state["variables"])
    if kept is None:
        return "fail"
    shapes = {
        "A": [observations, states],
        "B": [kept, kept, actions],
        "C": [observations],
        "D": [states],
    }
    return "pass" if same_json(matrix["shapes"], shapes) else "fail"


def _package(gnn: _Record, artifacts: _Record) -> _Status:
    details = obj(gnn.get("details"))
    manifest = obj(artifacts.get("_gnn_package_manifest"))
    matrices = obj(details.get("matrices"))
    if matrices.get("present") is False or matrices.get("validation_errors"):
        return "fail"
    if not manifest or "manifest" not in details:
        return "missing"
    if not same_json(details["manifest"], manifest):
        return "fail"
    if manifest.get("package_path") != artifacts.get("_gnn_package_dir"):
        return "fail"
    statuses = details.get("artifact_status")
    if not isinstance(statuses, dict) or not statuses:
        return "missing"
    if any(not isinstance(status, str) or not status for status in statuses.values()):
        return "fail"
    graph = obj(artifacts.get("_program_graph"))
    state = obj(artifacts.get("_state_space_model"))
    for counts, records, keys in (
        (obj(manifest.get("graph_stats")), graph, ("nodes", "edges")),
        (obj(manifest.get("state_space_stats")), state, ("variables", "observations", "actions")),
        (
            manifest,
            {"semantic_mappings_count": artifacts.get("_semantic_mappings")},
            ("semantic_mappings_count",),
        ),
    ):
        for key in keys:
            table = records.get(key)
            if key not in counts or not isinstance(table, dict):
                return "missing"
            if type(counts[key]) is not int or counts[key] != len(table):
                return "fail"
    if matrices.get("present") is not True or matrices.get("validation_errors") != []:
        return "missing"
    return _matrix_summary(matrices, state, gnn.get("warning_count"))


def _rejected(receipt: _Record) -> bool:
    """Propagate explicit source verification failures without re-running a worker."""
    source = obj(receipt.get("source_qualification"))
    for item in (source, obj(source.get("main"))):
        if item.get("ok") is False or item.get("imports_verified") is False:
            return True
    return False


def _syntax(details: _Record, config: _Record) -> _Status:
    # upstream_parse_summary is an optional probe even on core-only installations.
    if "upstream_gnn" not in details and not config.get("upstream_gnn_validation"):
        return "pass"
    syntax = obj(details.get("upstream_gnn"))
    if syntax.get("available") is False or syntax.get("ok") is False or _rejected(syntax):
        return "fail"
    if syntax.get("errors") or syntax.get("skipped_reason"):
        return "fail"
    if (
        syntax.get("available") is not True
        or syntax.get("ok") is not True
        or syntax.get("errors") != []
    ):
        return "missing"
    return "pass"


def _steps(validation: _Record, config: _Record) -> _Status:
    """Check per-step identity and status in addition to the aggregate counters."""
    if "upstream_pipeline" not in validation and not config.get("upstream_gnn_pipeline"):
        return "pass"
    report = obj(validation.get("upstream_pipeline"))
    if _rejected(report):
        return "fail"
    steps = report.get("steps")
    if not isinstance(steps, list) or not steps:
        return "missing"
    from cogant.gnn.upstream_bridge.pipeline import SUCCESS_STATUSES, UPSTREAM_STEP_SCRIPTS

    seen: set[int] = set()
    for raw in steps:
        row = obj(raw)
        index = row.get("step_index")
        if type(index) is not int or not 0 <= index < len(UPSTREAM_STEP_SCRIPTS) or index in seen:
            return "fail"
        seen.add(index)
        if "script" in row and row["script"] != UPSTREAM_STEP_SCRIPTS[index]:
            return "fail"
        if "status" in row and (
            not isinstance(row["status"], str) or row["status"] not in SUCCESS_STATUSES
        ):
            return "fail"
        if row.get("error") or row.get("success") is False:
            return "fail"
    if "executed" in report:
        executed = report["executed"]
        if not isinstance(executed, list) or any(type(i) is not int for i in executed):
            return "fail"
        if len(executed) != len(seen) or set(executed) != seen:
            return "fail"
    return "pass"


def check_summaries(
    results: _Record, artifacts: _Record, config: _Record
) -> list[tuple[str, _Status, str]]:
    """Return one path-free diagnostic for each independent producer contract."""
    if config.get("dry_run") is True:
        return [("summaries", "missing", "Dry run evidence")]
    validation = obj(results.get("validate"))
    gnn = obj(validation.get("gnn_validation"))
    return [
        ("types", _types(results), "Stage result type"),
        ("static", _static(obj(results.get("static")), artifacts), "Parsed module summary"),
        (
            "normalize",
            _normalized(obj(results.get("normalize")), artifacts),
            "Normalized fact summary",
        ),
        (
            "translate",
            _translated(obj(results.get("translate")), artifacts, config),
            "Mapping feature summary",
        ),
        ("package", _package(gnn, artifacts), "Package summary"),
        ("syntax", _syntax(obj(gnn.get("details")), config), "Upstream syntax evidence"),
        ("steps", _steps(validation, config), "Upstream step record"),
    ]


def quality_gaps(results: _Record, artifacts: _Record) -> list[str]:
    """Degraded best-effort output can match its digest but remain unsuitable for strict use."""
    validation = obj(results.get("validate"))
    details = obj(obj(validation.get("gnn_validation")).get("details"))
    manifest = obj(artifacts.get("_gnn_package_manifest"))
    gaps = []
    if artifacts.get("export_warnings"):
        gaps.append("export_warnings")
    if manifest.get("warnings"):
        gaps.append("package_warnings")
    for record in (manifest, details):
        statuses = obj(record.get("artifact_status"))
        if any(status != "success" for status in statuses.values()):
            gaps.append("placeholder_artifacts")
            break
    matrices = obj(details.get("matrices"))
    axes = obj(matrices.get("effective_dimensions"))
    if matrices.get("validation_warnings") or axes.get("n_states") == 0 or axes.get("n_obs") == 0:
        gaps.append("matrix_warnings")
    elif obj(validation.get("gnn_validation")).get("warning_count"):
        gaps.append("validation_warnings")
    pipeline = obj(validation.get("upstream_pipeline"))
    if pipeline:
        steps = pipeline.get("steps")
        if not isinstance(steps, list) or any(not obj(row).get("status") for row in steps):
            gaps.append("missing_step_status")
    return gaps
