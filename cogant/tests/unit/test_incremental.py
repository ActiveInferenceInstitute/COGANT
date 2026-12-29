"""Behavioral tests for the incremental pipeline mode.

These tests exercise the ``--incremental`` CLI wiring, the
``PipelineConfig.incremental_since`` field, the ``PipelineRunner``
cache hit / miss / partial flow, and the public
``get_changed_files`` / ``apply_incremental_patch`` helpers.

Per the project no-mocks policy, every test uses a real git
repository created on-disk with subprocess and drives the real
``PipelineRunner`` against it. Cache state is isolated to per-test
``tmp_path / "cache"`` directories so runs never touch the user's
``~/.cache/cogant``.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from cogant.api.pipeline import PipelineConfig, PipelineRunner
from cogant.ingest.incremental import (
    apply_incremental_patch,
    get_changed_files,
)

pytestmark = pytest.mark.unit


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    """Run a git command inside ``repo`` with deterministic author env."""
    env = os.environ.copy()
    env.update(
        {
            "GIT_AUTHOR_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "Test",
            "GIT_COMMITTER_EMAIL": "test@example.com",
        }
    )
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=check,
        env=env,
    )


@pytest.fixture
def py_repo(tmp_path: Path) -> Path:
    """A small git-tracked Python "repo" with a stable initial commit."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.py").write_text("def alpha():\n    return 1\n")
    (repo / "b.py").write_text(
        "class B:\n"
        "    def __init__(self):\n"
        "        self.x = 0\n"
        "    def bump(self):\n"
        "        self.x += 1\n"
    )
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "initial")
    return repo


# =====================================================================
# get_changed_files
# =====================================================================


class TestGetChangedFiles:
    def test_returns_empty_on_non_git_path(self, tmp_path: Path):
        result = get_changed_files(tmp_path, "HEAD~1")
        assert result == []

    def test_returns_modified_files_after_new_commit(self, py_repo: Path):
        (py_repo / "a.py").write_text("def alpha():\n    return 2\n")
        _git(py_repo, "add", "-A")
        _git(py_repo, "commit", "-q", "-m", "change alpha")

        changed = get_changed_files(py_repo, "HEAD~1", extensions={".py"})
        names = {p.name for p in changed}
        assert names == {"a.py"}

    def test_extensions_filter_restricts_to_py(self, py_repo: Path):
        (py_repo / "README.md").write_text("# hello\n")
        (py_repo / "c.py").write_text("C = 3\n")
        _git(py_repo, "add", "-A")
        _git(py_repo, "commit", "-q", "-m", "docs and c")

        changed = get_changed_files(py_repo, "HEAD~1", extensions={".py"})
        names = {p.name for p in changed}
        assert "c.py" in names
        assert "README.md" not in names


# =====================================================================
# apply_incremental_patch
# =====================================================================


class TestApplyIncrementalPatch:
    def test_merges_fresh_over_cached(self):
        cached = {"ingest": {"file_count": 10}, "static": {"modules": 10}}
        fresh = {"ingest": {"file_count": 2}, "graph": {"nodes": 5}}
        merged = apply_incremental_patch(cached, fresh, [Path("a.py")])
        assert merged["ingest"] == {"file_count": 2}  # fresh wins
        assert merged["static"] == {"modules": 10}  # cached carried over
        assert merged["graph"] == {"nodes": 5}  # new key added
        assert merged["_incremental_patch"]["changed_count"] == 1

    def test_inputs_not_mutated(self):
        cached = {"ingest": {"file_count": 10}}
        fresh = {"ingest": {"file_count": 2}}
        _ = apply_incremental_patch(cached, fresh, [])
        assert cached == {"ingest": {"file_count": 10}}
        assert fresh == {"ingest": {"file_count": 2}}


# =====================================================================
# PipelineConfig / PipelineRunner incremental wiring
# =====================================================================


