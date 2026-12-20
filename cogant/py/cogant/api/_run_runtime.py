"""Reconcile runtime observations and graph records without following recorded paths."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any, Literal, TypeGuard

from cogant.api._run_diagnostics import obj, same_json
from cogant.api._run_graph import weak_components

type Record = dict[str, Any]
type Result = Literal["pass", "fail", "missing"]


def cache_evidence(meta: Record, config: Record) -> Result:
    """A miss reparses the full inventory. Deleted files can outnumber survivors."""
    since = config.get("incremental_since")
    if not since:
        return "fail" if "incremental_stats" in meta else "pass"
    stats = obj(meta.get("incremental_stats"))
    if not {"enabled", "since", "cache_hit", "files_total", "files_reparsed"} <= stats.keys():
        return "missing"
    if (
        stats["enabled"] is not True
        or stats["since"] != since
        or type(stats["cache_hit"]) is not bool
    ):
        return "fail"
    for key in ("files_total", "files_reparsed", "files_changed"):
        if key in stats and (type(stats[key]) is not int or stats[key] < 0):
            return "fail"
    if stats["cache_hit"]:
        if "files_changed" not in stats:
            return "missing"
        if (
            stats["files_changed"]
            or stats["files_reparsed"]
            or stats.get("reason")
            or config.get("upstream_gnn_pipeline")
            or config.get("upstream_gnn_validation")
        ):
            return "fail"
    elif stats["files_reparsed"] != stats["files_total"]:
        return "fail"
    return "pass"


def full_cache_hit(meta: Record, config: Record) -> bool:
    """A full hit restores saved stages but never runs graph extraction again."""
    return (
        obj(meta.get("incremental_stats")).get("cache_hit") is True
        and cache_evidence(meta, config) == "pass"
    )


def _digest(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def _coverage_log(row: Record) -> Result:
    """SQLite coverage identity includes the presence and contents of its WAL."""
    wal = obj(row.get("wal"))
    if wal.get("state") not in ("absent", "present"):
        return "missing"
    if wal.get("path") != row["resolved_path"] + "-wal":
        return "fail"
    if wal["state"] == "absent":
        return "fail" if "sha256" in wal else "pass"
    return "pass" if _digest(wal.get("sha256")) else "missing"


def dynamic_inputs(
    meta: Record, results: Record, outcomes: Record, config: Record
) -> tuple[Result, str]:
    """Distinguish planned skips, no inputs, and successful enrichment."""
    evidence = meta.get("dynamic_evidence")
    result = obj(results.get("dynamic"))
    outcome = outcomes.get("dynamic")
    skipped = config.get("skip_stages")
    if not isinstance(evidence, dict) or not isinstance(skipped, list):
        return "missing", "unknown"
    if outcome is None:
        return ("fail", "unknown") if evidence or result else ("pass", "not_requested")
    if outcome == "skipped":
        if result.get("status", "skipped") != "skipped" or any(
            result.get(k)
            for k in (
                "error",
                "errors",
                "trace_path",
                "coverage_path",
                "evidence_sources",
                "trace_nodes_enriched",
                "coverage_nodes_enriched",
            )
        ):
            return "fail", "unknown"
    if config.get("skip_dynamic") or "dynamic" in skipped:
        if evidence or outcome != "skipped":
            return "fail", "unknown"
        if config.get("skip_dynamic") and result.get("reason") != "skip_dynamic=True":
            return "missing", "unknown"
        return "pass", "disabled"
    if evidence.keys() != {"coverage", "trace"}:
        return "missing", "unknown"
    plugin = obj(obj(config.get("plugins")).get("dynamic"))
    observed = []
    for name in ("coverage", "trace"):
        row = obj(evidence.get(name))
        path = row.get("path")
        field = name + "_path"
        requested = config.get(field) or plugin.get(field)
        if path is None:
            if (
                requested
                or row != {"path": None, "state": "absent"}
                or result.get(field) is not None
            ):
                return "fail", "unknown"
            continue
        if (
            not isinstance(path, str)
            or not path
            or row.get("state") != "present"
            or not _digest(row.get("sha256"))
        ):
            return "missing", "unknown"
        if not isinstance(row.get("resolved_path"), str) or not row["resolved_path"]:
            return "missing", "unknown"
        if path != result.get(field):
            return "fail", "unknown"
        if name == "coverage" and not path.lower().endswith(".xml"):
            wal_status = _coverage_log(row)
            if wal_status != "pass":
                return wal_status, "unknown"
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


_ENRICHMENT = {
    "coverage": {"coverage_hits", "branch_coverage"},
    "trace": {"call_count", "avg_duration_ms", "is_hot_path"},
}


def _node_metadata(left: Record, right: Record, dynamic: str, counts: Counter[str]) -> bool:
    before, after = left.get("metadata"), right.get("metadata")
    if not isinstance(before, dict) or not isinstance(after, dict):
        return False
    enriched = after.keys() - before.keys()
    for source, keys in _ENRICHMENT.items():
        if keys & enriched:
            if source not in dynamic or not keys <= enriched:
                return False
            counts[source] += 1
            enriched -= keys
    return not enriched and all(k in after and same_json(v, after[k]) for k, v in before.items())


def _created_at(record: Record) -> str | None:
    # Datetime.isoformat in the node summary uses T. The artifact uses a space.
    value = record.get("created_at")
    return value.replace(" ", "T", 1) if isinstance(value, str) else None


def _weight(value: object) -> TypeGuard[float | int]:
    return type(value) in (float, int)


def _edge_matches(left: Record, right: Record, dynamic: str) -> bool:
    """Trace enrichment may strengthen an existing call and append its source once."""
    weight, updated = left.get("weight"), right.get("weight")
    sources = left.get("evidence_sources")
    observed = right.get("evidence_sources")
    if (
        not _weight(weight)
        or not _weight(updated)
        or not isinstance(sources, list)
        or not isinstance(observed, list)
    ):
        return False
    if sources == observed and weight == updated:
        return True
    return bool(
        "trace" in dynamic
        and left["kind"] == "calls"
        and updated >= weight
        and "dynamic_trace" not in sources
        and observed == [*sources, "dynamic_trace"]
    )


def _trace_call(edge: Record, nodes: Record) -> bool:
    for field in ("source_id", "target_id"):
        key = edge.get(field)
        if not isinstance(key, str) or obj(nodes.get(key)).get("kind") not in (
            "function",
            "method",
        ):
            return False
    weight = edge.get("weight")
    return bool(
        edge.get("kind") == "calls"
        and edge.get("metadata") == {"source": "dynamic_trace"}
        and edge.get("evidence_sources") == ["dynamic_trace"]
        and _weight(weight)
        and weight > 0
    )


def graph_records(
    stage: Record, artifacts: Record, dynamic: str, observation: Record | None = None
) -> Result:
    """Check the original graph before any trace-only CALLS edges were added."""
    graph = obj(artifacts.get("_program_graph"))
    stats = obj(stage.get("statistics"))
    metadata = obj(stage.get("metadata"))
    final = obj(graph.get("metadata"))
    keys = ("repo_uri", "version", "languages")
    if any(k not in metadata or k not in final for k in keys):
        return "missing"
    if any(metadata[k] != final[k] for k in keys):
        return "fail"
    enriched: Counter[str] = Counter()
    for table, fields in (
        ("nodes", ("id", "kind", "name", "qualified_name", "language", "path", "source_range")),
        ("edges", ("id", "kind", "source_id", "target_id", "metadata")),
    ):
        before, after = stage.get(table), graph.get(table)
        total = stats.get("total_" + table)
        if not isinstance(before, dict) or not isinstance(after, dict) or type(total) is not int:
            return "missing"
        if total != len(before) or not before.keys() <= after.keys():
            return "fail"
        kinds: Counter[str] = Counter()
        for key, record in before.items():
            left, right = obj(record), obj(after[key])
            if left.get("id") != key or not key or not isinstance(left.get("kind"), str):
                return "fail"
            if any(
                field not in left or field not in right or not same_json(left[field], right[field])
                for field in fields
            ):
                return "fail"
            if _created_at(left) != _created_at(right):
                return "fail"
            if table == "nodes":
                if not _node_metadata(left, right, dynamic, enriched):
                    return "fail"
                if (
                    not isinstance(left.get("qualified_name"), str)
                    or not left["qualified_name"].strip()
                ):
                    return "missing"
            elif not _edge_matches(left, right, dynamic) or any(
                not isinstance(left.get(k), str) or left[k] not in stage["nodes"]
                for k in ("source_id", "target_id")
            ):
                return "fail"
            kinds[left["kind"]] += 1
        counts = stats.get(table + "_by_kind")
        if not isinstance(counts, dict):
            return "missing"
        if counts != dict(kinds) or any(type(v) is not int for v in counts.values()):
            return "fail"
        for key in after.keys() - before.keys():
            edge = obj(after[key])
            if (
                table != "edges"
                or dynamic not in ("trace", "coverage_and_trace")
                or edge.get("id") != key
                or not _trace_call(edge, stage["nodes"])
            ):
                return "fail"
    if observation is not None and dynamic in ("trace", "coverage", "coverage_and_trace"):
        if "graph" not in observation:
            return "missing"
        if not same_json(observation["graph"], graph) or observation.get(
            "evidence_sources"
        ) != final.get("evidence_sources"):
            return "fail"
        for source in _ENRICHMENT:
            count = observation.get(source + "_nodes_enriched")
            if type(count) is not int or count != enriched[source]:
                return "fail"
    if "connected_components" not in stats:
        return "missing"
    expected = stats["connected_components"]
    if type(expected) is not int or expected != weak_components(
        stage["nodes"], ((e["source_id"], e["target_id"]) for e in stage["edges"].values())
    ):
        return "fail"
    return "pass"


def mapping_records(artifacts: Record) -> Result:
    """Require the mapping fields used by the current translation engine."""
    table = artifacts.get("_semantic_mappings")
    if not isinstance(table, dict):
        return "missing"
    for key, raw in table.items():
        record = obj(raw)
        refs = record.get("graph_fragment_node_ids")
        if record.get("id") != key or not isinstance(refs, list) or not refs:
            return "fail"
        score = record.get("confidence_score")
        if not isinstance(score, (float, int)) or isinstance(score, bool) or not 0 <= score <= 1:
            return "fail"
    return "pass"
