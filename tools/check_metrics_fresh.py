#!/usr/bin/env python3
"""Check whether ``cogant/evaluation/METRICS.yaml`` is fresh.

"Fresh" here means three check families:

1. **Coverage drift** — ``testing.coverage_percent`` in METRICS.yaml agrees
   with ``cogant/coverage.json`` to within ``COVERAGE_TOLERANCE`` (±0.1 pp
   by default). This catches the common case of "tests ran again, coverage
   shifted, nobody re-ran ``regenerate_metrics.py``".

2. **Git SHA / worktree drift** — ``generator_git_sha`` is an ancestor of
   HEAD and no *metric-affecting source* (package code, tests, fixtures,
   roundtrip dataset, ``cogant/pyproject.toml``) changed in between. A literal
   ``generator_git_sha == HEAD`` is unsatisfiable on a committed tip — the
   commit that records the sha advances HEAD beyond it — so freshness is judged
   against source changes, not exact-equality. By default the script also
   warns when the worktree is dirty; ``--fail-on-dirty`` requires a clean
   checkout, verifiable Git history and coverage and roundtrip evidence.

3. **Roundtrip-status / score-source laundering** (added 2026-05-19,
   extended 2026-05-21) — the per-target ``roundtrip_status`` distribution
   and native aggregate score fields recorded in METRICS.yaml match what
   ``tools/regenerate_metrics.py`` would produce against the current
   ``roundtrip_results.jsonl`` data file. This catches the keystone failure
   mode where METRICS.yaml inherits a richer prior regen (with
   ``role_preservation_score`` fields) and the data file is subsequently
   stripped to unscored rows — leaving METRICS.yaml asserting
   ``role_preserved_count: N`` or ``mean_role_preservation_score: 1.0``
   while the current regen would tag every row as ``NON_NATIVE`` and leave
   native aggregate score fields null. Strict checks also reconcile each
   target by group and repository against the nonempty ledger.

Anything NOT checked here (ruff, mypy, test counts, ablation deltas) is
deliberately out of scope: this is a *fast* pre-commit / pre-PR guard. The
full refresh, run by ``tools/regenerate_metrics.py`` from CI on every merge,
is still the authoritative source of truth.

Exit codes
----------
* ``0`` — METRICS.yaml is in sync OR a prerequisite (coverage.json,
          roundtrip_results.jsonl, git) is unavailable in non-strict mode.
* ``1`` — detected drift OR the YAML is missing / malformed.

Invocation is directory-independent (paths anchored on ``__file__``); you
may call the script from any cwd.

Usage:
    uv run python tools/check_metrics_fresh.py           # from project root
    uv run python tools/check_metrics_fresh.py --fail-on-dirty
    cd cogant && uv run python ../tools/check_metrics_fresh.py
"""

from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import subprocess
import sys
from collections import Counter
from pathlib import Path

import yaml

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parent.parent
COGANT_DIR = REPO_ROOT / "cogant"
METRICS_PATH = COGANT_DIR / "evaluation" / "METRICS.yaml"
COVERAGE_JSON = COGANT_DIR / "coverage.json"

# Maximum allowed drift between METRICS.yaml and coverage.json (percent).
COVERAGE_TOLERANCE = 0.1

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _fail(msg: str) -> None:
    """Print a helpful out-of-sync metrics message to stderr and exit 1."""
    print("METRICS.yaml is OUT OF SYNC:", file=sys.stderr)
    print(f"  {msg}", file=sys.stderr)
    print(file=sys.stderr)
    print("Fix by regenerating and committing:", file=sys.stderr)
    print("  cd cogant && uv run python ../tools/regenerate_metrics.py", file=sys.stderr)
    print("  git add cogant/evaluation/METRICS.yaml && git commit", file=sys.stderr)
    sys.exit(1)


def _load_metrics() -> dict:
    if not METRICS_PATH.exists():
        _fail(f"{METRICS_PATH} does not exist")
    with METRICS_PATH.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        _fail(f"{METRICS_PATH} did not parse to a mapping")
    return data


