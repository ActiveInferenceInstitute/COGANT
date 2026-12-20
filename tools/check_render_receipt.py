#!/usr/bin/env python3
"""Check declared manuscript sources in a fresh checkout and verify a PDF if present."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PDF = Path("output/manuscript/COGANT.pdf")
RECEIPT = Path("docs/manuscript-render.json")
SOURCE_FILES = (
    "docs/manuscript/config.yaml",
    "docs/manuscript/preamble.md",
    "docs/manuscript/references.bib",
    "docs/manuscript/figures/cover.png",
    "cogant/evaluation/METRICS.yaml",
    "cogant/evaluation/figures/metrics.json",
    "scripts/render_manuscript.py",
    "scripts/wrap_code.lua",
    "scripts/z_generate_manuscript_variables.py",
    "tools/check_render_receipt.py",
    "tools/visualization_quality_audit.py",
    "cogant/py/cogant/viz/ablation_view.py",
    "tools/formalisms.py",
    "tools/manuscript_figure_registry.py",
    "tools/manuscript_figures.py",
    "tools/manuscript_vars.py",
)
SOURCE_GLOBS = (
    "docs/manuscript/*.md",
    "docs/manuscript/figures/*.svg",
    "cogant/evaluation/figures/*.png",
    "tools/figures/*.py",
)
# Mirrors infrastructure/rendering/manuscript_discovery.py EXCLUDE_NAMES.
EXCLUDE_NAMES = {
    "preamble.md",
    "AGENTS.md",
    "README.md",
    "SYNTAX.md",
    "MANUSCRIPT_STATUS.md",
    "config.yaml",
    "config.yaml.example",
    "references.bib",
    "_render_combined.md",
}
TEMPORARY_INPUTS = {
    "output/manuscript/_render_combined.md",
    "output/manuscript/_render_preamble.tex",
}


def is_section(path: Path) -> bool:
    return (
        path.is_file()
        and path.suffix.lower() == ".md"
        and path.name not in EXCLUDE_NAMES
    )


def manifest(root: Path, paths: list[Path]) -> list[dict]:
    records = []
    for path in sorted(set(paths)):
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256")
            size = os.fstat(stream.fileno()).st_size
        records.append(
            {
                "path": Path(os.path.relpath(path, root)).as_posix(),
                "sha256": digest.hexdigest(),
                "size_bytes": size,
            }
        )
    return records


def source_manifest(root: Path) -> list[dict]:
    """Rediscover additions and removals independently of the recorded paths."""
    paths = [root / name for name in SOURCE_FILES]
    for pattern in SOURCE_GLOBS:
        paths.extend(root.glob(pattern))
    return manifest(root, paths)


def fingerprint(records: list[dict]) -> str:
    encoded = json.dumps(records, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def _valid_digest(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value) is not None


def _records(receipt: dict, key: str, digest_key: str) -> list[dict]:
    records = receipt.get(key)
    if not isinstance(records, list) or not records:
        raise ValueError(f"missing {key}")
    seen = set()
    for row in records:
        if not isinstance(row, dict) or set(row) != {"path", "sha256", "size_bytes"}:
            raise ValueError(f"malformed {key} row")
        path = row.get("path")
        if (
            not isinstance(path, str)
            or not path
            or path in seen
            or PurePosixPath(path).is_absolute()
            or ".." in PurePosixPath(path).parts
            or path != PurePosixPath(path).as_posix()
            or "\\" in path
            or not _valid_digest(row.get("sha256"))
            or type(row.get("size_bytes")) is not int
            or row["size_bytes"] < 0
        ):
            raise ValueError(f"invalid or duplicate {key} entry: {path!r}")
        seen.add(path)
    if fingerprint(records) != receipt.get(digest_key):
        raise ValueError(f"{digest_key} mismatch")
    return records


def _compare(expected: list[dict], actual: list[dict], label: str) -> None:
    before = {row["path"]: row for row in expected}
    after = {row["path"]: row for row in actual}
    changed = sorted(
        path
        for path in before.keys() | after.keys()
        if before.get(path) != after.get(path)
    )
    if changed:
        raise ValueError(f"{label} changed: " + ", ".join(changed[:10]))


def generated_files(root: Path) -> list[Path]:
    """Leave the renderer's two disposable assembly files out of replay."""
    manuscript = root / "output/manuscript"
    sections = [p for p in manuscript.iterdir() if is_section(p)]
    return [
        *sections,
        *(
            manuscript / name
            for name in ("config.yaml", "references.bib", "preamble.md")
        ),
        *(p for p in (root / "output/figures").rglob("*") if p.is_file()),
    ]