class TestPipelineConfigField:
    def test_default_incremental_since_is_none(self):
        cfg = PipelineConfig()
        assert cfg.incremental_since is None
        assert cfg.cache_dir is None

    def test_incremental_since_is_carried_to_bundle_metadata(self, py_repo, tmp_path):
        cache = tmp_path / "cache"
        cfg = PipelineConfig(
            incremental_since="HEAD~1",
            cache_dir=str(cache),
            output_dir=str(tmp_path / "out"),
            skip_stages=["dynamic", "export", "validate"],
        )
        runner = PipelineRunner()
        bundle = runner.run(str(py_repo), cfg)
        stats = bundle.metadata.get("incremental_stats")
        assert stats is not None
        assert stats["enabled"] is True
        assert stats["since"] == "HEAD~1"


class TestIncrementalPreflight:
    def test_non_git_target_records_miss(self, tmp_path: Path):
        # A directory with no git metadata.
        target = tmp_path / "plain"
        target.mkdir()
        (target / "x.py").write_text("pass\n")

        cfg = PipelineConfig(
            incremental_since="HEAD~1",
            cache_dir=str(tmp_path / "cache"),
            output_dir=str(tmp_path / "out"),
            skip_stages=["dynamic", "export", "validate"],
        )
        runner = PipelineRunner()
        bundle = runner.run(str(target), cfg)
        stats = bundle.metadata["incremental_stats"]
        assert stats["cache_hit"] is False
        assert stats["reason"] == "target is not a git repository"

    def test_first_run_miss_then_full_cache_hit(self, py_repo, tmp_path):
        cache = tmp_path / "cache"
        out = tmp_path / "out"
        cfg = PipelineConfig(
            incremental_since="HEAD",
            cache_dir=str(cache),
            output_dir=str(out),
            skip_stages=["dynamic", "export", "validate"],
        )
        runner = PipelineRunner()

        # First run: no cache yet → miss, stats.cache_hit False.
        b1 = runner.run(str(py_repo), cfg)
        assert b1.metadata["incremental_stats"]["cache_hit"] is False
        assert "ingest" in b1.stage_results

        # Second run, no code changes → cache HIT (full).
        b2 = runner.run(str(py_repo), cfg)
        assert b2.metadata["incremental_stats"]["cache_hit"] is True
        assert b2.metadata["incremental_stats"]["files_reparsed"] == 0
        # The cached bundle's stage_results are restored.
        assert "ingest" in b2.stage_results

    def test_partial_change_reanalyses_full_snapshot(self, py_repo, tmp_path):
        cache = tmp_path / "cache"
        out = tmp_path / "out"
        cfg = PipelineConfig(
            incremental_since="HEAD~1",
            cache_dir=str(cache),
            output_dir=str(out),
            skip_stages=["dynamic", "export", "validate"],
        )
        runner = PipelineRunner()

        # Seed the cache with a full run against the initial commit.
        runner.run(str(py_repo), cfg)

        # Modify only a.py and commit → one change record. There is no
        # per-file merge of cached results, so the run must re-analyse the
        # whole snapshot instead of rebuilding the model from a.py alone.
        (py_repo / "a.py").write_text("def alpha():\n    return 99\n")
        _git(py_repo, "add", "-A")
        _git(py_repo, "commit", "-q", "-m", "alpha=99")

        b = runner.run(str(py_repo), cfg)
        stats = b.metadata["incremental_stats"]
        assert stats["cache_hit"] is False
        assert stats["files_changed"] == 1
        assert stats["files_reparsed"] == stats["files_total"] == 2
        ingest = b.stage_results["ingest"]
        assert ingest["file_count"] == 2
        assert "incremental" in ingest
        assert ingest["incremental"]["changed_count"] == 1


class TestIncrementalOff:
    def test_no_cache_read_or_write_when_disabled(self, py_repo, tmp_path):
        cache = tmp_path / "cache"
        cfg = PipelineConfig(
            incremental_since=None,
            cache_dir=str(cache),
            output_dir=str(tmp_path / "out"),
            skip_stages=["dynamic", "export", "validate"],
        )
        runner = PipelineRunner()
        bundle = runner.run(str(py_repo), cfg)
        # No incremental stats because the feature was off.
        assert "incremental_stats" not in bundle.metadata
        # And the cache directory is untouched.
        if cache.exists():
            assert not any(cache.rglob("*.json"))


