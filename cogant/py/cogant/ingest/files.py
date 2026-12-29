"""File enumeration and filtering for repository ingest."""

import hashlib
import logging
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath

logger = logging.getLogger(__name__)

__all__ = ["FileInfo", "FileEnumerator", "LANGUAGE_EXTENSIONS", "TEST_PATTERNS", "IGNORE_PATTERNS"]


LANGUAGE_EXTENSIONS = {
    "python": {".py", ".pyx", ".pyi"},
    "javascript": {".js", ".jsx", ".mjs", ".cjs"},
    "typescript": {".ts", ".tsx"},
    "rust": {".rs"},
    "go": {".go"},
    "java": {".java"},
    "cpp": {".cpp", ".cc", ".cxx", ".h", ".hpp", ".c"},
    "csharp": {".cs"},
    "ruby": {".rb"},
    "php": {".php"},
}

TEST_PATTERNS = {
    "test_",
    "_test.py",
    "_spec.py",
    "tests/",
    "test/",
    "__tests__/",
    "spec/",
}

IGNORE_PATTERNS = {
    "__pycache__",
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "target",
    "dist",
    "build",
    ".egg-info",
    ".pytest_cache",
    ".tox",
    ".mypy_cache",
    ".idea",
    ".vscode",
    ".DS_Store",
    "*.egg",
    "*.whl",
}


@dataclass
class FileInfo:
    """Information about a source file."""

    path: Path
    """Absolute path to file."""

    relative_path: str
    """Path relative to repository root."""

    language: str | None
    """Detected programming language."""

    size_bytes: int
    """File size in bytes."""

    is_test: bool = False
    """Whether file is a test file."""

    checksum: str | None = None
    """SHA256 checksum of file contents."""


@dataclass(frozen=True)
class _IgnoreRule:
    pattern: str
    directory_only: bool
    exclude: bool

    def matches(self, prefix: PurePosixPath) -> bool:
        if not self.pattern.startswith("/"):
            return fnmatchcase(prefix.name, self.pattern)
        # Track how many components could have matched after each segment.
        # An interior ** consumes zero or more directories. A terminal /**
        # matches entries beneath a directory, never that directory itself.
        parts = prefix.parts[1:]
        segments = self.pattern[1:].split("/")
        positions = {0}
        for index, segment in enumerate(segments):
            if segment == "**":
                minimum = min(positions) + int(index == len(segments) - 1)
                positions = set(range(minimum, len(parts) + 1))
            else:
                positions = {
                    pos + 1
                    for pos in positions
                    if pos < len(parts) and fnmatchcase(parts[pos], segment)
                }
            if not positions:
                return False
        return len(parts) in positions


