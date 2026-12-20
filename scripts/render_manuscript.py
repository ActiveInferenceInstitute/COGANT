#!/usr/bin/env python3
"""Render the COGANT manuscript to PDF from the injected Markdown tree.

This is the authoritative render entry point.  It follows the parent template's
conventions without importing the template package:

* Pandoc Markdown sections under ``docs/manuscript/`` in discovery order
  (``00_``–``10_`` main sections, then ``S0*`` appendices, then ``98_``
  glossary, then other files, then ``99_`` references last).
* Declared variables: ``{{TOKEN}}`` placeholders are resolved by
  ``scripts/z_generate_manuscript_variables.py`` from
  ``cogant/evaluation/METRICS.yaml``; this script refuses to render a document
  with surviving placeholders.
* Figure registry: ``tools/manuscript_figure_registry.py`` entries are checked
  during variable generation with ``--strict-figures``.
* One render command: Pandoc and pandoc-crossref prepare the document.
  Latexmk coordinates XeLaTeX and BibTeX over ``output/manuscript/`` with
  ``output/figures/`` on the resource path.

Usage (from the COGANT project root)::

    uv run python scripts/render_manuscript.py
    uv run python scripts/render_manuscript.py --skip-generate
    python run_gate.py manuscript        # same command, measured as a gate arm

Exit codes: ``0`` rendered, ``1`` generation/validation/render failure,
``2`` a required external tool is unavailable.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import check_render_receipt as receipt_check

MANUSCRIPT_DIR = ROOT / "docs" / "manuscript"
OUTPUT_DIR = ROOT / "output"
INJECTED_DIR = OUTPUT_DIR / "manuscript"
FIGURES_DIR = OUTPUT_DIR / "figures"
GENERATOR = ROOT / "scripts" / "z_generate_manuscript_variables.py"
FIGURE_CHECK = ROOT / "tools" / "manuscript_figures.py"
CODE_FILTER = ROOT / "scripts" / "wrap_code.lua"
COMBINED_NAME = "_render_combined.md"
PREAMBLE_TEX_NAME = "_render_preamble.tex"
DEFAULT_PDF = INJECTED_DIR / "COGANT.pdf"
RECEIPT = ROOT / "docs" / "manuscript-render.json"

LATEX_BLOCK = re.compile(r"```latex\n(.*?)```", re.DOTALL)
PLACEHOLDER = re.compile(r"\{\{[^{}\n]{1,120}\}\}")

# Characters that appear in manuscript prose but are absent from the default
# Latin Modern text fonts. ``newunicodechar`` maps them to math glyphs in text
# mode, so code spans and prose keep the character instead of dropping it.
UNICODE_REMAP = {
    "ε": r"\ensuremath{\varepsilon}",
    "ρ": r"\ensuremath{\rho}",
    "π": r"\ensuremath{\pi}",
    "≤": r"\ensuremath{\leq}",
    "≥": r"\ensuremath{\geq}",
    "∈": r"\ensuremath{\in}",
    "≈": r"\ensuremath{\approx}",
    "∎": r"\ensuremath{\blacksquare}",
    "⟺": r"\ensuremath{\Longleftrightarrow}",
    "↔": r"\ensuremath{\leftrightarrow}",
    "⊆": r"\ensuremath{\subseteq}",
    "η": r"\ensuremath{\eta}",
    "λ": r"\ensuremath{\lambda}",
    "μ": r"\ensuremath{\mu}",
    "τ": r"\ensuremath{\tau}",
}


def _fail(message: str) -> int:
    print(f"render_manuscript: {message}", file=sys.stderr)
    return 1


def _run(argv: list[str], *, cwd: Path) -> int:
    print(f"render_manuscript: {' '.join(argv)}")
    completed = subprocess.run(argv, cwd=cwd, check=False)
    return completed.returncode


def generate_injected_manuscript(*, strict_figures: bool) -> int:
    if not GENERATOR.is_file():
        return _fail(f"missing variable generator: {GENERATOR}")
    command = [sys.executable, str(GENERATOR)]
    if strict_figures:
        command.append("--strict-figures")
    return _run(command, cwd=ROOT)


def validate_figure_registry() -> int:
    if not FIGURE_CHECK.is_file():
        return _fail(f"missing figure checker: {FIGURE_CHECK}")
    return _run([sys.executable, str(FIGURE_CHECK), "--strict"], cwd=ROOT)


def discover(source_dir: Path) -> list[Path]:
    """Order manuscript files exactly like the parent template renderer."""
    files = [path for path in source_dir.iterdir() if receipt_check.is_section(path)]
    main: list[Path] = []
    supplemental: list[Path] = []
    glossary: list[Path] = []
    references: list[Path] = []
    other: list[Path] = []
    for path in files:
        stem = path.stem
        if stem.startswith("99_"):
            references.append(path)
        elif stem.startswith("98_"):
            glossary.append(path)
        elif stem.startswith("S"):
            supplemental.append(path)
        elif stem and stem[0].isdigit():
            main.append(path)
        else:
            other.append(path)
    ordered = (
        sorted(main, key=lambda p: p.stem)
        + sorted(supplemental, key=lambda p: p.stem)
        + sorted(glossary, key=lambda p: p.stem)
        + sorted(other, key=lambda p: p.stem)
        + sorted(references, key=lambda p: p.stem)
    )
    return ordered


def load_config(source_dir: Path) -> dict:
    path = source_dir / "config.yaml"
    if not path.is_file():
        raise SystemExit(
            f"render_manuscript: missing {path}; run the variable generator first"
        )
    loaded = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return loaded if isinstance(loaded, dict) else {}


def extract_preamble(source_dir: Path) -> str | None:
    path = source_dir / "preamble.md"
    if not path.is_file():
        return None
    blocks = LATEX_BLOCK.findall(path.read_text(encoding="utf-8"))
    if not blocks:
        return None
    body = "\n".join(block.strip() for block in blocks) + "\n"
    body += "\n\\usepackage{newunicodechar}\n"
    for char, replacement in UNICODE_REMAP.items():
        body += f"\\newunicodechar{{{char}}}{{{replacement}}}\n"
    target = source_dir / PREAMBLE_TEX_NAME
    target.write_text(body, encoding="utf-8")
    return str(target)


def cover_path(config: dict) -> Path | None:
    """Bind the fixed local drawing to the same receipt as the paper."""
    cover = (config.get("paper") or {}).get("cover")
    if cover is None:
        return None
    if not isinstance(cover, dict) or cover.get("image") != "figures/cover.png":
        raise ValueError("Unexpected cover asset")
    image = MANUSCRIPT_DIR / "figures" / "cover.png"
    if not image.is_file() or image.is_symlink() or image.parent.is_symlink():
        raise ValueError("Manuscript cover missing or symlinked")
    return image


def pandoc_metadata(config: dict) -> list[str]:
    paper = config.get("paper") or {}
    metadata = config.get("metadata") or {}
    args: list[str] = [
        "--metadata=linkReferences:true",
        "--metadata=link-citations:true",
    ]
    if isinstance(paper, dict):
        if paper.get("title"):
            args.append(f"--metadata=title:{paper['title']}")
        if paper.get("subtitle"):
            args.append(f"--metadata=subtitle:{paper['subtitle']}")
        date = paper.get("date") or dt.date.today().isoformat()
        args.append(f"--metadata=date:{date}")
    names = [
        str(author["name"])
        for author in config.get("authors") or []
        if isinstance(author, dict) and author.get("name")
    ]
    if names:
        args.append(f"--metadata=author:{'; '.join(names)}")
    language = (
        str(metadata.get("language") or "en") if isinstance(metadata, dict) else "en"
    )
    args.append(f"--metadata=lang:{language}")
    return args


def pandoc_command(
    *,
    pandoc: str,
    combined: Path,
    pdf: Path,
    preamble_tex: str | None,
    config: dict,
    crossref: str | None,
) -> list[str]:
    command = [
        pandoc,
        str(combined),
        "-o",
        str(pdf),
        "--from=markdown+tex_math_dollars+raw_tex+header_attributes+pipe_tables+citations",
        "--pdf-engine=latexmk",
        "--pdf-engine-opt=-xelatex",
        "--pdf-engine-opt=-bibtex",
        "--pdf-engine-opt=-Werror",
        "--standalone",
        "--fail-if-warnings",  # An unresolved figure would leave a blank cover.
        "--number-sections",
        # Resource paths first, then filters, then citation machinery: the
        # template's documented ordering contract.
        f"--resource-path={INJECTED_DIR}",
        f"--resource-path={FIGURES_DIR}",
        f"--resource-path={OUTPUT_DIR}",
        f"--resource-path={MANUSCRIPT_DIR}",
        *pandoc_metadata(config),
    ]
    metadata = config.get("metadata") or {}
    if isinstance(metadata, dict) and metadata.get("geometry"):
        command.extend(["-V", f"geometry:{metadata['geometry']}"])
    command.extend(["-V", "documentclass:article", "-V", "fontsize:11pt"])
    if preamble_tex:
        command.append(f"--include-in-header={preamble_tex}")
    if crossref:
        command.extend(["--filter", crossref])
    command.extend(["--lua-filter", str(CODE_FILTER)])
    bibliography = INJECTED_DIR / "references.bib"
    if bibliography.is_file():
        # Match the parent template's natbib and BibTeX route. Latexmk
        # reads the auxiliary file and reruns XeLaTeX after BibTeX.
        command.extend(["--natbib", f"--bibliography={bibliography}"])
    return command


def tool_error(names: list[str]) -> int:
    missing = [name for name in names if shutil.which(name) is None]
    if not missing:
        return 0
    print(
        "render_manuscript: required tool(s) unavailable: " + ", ".join(missing),
        file=sys.stderr,
    )
    return 2


def input_manifest(paths: list[Path]) -> list[dict]:
    """Observe declared render inputs, not an inferred Git/release identity."""
    return receipt_check.manifest(ROOT, paths)


def publish_render(
    staged_pdf: Path,
    pdf: Path,
    inputs: list[Path],
    before: list[dict],
    *,
    sources: list[dict] | None = None,
) -> int:
    """Publish only a new successful artifact; leave prior files on refusal."""
    if not staged_pdf.is_file() or staged_pdf.stat().st_size < 10_000:
        return _fail(f"PDF was not produced (or is implausibly small): {pdf}")
    if input_manifest(inputs) != before:
        return _fail("declared render inputs changed during rendering")
    if sources is not None and receipt_check.source_manifest(ROOT) != sources:
        return _fail("manuscript sources changed during generation or rendering")
    if sources is not None:
        try:
            receipt_check.check_inputs(ROOT, before, sources, local=True)
        except (OSError, ValueError) as exc:
            return _fail(str(exc))
    with staged_pdf.open("rb") as stream:
        if stream.read(5) != b"%PDF-":
            return _fail("rendered file is missing the PDF header")
    artifact = input_manifest([staged_pdf])[0]
    receipt = {
        "schema_version": "3.0",
        "identity_scope": "declared manuscript sources and observed render inputs",
        "full_render": sources is not None,
        "sources": sources or [],
        "source_digest": receipt_check.fingerprint(sources or []),
        "inputs": before,
        "input_digest": receipt_check.fingerprint(before),
        "pdf_artifact": os.path.relpath(pdf, ROOT),
        "pdf_bytes": artifact["size_bytes"],
        "pdf_sha256": artifact["sha256"],
        "artifact_availability": {
            "scope": "local-output",
            "observed_at_render": True,
            "retained_in_repository": False,
            "fresh_clone_comparable": False,
        },
        "limits": "Excludes transitive toolchain dependencies and Git history. The PDF is stored separately.",
    }
    RECEIPT.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=RECEIPT.parent,
            prefix=".render-",
            delete=False,
        ) as stream:
            temporary = Path(stream.name)
            json.dump(receipt, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        with tempfile.TemporaryDirectory(
            prefix=".render-publication-", dir=pdf.parent
        ) as transaction:
            backup = Path(transaction) / pdf.name
            had_previous = pdf.exists()
            if had_previous:
                shutil.copy2(pdf, backup)
            try:
                os.replace(staged_pdf, pdf)
                os.replace(temporary, RECEIPT)
            except BaseException:
                if had_previous:
                    os.replace(backup, pdf)
                else:
                    pdf.unlink(missing_ok=True)
                raise
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    print(
        f"render_manuscript: wrote {pdf} ({artifact['size_bytes']} bytes); receipt: {RECEIPT}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--skip-generate",
        action="store_true",
        help="use the existing output/manuscript/ tree instead of re-injecting variables",
    )
    parser.add_argument("--pdf", type=Path, default=DEFAULT_PDF, help="PDF output path")
    parser.add_argument(
        "--skip-figure-check",
        action="store_true",
        help="skip the figure-registry validation (renders with whatever assets exist)",
    )
    parser.add_argument(
        "--keep-combined",
        action="store_true",
        help="keep the combined Markdown and preamble used for the render",
    )
    args = parser.parse_args(argv)

    status = tool_error(["pandoc", "pandoc-crossref", "latexmk", "xelatex", "bibtex"])
    if status:
        return status
    crossref = shutil.which("pandoc-crossref")

    sources = None
    if not args.skip_generate and not args.skip_figure_check:
        sources = receipt_check.source_manifest(ROOT)
    # The generator writes a hydration manifest after the figure copy. A second
    # copy would invalidate that manifest by recreating timestamped sidecars.
    if (
        not args.skip_generate
        and generate_injected_manuscript(strict_figures=not args.skip_figure_check) != 0
    ):
        return _fail("variable injection failed")
    if not INJECTED_DIR.is_dir():
        return _fail(
            f"missing injected manuscript tree: {INJECTED_DIR} (run without --skip-generate)"
        )
    if (
        args.skip_generate
        and not args.skip_figure_check
        and validate_figure_registry() != 0
    ):
        return _fail(
            "figure registry is not backed by generated files; run the batch pipeline "
            "(cogant/ -> uv run python ../run_all.py --targets calculator,flask_app) first"
        )

    ordered = discover(INJECTED_DIR)
    if not ordered:
        return _fail(f"no manuscript files found in {INJECTED_DIR}")
    print(
        f"render_manuscript: {len(ordered)} section file(s), first={ordered[0].name}, last={ordered[-1].name}"
    )

    config = load_config(INJECTED_DIR)
    try:
        cover = cover_path(config)
    except ValueError as exc:
        return _fail(str(exc))
    opening = ""
    if cover is not None:
        affiliations = dict.fromkeys(
            field
            for person in config.get("authors", [])
            for field in person.get("affiliations", [])
        )
        opening = (
            " · ".join(affiliations)
            + "\n\n"
            + f"![]({cover.relative_to(MANUSCRIPT_DIR).as_posix()})"
            + "{width=94%}\n\n"
            + r"\clearpage"
            + "\n\n"
        )
    combined = INJECTED_DIR / COMBINED_NAME
    combined.write_text(
        opening
        + "\n\n".join(path.read_text(encoding="utf-8").strip() for path in ordered)
        + "\n",
        encoding="utf-8",
    )
    survived = sorted(set(PLACEHOLDER.findall(combined.read_text(encoding="utf-8"))))
    if survived:
        return _fail("unresolved placeholders remain: " + ", ".join(survived[:20]))

    preamble_tex = extract_preamble(INJECTED_DIR)

    pdf = args.pdf.resolve()
    pdf.parent.mkdir(parents=True, exist_ok=True)
    inputs = [*ordered, combined, INJECTED_DIR / "config.yaml", CODE_FILTER]
    if cover is not None:
        inputs.append(cover)
    for optional in (INJECTED_DIR / "references.bib", INJECTED_DIR / "preamble.md"):
        if optional.is_file():
            inputs.append(optional)
    if preamble_tex:
        inputs.append(Path(preamble_tex))
    if FIGURES_DIR.is_dir():
        inputs.extend(path for path in FIGURES_DIR.rglob("*") if path.is_file())
    before = input_manifest(inputs)
    # Render beside the destination and atomically publish only after success.
    # A failed pandoc invocation cannot destroy the previously receipted PDF.
    with tempfile.TemporaryDirectory(
        prefix=".cogant-render-", dir=pdf.parent
    ) as staging:
        staged_pdf = Path(staging) / pdf.name
        command = pandoc_command(
            pandoc=shutil.which("pandoc") or "pandoc",
            combined=combined,
            pdf=staged_pdf,
            preamble_tex=preamble_tex,
            config=config,
            crossref=crossref,
        )
        print("render_manuscript: " + " ".join(command))
        completed = subprocess.run(command, cwd=INJECTED_DIR, check=False)
        if completed.returncode != 0:
            return _fail(
                f"pandoc exited {completed.returncode}; combined source kept at {combined}"
            )
        status = publish_render(staged_pdf, pdf, inputs, before, sources=sources)
        if status:
            return status
    if not args.keep_combined:
        combined.unlink(missing_ok=True)
        if preamble_tex:
            Path(preamble_tex).unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
