"""Condense observations from the run without examining the original repository."""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from cogant.api.bundle import StageOutcome
from cogant.pipeline import RUNNER_STAGES

type Record = dict[str, Any]
_TOKEN = re.compile(r"[a-zA-Z0-9_+#.-]{1,50}")
_OUTCOMES = {v.value for v in StageOutcome}


def same_json(left: Any, right: Any) -> bool:
    """Compare decoded JSON, keeping booleans distinct from integer counters."""
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(
            same_json(value, right[key]) for key, value in left.items()
        )
    if isinstance(left, list):
        return len(left) == len(right) and all(
            same_json(a, b) for a, b in zip(left, right, strict=True)
        )
    return bool(left == right)


def obj(value: Any) -> Record:
    return value if isinstance(value, dict) else {}


def _size(value: Any) -> int | None:
    return len(value) if isinstance(value, list) else None


def _token(value: Any) -> str:
    return value if isinstance(value, str) and _TOKEN.fullmatch(value) else "unknown"


def stage_rows(bundle: Record) -> list[Record]:
    meta = obj(bundle.get("metadata"))
    declared = obj(meta.get("config")).get("stages")
    outcomes = obj(bundle.get("stage_outcomes"))
    timing = obj(meta.get("timing"))
    # Preserve custom stage order. Never let an omitted outcome hide a requested stage.
    names = [n for n in declared if n in RUNNER_STAGES] if isinstance(declared, list) else []
    names += [n for n in RUNNER_STAGES if n in outcomes]
    rows = []
    for name in dict.fromkeys(names):
        status = outcomes.get(name)
        ms = timing.get(name)
        rows.append(
            {
                "name": name,
                "status": status if isinstance(status, str) and status in _OUTCOMES else "unknown",
                "ms": round(ms, 3)
                if isinstance(ms, (int, float))
                and not isinstance(ms, bool)
                and 0 <= ms < 1e15
                and math.isfinite(ms)
                else None,
            }
        )
    return rows


def parser_evidence(bundle: Record) -> Record:
    """Distinguish installed frontends, encountered files and graph omissions."""
    results = obj(bundle.get("stage_results"))
    ingest = obj(results.get("ingest"))
    graph = obj(results.get("graph"))
    static = obj(results.get("static"))
    metadata = obj(bundle.get("metadata"))
    capabilities = obj(metadata.get("parser_capabilities"))
    counts = obj(ingest.get("language_distribution"))
    skipped = graph.get("skipped_files")
    missed: Counter[str] = Counter()
    if isinstance(skipped, list):
        missed.update(_token(obj(entry).get("language")) for entry in skipped)
    files: Counter[str] = Counter()
    for language, count in counts.items():
        if type(count) is int and 0 < count <= 1_000_000_000:
            files[_token(language)] += count
    languages: list[Record] = []
    for lang in sorted(files.keys() | missed.keys()):
        cap = obj(capabilities.get(lang))
        mode = _token(cap.get("active_implementation"))
        degraded = cap.get("degraded")
        languages.append(
            {
                "language": lang,
                "files": files.get(lang),
                "mode": mode,
                "degraded": degraded if isinstance(degraded, bool) else None,
                "skipped_files": missed[lang],
            }
        )
    counts_by_type = {
        "skipped_files": _size(skipped),
        "unsupported_constructs": _size(graph.get("unsupported_constructs")),
        "static_errors": _size(static.get("errors")),
    }
    gaps = []
    for field, count in counts_by_type.items():
        if count is None:
            gaps.append("missing_" + field)
        elif count:
            gaps.append(field)
    if any(row["degraded"] for row in languages):
        gaps.append("degraded_parser")
    if not languages or any(
        row["mode"] == "unknown"
        or row["degraded"] is None
        or row["files"] is None
        or row["skipped_files"] > row["files"]
        for row in languages
    ):
        gaps.append("unknown_frontend")
    ingested = ingest.get("file_count")
    if type(ingested) is not int or ingested != sum(files.values()):
        gaps.append("file_count_mismatch")
    if not same_json(capabilities, obj(graph.get("parser_capabilities"))):
        gaps.append("capability_mismatch")
    return {"languages": languages, **counts_by_type, "gaps": gaps}


def model_dimensions(bundle: Record) -> Record:
    """The producer stores preference IDs under the historical policies key."""
    model = obj(obj(bundle.get("stage_results")).get("statespace"))
    return {
        ("preferences" if axis == "policies" else axis): _size(model.get(axis))
        for axis in ("states", "observations", "actions", "policies")
    }
