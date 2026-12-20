"""Incremental analysis mode.

Detects which files in a repository have changed between two git refs
(or in the working tree) so downstream stages only need to re-analyze
the affected subset. Non-git repositories degrade to an empty result
without raising, which lets callers treat incremental mode as an
optional fast path.

Usage::

    from cogant.ingest.incremental import IncrementalIngester

    ingester = IncrementalIngester(repo_path)
    if ingester.is_git_repo():
        changed = ingester.changed_since("HEAD~1")
        python_changed = ingester.python_files_changed_since("HEAD~1")
"""

from __future__ import annotations

import logging
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from cogant.ingest.files import LANGUAGE_EXTENSIONS

logger = logging.getLogger(__name__)


@dataclass
class ChangedFile:
    """A single file that changed between two git refs.

    ``change_type`` follows ``git diff --name-status`` conventions:

    * ``A`` — added
    * ``M`` — modified
    * ``D`` — deleted
    * ``R`` — renamed
    * ``C`` — copied
    * ``T`` — type changed (e.g. symlink ↔ file)
    * ``U`` — unmerged
    * ``?`` — untracked (from ``git status``)
    """

    path: Path
    change_type: str


class IncrementalIngester:
    """Detect changed files between git refs for incremental re-analysis."""

    _SOURCE_EXTENSIONS: set[str] = set().union(*LANGUAGE_EXTENSIONS.values())

    def __init__(self, repo_path: Path, git_timeout: float = 30.0) -> None:
        self.repo_path = Path(repo_path)
        self.git_timeout = float(git_timeout)
        # Path of ``repo_path`` relative to the git work-tree top level
        # (``""`` at the top level, ``"pkg/sub/"`` inside a monorepo).
        self._worktree_prefix = ""
        self._git_available = self._check_git()
        self.diff_succeeded = False

    # ------------------------------------------------------------------
    # Git plumbing
    # ------------------------------------------------------------------

    def _check_git(self) -> bool:
        """Return True iff ``self.repo_path`` is inside a git work tree.

        Also records the work-tree prefix of ``repo_path`` so that
        top-level-relative paths reported by ``git status`` can be mapped
        back below ``repo_path``.
        """
        if not self.repo_path.exists():
            return False
        try:
            result = subprocess.run(
                ["git", "rev-parse", "--show-prefix"],
                cwd=self.repo_path,
                capture_output=True,
                timeout=5,
            )
        except (subprocess.SubprocessError, FileNotFoundError, OSError):
            return False
        if result.returncode != 0:
            return False
        self._worktree_prefix = os.fsdecode(result.stdout).removesuffix("\n")
        return True

    def is_git_repo(self) -> bool:
        """Return True when git plumbing can be used on this repo."""
        return self._git_available

    # ------------------------------------------------------------------
    # Public query API
    # ------------------------------------------------------------------

    def changed_since(self, ref: str = "HEAD~1") -> list[ChangedFile]:
        """Return files changed between ``ref`` and ``HEAD``.

        A failed Git query returns an empty list with diff_succeeded set
        to False so callers can distinguish it from an unchanged tree.
        Renamed and copied files are reported with the *new* path and
        ``R`` / ``C`` change types; callers that need the old path
        should use a richer git API.

        When ``repo_path`` is a subdirectory of the git work tree only
        changes below it are reported, as paths under ``repo_path``.
        """
        self.diff_succeeded = False
        if not self._git_available:
            logger.warning("Not a git repository, cannot do incremental analysis")
            return []

        try:
            result = subprocess.run(
                # NUL delimiters keep whitespace, quotes and newlines literal.
                # Scope paths to cwd and keep revisions distinct from paths.
                [
                    "git",
                    "diff",
                    "--name-status",
                    "-z",
                    "--relative",
                    "--end-of-options",
                    ref,
                    "HEAD",
                    "--",
                ],
                cwd=self.repo_path,
                capture_output=True,
                timeout=self.git_timeout,
            )
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            logger.warning("git diff error: %s", exc)
            return []

        if result.returncode != 0:
            logger.warning("git diff failed: %s", result.stderr.strip())
            return []

        self.diff_succeeded = True
        return self._parse_name_status(os.fsdecode(result.stdout))

    def changed_since_commit(self, commit_hash: str) -> list[ChangedFile]:
        """Return files changed since a specific commit."""
        return self.changed_since(commit_hash)

    def working_tree_changes(self) -> list[ChangedFile]:
        """Return uncommitted (index + worktree) changes.

        Uses ``git status --porcelain`` so both staged and unstaged
        modifications are reported with a single-character ``change_type``
        (the first column of the porcelain status, which covers the
        index state for tracked files and ``?`` for untracked ones).
        Only changes below ``repo_path`` are reported.
        """
        if not self._git_available:
            return []

        try:
            result = subprocess.run(
                # Porcelain paths are always relative to the work-tree top
                # level; the ``.`` pathspec limits them to ``repo_path`` and
                # the recorded prefix is stripped below.
                ["git", "status", "--porcelain", "-z", "--untracked-files=all", "--", "."],
                cwd=self.repo_path,
                capture_output=True,
                timeout=self.git_timeout,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            logger.warning("git status error: %s", exc)
            return []

        if result.returncode != 0:
            logger.warning("git status failed: %s", result.stderr.strip())
            return []

        changed: list[ChangedFile] = []
        records = iter(os.fsdecode(result.stdout).split("\0"))
        for line in records:
            if len(line) < 4:
                continue
            status = line[:2]
            if "R" in status or "C" in status:
                # With -z the destination comes first, followed by the source.
                next(records, None)
            path = line[3:]
            if not path.startswith(self._worktree_prefix):
                continue
            primary = status.strip()[:1] or "M"
            changed.append(
                ChangedFile(self.repo_path / path.removeprefix(self._worktree_prefix), primary)
            )
        return changed

    def python_files_changed_since(self, ref: str = "HEAD~1") -> list[Path]:
        """Return only Python files changed between ``ref`` and ``HEAD``."""
        return self.source_files_changed_since(ref, extensions={".py", ".pyx", ".pyi"})

    def source_files_changed_since(
        self,
        ref: str = "HEAD~1",
        extensions: set[str] | None = None,
    ) -> list[Path]:
        """Return source files changed since ``ref``.

        ``extensions`` defaults to the full cross-language set COGANT
        can ingest (``.py``, ``.js``, ``.ts``, ``.rs``, ``.go``, …).
        Deletions are excluded because there is nothing to re-parse.
        """
        exts = extensions or self._SOURCE_EXTENSIONS
        changed = self.changed_since(ref)
        return [
            cf.path for cf in changed if cf.change_type != "D" and cf.path.suffix.lower() in exts
        ]

    def source_changes_since(
        self,
        ref: str = "HEAD~1",
        extensions: set[str] | None = None,
    ) -> list[ChangedFile]:
        """Return source changes, retaining deletions and rename metadata.

        The older path-only helper intentionally omits deleted files for
        callers that immediately open each path. Cache invalidation needs the
        complete change record so a deletion or rename cannot look like a
        zero-change run.
        """
        exts = extensions or self._SOURCE_EXTENSIONS
        return [change for change in self.changed_since(ref) if change.path.suffix.lower() in exts]

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _parse_name_status(self, stdout: str) -> list[ChangedFile]:
        """Parse ``git diff --name-status`` output into ChangedFile list."""
        changed: list[ChangedFile] = []
        if "\0" in stdout:
            fields = iter(stdout.split("\0"))
            for status in fields:
                if not status:
                    continue
                if status[0] in {"R", "C"}:
                    next(fields, None)  # old path
                path = next(fields, None)
                if path:
                    changed.append(ChangedFile(self.repo_path / path, status[0]))
            return changed

        # Retain the helper's line-oriented form for non -z inputs.
        for line in stdout.strip().splitlines():
            if not line:
                continue
            parts = line.split("\t")
            if len(parts) < 2:
                continue
            raw_status = parts[0]
            # Rename / copy entries have 3 columns: R100\told\tnew
            if raw_status[0] in {"R", "C"} and len(parts) >= 3:
                path = parts[-1]
            else:
                path = parts[1]
            change_type = raw_status[0]
            changed.append(
                ChangedFile(
                    path=self.repo_path / path.strip(),
                    change_type=change_type,
                )
            )
        return changed


# ----------------------------------------------------------------------
# Module-level convenience API (used by PipelineRunner incremental mode)
# ----------------------------------------------------------------------


def get_changed_files(
    repo_path: Path, since_commit: str, extensions: set[str] | None = None
) -> list[Path]:
    """Return source files changed between ``since_commit`` and ``HEAD``.

    Thin functional wrapper over :class:`IncrementalIngester` that the
    pipeline layer uses to resolve the restricted file list for an
    incremental run. Non-git paths return an empty list (never raise).

    Args:
        repo_path: Repository root.
        since_commit: Git ref to diff against (commit hash, tag, branch,
            or relative ref such as ``HEAD~1``).
        extensions: Optional set of file extensions to restrict to
            (e.g. ``{".py"}``). Defaults to
            :attr:`IncrementalIngester._SOURCE_EXTENSIONS` — the full
            cross-language set.

    Returns:
        List of absolute ``Path`` objects for files that exist on disk
        after the change (deletions are filtered out).
    """
    ingester = IncrementalIngester(repo_path)
    if not ingester.is_git_repo():
        return []
    return ingester.source_files_changed_since(since_commit, extensions=extensions)


def apply_incremental_patch(
    cached_stage_results: dict,
    new_stage_results: dict,
    changed_files: list[Path],
) -> dict:
    """Merge fresh stage_results into a cached snapshot.

    Used by the PipelineRunner incremental path to combine a previously
    cached bundle with the re-parsed subset produced by the current run.
    The merge rule is intentionally simple and conservative:

    * Every key present in ``new_stage_results`` overrides the cached
      value (fresh stages always win).
    * Keys that only exist in ``cached_stage_results`` are carried over
      unchanged.
    * The returned dict is a new object — neither input is mutated.
    * ``changed_files`` is attached to a synthetic ``incremental``
      block so callers can inspect the patch summary without having
      to reach into the full bundle.

    Args:
        cached_stage_results: Stage results pulled from the cache.
        new_stage_results: Stage results from the current re-parse.
        changed_files: Paths that triggered the re-parse (informational).

    Returns:
        A merged dict suitable for assigning back onto ``bundle.stage_results``.
    """
    merged: dict = dict(cached_stage_results)
    for key, value in new_stage_results.items():
        merged[key] = value
    merged["_incremental_patch"] = {
        "changed_count": len(changed_files),
        "changed_files": [str(p) for p in changed_files],
    }
    return merged
