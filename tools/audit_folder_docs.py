#!/usr/bin/env python3
"""Audit COGANT-owned folder README/AGENTS coverage and link hygiene."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEXT_DOC_NAMES = {"README.md", "AGENTS.md"}

# The portable source revision is recorded in skills/repository-selection.json.
# Review a fresh export before changing these pins (tools/README.md).
SELECTION_SHA256 = "e0c6433ba582f388bc58f55a95ae1ce2f4fa935f291ee203b7c7f109994b0fcf"
INSTALL_SHA256 = "f8b37f7aeaf527ad8843d1a59e0060f8660afa6c368860bb8e576d69d986df78"

HARD_EXCLUDED_PARTS = {
    # The generated .aii pages have their own layout, but tracked links are public.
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


def is_public_guide(path: Path) -> bool:
    """Select project navigation and authoring helpers, never rendered chapters."""
    return path.suffix == ".md" and (
        path.parent.as_posix()
        in {".", "docs", "tools", "scripts", "cogant/evaluation/eval_repos"}
        or path.is_relative_to("docs/guides")
        or path.is_relative_to(".aii")
        or (path.is_relative_to("cogant/docs") and path.name in TEXT_DOC_NAMES)
        or path.as_posix()
        in {
            "cogant/README.md",
            "cogant/AGENTS.md",
            "cogant/docs/index.md",
            "cogant/docs/reference/documentation_modules.md",
        }
        or (
            path.parent == Path("docs/manuscript")
            and path.name in TEXT_DOC_NAMES | {"SYNTAX.md"}
        )
    )


def audit_public_guides(root: Path, working: Iterable[Path] = ()) -> list[Finding]:
    """Check both indexed guides and pending edits against the exact Git path set."""
    from document_links import anchors, local_links

    raw = subprocess.check_output(["git", "ls-files", "--stage", "-z"], cwd=root)
    files = {}
    for entry in raw.split(b"\0"):
        if entry:
            header, name = entry.split(b"\t", 1)
            mode, oid, stage = header.split()
            if mode in {b"100644", b"100755"} and stage == b"0":
                files[Path(os.fsdecode(name))] = oid.decode()
    directories = {parent for file in files for parent in file.parents}

    @cache
    def indexed(name: Path) -> str:
        return subprocess.check_output(
            ["git", "cat-file", "blob", files[name]], cwd=root
        ).decode()

    required = {
        Path("README.md"): Path("docs/README.md"),
        Path("docs/README.md"): Path("docs/manuscript/README.md"),
    }
    guides = {f for f in files if is_public_guide(f)}
    guides.update(filter(is_public_guide, (p.relative_to(root) for p in working)))
    findings: list[Finding] = []
    for name in sorted(guides | required.keys()):
        page = root / name
        if name not in files or not page.is_file() or page.resolve() != page:
            findings.append(Finding(page, f"missing tracked guide: {name}"))
            continue
        for text in dict.fromkeys((indexed(name), page.read_text(encoding="utf-8"))):
            targets = set()
            for link in local_links(text, same_page=True):
                target = (
                    Path(os.path.normpath(name.parent / link.path))
                    if link.path
                    else name
                )
                if not link.image:
                    targets.add(target)
                local = root / target
                present = (
                    target in files and not link.path.endswith("/") and local.is_file()
                ) or (not link.image and target in directories and local.is_dir())
                if not present or local.resolve() != local:
                    findings.append(
                        Finding(page, f"missing tracked target: {target}", link.line)
                    )
                elif (
                    link.fragment
                    and target.suffix == ".md"
                    and target in files
                    and link.fragment
                    not in anchors(text if target == name else indexed(target))
                ):
                    findings.append(
                        Finding(page, f"missing tracked anchor: {link.url}", link.line)
                    )
            if name in required and required[name] not in targets:
                findings.append(
                    Finding(page, f"missing navigation link to {required[name]}")
                )
    return findings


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


def audit(
    files: set[Path], *, full: bool = False, public: bool = False
) -> list[Finding]:
    # Explicit path audits also run on standalone portable exports without a Git index.
    local = {p for p in files if not (public and is_public_guide(p.relative_to(ROOT)))}
    return [
        *audit_coverage(files, full=full),
        *audit_documented_exceptions(files),
        *audit_placeholders(files),
        *audit_links(local),
        *(audit_public_guides(ROOT, files) if public else []),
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
    findings = audit(
        files,
        full=not args.paths or Path("skills") in args.paths,
        public=not args.paths,
    )
    if findings:
        print("Folder documentation audit failed:", file=sys.stderr)
        for finding in findings:
            print(f"- {finding.render()}", file=sys.stderr)
        return 1
    print("Folder documentation audit passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
