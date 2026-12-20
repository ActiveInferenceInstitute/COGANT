"""Check a saved Bundle without opening any path selected by its producer.

This checks consistency, not authorship. Source and rule digests are compared
between records. Only the caller's explicit export root permits file reads.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import Any, Literal

from cogant.api._run_exports import check_disk
from cogant.api.bundle import Bundle, StageOutcome
from cogant.config.pipeline import PipelineConfig
from cogant.pipeline import RUNNER_STAGES
from cogant.tools.organize_example_outputs import _dest_for_file

type _Record = dict[str, Any]
type _Status = Literal["pass", "fail", "missing", "unchecked"]

_PRODUCED = {
    "ingest": "repo_snapshot",
    "static": "parsed_modules_detail",
    "normalize": "normalized_facts",
    "graph": "_program_graph",
    "translate": "_semantic_mappings",
    "statespace": "_state_space_model",
    "process": "_process_model",
    "export": "export_paths",
}


def _mapping(value: Any) -> _Record:
    return value if isinstance(value, dict) else {}


def _digest(value: Any) -> str:
    # Bundle.artifact_manifest hashes the standard JSON spacing. Parser
    # capabilities use the compact encoding from PipelineRunner instead.
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _sha(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def _agreement(*values: Any) -> _Status:
    present = [v for v in values if v is not None]
    if any(v != present[0] for v in present):
        return "fail"
    return "pass" if len(present) == len(values) else "missing"


def _identity(meta: _Record, manifest: _Record, field: str) -> _Status:
    recorded = (
        _mapping(manifest.get("source_identity")).get("content_digest")
        if field == "source_content_digest"
        else manifest.get(field)
    )
    result = _agreement(meta.get(field), recorded)
    return "fail" if result == "pass" and not _sha(recorded) else result


def _stages(bundle: _Record, meta: _Record, manifest: _Record, config: _Record) -> _Status:
    outcomes = _mapping(bundle.get("stage_outcomes"))
    results = _mapping(bundle.get("stage_results"))
    if (
        bundle.get("errors")
        or manifest.get("errors")
        or "failed" in outcomes.values()
        or manifest.get("pipeline_status") == "failed"
    ):
        return "fail"
    if bundle.get("errors") != [] or manifest.get("errors") != [] or not outcomes:
        return "missing"
    consistency = _agreement(outcomes, meta.get("stage_outcomes"), manifest.get("stage_outcomes"))
    if consistency != "pass":
        return consistency
    if not {"stages", "skip_stages", "skip_dynamic", "dry_run", "layout_output"} <= config.keys():
        return "missing"
    try:
        typed = {key: StageOutcome(value) for key, value in outcomes.items()}
        plan = PipelineConfig.model_validate(config, strict=True)
    except (TypeError, ValueError):
        return "fail"
    actual = Bundle(target="", stage_outcomes=typed).pipeline_status.value
    status = _agreement(
        actual, manifest.get("pipeline_status"), bundle.get("pipeline_status", actual)
    )
    if status != "pass":
        return status
    if set(outcomes) != set(plan.stages) or results.keys() - outcomes.keys():
        return "fail"
    if plan.dry_run:
        return "missing"
    skipped = set(plan.skip_stages)
    if plan.skip_dynamic:
        skipped.add("dynamic")
    incomplete = not (set(RUNNER_STAGES) - {"dynamic"}) <= outcomes.keys()
    for name, outcome in typed.items():
        result = _mapping(results.get(name))
        if outcome == StageOutcome.SKIPPED:
            if name != "dynamic":
                incomplete = True
            if result and result.get("skipped") is not True:
                return "fail"
            continue
        if name in skipped or result.get("passed") is False or result.get("error"):
            return "fail"
        if result.get("status", outcome) != outcome:
            return "fail"
        if not result.get("type") or outcome != StageOutcome.SUCCESS:
            incomplete = True
        elif result.get("available") is False or any(
            result.get(flag)
            for flag in ("errors", "partial", "degraded", "unavailable", "skipped", "dry_run")
        ):
            return "fail"
    return "missing" if incomplete else "pass"


def _dynamic(
    meta: _Record, results: _Record, outcomes: _Record, config: _Record
) -> tuple[_Status, str]:
    """Separate a configured skip, automatic absence, and observed runtime inputs."""
    evidence = meta.get("dynamic_evidence")
    result = _mapping(results.get("dynamic"))
    outcome = outcomes.get("dynamic")
    skipped = config.get("skip_stages")
    if not isinstance(evidence, dict) or not isinstance(skipped, list):
        return "missing", "unknown"
    if outcome is None:
        return ("fail", "unknown") if evidence else ("pass", "not_requested")
    if config.get("skip_dynamic") or "dynamic" in skipped:
        if evidence or outcome != "skipped":
            return "fail", "unknown"
        return "pass", "disabled"
    if evidence.keys() != {"coverage", "trace"}:
        return "missing", "unknown"
    observed = []
    for name in ("coverage", "trace"):
        row = _mapping(evidence.get(name))
        path = row.get("path")
        if path is None:
            if row != {"path": None, "state": "absent"} or result.get(name + "_path") is not None:
                return "fail", "unknown"
            continue
        if (
            not isinstance(path, str)
            or row.get("state") != "present"
            or not _sha(row.get("sha256"))
        ):
            return "missing", "unknown"
        if path != result.get(name + "_path"):
            return "fail", "unknown"
        observed.append(name)
    if not observed:
        if (
            outcome != "skipped"
            or result.get("skipped") is not True
            or result.get("reason") != "no dynamic data available"
        ):
            return "fail", "unknown"
        return "pass", "no_data"
    if outcome != "success" or result.get("evidence_sources") != [
        "dynamic_" + name for name in observed
    ]:
        return "fail", "unknown"
    return "pass", "_and_".join(observed)


def _graph_records(stage: _Record, artifacts: _Record, dynamic: str) -> _Status:
    """Compare stable graph identities while permitting recorded trace enrichment."""
    graph = _mapping(artifacts.get("_program_graph"))
    stats = _mapping(stage.get("statistics"))
    for table, fields in (
        ("nodes", ("id", "kind", "qualified_name", "path")),
        ("edges", ("id", "kind", "source_id", "target_id")),
    ):
        before, after = stage.get(table), graph.get(table)
        total = stats.get("total_" + table)
        if not isinstance(before, dict) or not isinstance(after, dict) or type(total) is not int:
            return "missing"
        if total != len(before) or not before.keys() <= after.keys():
            return "fail"
        for key, record in before.items():
            left, right = _mapping(record), _mapping(after[key])
            if any(left.get(field) != right.get(field) for field in fields):
                return "fail"
        for key in after.keys() - before.keys():
            edge = _mapping(after[key])
            if (
                table != "edges"
                or dynamic not in ("trace", "coverage_and_trace")
                or edge.get("kind") != "calls"
                or "dynamic_trace" not in edge.get("evidence_sources", [])
            ):
                return "fail"
    return "pass"


def _input(bundle: _Record, ingest: _Record, snapshot: _Record) -> _Status:
    target = bundle.get("target")
    if not isinstance(target, str) or not target.strip():
        return "missing"
    files = snapshot.get("files")
    if not isinstance(files, list) or not files:
        return "missing"
    if type(ingest.get("file_count")) is not int or ingest["file_count"] != len(files):
        return "fail" if "file_count" in ingest else "missing"
    return _agreement(target, ingest.get("target"))


def _frontends(ingest: _Record, graph: _Record, snapshot: _Record) -> _Status:
    """Rebuild ingestion counts and the Python-native graph's omitted file list."""
    files = snapshot.get("files")
    if not isinstance(files, list) or not files:
        return "missing"
    languages: Counter[str] = Counter()
    expected: Counter[tuple[str, str]] = Counter()
    for item in files:
        file = _mapping(item)
        if "language" not in file:
            return "missing"
        language = file["language"]
        if language is None:
            continue
        if not isinstance(language, str) or not language:
            return "missing"
        languages[language] += 1
        if language != "python":
            path = file.get("relative_path", file.get("path"))
            if not isinstance(path, str) or not path:
                return "missing"
            expected[language, path] += 1

    counts = ingest.get("language_distribution")
    if isinstance(counts, dict) and (
        any(type(n) is not int for n in counts.values()) or counts != dict(languages)
    ):
        return "fail"
    skipped = graph.get("skipped_files")
    if not isinstance(skipped, list):
        return "missing"
    observed: Counter[tuple[str, str]] = Counter()
    for item in skipped:
        row = _mapping(item)
        language, path = row.get("language"), row.get("path")
        if not isinstance(language, str) or not isinstance(path, str):
            return "missing"
        observed[language, path] += 1
    if observed != expected:
        return "fail"
    return "pass" if isinstance(counts, dict) else "missing"