def _load_coverage_percent() -> float | None:
    if not COVERAGE_JSON.exists():
        # coverage.json is produced by pytest --cov runs; if it's missing,
        # we can't verify drift. Skip this check with a warning (exit 0).
        print(
            f"check_metrics_fresh: {COVERAGE_JSON} not found — skipping coverage drift check",
            file=sys.stderr,
        )
        return None
    try:
        with COVERAGE_JSON.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        _fail(f"could not read {COVERAGE_JSON}: {e}")
    totals = data.get("totals") if isinstance(data, dict) else None
    return _percentage(
        totals.get("percent_covered") if isinstance(totals, dict) else None,
        "coverage.json totals.percent_covered",
    )


def _percentage(value: object, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not 0 <= value <= 100:
        _fail(f"{field} must be a finite percentage between 0 and 100")
    return float(value)


def _current_git_sha() -> str | None:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        print(
            f"check_metrics_fresh: could not run git rev-parse HEAD: {e}",
            file=sys.stderr,
        )
        return None
    if result.returncode != 0:
        print(
            "check_metrics_fresh: git rev-parse HEAD failed — skipping sha check",
            file=sys.stderr,
        )
        return None
    return result.stdout.strip()


def _git_dirty_paths() -> list[str] | None:
    """Return porcelain status lines, or ``None`` when git status is unavailable."""
    try:
        result = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=all"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        print(
            f"check_metrics_fresh: could not run git status --porcelain: {e}",
            file=sys.stderr,
        )
        return None
    if result.returncode != 0:
        print(
            "check_metrics_fresh: git status --porcelain failed — skipping dirty-worktree check",
            file=sys.stderr,
        )
        return None
    return [line for line in result.stdout.splitlines() if line.strip()]


# Paths whose change invalidates METRICS.yaml (test counts, coverage, mypy/ruff,
# codebase stats, ablation, roundtrip). Everything else — the regenerated
# artifacts themselves (METRICS.yaml, evaluation/figures/*, coverage.json),
# the manuscript, tools/scripts, CI, and root-shell tests/ — does NOT, so a
# commit that touches only those keeps the metrics fresh even though HEAD moved.
_METRICS_SOURCE_PREFIXES = (
    "cogant/py/cogant/",
    "cogant/tests/",
    "cogant/examples/",
    "cogant/evaluation/dataset/",
)
_METRICS_SOURCE_FILES = ("cogant/pyproject.toml", "cogant/uv.lock")


def _path_is_metrics_source(path: str) -> bool:
    return path.startswith(_METRICS_SOURCE_PREFIXES) or path in _METRICS_SOURCE_FILES


