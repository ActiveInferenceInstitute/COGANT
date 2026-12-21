"""Exercise the two reader contexts without building a manuscript or changing a checkout."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "cogant/docs")]

import audit_folder_docs
import verify_manuscript_links
from document_links import local_links
from manuscript_figures import MANUSCRIPT_FIGURES, copy_manuscript_figures

from run_gate import ARMS, build_release_steps


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


@pytest.fixture
def guides(tmp_path: Path) -> Path:
    root = tmp_path / "guide checkout"
    root.mkdir()
    git(root, "init", "-q")
    write(root / "README.md", "[Documentation](docs/README.md)\n")
    write(root / "docs/README.md", "[Authoring](manuscript/README.md)\n")
    write(root / "docs/manuscript/README.md", "[Syntax](SYNTAX.md)\n")
    write(
        root / "docs/manuscript/SYNTAX.md",
        "[Guide][guide]\n\n[guide]: ../guides/build.md\n",
    )
    write(
        root / "docs/guides/build.md",
        '[Notes](<notes (a).md> "title") and ![map][map]\n\n'
        '[map]: map%20%281%29.png?raw=1#detail "overview"\n\n'
        "`[literal](not-present)`\n\n~~~md\n![example](gone.png)\n~~~\n",
    )
    write(root / "docs/guides/notes (a).md", "## More notes\n")
    write(root / "docs/guides/map (1).png", "map\n")
    write(
        root / "docs/manuscript/01_chapter.md", "![Generated](../figures/figure.png)\n"
    )
    write(root / ".aii/docs/INTEGRATION.md", "[Map](../../docs/)\n")
    git(root, "add", ".")
    return root


@pytest.mark.parametrize("name", ["docs/README.md", "docs/guides/map (1).png"])
def test_public_target_must_be_indexed_even_when_local_bytes_remain(guides, name):
    assert not audit_folder_docs.audit_public_guides(guides)
    git(guides, "rm", "--cached", "--", name)
    assert (guides / name).is_file()
    errors = audit_folder_docs.audit_public_guides(guides)
    assert any(name in error.message for error in errors)
    git(guides, "add", "--", name)
    assert not audit_folder_docs.audit_public_guides(guides)


@pytest.mark.parametrize(
    "source, target",
    [
        ("guides/README.md", "guides/first_project.md"),
        ("guides/AGENTS.md", "guides/first_project.md"),
        ("reference/documentation_modules.md", "api/finite_models.md"),
    ],
)
def test_package_navigation_follows_the_index(guides, source, target):
    docs = guides / "cogant/docs"
    page = write(docs / source, f"[Read](../{target})\n")
    local = write(docs / target, "# Reader\n")
    git(guides, "add", "cogant/docs")
    assert not audit_folder_docs.audit_public_guides(guides)
    git(guides, "rm", "--cached", "--", str(local.relative_to(guides)))
    assert local.is_file()
    errors = audit_folder_docs.audit_public_guides(guides)
    assert any(e.path == page and target in e.message for e in errors)


def test_local_generation_and_unstaged_edit_cannot_hide_a_bad_indexed_guide(guides):
    write(guides / ".gitignore", "output/\n")
    write(guides / "output/figures/figure.png", "generated\n")
    page = write(
        guides / ".aii/docs/INTEGRATION.md", "![image](../../output/figures/figure.png)"
    )
    git(guides, "add", "--", ".aii/docs/INTEGRATION.md")
    write(page, "See the generator.")
    errors = audit_folder_docs.audit_public_guides(guides)
    assert any(
        error.path == page and "output/figures/figure.png" in error.message
        for error in errors
    )


@pytest.mark.parametrize(
    "name, replacement",
    [
        ("README.md", "`[Documentation](docs/README.md)`"),
        ("README.md", "![Map](docs/README.md)"),
        ("docs/README.md", "[authoring]: manuscript/README.md"),
    ],
)
def test_public_entry_point_requires_a_navigation_link(guides, name, replacement):
    page = write(guides / name, replacement)
    git(guides, "add", name)
    errors = audit_folder_docs.audit_public_guides(guides)
    assert any(
        error.path == page and "missing navigation link" in error.message
        for error in errors
    )


@pytest.mark.parametrize(
    "bad", ["notes%20(a).md/", "Notes%20(a).md", "notes%20(a).md#missing"]
)
def test_guide_rejects_wrong_kind_case_or_anchor(guides, bad):
    page = guides / "docs/guides/build.md"
    write(page, "[Notes](notes%20(a).md#more%2Dnotes)\n")
    assert not audit_folder_docs.audit_public_guides(guides)
    write(page, f"[Notes]({bad})\n")
    assert any(
        error.path == page for error in audit_folder_docs.audit_public_guides(guides)
    )


def test_link_reader_treats_examples_as_literals_and_decodes_once():
    text = (
        "[![Map](plots/plot(1).png)](guide%23a%2520.md?raw=1#part%202)\n\n"
        '![Other][key]\n\n[key]: <plots/plot 2.png> "title"\n\n'
        "\\[escaped](absent) and ``[code](gone)``\n\n"
        "    [indented](absent)\n\n```md\n![example](gone.png)\n```\n"
    )
    assert [(link.image, link.path, link.fragment) for link in local_links(text)] == [
        (False, "guide#a%20.md", "part 2"),
        (True, "plots/plot(1).png", ""),
        (True, "plots/plot 2.png", ""),
    ]


@pytest.fixture(scope="module")
def promoted(tmp_path_factory):
    """Promote real tracked evaluation figures through the native copier."""
    root = tmp_path_factory.mktemp("promoted")
    figures = tuple(
        f for f in MANUSCRIPT_FIGURES if f.source.startswith("cogant/evaluation/")
    )
    assert figures
    for figure in figures:
        for name in (figure.source, figure.source_artifact):
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, root / name)
    text = "\n\n".join(f"![Plot](../figures/{f.destination})" for f in figures)
    write(root / "docs/manuscript/01_results.md", text)
    write(root / "output/manuscript/01_results.md", text)
    write(root / "output/manuscript/README.md", "![Example](../figures/ignored.png)")
    copy_manuscript_figures(root, figures=figures, strict=True)
    return root, figures


@pytest.fixture
def chapter(tmp_path, promoted):
    root, figures = promoted
    for folder in ("docs", "output"):
        shutil.copytree(root / folder, tmp_path / folder)
    page = Path("manuscript/01_results.md")
    return tmp_path / "docs" / page, tmp_path / "output" / page, figures


def test_only_promoted_targets_resolve_from_the_hydrated_chapter(tmp_path, chapter):
    _, _, figures = chapter
    check = verify_manuscript_links.check_hydrated_links
    check(tmp_path, figures)
    for figure in figures:
        image = tmp_path / "output/figures" / figure.destination
        held = image.rename(tmp_path / image.name)
        with pytest.raises(ValueError, match=image.name):
            check(tmp_path, figures)
        held.rename(image)
        check(tmp_path, figures)


@pytest.mark.parametrize("replacement", ["directory", "symlink", "file"])
def test_staged_repository_links_require_the_declared_kind_and_path(
    tmp_path, chapter, replacement
):
    source, staged, figures = chapter
    schema = write(tmp_path / "cogant/schemas/semantic.py", "# schema\n")
    docs = tmp_path / "cogant/docs"
    docs.mkdir()
    for page in (source, staged):
        write(
            page,
            page.read_text()
            + "\n\n[Schema](../../cogant/schemas/semantic.py) [Docs](../../cogant/docs/)",
        )
    check = verify_manuscript_links.check_hydrated_links
    check(tmp_path, figures)
    target = docs if replacement == "file" else schema
    other = target.rename(target.with_name("other"))
    if replacement == "file":
        write(target, "misplaced file")
    elif replacement == "directory":
        target.mkdir()
    else:
        target.symlink_to(other)
    with pytest.raises(ValueError, match=target.name):
        check(tmp_path, figures)


def test_hydration_preserves_order_and_requires_real_image_references(
    tmp_path, chapter
):
    source, staged, figures = chapter
    check = verify_manuscript_links.check_hydrated_links
    text = staged.read_text()
    write(staged, "\n\n".join(reversed(text.split("\n\n"))))
    with pytest.raises(ValueError, match=staged.name):
        check(tmp_path, figures)
    literal = f"`{text.splitlines()[0]}`\n" + "\n".join(text.splitlines()[1:])
    write(staged, literal)
    write(source, literal)
    with pytest.raises(ValueError, match=figures[0].destination):
        check(tmp_path, figures)


def test_stage_requires_the_chapter_and_matching_sidecar(tmp_path, chapter):
    _, staged, figures = chapter
    check = verify_manuscript_links.check_hydrated_links
    held = staged.rename(tmp_path / staged.name)
    with pytest.raises(ValueError, match=staged.name):
        check(tmp_path, figures)
    held.rename(staged)
    image = tmp_path / "output/figures" / figures[0].destination
    write(image.with_suffix(".figure.json"), "{}")
    with pytest.raises(ValueError, match=image.name):
        check(tmp_path, figures)


def test_wrong_bytes_or_rebased_figure_cannot_pass_by_basename(tmp_path, chapter):
    source, staged, figures = chapter
    image = tmp_path / "output/figures" / figures[0].destination
    decoy = tmp_path / image.name
    shutil.copyfile(image, decoy)
    original = source.read_text()
    for page in (source, staged):
        write(page, original.replace("../figures/", "../../", 1))
    with pytest.raises(ValueError, match="unexpected image"):
        verify_manuscript_links.check_hydrated_links(tmp_path, figures)
    for page in (source, staged):
        write(page, original)
    image.write_bytes(b"stale")
    with pytest.raises(ValueError, match=image.name):
        verify_manuscript_links.check_hydrated_links(tmp_path, figures)


def test_generated_guide_cannot_supply_a_missing_authored_figure(tmp_path, chapter):
    source, staged, figures = chapter
    image = figures[0].destination
    first, rest = staged.read_text().split("\n\n", 1)
    reference = f'![plot][p]\n\n[p]: <../figures/{image}> "Title"\n\n{rest}'
    for page in (source, staged):
        write(page, reference)
    check = verify_manuscript_links.check_hydrated_links
    assert check(tmp_path, figures) == len(figures)
    write(staged.with_name("README.md"), first)
    for page in (source, staged):
        write(page, rest)
    with pytest.raises(ValueError, match=image):
        check(tmp_path, figures)


def test_staged_inventory_comes_from_registry_not_just_remaining_files(
    tmp_path, chapter
):
    _, _, figures = chapter
    manifest = tmp_path / "output/figures/manifest.json"
    data = json.loads(manifest.read_bytes())
    data["figures"].pop()
    data["copied_count"] = len(data["figures"])
    write(manifest, json.dumps(data))
    with pytest.raises(ValueError, match="registry"):
        verify_manuscript_links.check_hydrated_links(tmp_path, figures)


def test_manuscript_and_release_share_a_staged_check_only_after_render():
    release = dict(build_release_steps())
    assert release["folder-docs"] in ARMS["content"].steps
    staged = release["hydrated-figure-links"]
    assert "--staged" in staged.argv
    assert staged == ARMS["manuscript"].steps[-1]
    assert staged not in ARMS["content"].steps + ARMS["docs"].steps
    assert "--require-generated" in release["render-receipt"].argv
    assert "--require-pdf" in release["render-receipt"].argv