def _models(results: _Record, artifacts: _Record) -> _Status:
    """Stage summaries must describe the exact IDs in the saved model tables."""
    state = _mapping(artifacts.get("_state_space_model"))
    process = _mapping(artifacts.get("_process_model"))
    incomplete = False
    for stage, field, table, count in (
        ("translate", "mapping_ids", artifacts.get("_semantic_mappings"), "mapping_count"),
        ("statespace", "states", state.get("variables"), None),
        ("statespace", "observations", state.get("observations"), None),
        ("statespace", "actions", state.get("actions"), None),
        ("statespace", "policies", state.get("preferences"), None),
        ("process", "stages", process.get("stages"), "stage_count"),
        ("process", "dependencies", process.get("connections"), None),
    ):
        result = _mapping(results.get(stage))
        ids = result.get(field)
        if not isinstance(table, dict):
            incomplete = True
            continue
        if count is not None:
            if count not in result:
                incomplete = True
            elif type(result[count]) is not int or result[count] != len(table):
                return "fail"
        if not isinstance(ids, list) or not all(isinstance(key, str) for key in ids):
            incomplete = True
        elif len(ids) != len(table) or set(ids) != table.keys():
            return "fail"
    return "missing" if incomplete else "pass"


def _issues(result: _Record) -> _Status:
    checks = _mapping(result.get("checks"))
    issues = result.get("issues")
    if checks.get("error_count") or result.get("passed") is False:
        return "fail"
    if not isinstance(issues, list):
        return "missing"
    severities = [_mapping(issue).get("severity") for issue in issues]
    if "error" in severities:
        return "fail"
    total = checks.get("issue_count")
    # run_validate saves the first 50 issues but counts every issue and error.
    if type(total) is int and len(issues) != min(total, 50):
        return "fail"
    if (
        type(total) is not int
        or type(checks.get("error_count")) is not int
        or any(severity not in ("warning", "info") for severity in severities)
        or result.get("passed") is not True
        or result.get("dry_run")
    ):
        return "missing"
    return "pass"


