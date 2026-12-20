from __future__ import annotations

import logging
from pathlib import Path

from cogant import _graphviz
from cogant.viz._review import diagram_outputs

logger = logging.getLogger(__name__)


def render_graphviz_dot_to_png(dot_file: Path, output_png: Path, *, timeout: int = 120) -> bool:
    """Render a DOT file with the Graphviz executable or native bindings."""
    if not dot_file.is_file():
        return False
    try:
        _graphviz.render(dot_file.read_bytes(), output_png, "png", timeout=timeout)
        return True
    except (OSError, RuntimeError) as exc:
        logger.warning("Graphviz render failed for %s: %s", dot_file.name, exc)
        return False


def render_all_dot_in_run(run_dir: Path, *, output_dir: Path | None = None) -> list[Path]:
    """Render DOT diagrams beside their source or mirror them below ``output_dir``."""
    written: list[Path] = []
    if not _graphviz.available():
        return written
    for dot, png in diagram_outputs(run_dir, "*.dot", output_dir):
        try:
            if render_graphviz_dot_to_png(dot, png):
                written.append(png)
        except Exception as e:  # noqa: BLE001
            logger.warning("dot→PNG failed for %s: %s", dot.name, e)
    return written


def find_graph_dot(run_dir: Path) -> Path | None:
    """Return path to ``graph.dot`` under ``diagrams/`` or run root."""
    for candidate in (run_dir / "diagrams" / "graph.dot", run_dir / "graph.dot"):
        if candidate.is_file():
            return candidate
    return None