def _git_committed_changes_since(base_sha: str) -> list[str] | None:
    """Require an actual ancestor, even when unrelated trees have identical files."""
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", base_sha):
        return None
    try:
        subprocess.run(
            ["git", "merge-base", "--is-ancestor", base_sha, "HEAD"],
            cwd=REPO_ROOT, capture_output=True, timeout=10, check=True,
        )
        # Treat a move as deletion plus addition. NUL framing keeps literal
        # arrows, newlines and non-ASCII names from hiding a source change.
        result = subprocess.run(
            ["git", "diff", "--name-only", "--no-renames", "-z", base_sha, "HEAD", "--"],
            cwd=REPO_ROOT, capture_output=True, timeout=10, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return [name.decode("utf-8", "surrogateescape") for name in result.stdout.split(b"\0") if name]


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------


def check_coverage_percent(metrics: dict, *, required: bool = False) -> None:
    """Compare METRICS.yaml testing.coverage_percent vs coverage.json totals."""
    live_percent = _load_coverage_percent()
    if live_percent is None:
        if required:
            _fail("strict freshness requires cogant/coverage.json")
        return
    testing = metrics.get("testing")
    recorded = _percentage(
        testing.get("coverage_percent") if isinstance(testing, dict) else None,
        "METRICS.yaml testing.coverage_percent",
    )
    drift = abs(recorded - live_percent)
    if drift > COVERAGE_TOLERANCE:
        _fail(
            f"testing.coverage_percent drift: METRICS.yaml={recorded} "
            f"vs coverage.json={live_percent:.2f} (|drift|={drift:.3f} > {COVERAGE_TOLERANCE})"
        )


def check_git_sha(metrics: dict, *, fail_on_dirty: bool = False) -> None:
    """Verify METRICS.yaml is in sync with *metric-affecting source*.

    ``generator_git_sha`` records HEAD at regeneration time. Because committing
    the regenerated METRICS.yaml necessarily advances HEAD, a literal
    ``generator_git_sha == HEAD`` equality is unsatisfiable on any committed tip
    (a git hash cannot contain its own value). Instead we treat the metrics as
    fresh when ``generator_git_sha`` is an ancestor of HEAD and **no
    metric-affecting source** (see ``_METRICS_SOURCE_PREFIXES``) changed in
    between — i.e. only the regenerated artifacts / manuscript / tooling moved.
    """
    live_sha = _current_git_sha()
    if live_sha is None:
        if fail_on_dirty:
            _fail("strict freshness requires a verifiable Git HEAD")
        return
    recorded = metrics.get("generator_git_sha")
    if not isinstance(recorded, str) or not recorded:
        _fail("METRICS.yaml missing generator_git_sha")
    if recorded != live_sha:
        changed = _git_committed_changes_since(recorded)
        if changed is None:
            _fail(
                f"generator_git_sha {recorded} is not an ancestor of HEAD "
                f"{live_sha}; cannot verify freshness — regenerate METRICS.yaml"
            )
        source_changed = sorted(p for p in changed if _path_is_metrics_source(p))
        if source_changed:
            preview = "\n".join(f"    {p}" for p in source_changed[:20])
            if len(source_changed) > 20:
                preview += f"\n    ... {len(source_changed) - 20} more"
            _fail(
                f"metric-affecting source changed since generator_git_sha "
                f"{recorded[:12]} (HEAD={live_sha[:12]}):\n{preview}"
            )
        # Only regenerated artifacts / docs / tooling changed since regen — fresh.
    dirty_paths = _git_dirty_paths()
    if dirty_paths is None and fail_on_dirty:
        _fail("strict freshness could not verify git status")
    if not dirty_paths:
        return
    preview = "\n".join(f"    {line}" for line in dirty_paths[:20])
    if len(dirty_paths) > 20:
        preview += f"\n    ... {len(dirty_paths) - 20} more"
    message = (
        f"worktree has {len(dirty_paths)} uncommitted path(s); "
        "generator_git_sha only binds committed HEAD, not these edits:\n"
        f"{preview}"
    )
    if fail_on_dirty:
        print(f"check_metrics_fresh: {message}", file=sys.stderr)
        print("Review the working tree and retry from a clean checkout.", file=sys.stderr)
        raise SystemExit(1)
    print(f"check_metrics_fresh: WARNING: {message}", file=sys.stderr)


# ---------------------------------------------------------------------------
# Roundtrip-status laundering check (RedTeam F19, 2026-05-19)
# ---------------------------------------------------------------------------


_JSONL_PATH = COGANT_DIR / "evaluation" / "dataset" / "roundtrip_results.jsonl"
_PRESERVED_STATUSES = {"STRUCTURALLY_ISOMORPHIC", "ROLE_PRESERVED"}
_ROUNDTRIP_STATUSES = _PRESERVED_STATUSES | {"DRIFT", "FAILED", "NON_NATIVE"}


def _classify_row(entry: dict) -> str:
    """Use explicit native statuses and preserve the historical tier fallback."""
    if "roundtrip_status" in entry:
        status = entry["roundtrip_status"]
        if not isinstance(status, str) or status not in _ROUNDTRIP_STATUSES:
            raise ValueError(f"unsupported roundtrip_status {status!r}")
        return status
    if "role_preservation_score" not in entry:
        return "NON_NATIVE"
    tier = str(entry.get("tier") or "").upper()
    if tier == "ISOMORPHIC":
        return "ROLE_PRESERVED"
    if tier in {"APPROXIMATE", "DIVERGENT"}:
        return "DRIFT"
    return "FAILED" if entry.get("error") else "DRIFT"


def _target_identity(row: dict, name_key: str) -> tuple[str, str]:
    for key in ("group", name_key):
        value = row.get(key)
        if not isinstance(value, str) or not value.strip() or value != value.strip():
            raise ValueError(f"{key} must be a nonblank string without surrounding whitespace")
    return row["group"], row[name_key]


def _validate_strict_matrices(matrix: object) -> None:
    """Cross-check each observed slot. Empty axes can leave other slots absent."""
    if not isinstance(matrix, dict) or not matrix:
        raise ValueError("missing strict matrix deltas")
    slots = matrix.get("matrices")
    if not isinstance(slots, dict) or set(slots) != set("ABCD"):
        raise ValueError("missing strict A/B/C/D evidence")
    errors = []
    for key, rank in (("A", 2), ("B", 3), ("C", 1), ("D", 1)):
        slot = slots[key]
        if not isinstance(slot, dict) or slot.get("length_mismatch") is not False:
            raise ValueError(f"invalid matrix slot {key}")
        shape = slot.get("original_shape")
        new_shape = slot.get("synthesized_shape")
        if (
            not isinstance(shape, list)
            or shape != new_shape
            or (
                shape
                and (
                    len(shape) != rank
                    or any(type(n) is not int or n <= 0 for n in shape + new_shape)
                )
            )
        ):
            raise ValueError(f"invalid strict matrix shape for {key}")
        size = math.prod(shape) if shape else 0
        counts = (slot.get("original_values"), slot.get("synthesized_values"))
        if slot.get("shape_match") is not bool(shape) or any(
            type(n) is not int or n != size for n in counts
        ):
            raise ValueError(f"invalid strict matrix dimensions for {key}")
        delta = slot.get("max_abs_delta")
        if shape:
            # Match MATRIX_VALUE_TOLERANCE without importing the package in this gate.
            if type(delta) not in (int, float) or not 0 <= delta <= 1e-9:
                raise ValueError(f"invalid strict matrix delta for {key}")
            errors.append(delta)
        elif delta is not None:
            raise ValueError(f"unexpected value delta for absent matrix {key}")
    if (
        not errors
        or matrix.get("length_mismatch") is not False
        or matrix.get("finite_values") is not True
        or any(
            type(matrix.get(k)) is not int or matrix[k] != len(errors)
            for k in ("compared_count", "shape_match_count")
        )
        or type(matrix.get("shape_score")) not in (int, float)
        or matrix["shape_score"] != 1
        or type(matrix.get("max_abs_delta")) not in (int, float)
        or matrix["max_abs_delta"] != max(errors)
    ):
        raise ValueError("strict matrix summary contradicts observed values")


def _validate_strict_evidence(row: dict) -> None:
    """Reject unsupported strict claims on rows carrying synthesis diagnostics."""
    required = {
        "role_preserved",
        "state_space_shape_preserved",
        "graph_node_edge_preserved",
        "edge_kinds_preserved",
        "matrix_preserved",
        "matrix_shape_preserved",
        "matrix_values_preserved",
        "gnn_sections_preserved",
        "generated_code_ok",
        "forward_rerun_success",
        "typed_topology_preserved",
        "roles_exact",
        "states_observed",
        "parsed_matrices_preserved",
        "initial_parameters_preserved",
    }
    mode = row.get("synthesis_mode")
    if mode in ("gnn-tables", "gnn-structure-v1"):
        required.add("roles_aligned")
    elif mode not in ("runtime", "minimal"):
        raise ValueError(f"unknown strict synthesis_mode {mode!r}")

    checks = row.get("invariants")
    failed = row.get("failed_invariants")
    if (
        not isinstance(checks, dict)
        or not isinstance(failed, list)
        or not all(isinstance(name, str) for name in failed)
    ):
        raise ValueError("missing or malformed strict invariant evidence")
    invalid = {key for key in required if checks.get(key) is not True} | required.intersection(
        failed
    )
    if invalid:
        raise ValueError(f"unverified strict invariants: {', '.join(sorted(invalid))}")
    if row.get("errors") or row.get("error"):
        raise ValueError("strict result reports verification errors")
    if row.get("structurally_isomorphic") is not True or row.get("generated_code_ok") is not True:
        raise ValueError("strict result lacks successful synthesis and compilation")
    if row.get("role_preservation_score") != 1.0 or row.get("role_delta") != {}:
        raise ValueError("strict result contradicts exact role counts")
    shape = row.get("shape_match")
    if not isinstance(shape, dict) or any(
        shape.get(axis) is not True
        or f"orig_n_{role}" not in row
        or row[f"orig_n_{role}"] != row.get(f"synth_n_{role}")
        for axis, role in (("n_states", "hidden"), ("n_obs", "obs"), ("n_actions", "actions"))
    ):
        raise ValueError("strict result contradicts state-space or role counts")

    graph = row.get("graph_delta")
    if not isinstance(graph, dict) or not all(
        isinstance(graph.get(k), dict) for k in ("node_kind_delta", "edge_kind_delta")
    ):
        raise ValueError("missing strict graph deltas")
    deltas = (
        graph.get("node_delta"),
        graph.get("edge_delta"),
        *graph["node_kind_delta"].values(),
        *graph["edge_kind_delta"].values(),
    )
    if any(type(value) is not int or value != 0 for value in deltas):
        raise ValueError("strict result requires zero graph deltas")
    diff = row.get("gnn_diff")
    if (
        not isinstance(diff, dict)
        or diff.get("section_score") != 1
        or diff.get("missing_sections") != []
        or diff.get("extra_sections") != []
        or type(diff.get("common_section_count")) is not int
        or diff["common_section_count"] <= 0
        or any(
            type(diff.get(k)) is not int or diff[k] != diff["common_section_count"]
            for k in ("original_section_count", "synthesized_section_count")
        )
    ):
        raise ValueError("strict result contradicts GNN section counts")
    _validate_strict_matrices(row.get("matrix_delta"))


def _validate_roundtrip_row(row: dict, *, strict: bool) -> None:
    status = _classify_row(row)
    # Historical rows used tier and epsilon in place of native outcomes.
    if strict and "roundtrip_status" not in row and status == "NON_NATIVE" and not (
        row.get("tier") or "epsilon" in row
    ):
        raise ValueError("missing roundtrip_status or historical result")
    if "role_preservation_score" in row:
        score = row["role_preservation_score"]
        if type(score) not in (float, int) or not 0 <= score <= 1:
            raise ValueError("role_preservation_score must be a finite number between 0 and 1")
        if status == "NON_NATIVE":
            raise ValueError("NON_NATIVE rows cannot supply a native role_preservation_score")
    elif strict and status not in {"FAILED", "NON_NATIVE"}:
        raise ValueError(f"{status} requires a native role_preservation_score")

    if (
        strict
        and "structurally_isomorphic" in row
        and status in _PRESERVED_STATUSES | {"DRIFT"}
        and row["structurally_isomorphic"] is not (status == "STRUCTURALLY_ISOMORPHIC")
    ):
        raise ValueError("structurally_isomorphic disagrees with roundtrip_status")

    if status == "STRUCTURALLY_ISOMORPHIC" and any(
        k in row for k in ("synthesis_mode", "runtime_only", "invariants", "graph_delta", "matrix_delta")
    ):
        _validate_strict_evidence(row)

    source_roles = 0
    for role in ("hidden", "obs", "actions"):
        for prefix in ("orig", "synth"):
            key = f"{prefix}_n_{role}"
            count = row.get(key, 0)
            if type(count) is not int or count < 0:
                raise ValueError(f"{key} must be a nonnegative integer")
            if prefix == "orig":
                source_roles += count
    if (
        "control_positive" in (row.get("fixture_group"), row.get("group"))
        and status not in {"FAILED", "NON_NATIVE"}
        and not source_roles
    ):
        raise ValueError(f"control_positive/{row.get('repo')}: source role count is zero")


def read_roundtrip_ledger(path: Path, *, strict: bool = True) -> list[dict]:
    """Read the same validated evidence in the release gate and the generator."""
    rows: list[dict] = []
    seen: set[tuple[str, str]] = set()
    with path.open(encoding="utf-8") as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise TypeError("expected a JSON object")
                _validate_roundtrip_row(row, strict=strict)
                # Older distribution-only checks accepted rows without identities.
                if strict or "group" in row or "repo" in row:
                    identity = _target_identity(row, "repo")
                    if identity in seen:
                        raise ValueError(f"duplicate target {identity[0]}/{identity[1]}")
                    seen.add(identity)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"line {number}: {exc}") from exc
            rows.append(row)
    if strict and not rows:
        raise ValueError("strict metrics require a nonempty roundtrip ledger")
    # Both metrics regeneration and release verification enter here. Keep
    # standalone legacy ledgers readable outside the shipped example tree.
    if path == COGANT_DIR / "evaluation/dataset/roundtrip_results.jsonl" and (
        (COGANT_DIR / "examples").is_dir() or any("runtime_only" in row for row in rows)
    ):
        _check_paired_ledgers(rows, path.with_name("roundtrip_runtime_only.jsonl"))
    return rows


