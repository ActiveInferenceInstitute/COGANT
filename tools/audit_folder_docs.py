#!/usr/bin/env python3
"""Audit COGANT-owned folder README/AGENTS coverage and link hygiene."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEXT_DOC_NAMES = {"README.md", "AGENTS.md"}

# Host selection and portable install from aii-active-inference-skills a51b4323.
# Review a fresh export before changing these pins (tools/README.md).
SELECTION_SHA256 = "4084dbf09d3433880ba8b1750828152009ef29504994a4c179c353c004898746"
INSTALL_SHA256 = "2184ef533de7c835af75107c9d152d7ed4d761a1805c819f527cf94b1c525030"

HARD_EXCLUDED_PARTS = {
    # .aii is an editor/tool sidecar owned by the surrounding workspace, not
    # part of the COGANT source or release tree.
    ".aii",
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".venv",
    "__pycache__",
    "htmlcov",
    "node_modules",
    "site",
    "target",
}
EXCLUDED_PREFIXES = {
    "cogant/evaluation/eval_repos",
    "cogant/out",
    "cogant/output",
    "output",
}
README_EXCEPTIONS = {
    "cogant/docs": "MkDocs uses docs/index.md as the site root; docs/README.md is intentionally absent.",
}
DOCUMENTABLE_SUFFIXES = {
    ".bib",
    ".html",
    ".ipynb",
    ".json",
    ".md",
    ".mmd",
    ".py",
    ".rs",
    ".toml",
    ".txt",
    ".yaml",
    ".yml",
}
DOCUMENTABLE_FILENAMES = {
    "Dockerfile",
    "Makefile",
}
PLACEHOLDER_PATTERNS = (
    "Describe what belongs",
    "This directory is part of the COGANT codebase-to-GNN translation engine",
    "Machine-oriented index for automation and editors",
    "Run `uv run pytest tests/` from the repository root",
)
LINK_RE = re.compile(r"(?<!!)\[[^\]]+\]\(([^)]+)\)")


@dataclass(frozen=True)
class Finding:
    path: Path
    message: str
    line: int | None = None

    def render(self) -> str:
        rel = self.path.relative_to(ROOT) if self.path.is_relative_to(ROOT) else self.path
        if self.line is None:
            return f"{rel}: {self.message}"
        return f"{rel}:{self.line}: {self.message}"


def is_excluded(path: Path) -> bool:
    try:
        rel = path.relative_to(ROOT).as_posix()
    except ValueError:
        return False
    if any(part in HARD_EXCLUDED_PARTS for part in path.relative_to(ROOT).parts):
        return True
    return any(rel == prefix or rel.startswith(f"{prefix}/") for prefix in EXCLUDED_PREFIXES)


def tracked_and_untracked_files() -> set[Path]:
    tracked = subprocess.check_output(["git", "ls-files"], cwd=ROOT, text=True).splitlines()
    untracked = subprocess.check_output(
        ["git", "ls-files", "--others", "--exclude-standard"], cwd=ROOT, text=True
    ).splitlines()
    files: set[Path] = set()
    for raw in [*tracked, *untracked]:
        path = ROOT / raw
        if path.is_file() and not is_excluded(path):
            files.add(path)
    return files


def files_under(paths: Iterable[Path]) -> set[Path]:
    files: set[Path] = set()
    for raw_path in paths:
        path = raw_path if raw_path.is_absolute() else ROOT / raw_path
        if not path.exists() or is_excluded(path):
            continue
        if path.is_file():
            files.add(path)
            continue
        for child in path.rglob("*"):
            if child.is_file() and not is_excluded(child):
                files.add(child)
    return files


def is_documentable_file(path: Path) -> bool:
    if path.name in DOCUMENTABLE_FILENAMES:
        return True
    return path.suffix.lower() in DOCUMENTABLE_SUFFIXES


def documentable_dirs(files: set[Path]) -> set[Path]:
    dirs: set[Path] = set()
    for path in files:
        if not is_documentable_file(path):
            continue
        parent = path.parent
        while parent != ROOT.parent and parent != parent.parent:
            if parent == ROOT or is_excluded(parent):
                break
            dirs.add(parent)
            parent = parent.parent
    return dirs


def verified_file(path: Path, digest: str) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"{path.relative_to(ROOT)}: missing, symlink or non-file")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"{path.relative_to(ROOT)}: digest mismatch")
    return data


def managed_skill_dirs() -> set[Path]:
    """Only exact portable exports inherit the bundle's README and AGENTS."""
    bundle = ROOT / "skills"
    if bundle.is_symlink() or not bundle.is_dir():
        raise ValueError("missing skills directory or symlink")
    verified_file(bundle / "repository-selection.json", SELECTION_SHA256)
    manifest = json.loads(verified_file(bundle / ".aii-skills-install.json", INSTALL_SHA256))
    covered: set[Path] = set()
    for skill, entries in manifest["skills"].items():
        folder = bundle / skill
        expected_files = {folder / name for name in entries}
        for directory in (folder, folder / "references"):
            if directory.is_symlink() or not directory.is_dir():
                raise ValueError(f"{directory.relative_to(ROOT)}: missing directory or symlink")
            expected = {path.name for path in expected_files if path.parent == directory}
            if directory == folder:
                expected.add("references")
            if {child.name for child in directory.iterdir()} != expected:
                raise ValueError(f"{directory.relative_to(ROOT)}: unexpected or missing entries")
            covered.add(directory)
        for name, digest in entries.items():
            verified_file(folder / name, digest)
    for guide in TEXT_DOC_NAMES:
        if (bundle / guide).is_symlink():
            raise ValueError(f"{guide}: symlink")
    return covered


