"""Source digest changes should follow the inputs consumed by ingest."""

from pathlib import Path

import pytest

from cogant.cache.hasher import hash_repo
from cogant.ingest.files import FileEnumerator

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("relative", ["src/keep.py", "src/a/keep.py", "src/a/b/keep.py"])
def test_recursive_negation_matches_any_depth(tmp_path: Path, relative: str) -> None:
    (tmp_path / ".gitignore").write_text("*.py\n!src/**/keep.py\n")
    kept = tmp_path / relative
    kept.parent.mkdir(parents=True)
    kept.write_text("value = 1\n")
    skipped = kept.with_name("skip.py")
    skipped.write_text("value = 1\n")
    assert [f.relative_path for f in FileEnumerator(tmp_path).enumerate()] == [relative]
    before = hash_repo(tmp_path)
    skipped.write_text("value = 2\n")
    assert hash_repo(tmp_path) == before
    kept.write_text("value = 2\n")
    assert hash_repo(tmp_path) != before


def test_ignored_sources_do_not_change_the_digest(tmp_path: Path) -> None:
    repo = tmp_path / "build" / "project"
    repo.mkdir(parents=True)
    source = repo / "main.py"
    source.write_text("x = 1\n")
    (repo / ".gitignore").write_text("ignored.py\n*.generated.py\ngenerated/\n/src/derived/\n")
    before = hash_repo(repo)
    custom = hash_repo(repo, extensions=[".py", ".csv"])
    ignored = [
        "build/generated.py",
        "dist/main.py",
        "target/code.rs",
        "pkg.egg-info/metadata.py",
        ".tox/test.py",
        ".pytest_cache/test.py",
        ".mypy_cache/cache.py",
        "venv/lib/vendor.py",
        "nested/ignored.py",
        "code.generated.py",
        "nested/generated/code.py",
        "src/derived/output.py",
        "generated/values.csv",
    ]
    for name in ignored:
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("ignored\n")

    assert [item.relative_path for item in FileEnumerator(repo).enumerate()] == ["main.py"]
    assert hash_repo(repo) == before
    assert hash_repo(repo, extensions=[".py", ".csv"]) == custom
    source.write_text("x = 2\n")
    assert hash_repo(repo) != before
    assert hash_repo(repo, extensions=[".py", ".csv"]) != custom


def test_ignore_policy_and_independent_root_manifests_are_inputs(tmp_path: Path) -> None:
    source = tmp_path / "generated.py"
    source.write_text("x = 1\n")
    rules = tmp_path / ".gitignore"
    rules.write_text("generated.py\nsetup.py\nrequirements.txt\n")
    digest = hash_repo(tmp_path)
    source.unlink()
    assert hash_repo(tmp_path) == digest

    for name in ("setup.py", "requirements.txt"):
        (tmp_path / name).write_text("dependency\n")
        changed = hash_repo(tmp_path)
        assert changed != digest
        digest = changed
    rules.write_text("setup.py\nrequirements.txt\n")
    assert hash_repo(tmp_path) != digest


def test_ignored_root_package_marker_changes_resolution_but_its_contents_do_not(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "demo"
    repo.mkdir()
    (repo / ".gitignore").write_text("__init__.py\n")
    (repo / "main.py").write_text("from demo.helper import read\n\ndef run():\n    return read()\n")
    (repo / "helper.py").write_text("def read():\n    return 1\n")
    without_marker = hash_repo(repo)
    (repo / "nested").mkdir()
    (repo / "nested/__init__.py").touch()
    assert hash_repo(repo) == without_marker
    marker = repo / "__init__.py"
    marker.touch()
    with_marker = hash_repo(repo)
    assert with_marker != without_marker
    assert {f.relative_path for f in FileEnumerator(repo).enumerate()} == {"main.py", "helper.py"}
    marker.write_text("ignored = True\n")
    assert hash_repo(repo) == with_marker
    marker.unlink()
    assert hash_repo(repo) == without_marker


@pytest.mark.parametrize(
    ("rules", "included"),
    [
        ("generated/\n!src/generated/\n", True),
        ("!src/generated/\ngenerated/\n", False),
        ("generated/\n!src/generated/\ngenerated/\n", False),
        ("generated/\n!src/generated/kept.py\n", False),  # Parent still excluded.
        ("*.py\n!/src/generated/kept.py\n", True),
        ("generated/\n!src/generated/\n*.py\n", False),
    ],
)
def test_ordered_ignore_rules_apply_to_enumeration_and_hashing(
    tmp_path: Path, rules: str, included: bool
) -> None:
    (tmp_path / ".gitignore").write_text(rules)
    kept = tmp_path / "src/generated/kept.py"
    other = tmp_path / "other/src/generated/kept.py"
    for source in (kept, other):
        source.parent.mkdir(parents=True)
        source.write_text("value = 1\n")

    files = FileEnumerator(tmp_path).enumerate()
    expected = [str(kept.relative_to(tmp_path))] if included else []
    assert [f.relative_path for f in files] == expected
    for extensions in (None, [".py"]):
        before = hash_repo(tmp_path, extensions)
        other.write_text("value = 2\n")
        assert hash_repo(tmp_path, extensions) == before
        kept.write_text("value = 2\n")
        assert (hash_repo(tmp_path, extensions) != before) is included
        kept.write_text("value = 1\n")
        other.write_text("value = 1\n")