def _check_paired_ledgers(rows: list[dict], companion: Path) -> None:
    """Require two independent modes over the same shipped Python fixtures."""
    expected = {
        (group, repo.name)
        for group in ("zoo", "control_positive", "real_world")
        for repo in (COGANT_DIR / "examples" / group).iterdir()
        if repo.is_dir()
        and any(p.is_file() for p in repo.rglob("*.py") if "__pycache__" not in p.parts)
    }
    sources = {}
    for runtime_only, records in ((False, rows), (True, read_roundtrip_ledger(companion))):
        actual = {_target_identity(row, "repo") for row in records}
        if not expected or actual != expected or len(records) != len(expected):
            raise ValueError(
                f"roundtrip cohort differs from shipped fixtures: {sorted(expected ^ actual)}"
            )
        for row in records:
            key = _target_identity(row, "repo")
            if row.get("runtime_only") is not runtime_only or row.get("fixture_group") != key[0]:
                raise ValueError(f"wrong roundtrip mode or group for {key}")
            if row.get("roundtrip_status") == "FAILED" and (row.get("error") or row.get("errors")):
                continue  # A failed forward pass may not have produced graph evidence.
            mode = row.get("synthesis_mode")
            projected = mode in ("gnn-tables", "gnn-structure-v1")
            checks = row.get("invariants")
            if (
                not isinstance(checks, dict)
                or ("roles_aligned" in checks) != projected
                or (projected and runtime_only)
                or (not projected and mode not in ("runtime", "minimal"))
            ):
                raise ValueError(f"invalid paired synthesis_mode for {key}")
            fields = (
                "file_count",
                "loc",
                "node_count",
                "edge_count",
                "orig_n_hidden",
                "orig_n_obs",
                "orig_n_actions",
            )
            counts = tuple(row.get(field) for field in fields)
            if (
                any(type(n) is not int or n < 0 for n in counts)
                or sources.setdefault(key, counts) != counts
            ):
                raise ValueError(f"paired source counts missing or inconsistent for {key}")


