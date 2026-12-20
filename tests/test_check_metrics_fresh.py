"""Tests for ``tools/check_metrics_fresh.py``, including the
roundtrip-status laundering guard added 2026-05-19 (RedTeam F19).

Three contracts:

1. **Positive control** — the shipped METRICS.yaml passes the gate against
   the shipped data file. If a future regen breaks this, the gate flips red
   and the team is alerted before out-of-sync metric laundering ships. The
   live-tree control skips (with the reason) while METRICS.yaml predates
   metric-affecting source changes; sandbox controls below always run.

2. **Negative control** — a synthetic METRICS.yaml that asserts a non-zero
   ``role_preserved_count`` against a NON_NATIVE-only data file MUST fail
   the gate. Without this control, a regression in the classify-and-recount
   logic would let laundered METRICS.yaml through silently — the very
   failure mode this gate was added to catch (see
   ``feedback-shape-tests-dont-bind-truth`` memory).

3. **Dirty-tree control** — the default gate warns on uncommitted work, while
   ``--fail-on-dirty`` turns that warning into a release-gate failure.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
GATE = ROOT / "tools" / "check_metrics_fresh.py"


def _run() -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(GATE)],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=False,
    )


def _load_gate():
    spec = importlib.util.spec_from_file_location("_check_metrics_fresh_gate", GATE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _current_tree_freshness_skip_reason() -> str | None:
    """Why the live-tree positive control cannot apply here, or ``None``.

    The control asserts that a *regenerated* METRICS.yaml agrees with the
    tree. That precondition is absent when METRICS.yaml is not bound to an
    ancestor of HEAD, or when metric-affecting source changed after the
    regeneration (the expected state between source changes and the next
    ``regenerate_metrics.py`` run, which the gate itself reports as drift).
    """
    gate = _load_gate()
    metrics = yaml.safe_load(gate.METRICS_PATH.read_text(encoding="utf-8")) or {}
    recorded = str(metrics.get("generator_git_sha") or "")
    if not recorded:
        return "METRICS.yaml records no generator_git_sha"
    ancestry = subprocess.run(
        ["git", "merge-base", "--is-ancestor", recorded, "HEAD"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if ancestry.returncode != 0:
        return f"METRICS.yaml generator_git_sha {recorded[:12]} is not an ancestor of HEAD"
    changed = gate._git_committed_changes_since(recorded) or []
    stale = sorted(path for path in changed if gate._path_is_metrics_source(path))
    if stale:
        return (
            f"metric-affecting source changed in {len(stale)} file(s) since METRICS.yaml was "
            f"regenerated at {recorded[:12]} (e.g. {stale[0]}); run tools/regenerate_metrics.py"
        )
    return None


def test_freshness_gate_passes_on_current_tree() -> None:
    """A tree whose METRICS.yaml was regenerated after its last metric-affecting
    change must satisfy the non-strict freshness checks."""
    reason = _current_tree_freshness_skip_reason()
    if reason:
        pytest.skip(reason)
    result = _run()
    assert result.returncode == 0, (
        f"check_metrics_fresh failed on current tree:\nstdout:\n{result.stdout}\n"
        f"stderr:\n{result.stderr}"
    )
    assert "is in sync" in result.stdout


def test_freshness_gate_detects_laundered_roundtrip_count(tmp_path: Path) -> None:
    """A synthetic METRICS.yaml with ``role_preserved_count: 23`` against a
    non-native data file must FAIL the gate.

    This replicates the F1/F19 keystone laundering scenario: an out-of-sync
    METRICS.yaml that asserts a richer count than the current data file
    can support. The fix in ``check_metrics_fresh.py:check_roundtrip_status_distribution``
    re-classifies every row via the shared ledger parser and compares the
    resulting count to the committed value.

    To isolate the test from the live tree, we copy the gate into a
    minimal sandbox with a forged METRICS.yaml and a non-native JSONL.
    """
    sandbox = tmp_path / "sandbox"
    (sandbox / "cogant" / "evaluation" / "dataset").mkdir(parents=True)
    (sandbox / "tools").mkdir()

    # 1. Copy the gate script into the sandbox so its ``REPO_ROOT`` anchor
    #    resolves to the sandbox (the gate uses Path(__file__).parent.parent).
    (sandbox / "tools" / "check_metrics_fresh.py").write_text(GATE.read_text())

    # 2. Write a non-native JSONL with
    #    THREE rows, all previous (no role_preservation_score, no roundtrip_status).
    jsonl = sandbox / "cogant" / "evaluation" / "dataset" / "roundtrip_results.jsonl"
    non_native_rows = [
        {"rank": 1, "group": "zoo", "repo": "fake_a", "tier": "ISOMORPHIC", "epsilon": 1.0},
        {"rank": 2, "group": "zoo", "repo": "fake_b", "tier": "ISOMORPHIC", "epsilon": 1.0},
        {"rank": 3, "group": "rw", "repo": "fake_c", "tier": "APPROXIMATE", "epsilon": 0.6},
    ]
    jsonl.write_text("\n".join(json.dumps(r) for r in non_native_rows) + "\n")

    # 3. Write a LAUNDERED METRICS.yaml that claims all 3 are role-preserved
    #    against this non-native data — the gate must catch this.
    metrics_path = sandbox / "cogant" / "evaluation" / "METRICS.yaml"
    metrics = {
        "schema_version": "1.0",
        "generator_git_sha": "deadbeef" * 5,  # gate will skip git check if /sandbox isn't a repo
        "testing": {"coverage_percent": 95.0},
        "evaluation": {
            "roundtrip": {
                "total_targets": 3,
                "role_preserved_count": 3,  # WRONG — should be 0 (all NON_NATIVE)
                "strict_isomorphism_count": 3,  # WRONG — should be 0
                "drift_count": 0,
                "failed_count": 0,
                "non_native_count": 3,
                "role_preservation_score_source": "empty",
                "mean_role_preservation_score": None,
                "median_role_preservation_score": None,
                "min_role_preservation_score": None,
                "max_role_preservation_score": None,
            },
        },
    }
    metrics_path.write_text(yaml.safe_dump(metrics))

    # 4. Run the gate from the sandbox; the SHA check will skip because
    #    sandbox is not a git repo. Coverage check will skip because
    #    coverage.json is absent. Only the new distribution check should
    #    drive the verdict.
    result = subprocess.run(
        [sys.executable, str(sandbox / "tools" / "check_metrics_fresh.py")],
        capture_output=True,
        text=True,
        cwd=sandbox,
        check=False,
    )
    assert result.returncode == 1, (
        "Laundered METRICS.yaml passed the freshness gate — regression in the "
        f"roundtrip-status distribution check.\nstdout:\n{result.stdout}\n"
        f"stderr:\n{result.stderr}"
    )
    combined = result.stdout + result.stderr
    assert "role_preserved_count" in combined
    assert "NON_NATIVE" in combined or "laundering" in combined.lower() or "live classification" in combined


def test_freshness_gate_passes_when_metrics_match_non_native_data(tmp_path: Path) -> None:
    """The honest case: METRICS.yaml asserts 0/0/0/0 against non-native data.
    The gate must pass.
    """
    sandbox = tmp_path / "sandbox"
    (sandbox / "cogant" / "evaluation" / "dataset").mkdir(parents=True)
    (sandbox / "tools").mkdir()
    (sandbox / "tools" / "check_metrics_fresh.py").write_text(GATE.read_text())
    jsonl = sandbox / "cogant" / "evaluation" / "dataset" / "roundtrip_results.jsonl"
    non_native_rows = [
        {"rank": 1, "group": "zoo", "repo": "fake_a", "tier": "ISOMORPHIC", "epsilon": 1.0},
        {"rank": 2, "group": "zoo", "repo": "fake_b", "tier": "ISOMORPHIC", "epsilon": 1.0},
    ]
    jsonl.write_text("\n".join(json.dumps(r) for r in non_native_rows) + "\n")
    metrics_path = sandbox / "cogant" / "evaluation" / "METRICS.yaml"
    metrics = {
        "schema_version": "1.0",
        "generator_git_sha": "deadbeef" * 5,
        "testing": {"coverage_percent": 95.0},
        "evaluation": {
            "roundtrip": {
                "total_targets": 2,
                "role_preserved_count": 0,  # Honest: all NON_NATIVE
                "strict_isomorphism_count": 0,
                "drift_count": 0,
                "failed_count": 0,
                "non_native_count": 2,
                "role_preservation_score_source": "empty",
                "mean_role_preservation_score": None,
                "median_role_preservation_score": None,
                "min_role_preservation_score": None,
                "max_role_preservation_score": None,
            },
        },
    }
    metrics_path.write_text(yaml.safe_dump(metrics))
    result = subprocess.run(
        [sys.executable, str(sandbox / "tools" / "check_metrics_fresh.py")],
        capture_output=True,
        text=True,
        cwd=sandbox,
        check=False,
    )
    assert result.returncode == 0, (
        f"Honest non-native METRICS.yaml failed the freshness gate:\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )


def test_freshness_gate_strict_detects_dirty_worktree(tmp_path: Path) -> None:
    """``generator_git_sha`` only binds committed HEAD, so strict mode must
    fail when the worktree carries uncommitted changes.
    """
    sandbox = tmp_path / "sandbox"
    (sandbox / "cogant" / "evaluation" / "dataset").mkdir(parents=True)
    (sandbox / "tools").mkdir()
    (sandbox / "tools" / "check_metrics_fresh.py").write_text(GATE.read_text())
    jsonl = sandbox / "cogant" / "evaluation" / "dataset" / "roundtrip_results.jsonl"
    jsonl.write_text(json.dumps({"tier": "ISOMORPHIC", "epsilon": 1.0}) + "\n")
    coverage = sandbox / "cogant" / "coverage.json"
    coverage.write_text(json.dumps({"totals": {"percent_covered": 95.0}}))

    subprocess.run(["git", "init"], cwd=sandbox, capture_output=True, text=True, check=True)
    subprocess.run(["git", "add", "."], cwd=sandbox, capture_output=True, text=True, check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=COGANT Test",
            "-c",
            "user.email=cogant-test@example.com",
            "commit",
            "-m",
            "seed freshness gate sandbox",
        ],
        cwd=sandbox,
        capture_output=True,
        text=True,
        check=True,
    )
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=sandbox,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()

    metrics_path = sandbox / "cogant" / "evaluation" / "METRICS.yaml"
    metrics = {
        "schema_version": "1.0",
        "generator_git_sha": head,
        "testing": {"coverage_percent": 95.0},
        "evaluation": {
            "roundtrip": {
                "total_targets": 1,
                "role_preserved_count": 0,
                "strict_isomorphism_count": 0,
                "drift_count": 0,
                "failed_count": 0,
                "non_native_count": 1,
                "role_preservation_score_source": "empty",
                "mean_role_preservation_score": None,
                "median_role_preservation_score": None,
                "min_role_preservation_score": None,
                "max_role_preservation_score": None,
            },
        },
    }
    metrics_path.write_text(yaml.safe_dump(metrics))

    default_result = subprocess.run(
        [sys.executable, str(sandbox / "tools" / "check_metrics_fresh.py")],
        capture_output=True,
        text=True,
        cwd=sandbox,
        check=False,
    )
    assert default_result.returncode == 0
    assert "worktree has" in default_result.stderr

    strict_result = subprocess.run(
        [sys.executable, str(sandbox / "tools" / "check_metrics_fresh.py"), "--fail-on-dirty"],
        capture_output=True,
        text=True,
        cwd=sandbox,
        check=False,
    )
    assert strict_result.returncode == 1
    assert "generator_git_sha only binds committed HEAD" in (
        strict_result.stdout + strict_result.stderr
    )


def _git(sandbox: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=T", "-c", "user.email=t@e.x", *args],
        cwd=sandbox,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def _seed_sandbox(tmp_path: Path) -> Path:
    """A minimal git repo with a metric source file, dataset, coverage, and gate."""
    sandbox = tmp_path / "sandbox"
    (sandbox / "cogant" / "py" / "cogant").mkdir(parents=True)
    (sandbox / "cogant" / "evaluation" / "dataset").mkdir(parents=True)
    (sandbox / "tools").mkdir()
    (sandbox / "manuscript").mkdir()
    (sandbox / "tools" / "check_metrics_fresh.py").write_text(GATE.read_text())
    (sandbox / "cogant" / "py" / "cogant" / "core.py").write_text("X = 1\n")
    (sandbox / "manuscript" / "ch.md").write_text("draft\n")
    (sandbox / "cogant" / "evaluation" / "dataset" / "roundtrip_results.jsonl").write_text(
        json.dumps({"tier": "ISOMORPHIC", "epsilon": 1.0}) + "\n"
    )
    (sandbox / "cogant" / "coverage.json").write_text(json.dumps({"totals": {"percent_covered": 95.0}}))
    _git(sandbox, "init")
    _git(sandbox, "add", ".")
    _git(sandbox, "commit", "-m", "seed source")
    return sandbox


def _write_metrics(sandbox: Path, sha: str) -> None:
    (sandbox / "cogant" / "evaluation" / "METRICS.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": "1.0",
                "generator_git_sha": sha,
                "testing": {"coverage_percent": 95.0},
                "evaluation": {
                    "roundtrip": {
                        "total_targets": 1,
                        "role_preserved_count": 0,
                        "strict_isomorphism_count": 0,
                        "drift_count": 0,
                        "failed_count": 0,
                        "non_native_count": 1,
                        "role_preservation_score_source": "empty",
                        "mean_role_preservation_score": None,
                        "median_role_preservation_score": None,
                        "min_role_preservation_score": None,
                        "max_role_preservation_score": None,
                    },
                },
            }
        )
    )


def _run_in(sandbox: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(sandbox / "tools" / "check_metrics_fresh.py")],
        capture_output=True,
        text=True,
        cwd=sandbox,
        check=False,
    )


def test_freshness_gate_passes_when_only_artifacts_changed_since_sha(tmp_path: Path) -> None:
    """C1: the committed tip can never satisfy ``generator_git_sha == HEAD``
    (the metrics commit advances HEAD). The gate must instead pass when only
    NON-metric-affecting paths (METRICS.yaml, manuscript, tooling) changed
    since ``generator_git_sha``.
    """
    sandbox = _seed_sandbox(tmp_path)
    base = _git(sandbox, "rev-parse", "HEAD")
    _write_metrics(sandbox, base)  # regenerated against `base`'s source tree
    (sandbox / "manuscript" / "ch.md").write_text("revised prose\n")  # non-source edit
    _git(sandbox, "add", ".")
    _git(sandbox, "commit", "-m", "commit metrics + manuscript (HEAD now != base)")

    result = _run_in(sandbox)
    assert result.returncode == 0, (
        "gate must treat artifact/manuscript-only changes since generator_git_sha "
        f"as fresh.\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
    assert "is in sync" in result.stdout


def test_freshness_gate_fails_when_source_changed_since_sha(tmp_path: Path) -> None:
    """The dual: if metric-affecting source (package code) changed since
    ``generator_git_sha``, the metrics are out of sync and the gate must fail."""
    sandbox = _seed_sandbox(tmp_path)
    base = _git(sandbox, "rev-parse", "HEAD")
    _write_metrics(sandbox, base)
    (sandbox / "cogant" / "py" / "cogant" / "core.py").write_text("X = 2  # changed\n")
    _git(sandbox, "add", ".")
    _git(sandbox, "commit", "-m", "change package source after metrics")

    result = _run_in(sandbox)
    assert result.returncode == 1, (
        "gate must flag metrics when package source changed since "
        f"generator_git_sha.\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
    assert "metric-affecting source changed" in (result.stdout + result.stderr)


def test_classify_row_matches_regenerator_logic() -> None:
    """Pin the shared status classifier for historical and native rows."""
    cmf = _load_gate()
    cases = [
        # Non-native rows (no role_preservation_score field) — NON_NATIVE
        ({"tier": "ISOMORPHIC", "epsilon": 1.0}, "NON_NATIVE"),
        ({"tier": "APPROXIMATE", "epsilon": 0.6}, "NON_NATIVE"),
        # current rows with explicit roundtrip_status — pass through
        ({"roundtrip_status": "ROLE_PRESERVED", "role_preservation_score": 1.0}, "ROLE_PRESERVED"),
        ({"roundtrip_status": "STRUCTURALLY_ISOMORPHIC", "role_preservation_score": 1.0}, "STRUCTURALLY_ISOMORPHIC"),
        # current rows without explicit status but with role_preservation_score
        # (derived from tier)
        ({"role_preservation_score": 0.9, "tier": "ISOMORPHIC"}, "ROLE_PRESERVED"),
        ({"role_preservation_score": 0.6, "tier": "APPROXIMATE"}, "DRIFT"),
        ({"role_preservation_score": 0.3, "tier": "DIVERGENT"}, "DRIFT"),
        ({"role_preservation_score": 0.0, "error": "boom"}, "FAILED"),
    ]
    for entry, expected in cases:
        got = cmf._classify_row(entry)
        assert got == expected, f"_classify_row({entry!r}) = {got!r}, expected {expected!r}"


def test_freshness_gate_detects_epsilon_proxy_scores_mislabeled_as_native(tmp_path: Path) -> None:
    """Epsilon-only rows must not populate native role-score aggregates."""
    sandbox = tmp_path / "sandbox"
    (sandbox / "cogant" / "evaluation" / "dataset").mkdir(parents=True)
    (sandbox / "tools").mkdir()
    (sandbox / "tools" / "check_metrics_fresh.py").write_text(GATE.read_text())
    (sandbox / "cogant" / "evaluation" / "dataset" / "roundtrip_results.jsonl").write_text(
        json.dumps({"rank": 1, "group": "zoo", "repo": "fake", "tier": "ISOMORPHIC", "epsilon": 1.0})
        + "\n"
    )
    metrics = {
        "schema_version": "1.0",
        "generator_git_sha": "deadbeef" * 5,
        "testing": {"coverage_percent": 95.0},
        "evaluation": {
            "roundtrip": {
                "total_targets": 1,
                "role_preserved_count": 0,
                "strict_isomorphism_count": 0,
                "drift_count": 0,
                "failed_count": 0,
                "non_native_count": 1,
                "role_preservation_score_source": "current_native",  # WRONG: no native field exists
                "mean_role_preservation_score": 1.0,  # WRONG: epsilon proxy, not native s_role
                "median_role_preservation_score": 1.0,
                "min_role_preservation_score": 1.0,
                "max_role_preservation_score": 1.0,
            },
        },
    }
    (sandbox / "cogant" / "evaluation" / "METRICS.yaml").write_text(yaml.safe_dump(metrics))

    result = subprocess.run(
        [sys.executable, str(sandbox / "tools" / "check_metrics_fresh.py")],
        capture_output=True,
        text=True,
        cwd=sandbox,
        check=False,
    )
    assert result.returncode == 1
    combined = result.stdout + result.stderr
    assert "role_preservation_score_source" in combined
    assert "mean_role_preservation_score" in combined


def test_freshness_rejects_unrelated_generator_with_identical_tree(tmp_path: Path) -> None:
    sandbox = _seed_sandbox(tmp_path)
    other = _git(sandbox, "commit-tree", "HEAD^{tree}", "-m", "other root")
    _write_metrics(sandbox, other)
    result = _run_in(sandbox)
    assert result.returncode == 1
    assert "not an ancestor" in result.stderr


@pytest.mark.parametrize("name", ["été.py", "literal -> arrow.py", "line\nbreak.py"])
def test_freshness_detects_moved_and_unusual_source_names(tmp_path: Path, name: str) -> None:
    sandbox = _seed_sandbox(tmp_path)
    source = sandbox / "cogant" / "py" / "cogant" / name
    source.write_text("value = 1\n")
    _git(sandbox, "add", ".")
    _git(sandbox, "commit", "-m", "add source")
    _write_metrics(sandbox, _git(sandbox, "rev-parse", "HEAD"))
    source.rename(sandbox / "manuscript" / "archived.txt")
    _git(sandbox, "add", "-A")
    _git(sandbox, "commit", "-m", "move source out of the package")
    result = _run_in(sandbox)
    assert result.returncode == 1
    assert "metric-affecting source changed" in result.stderr


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -1, 101, True, "95", None])
def test_freshness_rejects_invalid_coverage(tmp_path: Path, value: object) -> None:
    sandbox = _seed_sandbox(tmp_path)
    _write_metrics(sandbox, _git(sandbox, "rev-parse", "HEAD"))
    (sandbox / "cogant/coverage.json").write_text(json.dumps({"totals": {"percent_covered": value}}))
    result = _run_in(sandbox)
    assert result.returncode == 1
    assert "finite percentage" in result.stderr


def test_strict_freshness_requires_coverage_even_on_clean_checkout(tmp_path: Path) -> None:
    sandbox = _seed_sandbox(tmp_path)
    _write_metrics(sandbox, _git(sandbox, "rev-parse", "HEAD"))
    _git(sandbox, "rm", "cogant/coverage.json")
    _git(sandbox, "add", ".")
    _git(sandbox, "commit", "-m", "missing coverage")
    assert _run_in(sandbox).returncode == 0
    result = subprocess.run(
        [sys.executable, "tools/check_metrics_fresh.py", "--fail-on-dirty"],
        cwd=sandbox, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 1
    assert "requires cogant/coverage.json" in result.stderr


def test_strict_freshness_requires_ledger_on_clean_checkout(tmp_path: Path) -> None:
    sandbox = _seed_sandbox(tmp_path)
    _git(sandbox, "rm", "cogant/evaluation/dataset/roundtrip_results.jsonl")
    _git(sandbox, "commit", "-m", "remove ledger before measurement")
    (sandbox / "cogant/evaluation").mkdir(exist_ok=True)
    _write_metrics(sandbox, _git(sandbox, "rev-parse", "HEAD"))
    _git(sandbox, "add", ".")
    _git(sandbox, "commit", "-m", "commit metrics without a ledger")
    assert _run_in(sandbox).returncode == 0
    result = subprocess.run(
        [sys.executable, "tools/check_metrics_fresh.py", "--fail-on-dirty"],
        cwd=sandbox, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 1
    assert "roundtrip_results.jsonl" in result.stderr
    assert "Traceback" not in result.stderr


def test_shipped_roundtrip_outcomes_match_ledger() -> None:
    gate = _load_gate()
    gate.check_roundtrip_status_distribution(gate._load_metrics(), required=True)


@pytest.mark.parametrize("value", [True, "1", 1.5, 1.0, None])
def test_roundtrip_counters_require_exact_integers(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], value: object
) -> None:
    gate = _load_gate()
    gate._JSONL_PATH = tmp_path / "roundtrip_results.jsonl"
    gate._JSONL_PATH.write_text('{"group":"zoo","repo":"example","tier":"ISOMORPHIC"}\n')
    rows = gate.read_roundtrip_ledger(gate._JSONL_PATH)
    summary = {**gate.roundtrip_summary(rows), "per_target": [gate.roundtrip_outcome(rows[0])]}
    metrics = {"evaluation": {"roundtrip": summary}}
    gate.check_roundtrip_status_distribution(metrics, required=True)
    summary["non_native_count"] = value
    with pytest.raises(SystemExit, match="1"):
        gate.check_roundtrip_status_distribution(metrics, required=True)
    assert "non_native_count" in capsys.readouterr().err


@pytest.mark.parametrize(
    "change",
    ["duplicate", "missing", "swapped_scores", "renamed", "status", "boolean", "fractional_total"],
)
def test_strict_freshness_rejects_corrupt_target_records(
    tmp_path: Path, change: str, capsys: pytest.CaptureFixture[str]
) -> None:
    gate = _load_gate()
    gate._JSONL_PATH = tmp_path / "roundtrip_results.jsonl"
    rows = [
        {"group": "zoo", "repo": "a", "roundtrip_status": "DRIFT", "role_preservation_score": 0.2},
        {"group": "zoo", "repo": "b", "roundtrip_status": "DRIFT", "role_preservation_score": 0.3},
    ]
    gate._JSONL_PATH.write_text("\n".join(map(json.dumps, rows)))
    targets = [gate.roundtrip_outcome(row) for row in reversed(rows)]
    summary = {**gate.roundtrip_summary(rows), "per_target": targets}
    metrics = {"evaluation": {"roundtrip": summary}}
    gate.check_roundtrip_status_distribution(metrics, required=True)
    if change == "duplicate":
        targets[0] = targets[1]
    elif change == "missing":
        targets.pop()
    elif change == "swapped_scores":
        key = "role_preservation_score"
        targets[0][key], targets[-1][key] = targets[-1][key], targets[0][key]
    elif change == "renamed":
        targets[0]["name"] = "unmeasured-target"
    elif change == "status":
        targets[0]["roundtrip_status"] = "NOT_AN_OUTCOME"
    elif change == "boolean":
        targets[0]["strict_structural"] = int(targets[0]["strict_structural"])
    else:
        summary["total_targets"] += 0.01
    with pytest.raises(SystemExit, match="1"):
        gate.check_roundtrip_status_distribution(metrics, required=True)
    field = "total_targets" if change == "fractional_total" else "per_target"
    assert field in capsys.readouterr().err
