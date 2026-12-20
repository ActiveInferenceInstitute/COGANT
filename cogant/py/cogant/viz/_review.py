"""Keep later review renders separate from the files bound by a translation."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path


def _saved(run: Path) -> bool:
    return any((base / "bundle.json").is_file() for base in (run, run / "data"))


def review_root(run: Path) -> Path:
    """Use a sibling of the exported trees for saved runs, including relocated runs.

    The bundle is a presence marker, never a source of paths to write. Check both
    layouts so an explicit input selection cannot overwrite the other layout's
    evidence. A translation still in progress writes its own initial exports.
    """
    # A recursive render from a batch parent or inside a hashed directory
    # must not select the standalone sibling-writing behavior.
    for parent in run.resolve().parents:
        if _saved(parent):
            raise ValueError(f"Select the saved run directory itself: {parent}")
    if not _saved(run):
        if any(path.is_file() for path in run.rglob("bundle.json")):
            raise ValueError(f"Select one saved run directory at a time under {run}")
        return run
    root = run / "review"
    if root.is_symlink():
        raise ValueError(f"Review directory cannot be a symbolic link: {root}")
    root.mkdir(exist_ok=True)
    # Do not follow an old review link back into a sealed export, including a
    # hard-linked file which would otherwise be truncated by the renderer.
    for path in root.rglob("*"):
        if path.is_symlink() or (
            not path.is_dir() and (not path.is_file() or path.stat().st_nlink > 1)
        ):
            raise ValueError(f"Unsafe review output: {path}")
    return root


def diagram_outputs(
    run_dir: Path, pattern: str, output_dir: Path | None
) -> Iterator[tuple[Path, Path]]:
    """Mirror diagram paths under the output root without scanning prior reviews."""
    destination = output_dir if output_dir is not None else review_root(run_dir)
    for source in sorted(run_dir.rglob(pattern)):
        relative = source.relative_to(run_dir)
        if relative.parts[0] == "review" or source.is_symlink() or not source.is_file():
            continue
        png = (destination / relative).with_suffix(".png")
        png.parent.mkdir(parents=True, exist_ok=True)
        yield source, png