def _scaffolding_fraction(row: dict) -> float | None:
    """Return the share of synthesized roles above the original role count."""
    roles = ("hidden", "obs", "actions")
    if not any(f"{prefix}_n_{role}" in row for prefix in ("orig", "synth") for role in roles):
        return None
    original = sum(row.get(f"orig_n_{role}", 0) for role in roles)
    synthesized = sum(row.get(f"synth_n_{role}", 0) for role in roles)
    return round((synthesized - original) / synthesized, 4) if synthesized else 0.0


def roundtrip_outcome(row: dict) -> dict:
    """Project an identified ledger row into the recorded per-target outcome."""
    status = _classify_row(row)
    score = row.get("role_preservation_score")
    return {
        "name": row["repo"],
        "group": row["group"],
        "role_preservation_score": float(score) if score is not None else None,
        "role_preservation_score_source": "current_native" if score is not None else "empty",
        "scaffolding_fraction": _scaffolding_fraction(row),
        "roundtrip_status": status,
        "strict_structural": status == "STRUCTURALLY_ISOMORPHIC",
        "role_preserved": status in _PRESERVED_STATUSES,
    }


def roundtrip_summary(rows: list[dict]) -> dict:
    """Count strict isomorphisms as a subset of preserved roles."""
    counts = Counter(_classify_row(row) for row in rows)
    scores = [
        float(row["role_preservation_score"]) for row in rows if "role_preservation_score" in row
    ]
    return {
        "total_targets": len(rows),
        "role_preserved_count": sum(counts[status] for status in _PRESERVED_STATUSES),
        "strict_isomorphism_count": counts["STRUCTURALLY_ISOMORPHIC"],
        "drift_count": counts["DRIFT"],
        "failed_count": counts["FAILED"],
        "non_native_count": counts["NON_NATIVE"],
        "role_preservation_score_source": "current_native" if scores else "empty",
        "mean_role_preservation_score": round(statistics.mean(scores), 4) if scores else None,
        "median_role_preservation_score": round(statistics.median(scores), 4) if scores else None,
        "min_role_preservation_score": min(scores) if scores else None,
        "max_role_preservation_score": max(scores) if scores else None,
    }