class TestOrchestrationFilter:
    def test_ingest_reports_changes_without_dropping_files(self, py_repo, tmp_path):
        """Directly invoke ``run_ingest`` with a pre-populated incremental
        metadata block: the change count is reported, every file is kept."""
        from cogant.api.bundle import Bundle
        from cogant.api.orchestration import run_ingest

        bundle = Bundle(target=str(py_repo))
        bundle.metadata["_incremental"] = {
            "changed_files": [str(py_repo / "a.py")],
            "changed_count": 1,
        }
        result = run_ingest(str(py_repo), bundle)
        assert result["file_count"] == 2
        assert result["incremental"]["changed_count"] == 1
        # b.py is unchanged but still part of the model.
        snapshot = bundle.artifacts["repo_snapshot"]
        remaining = {Path(f.path).name for f in snapshot.files}
        assert remaining == {"a.py", "b.py"}


def test_incremental_mixed_sources_and_ignore_changes_match_ingest(py_repo, tmp_path):
    runner = PipelineRunner()
    config = PipelineConfig(
        stages=["ingest"], incremental_since="HEAD", cache_dir=str(tmp_path / "cache")
    )

    def analyze(expected_count: int, hit: bool = False) -> None:
        result = runner.run(str(py_repo), config)
        stats = result.metadata["incremental_stats"]
        assert stats["cache_hit"] is hit
        assert (
            stats["files_total"] == result.stage_results["ingest"]["file_count"] == expected_count
        )
        assert stats["files_reparsed"] == (0 if hit else expected_count)

    analyze(2)
    analyze(2, hit=True)
    (py_repo / "worker.TS").write_text("let value = 1;")
    analyze(3)
    (py_repo / "Main.java").write_text("class Main {}")
    analyze(4)
    (py_repo / ".gitignore").write_text("b.py\n")
    analyze(3)
    analyze(3, hit=True)


def test_dry_run_and_unresolved_ref_cannot_replay_a_live_result(py_repo, tmp_path):
    runner = PipelineRunner()
    config = PipelineConfig(
        stages=["ingest"], incremental_since="HEAD", cache_dir=str(tmp_path / "cache")
    )
    runner.run(str(py_repo), config)
    dry = runner.run(str(py_repo), config.override(dry_run=True))
    assert dry.metadata["incremental_stats"]["cache_hit"] is False
    assert dry.stage_results["ingest"]["dry_run"] is True
    unknown = runner.run(str(py_repo), config.override(incremental_since="unknown-ref"))
    stats = unknown.metadata["incremental_stats"]
    assert stats["cache_hit"] is False
    assert "git diff unavailable" in stats["reason"]
    assert "files_changed" not in stats
    assert unknown.stage_results["ingest"]["file_count"] == 2


@pytest.mark.parametrize("field", ["stage_outcomes", "stage_results", "errors"])
def test_incomplete_cache_envelope_recomputes(py_repo, tmp_path, field):
    from cogant.cache import CacheStore

    runner = PipelineRunner()
    config = PipelineConfig(
        stages=["ingest"], incremental_since="HEAD", cache_dir=str(tmp_path / "cache")
    )
    runner.run(str(py_repo), config)
    store = CacheStore(tmp_path / "cache")
    key = runner._cache_key(str(py_repo), config)
    entry = store.get(key)
    assert entry is not None
    del entry.stage_results[field]
    store.put(key, entry.stage_results)

    result = runner.run(str(py_repo), config)
    assert result.metadata["incremental_stats"]["cache_hit"] is False
    assert result.stage_results["ingest"]["file_count"] == 2
    assert runner.run(str(py_repo), config).metadata["incremental_stats"]["cache_hit"] is True


def test_removed_source_counts_even_without_a_path_to_reparse(py_repo, tmp_path):
    runner = PipelineRunner()
    config = PipelineConfig(
        stages=["ingest"], incremental_since="HEAD", cache_dir=str(tmp_path / "cache")
    )
    runner.run(str(py_repo), config)
    _git(py_repo, "rm", "a.py")
    _git(py_repo, "commit", "-q", "-m", "remove a")
    result = runner.run(str(py_repo), config.override(incremental_since="HEAD~1"))

    assert result.metadata["incremental_stats"]["files_changed"] == 1
    assert result.metadata["_incremental"]["changed_files"] == []
    assert result.stage_results["ingest"]["incremental"]["changed_count"] == 1
    assert result.stage_results["ingest"]["file_count"] == 1


