"""Check folder-audit behavior on isolated copies of the two portable exports."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def bundle(tmp_path: Path) -> Path:
    tools = tmp_path / "tools"
    tools.mkdir()
    shutil.copy(ROOT / "tools/audit_folder_docs.py", tools)
    return shutil.copytree(ROOT / "skills", tmp_path / "skills")


def audit(bundle: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", "tools/audit_folder_docs.py", "skills"],
        cwd=bundle.parent,
        text=True,
        capture_output=True,
        check=False,
    )


def test_portable_exports_need_no_unmanaged_files(bundle: Path) -> None:
    result = audit(bundle)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("name", ["LICENSE", "SKILL.md", "references/standalone-validation.md"])
def test_export_digest_and_manifest_drift(bundle: Path, name: str) -> None:
    path = bundle / "aii-validate-gnn" / name
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    path.write_bytes(b"drift")
    assert "digest" in audit(bundle).stderr
    manifest = bundle / ".aii-skills-install.json"
    after = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest.write_text(manifest.read_text().replace(before, after))
    assert ".aii-skills-install.json" in audit(bundle).stderr


@pytest.mark.parametrize(
    "name", ["README.md", "AGENTS.md", "references/.hidden", "references/unused"]
)
def test_extra_entry_invalidates_coverage(bundle: Path, name: str) -> None:
    extra = bundle / "aii-check-release-compatibility" / name
    if name.endswith("unused"):
        extra.mkdir()
    else:
        extra.touch()
    assert "entries" in audit(bundle).stderr


@pytest.mark.parametrize("name", ["references", "LICENSE"])
def test_identical_symlink_is_not_a_managed_entry(bundle: Path, name: str) -> None:
    entry = bundle / "aii-validate-gnn" / name
    target = entry.rename(bundle.parent / name)
    entry.symlink_to(target, target_is_directory=target.is_dir())
    assert "symlink" in audit(bundle).stderr


def test_selection_receipt_required(bundle: Path) -> None:
    (bundle / "repository-selection.json").unlink()
    assert "repository-selection.json: missing" in audit(bundle).stderr


def test_links_and_sibling_coverage_still_apply(bundle: Path) -> None:
    (bundle / "AGENTS.md").unlink()
    folder = bundle / "independent"
    folder.mkdir()
    (folder / "guide.md").touch()
    skill = bundle / "aii-validate-gnn/SKILL.md"
    skill.write_text("[lost guide](not-here.md)")
    errors = audit(bundle).stderr
    assert "broken relative link: 'not-here.md'" in errors
    assert "skills: missing AGENTS.md" in errors
    assert "skills/independent: missing README.md" in errors


def test_missing_entire_bundle_is_reported(bundle: Path) -> None:
    shutil.rmtree(bundle)
    assert "missing skills directory" in audit(bundle).stderr