def _check_target_outcomes(rows: list[dict], recorded: object) -> None:
    """Compare by identity so reordering rows cannot disguise substitutions."""
    pending = {(row["group"], row["repo"]): roundtrip_outcome(row) for row in rows}
    if not isinstance(recorded, list) or len(recorded) != len(pending):
        raise ValueError(f"per_target must contain exactly {len(pending)} targets")
    for index, target in enumerate(recorded):
        if not isinstance(target, dict):
            raise TypeError(f"per_target[{index}] must be a mapping")
        identity = _target_identity(target, "name")
        outcome = pending.pop(identity, None)
        if outcome is None:
            raise ValueError(f"per_target[{index}] duplicate or unexpected target {identity!r}")
        for key, want in outcome.items():
            got = target.get(key)
            if key not in target or type(got) is not type(want) or got != want:
                raise ValueError(f"per_target[{index}].{key} for {identity!r} must be {want!r}")


def check_roundtrip_status_distribution(metrics: dict, *, required: bool = False) -> None:
    """Reconcile the recorded distribution with the JSONL ledger."""
    if not required and not _JSONL_PATH.exists():
        print(
            f"check_metrics_fresh: {_JSONL_PATH} not found — skipping roundtrip distribution check",
            file=sys.stderr,
        )
        return
    try:
        rows = read_roundtrip_ledger(_JSONL_PATH, strict=required)
    except (OSError, ValueError) as exc:
        _fail(f"could not read {_JSONL_PATH}: {exc}")

    evaluation = metrics.get("evaluation")
    roundtrip = evaluation.get("roundtrip") if isinstance(evaluation, dict) else None
    if not isinstance(roundtrip, dict):
        _fail("METRICS.yaml evaluation.roundtrip must be a mapping")
    drifts: list[str] = []
    for key, want in roundtrip_summary(rows).items():
        got = roundtrip.get(key)
        if key not in roundtrip and (required or want is not None):
            drifts.append(f"  {key}: missing in METRICS.yaml; expected {want}")
            continue
        if isinstance(want, float):
            matches = type(got) in (int, float) and 0 <= got <= 1 and math.isclose(
                got, want, rel_tol=0, abs_tol=0 if required else 0.0001
            )
        else:
            # A bool, a numeric string or a fractional count is never an integer counter.
            matches = type(got) is type(want) and got == want
        if not matches:
            drifts.append(f"  {key}: METRICS.yaml={got!r} but live classification produces {want!r}")
    if required:
        try:
            _check_target_outcomes(rows, roundtrip.get("per_target"))
        except (TypeError, ValueError) as exc:
            drifts.append(f"  {exc}")
    if drifts:
        msg = (
            "roundtrip status distribution mismatch — METRICS.yaml is out of sync "
            "with the current roundtrip_results.jsonl (laundering risk per RedTeam F1/F19):\n"
            + "\n".join(drifts)
        )
        _fail(msg)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fail-on-dirty",
        action="store_true",
        help="Require coverage and roundtrip evidence, verified Git history and a clean worktree.",
    )
    args = parser.parse_args(argv)

    metrics = _load_metrics()
    check_coverage_percent(metrics, required=args.fail_on_dirty)
    check_git_sha(metrics, fail_on_dirty=args.fail_on_dirty)
    check_roundtrip_status_distribution(metrics, required=args.fail_on_dirty)
    print("check_metrics_fresh: METRICS.yaml is in sync")
    return 0


if __name__ == "__main__":
    sys.exit(main())
