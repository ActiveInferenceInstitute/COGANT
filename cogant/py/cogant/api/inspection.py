"""Inspect a saved run, independently of the original checkout or live pipeline."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import stat
from pathlib import Path
from typing import Any, NoReturn

from cogant.api._run_consistency import quality_gaps
from cogant.api._run_diagnostics import model_dimensions, obj, parser_evidence, stage_rows
from cogant.api._run_graph import compare_graphs, summarize_graph
from cogant.api._run_integrity import audit_integrity

type Record = dict[str, Any]
_MAX_BYTES = 64 * 1024 * 1024
_PRIORITY = ("verified", "recorded", "incomplete", "invalid")


def _unique(pairs: list[tuple[str, Any]]) -> Record:
    result: Record = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _nonfinite(_: str) -> NoReturn:
    raise ValueError("non-finite value")


def _number(raw: str) -> float:
    value = float(raw)
    if not math.isfinite(value):
        _nonfinite(raw)
    return value


def _read(path: Path) -> tuple[Record, str]:
    if path.is_symlink() or any(parent.is_symlink() for parent in path.absolute().parents):
        raise ValueError("Choose a regular bundle file or directory, without symlinks.")
    if path.is_dir():
        flat, organized = path / "bundle.json", path / "data" / "bundle.json"
        if organized.parent.is_symlink() or flat.is_symlink() or organized.is_symlink():
            raise ValueError("Choose the bundle file explicitly, without symlinks.")
        candidates = [p for p in (flat, organized) if p.is_file()]
        if len(candidates) != 1:
            raise ValueError(
                "Expected one bundle.json or data/bundle.json. Specify the file explicitly."
            )
        path = candidates[0]
    try:
        original = path.stat(follow_symlinks=False)
    except FileNotFoundError as exc:
        raise ValueError("The bundle must be a readable regular JSON file.") from exc
    if not stat.S_ISREG(original.st_mode):
        raise ValueError("The bundle must be a readable regular JSON file.")
    if original.st_size > _MAX_BYTES:
        raise ValueError("A bundle may contain at most 64 MiB.")
    flags = (
        os.O_RDONLY
        | getattr(os, "O_BINARY", 0)
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_NOFOLLOW_ANY", getattr(os, "O_NOFOLLOW", 0))
    )
    with os.fdopen(os.open(path, flags), "rb") as stream:
        current = os.fstat(stream.fileno())
        if not stat.S_ISREG(current.st_mode) or not os.path.samestat(original, current):
            raise ValueError("Bundle changed during inspection.")
        raw = stream.read(_MAX_BYTES + 1)
        end = os.fstat(stream.fileno())
        if end.st_size != len(raw) or end.st_mtime_ns != current.st_mtime_ns:
            raise ValueError("Bundle changed during inspection.")
    if len(raw) > _MAX_BYTES:
        raise ValueError("A bundle may contain at most 64 MiB.")
    try:
        data = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique,
            parse_constant=_nonfinite,
            parse_float=_number,
        )
    except (ValueError, RecursionError) as exc:
        raise ValueError("Expected valid UTF-8 JSON with unique keys and finite numbers.") from exc
    if (
        not isinstance(data, dict)
        or not {"artifacts", "stage_results", "stage_outcomes"} & data.keys()
    ):
        raise ValueError("Expected a COGANT bundle object with artifacts or stage evidence.")
    return data, hashlib.sha256(raw).hexdigest()


def _identities(bundle: Record) -> dict[str, str | None]:
    meta = obj(bundle.get("metadata"))
    manifest = obj(meta.get("artifact_manifest"))
    values = {
        "source": meta.get("source_content_digest"),
        "configuration": manifest.get("configuration_digest"),
        "parser": meta.get("parser_digest"),
        "rules": meta.get("rule_digest"),
    }
    return {
        k: v if isinstance(v, str) and re.fullmatch(r"[a-f0-9]{64}", v) else None
        for k, v in values.items()
    }


def _summarize(bundle: Record, digest: str, root: Path | None) -> Record:
    integrity = audit_integrity(bundle, export_root=root)
    graph = summarize_graph(bundle)
    gaps = []
    if not graph["available"]:
        gaps.append("graph_unavailable")
    if not graph["mappings_available"]:
        gaps.append("mappings_unavailable")
    for field in ("node_kinds", "edge_kinds", "roles", "confidence_tiers"):
        if "unknown" in graph[field]:
            gaps.append("unknown_" + field)
    if graph["dangling_edges"] or graph["dangling_mappings"]:
        integrity["status"] = "invalid"
        gaps.append("dangling_references")
    if gaps and integrity["status"] != "invalid":
        integrity["status"] = "incomplete"
    gaps.extend(quality_gaps(obj(bundle.get("stage_results")), obj(bundle.get("artifacts"))))
    parsers = parser_evidence(bundle)
    return {
        "bundle_sha256": digest,
        "identities": _identities(bundle),
        "integrity": integrity,
        "graph": graph,
        "stages": stage_rows(bundle),
        "parsers": parsers,
        "dimensions": model_dimensions(bundle),
        "gaps": gaps + parsers["gaps"],
    }


def _comparison(old: Record, new: Record, baseline: Record, candidate: Record) -> Record:
    delta = compare_graphs(old, new)
    identities = {}
    for key, current in candidate["identities"].items():
        previous = baseline["identities"][key]
        identities[key] = (
            "unknown"
            if not previous or not current
            else ("same" if previous == current else "changed")
        )
    delta["identities"] = identities
    delta["dimension_changes"] = {
        name: (
            count - baseline["dimensions"][name]
            if count is not None and baseline["dimensions"][name] is not None
            else None
        )
        for name, count in candidate["dimensions"].items()
    }
    delta["shared_nodes"] = (
        candidate["graph"]["nodes"] - delta["added_nodes"] if delta["available"] else None
    )
    delta["changed"] = any(
        delta[field]
        for field in (
            "added_nodes",
            "removed_nodes",
            "added_edges",
            "removed_edges",
            "role_changes",
        )
    )
    return delta


def inspect_run(
    path: Path | str,
    *,
    against: Path | str | None = None,
    export_root: Path | str | None = None,
    baseline_root: Path | str | None = None,
) -> dict[str, Any]:
    """Return a JSON-safe report of recorded evidence and optional export checks.

    The first input is the candidate. Comparisons run from the baseline to the
    candidate. Neither bundle supplies permission to open paths. Explicit roots
    opt in to checking disk contents. Contradictions appear in the report, while
    unreadable inputs raise OSError or ValueError. No original source is run.
    """
    if against is None and baseline_root is not None:
        raise ValueError("A baseline export root requires a baseline bundle.")
    data, digest = _read(Path(path))
    candidate = _summarize(data, digest, Path(export_root) if export_root is not None else None)
    runs = [candidate]
    comparison = baseline = None
    if against is not None:
        previous, prior_digest = _read(Path(against))
        baseline = _summarize(
            previous, prior_digest, Path(baseline_root) if baseline_root is not None else None
        )
        comparison = _comparison(previous, data, baseline, candidate)
        runs.append(baseline)
    status = max((r["integrity"]["status"] for r in runs), key=_PRIORITY.index)
    return {
        "schema_version": "1.0",
        "status": status,
        "strict_ready": status == "verified" and all(not run["gaps"] for run in runs),
        "candidate": candidate,
        "baseline": baseline,
        "comparison": comparison,
    }
