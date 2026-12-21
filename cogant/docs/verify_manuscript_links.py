"""Verify relative markdown links from ``docs/manuscript/*.md``.

Walks every ``docs/manuscript/**/*.md`` file next to this package root, extracts
inline and reference-style targets, and checks that each relative path resolves
inside the git work tree. Links beginning with ``../../../`` are checked when
they resolve inside the current checkout and skipped only when COGANT is being
validated as a standalone subrepository. Links beginning with ``../figures/``
are resolved against the generated ``output/figures`` directory and must have
matching figure sidecars.

After a full native render, ``--staged`` also checks each hydrated chapter
against the authoring source, the figure registry and the render receipt.

Invocation is directory-independent — all paths are anchored on
``__file__``. Run from anywhere::

    uv run python cogant/docs/verify_manuscript_links.py
    cd cogant && uv run python docs/verify_manuscript_links.py

Exit codes
----------
* ``0`` — all checked links resolved (summary printed to stdout).
* ``1`` — at least one broken or escaping link was reported, or the
          ``docs/manuscript/`` directory was missing.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

_DOCS_DIR = Path(__file__).resolve().parent
# Package root: parent of ``docs/`` (``py/``, ``tests/``, …).
_PKG_ROOT = _DOCS_DIR.parent
# Staging root: parent of package root (contains ``docs/manuscript/`` next to ``cogant/``).
_STAGING_ROOT = _PKG_ROOT.parent
_MANUSCRIPT_DIR = _STAGING_ROOT / "docs" / "manuscript"
_FIGURES_DIR = _STAGING_ROOT / "output" / "figures"
_FIGURE_MANIFEST = _FIGURES_DIR / "manifest.json"

if __name__ == "__main__" and not _MANUSCRIPT_DIR.is_dir():
    raise SystemExit(
        f"Manuscript directory not found: {_MANUSCRIPT_DIR} (expected next to the package root)."
    )

sys.path.insert(0, str(_STAGING_ROOT / "tools"))
import check_render_receipt  # noqa: E402
from document_links import anchors, local_links  # noqa: E402
from manuscript_figure_registry import MANUSCRIPT_FIGURES, ManuscriptFigure  # noqa: E402


def _git_root(start: Path) -> Path:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=start,
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
        if out.returncode == 0 and out.stdout.strip():
            return Path(out.stdout.strip()).resolve()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return _STAGING_ROOT.resolve()


_REPO_ROOT = _git_root(_STAGING_ROOT)


def _check_fragment(
    errors: list[str], md_path: Path, raw: str, resolved: Path, fragment: str
) -> None:
    """Append an error if ``fragment`` is absent from a resolved Markdown file."""
    if not fragment or resolved.suffix.lower() != ".md":
        return
    if fragment not in anchors(resolved.read_text(encoding="utf-8")):
        errors.append(
            f"{md_path.relative_to(_STAGING_ROOT)}: missing anchor #{fragment!r} in {raw!r}"
        )


def _manifest_destinations() -> set[str]:
    if not _FIGURE_MANIFEST.is_file():
        return set()
    try:
        manifest = json.loads(_FIGURE_MANIFEST.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return set()
    figures = manifest.get("figures", []) if isinstance(manifest, dict) else []
    if not isinstance(figures, list):
        return set()
    destinations: set[str] = set()
    for figure in figures:
        if isinstance(figure, dict) and isinstance(figure.get("destination"), str):
            destination = figure["destination"]
            destinations.add(destination)
            destinations.add(Path(destination).name)
            try:
                destinations.add(str(Path(destination).relative_to("output/figures")))
            except ValueError:
                pass
    return destinations


def _check_figure_link(errors: list[str], md_path: Path, raw: str, path_part: str) -> bool:
    """Validate generated manuscript figure targets and sidecars."""
    if not path_part.startswith("../figures/"):
        return False
    figure_name = path_part.removeprefix("../figures/")
    resolved = (_FIGURES_DIR / figure_name).resolve()
    if not resolved.is_file():
        errors.append(
            f"{md_path.relative_to(_STAGING_ROOT)}: missing generated figure {raw!r} "
            f"(resolved {resolved})"
        )
        return True
    sidecar = resolved.with_suffix(".figure.json")
    if not sidecar.is_file():
        errors.append(
            f"{md_path.relative_to(_STAGING_ROOT)}: missing figure sidecar for {raw!r} "
            f"(expected {sidecar})"
        )
    manifest_destinations = _manifest_destinations()
    if manifest_destinations and figure_name not in manifest_destinations:
        errors.append(
            f"{md_path.relative_to(_STAGING_ROOT)}: figure {raw!r} is absent from "
            f"{_FIGURE_MANIFEST.relative_to(_STAGING_ROOT)}"
        )
    return True


def verify_manuscript() -> list[str]:
    """Return human-readable errors for broken relative links in ``docs/manuscript/``.

    Populates the module-level counters :data:`_LAST_FILES_SCANNED`,
    :data:`_LAST_LINKS_CHECKED`, and :data:`_LAST_LINKS_SKIPPED` so
    :func:`main` can emit a summary line in both success and failure.
    """
    global _LAST_FILES_SCANNED, _LAST_LINKS_CHECKED, _LAST_LINKS_SKIPPED
    _LAST_FILES_SCANNED = 0
    _LAST_LINKS_CHECKED = 0
    _LAST_LINKS_SKIPPED = 0
    errors: list[str] = []
    if not _MANUSCRIPT_DIR.is_dir():
        return [
            f"Manuscript directory not found: {_MANUSCRIPT_DIR} "
            "(expected next to the package root)."
        ]
    for md_path in sorted(_MANUSCRIPT_DIR.rglob("*.md")):
        _LAST_FILES_SCANNED += 1
        text = md_path.read_text(encoding="utf-8")
        base = md_path.parent
        for link in local_links(text):
            raw, path_part, frag = link.url, link.path, link.fragment
            if _check_figure_link(errors, md_path, raw, path_part):
                _LAST_LINKS_CHECKED += 1
                continue
            _LAST_LINKS_CHECKED += 1
            resolved = (base / path_part).resolve()
            try:
                resolved.relative_to(_REPO_ROOT)
            except ValueError:
                if path_part.startswith("../../../"):
                    _LAST_LINKS_SKIPPED += 1
                    continue
                errors.append(
                    f"{md_path.relative_to(_STAGING_ROOT)}: link escapes git root: {raw!r}"
                )
                continue
            if resolved.is_file():
                _check_fragment(errors, md_path, raw, resolved, frag)
                continue
            if resolved.is_dir():
                continue
            errors.append(
                f"{md_path.relative_to(_STAGING_ROOT)}: missing target {raw!r} "
                f"(resolved {resolved.relative_to(_REPO_ROOT)})"
            )
    return errors


# Summary counters populated by :func:`verify_manuscript` for :func:`main`.
_LAST_FILES_SCANNED: int = 0
_LAST_LINKS_CHECKED: int = 0
_LAST_LINKS_SKIPPED: int = 0


def check_hydrated_links(
    root: Path, figures: tuple[ManuscriptFigure, ...] = MANUSCRIPT_FIGURES
) -> int:
    """Read actual render sections. Neither helper pages nor a matching basename count."""
    source = root / "docs/manuscript"
    staged = root / "output/manuscript"
    expected = {f"output/figures/{figure.destination}": figure.key for figure in figures}
    required = {figure.destination for figure in figures if figure.require_manuscript_reference}
    seen: set[str] = set()
    for page in sorted(source.glob("*.md")):
        if not check_render_receipt.is_section(page):
            continue
        generated = staged / page.name
        if not generated.is_file() or generated.resolve() != generated:
            raise ValueError(f"missing hydrated chapter {generated.relative_to(root)}")
        authored = list(local_links(page.read_text(encoding="utf-8")))
        hydrated = list(local_links(generated.read_text(encoding="utf-8")))
        if [(link.image, link.url) for link in authored] != [
            (link.image, link.url) for link in hydrated
        ]:
            raise ValueError(f"local links changed during hydration of {page.name}")
        for link in hydrated:
            raw = generated.parent / link.path
            target = Path(os.path.normpath(raw))
            if (
                Path(link.path).is_absolute()
                or not target.is_relative_to(root)
                or raw.resolve() != target
            ):
                raise ValueError(
                    f"{generated.relative_to(root)}: indirect or escaping staged target {link.url}"
                )
            directory = link.path.endswith("/")
            if not (target.is_dir() if directory else target.is_file()):
                kind = "directory" if directory else "file"
                raise ValueError(
                    f"{generated.relative_to(root)}: missing staged target {link.url} (expected {kind})"
                )
            if link.image:
                if (
                    not target.is_file()
                    or target.relative_to(root).as_posix() not in expected
                    or link.path != f"../figures/{target.name}"
                ):
                    raise ValueError(f"{generated.relative_to(root)}: unexpected image {link.url}")
                seen.add(target.name)
    if required - seen:
        raise ValueError("missing staged images: " + ", ".join(sorted(required - seen)))
    if not seen:
        raise ValueError("no referenced images in the hydrated manuscript")

    _check_promoted_figures(root, expected)
    return len(seen)


def _check_promoted_figures(root: Path, expected: dict[str, str]) -> None:
    """Bind the exact registry paths to their promoted bytes and companion metadata."""
    manifest_path = root / "output/figures/manifest.json"
    if manifest_path.resolve() != manifest_path:
        raise ValueError("symlinked figure manifest")
    manifest = json.loads(manifest_path.read_bytes())
    rows = manifest["figures"]
    if (
        len(rows) != len(expected)
        or {row["destination"]: row["key"] for row in rows} != expected
        or manifest["missing"]
        or manifest["strict_metadata_failures"]
    ):
        raise ValueError("promoted figure manifest differs from registry")
    for row in rows:
        image = root / row["destination"]
        sidecar = image.with_suffix(".figure.json")
        metadata = row["figure_metadata"]
        if (
            image.resolve() != image
            or sidecar.resolve() != sidecar
            or row["destination_figure_sidecar"] != sidecar.relative_to(root).as_posix()
            or sha256(image.read_bytes()).hexdigest() != row["sha256"]
            or any(metadata[field] != row[field] for field in ("key", "destination", "sha256"))
            or json.loads(sidecar.read_bytes()) != metadata
        ):
            raise ValueError(f"figure or sidecar differs from manifest: {image.name}")


def main(*, staged: bool = False) -> int:
    errs = verify_manuscript()
    if staged:
        try:
            count = check_hydrated_links(_STAGING_ROOT)
            check_render_receipt.verify(_STAGING_ROOT, require_generated=True, require_pdf=True)
            print(f"Verified {count} referenced figures in the hydrated chapters and full render.")
        except (KeyError, OSError, TypeError, ValueError) as error:
            errs.append(f"staged manuscript: {error}")
    summary = (
        f"verify_manuscript_links: {_LAST_FILES_SCANNED} file(s) scanned, "
        f"{_LAST_LINKS_CHECKED} link(s) checked, {_LAST_LINKS_SKIPPED} skipped "
        f"(external template outside this checkout), {len(errs)} broken"
    )
    if errs:
        print("\n".join(errs))
        print("\n" + summary)
        return 1
    print(summary)
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--staged", action="store_true", help="require a matching full local render"
    )
    raise SystemExit(main(staged=parser.parse_args().staged))