def check_inputs(
    root: Path, inputs: list[dict], sources: list[dict], *, local: bool
) -> None:
    """Bind the hydrated chapter set and directly used sources to the same render."""
    by_name = {row["path"]: row for row in inputs}
    expected = {
        "output/manuscript/" + p.name
        for p in (root / "docs/manuscript").glob("*.md")
        if is_section(p)
    }
    expected.update(
        "output/manuscript/" + name
        for name in ("config.yaml", "references.bib", "preamble.md")
    )
    expected.update(TEMPORARY_INPUTS)
    direct = {"scripts/wrap_code.lua", "docs/manuscript/figures/cover.png"}
    expected.update(direct)
    figures = {name for name in by_name if name.startswith("output/figures/")}
    if "output/figures/manifest.json" not in figures or not any(
        p.endswith(".png") for p in figures
    ):
        raise ValueError("missing figure manifest or images")
    if set(by_name) - figures != expected:
        raise ValueError(
            "render input paths changed: "
            + ", ".join(sorted((set(by_name) - figures) ^ expected)[:10])
        )
    for source in sources:
        if source["path"] in direct and by_name[source["path"]] != source:
            raise ValueError(f"input differs from source: {source['path']}")
    if local:
        generated = [
            row for row in inputs if row["path"] not in TEMPORARY_INPUTS | direct
        ]
        _compare(
            generated, manifest(root, generated_files(root)), "generated render inputs"
        )


def verify(
    root: Path,
    *,
    pdf: Path | None = None,
    require_pdf: bool = False,
    require_generated: bool = False,
) -> str:
    receipt = json.loads((root / RECEIPT).read_text(encoding="utf-8"))
    if not isinstance(receipt, dict) or receipt.get("schema_version") != "3.0":
        raise ValueError("full render receipt v3 required")
    if receipt.get("full_render") is not True:
        raise ValueError("render skipped generation or figure validation")
    records = _records(receipt, "sources", "source_digest")
    _compare(records, source_manifest(root), "manuscript sources")
    inputs = _records(receipt, "inputs", "input_digest")
    check_inputs(root, inputs, records, local=require_generated)
    if (
        type(receipt.get("pdf_bytes")) is not int
        or receipt["pdf_bytes"] < 10_000
        or not _valid_digest(receipt.get("pdf_sha256"))
    ):
        raise ValueError("missing or malformed PDF identity")
    # A committed receipt might name a custom or external path. Require explicit opt-in.
    artifact = root / DEFAULT_PDF if pdf is None else pdf
    message = f"verified {len(records)} manuscript sources"
    if not artifact.exists() and pdf is None and not require_pdf:
        return message + ", PDF unavailable (source check only)"
    with artifact.open("rb") as stream:
        if stream.read(5) != b"%PDF-":
            raise ValueError("invalid PDF header")
    observed = manifest(root, [artifact])[0]
    if (
        observed["size_bytes"] != receipt["pdf_bytes"]
        or observed["sha256"] != receipt["pdf_sha256"]
    ):
        raise ValueError(f"PDF bytes differ from receipt: {artifact}")
    return message + f" and PDF ({observed['size_bytes']} bytes)"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pdf", type=Path, help="Require and compare this retained PDF"
    )
    parser.add_argument(
        "--require-pdf", action="store_true", help="Fail if the PDF is absent"
    )
    parser.add_argument(
        "--require-generated",
        action="store_true",
        help="Compare local hydrated sections and figures",
    )
    args = parser.parse_args(argv)
    try:
        print(verify(ROOT, **vars(args)))
    except (OSError, ValueError) as exc:
        print(f"check_render_receipt: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