@pytest.mark.parametrize(
    ("relative", "change", "hit"),
    [
        ("build/generated.py", "M", True),
        ("src/nested/generated.py", "A", True),
        ("src/nested/generated.py", "D", True),
        ("setup.py", "M", False),
        ("__init__.py", "A", False),
        ("__init__.py", "M", True),
        ("__init__.py", "D", False),
    ],
)
def test_incremental_commit_with_only_ignored_sources(py_repo, tmp_path, relative, change, hit):
    """Ignored source records cannot mask independent root inputs in the digest."""
    (py_repo / ".gitignore").write_text("src/**/generated.py\n/setup.py\n/__init__.py\n")
    _git(py_repo, "add", "-f", ".gitignore")
    path = py_repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if change != "A":
        path.write_text("# original\n")
        _git(py_repo, "add", "-f", relative)
    _git(py_repo, "commit", "-q", "-m", "seed tracked inputs")

    runner = PipelineRunner()
    config = PipelineConfig(
        stages=["ingest"], incremental_since="HEAD", cache_dir=str(tmp_path / "cache")
    )
    before = runner.run(str(py_repo), config)
    assert before.errors == []
    digest = before.metadata["source_content_digest"]

    if change == "D":
        _git(py_repo, "rm", relative)
    else:
        path.write_text("# updated\n")
        _git(py_repo, "add", "-f", relative)
    _git(py_repo, "commit", "-q", "-m", "change one tracked input")
    diff = _git(py_repo, "diff", "--name-status", "HEAD~1", "HEAD")
    assert diff.stdout == f"{change}\t{relative}\n"

    after = runner.run(str(py_repo), config.override(incremental_since="HEAD~1"))
    assert after.errors == []
    assert (after.metadata["source_content_digest"] == digest) is hit
    stats = after.metadata["incremental_stats"]
    assert stats["files_changed"] == 0
    assert stats["cache_hit"] is hit
    assert stats["files_total"] == after.stage_results["ingest"]["file_count"] == 2
    assert stats["files_reparsed"] == (0 if hit else 2)


def test_incremental_rename_across_ignore_rules(py_repo, tmp_path):
    """A move out of the source inventory removes a file even if the new name is ignored."""
    _git(py_repo, "config", "diff.renames", "true")
    (py_repo / ".gitignore").write_text("generated/*.py\n!generated/keep.py\n")
    _git(py_repo, "add", "-f", ".gitignore")
    _git(py_repo, "commit", "-q", "-m", "ignore generated sources except keep.py")
    (py_repo / "generated").mkdir()
    runner = PipelineRunner()
    config = PipelineConfig(
        stages=["ingest"], incremental_since="HEAD", cache_dir=str(tmp_path / "cache")
    )
    assert runner.run(str(py_repo), config).errors == []

    def move(old, new):
        _git(py_repo, "mv", old, new)
        _git(py_repo, "commit", "-q", "-m", "rename source")
        result = runner.run(str(py_repo), config.override(incremental_since="HEAD~1"))
        assert result.errors == []
        return result

    removed = move("a.py", "generated/one.py")
    assert removed.metadata["incremental_stats"]["cache_hit"] is False
    assert removed.metadata["_incremental"]["changed_files"] == []
    assert removed.metadata["_incremental"]["change_records"] == [
        {"path": str(py_repo.resolve() / "a.py"), "change_type": "D"}
    ]
    ignored = move("generated/one.py", "generated/two.py")
    assert ignored.metadata["incremental_stats"]["cache_hit"] is True
    assert ignored.metadata["incremental_stats"]["files_changed"] == 0
    restored = move("generated/two.py", "generated/keep.py")
    assert restored.metadata["incremental_stats"]["cache_hit"] is False
    assert restored.metadata["_incremental"]["change_records"] == [
        {"path": str(py_repo.resolve() / "generated/keep.py"), "change_type": "R"}
    ]