def _upstream(result: _Record, artifacts: _Record, config: _Record) -> _Status:
    reported = _mapping(result.get("upstream_pipeline"))
    summary = _mapping(artifacts.get("upstream_pipeline_summary"))
    steps = artifacts.get("upstream_pipeline_steps")
    present = "upstream_pipeline" in result or bool(
        {"upstream_pipeline_summary", "upstream_pipeline_steps"} & artifacts.keys()
    )
    if not present:
        return "missing" if config.get("upstream_gnn_pipeline") else "pass"
    if reported and summary and _digest(reported) != _digest(summary):
        return "fail"
    evidence = reported or summary
    if evidence.get("error") or evidence.get("failure_count") or evidence.get("available") is False:
        return "fail"
    embedded = evidence.get("steps")
    if (
        isinstance(steps, list)
        and isinstance(embedded, list)
        and _digest(steps) != _digest(embedded)
    ):
        return "fail"
    entries = embedded if isinstance(embedded, list) else steps
    if not isinstance(entries, list):
        return "missing"
    successes = [_mapping(entry).get("success") for entry in entries]
    count = evidence.get("success_count")
    if any(ok is False for ok in successes) or (type(count) is int and count != len(entries)):
        return "fail"
    if (
        not reported
        or not summary
        or evidence.get("available") is not True
        or type(evidence.get("failure_count")) is not int
        or type(count) is not int
        or not isinstance(steps, list)
        or not isinstance(embedded, list)
        or not entries
        or not all(ok is True for ok in successes)
    ):
        return "missing"
    return "pass"


