"""Only successful, nontrivial PDF renders replace the documentation receipt."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def render_workspace(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location(
        "render_manuscript", ROOT / "scripts/render_manuscript.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    receipt = tmp_path / "docs/manuscript-render.json"
    receipt.parent.mkdir()
    receipt.write_text("previous successful render\n", encoding="utf-8")
    pdf = tmp_path / "COGANT.pdf"
    pdf.write_bytes(b"previous artifact")
    source = tmp_path / "00_abstract.md"
    source.write_text("# Example\n", encoding="utf-8")
    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(module, "RECEIPT", receipt)
    return module, receipt, pdf, source


def test_render_receipt_binds_actual_input_and_artifact_bytes(
    render_workspace, tmp_path
):
    module, receipt, pdf, source = render_workspace
    staged = tmp_path / "staged.pdf"
    content = b"%PDF-1.4\n" + b"x" * 10_001
    staged.write_bytes(content)
    inputs = module.input_manifest([source])
    assert module.publish_render(staged, pdf, [source], inputs) == 0
    recorded = json.loads(receipt.read_text(encoding="utf-8"))
    assert pdf.read_bytes() == content
    assert recorded["pdf_sha256"] == hashlib.sha256(content).hexdigest()
    assert recorded["pdf_bytes"] == len(content)
    assert recorded["inputs"] == [
        {
            "path": source.name,
            "sha256": hashlib.sha256(b"# Example\n").hexdigest(),
            "size_bytes": len(b"# Example\n"),
        }
    ]
    assert recorded["artifact_availability"] == {
        "scope": "local-output",
        "observed_at_render": True,
        "retained_in_repository": False,
        "fresh_clone_comparable": False,
    }


@pytest.mark.parametrize("failure", ["missing", "small", "changed-input"])
def test_render_refusal_preserves_prior_receipt_and_pdf(
    render_workspace, tmp_path, failure
):
    module, receipt, pdf, source = render_workspace
    before = module.input_manifest([source])
    staged = tmp_path / "staged.pdf"
    if failure != "missing":
        staged.write_bytes(b"x" * (20 if failure == "small" else 10_001))
    if failure == "changed-input":
        source.write_text("# Concurrent edit\n", encoding="utf-8")
    assert module.publish_render(staged, pdf, [source], before) == 1
    assert receipt.read_text(encoding="utf-8") == "previous successful render\n"
    assert pdf.read_bytes() == b"previous artifact"


def test_published_pdf_stays_readable_until_atomic_replacement(
    render_workspace, tmp_path, monkeypatch
):
    module, _receipt, pdf, source = render_workspace
    staged = tmp_path / "staged.pdf"
    staged.write_bytes(b"%PDF-1.4\n" + b"x" * 10_001)
    original_replace = module.os.replace
    observed = []

    def replace(source_path, destination):
        observed.append(pdf.read_bytes())
        return original_replace(source_path, destination)

    monkeypatch.setattr(module.os, "replace", replace)
    assert (
        module.publish_render(staged, pdf, [source], module.input_manifest([source]))
        == 0
    )
    assert observed[0] == b"previous artifact"
    assert all(observed)


def test_receipt_publication_failure_restores_prior_pdf(
    render_workspace, tmp_path, monkeypatch
):
    module, receipt, pdf, source = render_workspace
    staged = tmp_path / "staged.pdf"
    staged.write_bytes(b"%PDF-1.4\n" + b"x" * 10_001)
    original_replace = module.os.replace

    def replace(source_path, destination):
        if destination == receipt:
            raise OSError("receipt destination refused")
        return original_replace(source_path, destination)

    monkeypatch.setattr(module.os, "replace", replace)
    with pytest.raises(OSError, match="receipt destination refused"):
        module.publish_render(staged, pdf, [source], module.input_manifest([source]))
    assert pdf.read_bytes() == b"previous artifact"
    assert receipt.read_text(encoding="utf-8") == "previous successful render\n"


def test_pdf_command_runs_bibtex_and_requires_resolved_references(
    tmp_path, monkeypatch
):
    spec = importlib.util.spec_from_file_location(
        "render_manuscript", ROOT / "scripts/render_manuscript.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "INJECTED_DIR", tmp_path)
    bibliography = tmp_path / "references.bib"
    bibliography.write_text("@article{example, title={A bibliography}, year={2025}}\n")
    command = module.pandoc_command(
        pandoc="pandoc",
        combined=tmp_path / "paper.md",
        pdf=tmp_path / "paper.pdf",
        preamble_tex=None,
        config={},
        crossref="pandoc-crossref",
    )
    assert command[command.index("--lua-filter") + 1] == str(module.CODE_FILTER)
    assert module.CODE_FILTER.is_file()
    assert "--pdf-engine=latexmk" in command
    assert f"--resource-path={module.MANUSCRIPT_DIR}" in command
    assert "--fail-if-warnings" in command
    assert "--pdf-engine-opt=-xelatex" in command
    assert "--pdf-engine-opt=-bibtex" in command
    assert "--pdf-engine-opt=-Werror" in command
    bibliography_flag = f"--bibliography={bibliography}"
    assert (
        command.index("--filter")
        < command.index("--natbib")
        < command.index(bibliography_flag)
    )


def test_cover_requires_the_recorded_model_diagram(render_workspace, monkeypatch):
    module, _, _, source = render_workspace
    monkeypatch.setattr(module, "MANUSCRIPT_DIR", source.parent)
    assert module.cover_path({}) is None
    config = {"paper": {"cover": {"image": "figures/cover.png"}}}
    with pytest.raises(ValueError, match="missing"):
        module.cover_path(config)
    png = source.parent / "figures" / "cover.png"
    png.parent.mkdir()
    png.write_bytes(b"illustration")
    assert module.cover_path(config) == png
    with pytest.raises(ValueError, match="Unexpected"):
        module.cover_path({"paper": {"cover": {"image": "../other.png"}}})


@pytest.mark.pandoc
@pytest.mark.skipif(shutil.which("pandoc") is None, reason="requires installed Pandoc")
def test_pdf_path_breaks_preserve_literals_and_escape_tex():
    source = r"`path/to/the_very_long_file.py` and `short` and `path/to/\input{bad}.py`"
    result = subprocess.run(
        ["pandoc", "--lua-filter", str(ROOT / "scripts/wrap_code.lua"), "-t", "latex"],
        input=source,
        text=True,
        capture_output=True,
        check=True,
    ).stdout
    assert r"\allowbreak{}" in result
    assert r"\texttt{short}" in result
    assert r"\input{bad}" not in result
    unwrapped = result.replace(r"}\allowbreak{}\texttt{", "")
    assert r"\texttt{path/to/the\_very\_long\_file.py}" in unwrapped


@pytest.mark.pandoc
@pytest.mark.skipif(shutil.which("pandoc") is None, reason="requires installed Pandoc")
def test_only_the_pdf_docs_directory_link_uses_the_public_tree():
    def convert(writer: str) -> str:
        script = ROOT / "scripts/wrap_code.lua"
        return subprocess.run(
            ["pandoc", "--lua-filter", str(script), "-t", writer],
            input="[docs](../../cogant/docs/) [index](../../cogant/docs/index.md) "
            "[other](../../cogant/examples/)",
            text=True,
            capture_output=True,
            check=True,
        ).stdout

    latex = convert("latex")
    url = "https://github.com/ActiveInferenceInstitute/COGANT/tree/main/cogant/docs"
    assert rf"\href{{{url}}}{{docs}}" in latex
    assert r"\href{../../cogant/docs/index.md}{index}" in latex
    assert r"\href{../../cogant/examples/}{other}" in latex
    assert 'href="../../cogant/docs/"' in convert("html")


@pytest.fixture
def declared_sources(render_workspace, tmp_path):
    module, _, _, _ = render_workspace
    check = module.receipt_check
    for name in (
        *check.SOURCE_FILES,
        "docs/manuscript/01_main.md",
        "tools/figures/plot.py",
    ):
        source = tmp_path / name
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(name)
    staged = tmp_path / "new.pdf"
    staged.write_bytes(b"%PDF-1.5\n" + b"x" * 10_000)
    return check, staged, check.source_manifest(tmp_path)


@pytest.fixture
def published(render_workspace, declared_sources, tmp_path):
    module, receipt, _, _ = render_workspace
    check, staged, sources = declared_sources
    inputs = []
    for name in (
        "01_main.md",
        "config.yaml",
        "references.bib",
        "preamble.md",
        "_render_combined.md",
        "_render_preamble.tex",
        "../figures/manifest.json",
        "../figures/plot.png",
    ):
        path = (tmp_path / "output/manuscript" / name).resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name)
        inputs.append(path)
    inputs.extend(
        [
            tmp_path / "scripts/wrap_code.lua",
            tmp_path / "docs/manuscript/figures/cover.png",
        ]
    )
    pdf = tmp_path / check.DEFAULT_PDF
    assert (
        module.publish_render(
            staged, pdf, inputs, module.input_manifest(inputs), sources=sources
        )
        == 0
    )
    (pdf.parent / "_render_combined.md").unlink()
    return check, receipt, pdf


def test_sources_and_retained_pdf_verify_without_render_outputs(published, tmp_path):
    check, _, pdf = published
    assert "PDF (" in check.verify(tmp_path, require_pdf=True, require_generated=True)
    retained = tmp_path / "retained.pdf"
    pdf.rename(retained)
    shutil.rmtree(tmp_path / "output")
    assert "source check only" in check.verify(tmp_path)
    with pytest.raises(FileNotFoundError):
        check.verify(tmp_path, require_pdf=True)
    assert "PDF (" in check.verify(tmp_path, pdf=retained)
    retained.write_bytes(b"%PDF-1.5\n" + b"y" * 10_000)
    with pytest.raises(ValueError, match="PDF bytes differ"):
        check.verify(tmp_path, pdf=retained)
    with pytest.raises(FileNotFoundError):
        check.verify(tmp_path, pdf=pdf)


@pytest.mark.parametrize(
    "change", ["edit", "add", "remove", "generator", "generated", "extra"]
)
def test_verify_discovers_source_and_local_input_drift(published, tmp_path, change):
    check, _, _ = published
    chapter = tmp_path / "docs/manuscript/01_main.md"
    if change == "add":
        chapter.with_name("02_next.md").touch()
    elif change == "remove":
        chapter.unlink()
    elif change == "generator":
        (tmp_path / "tools/figures/plot.py").write_text("# New generator")
    elif change in ("generated", "extra"):
        name = "01_main.md" if change == "generated" else "99_extra.md"
        (tmp_path / "output/manuscript" / name).write_text("# New section")
    else:
        chapter.write_text("# New chapter")
    with pytest.raises(ValueError, match="changed"):
        check.verify(tmp_path, require_generated=True)


@pytest.mark.parametrize(
    "field", ["sources", "input_digest", "inputs", "pdf_bytes", "full_render"]
)
def test_verify_rejects_incomplete_receipt(published, tmp_path, field):
    check, receipt, _ = published
    data = json.loads(receipt.read_bytes())
    del data[field]
    receipt.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        check.verify(tmp_path)


def test_concurrent_source_edit_preserves_previous_receipt_and_pdf(
    render_workspace, declared_sources, tmp_path
):
    module, receipt, pdf, source = render_workspace
    _, staged, sources = declared_sources
    (tmp_path / "docs/manuscript/01_main.md").write_text("# changed before injection")
    assert (
        module.publish_render(
            staged, pdf, [source], module.input_manifest([source]), sources=sources
        )
        == 1
    )
    assert receipt.read_text() == "previous successful render\n"
    assert pdf.read_bytes() == b"previous artifact"


@pytest.mark.parametrize("change", ["omit", "substitute", "unexpected", "duplicate"])
def test_rehashing_incomplete_or_unrelated_input_lists_is_insufficient(
    published, tmp_path, change
):
    check, receipt, _ = published
    data = json.loads(receipt.read_bytes())
    inputs = data["inputs"]
    code = next(row for row in inputs if row["path"] == "scripts/wrap_code.lua")
    if change == "omit":
        inputs.remove(code)
    elif change == "substitute":
        code["sha256"] = "a" * 64
    else:
        inputs.append(dict(code, path="other.txt") if change == "unexpected" else code)
    data["input_digest"] = check.fingerprint(inputs)
    receipt.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        check.verify(tmp_path)


def test_late_figure_cannot_enter_a_published_render(
    render_workspace, published, tmp_path
):
    module, receipt, _, _ = render_workspace
    check, _, pdf = published
    previous = receipt.read_bytes()
    old_pdf = pdf.read_bytes()
    before = json.loads(previous)
    (pdf.parent / "_render_combined.md").write_text("_render_combined.md")
    (tmp_path / "output/figures/late.png").write_bytes(b"unobserved")
    staged = tmp_path / "late.pdf"
    staged.write_bytes(b"%PDF-1.5\n" + b"z" * 10_000)
    paths = [tmp_path / row["path"] for row in before["inputs"]]
    assert (
        module.publish_render(
            staged,
            pdf,
            paths,
            before["inputs"],
            sources=check.source_manifest(tmp_path),
        )
        == 1
    )
    assert receipt.read_bytes() == previous and pdf.read_bytes() == old_pdf