class FileEnumerator:
    """Enumerate files in a repository with language detection and filtering."""

    def __init__(self, repo_root: Path, respect_gitignore: bool = True):
        """Initialize file enumerator.

        Args:
            repo_root: Root path of repository.
            respect_gitignore: If True, skip files matching .gitignore patterns.
        """
        self.repo_root = Path(repo_root).resolve()
        self.respect_gitignore = respect_gitignore
        self._gitignore_patterns: set[str] | None = None
        self._gitignore_rules: list[_IgnoreRule] = []

    def _load_gitignore(self) -> set[str]:
        """Cache rules in file order and retain the original set for inspection."""
        if self._gitignore_patterns is not None:
            return self._gitignore_patterns

        patterns = set()
        gitignore_path = self.repo_root / ".gitignore"

        if gitignore_path.is_file() and gitignore_path.resolve().is_relative_to(self.repo_root):
            try:
                with open(gitignore_path) as f:
                    for line in f:
                        line = line.strip()
                        if not line or line.startswith("#"):
                            continue
                        patterns.add(line)
                        pattern = line.removeprefix("!").rstrip("/")
                        if not pattern or pattern == ".":
                            continue
                        if pattern.startswith(("\\!", "\\#")):
                            pattern = pattern[1:]
                        # A leading or internal slash anchors a rule to
                        # the root. Bare names match at every depth.
                        if "/" in pattern:
                            pattern = "/" + pattern.lstrip("/")
                        self._gitignore_rules.append(
                            _IgnoreRule(
                                pattern,
                                directory_only=line.endswith("/"),
                                exclude=not line.startswith("!"),
                            )
                        )
            except Exception as e:
                logger.warning(f"Failed to load .gitignore: {e}")

        self._gitignore_patterns = patterns
        return patterns

    def should_ignore(self, path: Path) -> bool:
        """Check if path should be ignored based on patterns.

        Directory patterns are matched against the components *below* the
        repository root only, so a repository checked out under a directory
        named ``build``/``dist``/``target``/... is still ingested.

        Args:
            path: Path to check.

        Returns:
            True if path should be ignored.
        """
        try:
            relative = path.relative_to(self.repo_root)
        except ValueError:
            # Not lexically below the root (caller passed an unrelated or
            # unresolved path): fall back to matching every component.
            relative = path

        # Always ignore certain patterns
        if any(part.endswith(".egg-info") for part in relative.parts):
            return True
        for ignore_pattern in IGNORE_PATTERNS:
            if ignore_pattern in relative.parts or path.name.endswith(ignore_pattern):
                return True

        if not self.respect_gitignore or not self._load_gitignore():
            return False

        # The last matching rule wins for each path component. A child
        # cannot be re-included unless every excluded parent is reopened.
        prefix = PurePosixPath("/")
        for depth, part in enumerate(relative.parts, start=1):
            prefix /= part
            for rule in reversed(self._gitignore_rules):
                if not rule.matches(prefix):
                    continue
                if rule.directory_only and depth == len(relative.parts) and not path.is_dir():
                    continue
                if rule.exclude:
                    return True
                break

        return False

    # Retain the original helper name for callers of earlier releases.
    _should_ignore = should_ignore

    def _detect_language(self, path: Path) -> str | None:
        """Detect programming language from file extension.

        Args:
            path: File path.

        Returns:
            Language name or None if not recognized.
        """
        suffix = path.suffix.lower()

        for lang, extensions in LANGUAGE_EXTENSIONS.items():
            if suffix in extensions:
                return lang

        return None

    def _is_test_file(self, relative_path: str) -> bool:
        """Check if file is likely a test file.

        Args:
            relative_path: Relative path to file.

        Returns:
            True if file appears to be a test.
        """
        for pattern in TEST_PATTERNS:
            if pattern in relative_path:
                return True
        return False

    def _compute_checksum(self, path: Path) -> str:
        """Compute SHA256 checksum of file.

        Args:
            path: File path.

        Returns:
            Hex-encoded SHA256 hash.
        """
        try:
            sha256_hash = hashlib.sha256()
            with open(path, "rb") as f:
                # Read in chunks to handle large files
                for chunk in iter(lambda: f.read(4096), b""):
                    sha256_hash.update(chunk)
            return sha256_hash.hexdigest()
        except Exception as e:
            logger.warning(f"Failed to compute checksum for {path}: {e}")
            return ""

    def enumerate(
        self, include_test_files: bool = True, compute_checksums: bool = False
    ) -> list[FileInfo]:
        """Enumerate all source files in repository.

        Args:
            include_test_files: Include test files in results.
            compute_checksums: Compute SHA256 checksums for each file.

        Returns:
            List of FileInfo for source files.
        """
        files: list[FileInfo] = []

        try:
            for path in self.repo_root.rglob("*"):
                if not path.is_file():
                    continue

                # Reject files whose real path escapes the repository root.
                # pathlib rglob recurses through symlinked directories and
                # is_file() follows symlinks, so without this guard a hostile
                # repo could place a symlink that reads/analyzes host files
                # outside the repo (scope escape + content exfiltration into
                # the exported bundle). Resolve and require containment.
                try:
                    resolved = path.resolve()
                    resolved.relative_to(self.repo_root.resolve())
                except (OSError, ValueError):
                    logger.warning(f"Skipping path outside repository root: {path}")
                    continue

                if self.should_ignore(path):
                    continue

                # Detect language
                language = self._detect_language(path)
                if language is None:
                    continue

                # Check if test file
                try:
                    relative_path = path.relative_to(self.repo_root)
                except ValueError:
                    continue

                is_test = self._is_test_file(str(relative_path))
                if is_test and not include_test_files:
                    continue

                # Get file size
                try:
                    size_bytes = path.stat().st_size
                except OSError:
                    logger.warning(f"Could not stat file: {path}")
                    continue

                # Compute checksum if requested
                checksum = None
                if compute_checksums:
                    checksum = self._compute_checksum(path)

                file_info = FileInfo(
                    path=path,
                    relative_path=str(relative_path),
                    language=language,
                    size_bytes=size_bytes,
                    is_test=is_test,
                    checksum=checksum,
                )
                files.append(file_info)

        except Exception as e:
            logger.error(f"Error enumerating files in {self.repo_root}: {e}")

        return files