def _validation(result: _Record, artifacts: _Record, config: _Record) -> _Status:
    statuses = [_issues(result), _upstream(result, artifacts, config)]
    gnn = _mapping(result.get("gnn_validation"))
    if gnn.get("valid") is False or gnn.get("error") or gnn.get("error_count"):
        return "fail"
    if "_gnn_package_dir" in artifacts or gnn:
        if gnn.get("valid") is not True or type(gnn.get("error_count")) is not int:
            statuses.append("missing")
        statuses.append(_agreement(gnn.get("package_dir"), artifacts.get("_gnn_package_dir")))
    if "fail" in statuses:
        return "fail"
    return "missing" if "missing" in statuses else "pass"


def _artifacts(
    artifacts: _Record, manifest: _Record, outcomes: _Record, exports: _Record
) -> _Status:
    records = manifest.get("artifact_digests")
    if not artifacts or not isinstance(records, list) or not records:
        return "missing"
    seen: set[str] = set()
    for record in records:
        row = _mapping(record)
        key = row.get("key")
        if not isinstance(key, str) or key in seen or key not in artifacts or "error" in row:
            return "fail"
        seen.add(key)
        value = artifacts[key]
        if "sha256" not in row or not row.get("kind"):
            return "missing"
        if not _sha(row.get("sha256")):
            return "fail"
        if "path" in row or key == "_gnn_package_dir":
            if not isinstance(value, str) or row.get("path") != value:
                return "fail"
            evidence = _mapping(exports.get(value))
            if not evidence:
                return "missing"
            if key == "_gnn_package_dir" and evidence.get("kind") != "directory":
                return "fail"
            if any(evidence.get(field) != row.get(field) for field in ("sha256", "size_bytes")):
                return "fail"
        elif _digest(value) != row["sha256"] or row.get("value", value) != value:
            return "fail"
    if seen != artifacts.keys():
        return "fail"
    if any(
        artifacts.get(key) is None
        for stage, key in _PRODUCED.items()
        if outcomes.get(stage) == "success"
    ):
        return "missing"
    return "pass"


def _export_paths(
    config: _Record, result: _Record, artifacts: _Record, exports: _Record
) -> tuple[_Status, dict[PurePosixPath, _Record]]:
    paths = result.get("artifacts")
    base = result.get("output_dir")
    if not paths or not exports or not isinstance(base, str) or not base.strip():
        return "missing", {}
    if not isinstance(paths, list) or any(not isinstance(name, str) for name in paths):
        return "fail", {}
    if (
        paths != artifacts.get("export_paths")
        or len(paths) != len(exports)
        or set(paths) != exports.keys()
        or base != config.get("output_dir")
    ):
        return "fail", {}
    # Recorded absolute roots are labels. Derive a lexical suffix, never
    # resolve a recorded path or search other directories for the same name.
    relative: dict[PurePosixPath, _Record] = {}
    for name in paths:
        if "\\" in name or "\x00" in name or ".." in PurePosixPath(name).parts:
            return "fail", {}
        try:
            suffix = PurePosixPath(name).relative_to(PurePosixPath(base))
        except ValueError:
            return "fail", {}
        if not suffix.parts or suffix in relative or suffix.is_absolute():
            return "fail", {}
        record = _mapping(exports[name])
        size = record.get("size_bytes")
        if "error" in record or type(size) is not int or size < 0 or not _sha(record.get("sha256")):
            return "fail", {}
        if record.get("kind") not in ("file", "directory"):
            return "missing", {}
        relative[suffix] = record
    return "pass", relative