def audit_coverage(files: set[Path], *, full: bool = False) -> list[Finding]:
    findings: list[Finding] = []
    covered: set[Path] = set()
    bundle = ROOT / "skills"
    if full or any(path.is_relative_to(bundle) for path in files):
        try:
            covered = managed_skill_dirs()
        except (OSError, ValueError) as error:
            findings.append(Finding(bundle, f"invalid portable export: {error}"))
    file_set = {path.relative_to(ROOT) for path in files if path.is_relative_to(ROOT)}
    for folder in sorted(documentable_dirs(files), key=lambda p: p.relative_to(ROOT).as_posix()):
        if folder in covered:
            continue
        rel = folder.relative_to(ROOT).as_posix()
        readme = Path(rel) / "README.md"
        agents = Path(rel) / "AGENTS.md"
        if readme not in file_set and rel not in README_EXCEPTIONS:
            findings.append(Finding(folder, "missing README.md"))
        if agents not in file_set:
            findings.append(Finding(folder, "missing AGENTS.md"))
    return findings


def iter_doc_files(files: set[Path]) -> Iterable[Path]:
    for path in sorted(files):
        skill_doc = path.is_relative_to(ROOT / "skills") and path.suffix == ".md"
        if skill_doc and any(p.is_symlink() for p in (path, *path.parents) if p.is_relative_to(ROOT)):
            continue
        if (path.name in TEXT_DOC_NAMES or skill_doc) and not is_excluded(path):
            yield path


def audit_placeholders(files: set[Path]) -> list[Finding]:
    findings: list[Finding] = []
    for path in iter_doc_files(files):
        text = path.read_text(encoding="utf-8", errors="ignore")
        for line_number, line in enumerate(text.splitlines(), start=1):
            for pattern in PLACEHOLDER_PATTERNS:
                if pattern in line:
                    findings.append(Finding(path, f"placeholder boilerplate: {pattern!r}", line_number))
    return findings


def is_external_link(target: str) -> bool:
    lowered = target.lower()
    return target.startswith("#") or lowered.startswith(("http://", "https://", "mailto:"))


def audit_links(files: set[Path]) -> list[Finding]:
    findings: list[Finding] = []
    for path in iter_doc_files(files):
        text = path.read_text(encoding="utf-8", errors="ignore")
        for line_number, line in enumerate(text.splitlines(), start=1):
            for match in LINK_RE.finditer(line):
                target = match.group(1).strip()
                if is_external_link(target):
                    continue
                target = target.split("#", 1)[0]
                if not target:
                    continue
                resolved = (path.parent / target).resolve()
                if not resolved.exists():
                    findings.append(Finding(path, f"broken relative link: {match.group(1)!r}", line_number))
    return findings


def audit_documented_exceptions(files: set[Path]) -> list[Finding]:
    findings: list[Finding] = []
    file_set = {path.relative_to(ROOT) for path in files if path.is_relative_to(ROOT)}
    for rel, reason in README_EXCEPTIONS.items():
        readme = Path(rel) / "README.md"
        if readme in file_set:
            findings.append(Finding(ROOT / readme, f"README.md should remain absent: {reason}"))
    return findings


def audit(files: set[Path], *, full: bool = False) -> list[Finding]:
    return [
        *audit_coverage(files, full=full),
        *audit_documented_exceptions(files),
        *audit_placeholders(files),
        *audit_links(files),
    ]



def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "paths",
        nargs="*",
        type=Path,
        help="Optional files or directories to scan. Defaults to git-tracked and untracked COGANT-owned files.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    files = files_under(args.paths) if args.paths else tracked_and_untracked_files()
    findings = audit(files, full=not args.paths or Path("skills") in args.paths)
    if findings:
        print("Folder documentation audit failed:", file=sys.stderr)
        for finding in findings:
            print(f"- {finding.render()}", file=sys.stderr)
        return 1
    print("Folder documentation audit passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