def audit_integrity(bundle: dict[str, Any], *, export_root: Path | None = None) -> dict[str, Any]:
    """Reconcile a saved Bundle and optionally check the caller's relocated exports.

    A recorded run has matching in-document evidence. Verification additionally
    requires a byte check of every declared export. Neither result re-runs the
    analyzer, verifies the source tree, or authenticates the producer.
    """
    checks: list[dict[str, str]] = []

    def check(code: str, status: _Status, subject: str) -> None:
        message = {
            "pass": "agrees with the evidence",
            "fail": "is inconsistent or failed",
            "missing": "is incomplete or unsupported",
            "unchecked": "was not checked",
        }[status]
        checks.append({"code": code, "status": status, "message": f"{subject} {message}."})

    meta = _mapping(bundle.get("metadata"))
    manifest = _mapping(meta.get("artifact_manifest"))
    config = _mapping(meta.get("config"))
    results = _mapping(bundle.get("stage_results"))
    outcomes = _mapping(bundle.get("stage_outcomes"))
    artifacts = _mapping(bundle.get("artifacts"))
    exports = _mapping(manifest.get("export_digests"))
    checked = 0
    disk_checks: list[_Record] = []
    dynamic = "unknown"
    if manifest.get("schema_version") != "1.0":
        check("manifest", "missing", "Manifest version")
        if bundle.get("errors") or "failed" in outcomes.values():
            check("stages", "fail", "Pipeline")
    else:
        try:
            check(
                "configuration",
                _agreement(
                    _digest(config) if config else None, manifest.get("configuration_digest")
                ),
                "Configuration",
            )
            check("stages", _stages(bundle, meta, manifest, config), "Stage plan")
            check(
                "validation",
                _validation(_mapping(results.get("validate")), artifacts, config),
                "Validation",
            )
            ingest = _mapping(results.get("ingest"))
            graph = _mapping(results.get("graph"))
            runtime, dynamic = _dynamic(meta, results, outcomes, config)
            check("dynamic", runtime, "Dynamic evidence")
            check("graph", _graph_records(graph, artifacts, dynamic), "Graph summary")
            snapshot = _mapping(artifacts.get("repo_snapshot"))
            source = _mapping(manifest.get("source_identity"))
            check(
                "target",
                _agreement(
                    manifest.get("target"),
                    source.get("target"),
                    ingest.get("root"),
                    snapshot.get("root_path"),
                ),
                "Source identity",
            )
            check("input", _input(bundle, ingest, snapshot), "Analysis target")
            check("frontends", _frontends(ingest, graph, snapshot), "Frontend coverage")
            check("models", _models(results, artifacts), "Model summary")
            check("source", _identity(meta, manifest, "source_content_digest"), "Source digest")
            check("rules", _identity(meta, manifest, "rule_digest"), "Rule digest")
            check("parser", _identity(meta, manifest, "parser_digest"), "Parser digest")
            capabilities = _mapping(meta.get("parser_capabilities"))
            parser = _agreement(
                capabilities or None,
                manifest.get("parser_capabilities"),
                meta.get("graph_capability_report"),
                graph.get("parser_capabilities"),
            )
            if capabilities and meta.get("parser_digest") is not None:
                encoded = json.dumps(
                    capabilities, sort_keys=True, separators=(",", ":"), allow_nan=False
                ).encode()
                if hashlib.sha256(encoded).hexdigest() != meta["parser_digest"]:
                    parser = "fail"
            check("capabilities", parser, "Parser capability report")
            check(
                "artifacts",
                _artifacts(artifacts, manifest, outcomes, exports),
                "Artifact inventory",
            )
            status, paths = _export_paths(
                config, _mapping(results.get("export")), artifacts, exports
            )
            check("exports", status, "Export inventory")
            if status == "pass":
                layout = bool(config.get("layout_output"))
                required = (
                    "program_graph.json",
                    "state_space.json",
                    "process_model.json",
                    "gnn_model.json",
                )
                expected = {
                    PurePosixPath((_dest_for_file(name) or ".") if layout else ".", name)
                    for name in required
                }
                coverage: _Status = "pass" if expected <= paths.keys() else "missing"
                if not artifacts.get("_gnn_package_dir") or not artifacts.get(
                    "_gnn_package_manifest"
                ):
                    coverage = "missing"
                check("layout", coverage, "Core export set")
                if export_root is not None:
                    status, checked, disk_checks = check_disk(export_root, paths)
                    check("disk", status, "Export content")
        except (TypeError, ValueError, OverflowError, RecursionError):
            check("encoding", "fail", "Bundle encoding")
    if not any(row["code"] == "disk" for row in checks):
        check("disk", "unchecked", "Export content")
    statuses = {row["status"] for row in checks}
    verdict = "verified" if checked and checked == len(exports) else "recorded"
    if "fail" in statuses:
        verdict = "invalid"
    elif "missing" in statuses:
        verdict = "incomplete"
    return {
        "status": verdict,
        "checks": checks,
        "artifact_count": len(artifacts),
        "export_count": len(exports),
        "checked_exports": checked,
        "export_checks": disk_checks,
        "dynamic": dynamic,
    }
