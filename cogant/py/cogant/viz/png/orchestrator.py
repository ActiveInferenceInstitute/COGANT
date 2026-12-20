from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, TypedDict

from cogant.viz._review import review_root
from cogant.viz.png.config import DEFAULT_CONFIG, RenderConfig
from cogant.viz.png.discovery import (
    discover_layout_json,
    discover_process_model_json,
    discover_state_space_json,
    first_existing,
    load_process_model_from_json,
    load_state_space_from_json,
)
from cogant.viz.png.dot import render_all_dot_in_run
from cogant.viz.png.gnn_markdown import render_gnn_markdown_mosaic_png, render_gnn_markdown_png
from cogant.viz.png.markov_blanket import render_markov_blanket_png
from cogant.viz.png.mermaid import render_all_mermaid_in_run
from cogant.viz.png.process_gantt import render_process_gantt_png
from cogant.viz.png.program_graph import render_program_graph_png
from cogant.viz.png.state_space import (
    render_connections_matrix_png,
    render_state_space_factor_png,
)
from cogant.viz.png.summary import (
    render_interpretability_overview_png,
    render_summary_cover_png,
)
from cogant.viz.png.svg import render_all_svg_in_run

logger = logging.getLogger(__name__)


class _LayoutOptions(TypedDict, total=False):
    layout_output: bool


class _RendererFailureCapture(logging.Handler):
    """Scoped handler that records per-renderer warnings during a render run.

    Each renderer in :func:`render_all_pngs` catches its own exception and logs
    a warning so one bad artifact does not abort the rest. Without this capture
    those warnings vanished into the log and a half-failed run reported the same
    green success as a complete one. This collects them so the run can emit a
    single distinct ERROR summary and expose the failures to the caller.
    """

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        if record.levelno >= logging.WARNING:
            self.messages.append(record.getMessage())


def render_all_pngs(
    run_dir: Path,
    *,
    program_graph_path: Path | None = None,
    layout_output: bool | None = None,
    state_space: Any = None,
    process_model: Any = None,
    cfg: RenderConfig | None = None,
    failures: list[str] | None = None,
    strict_real_matrices: bool = True,
    for_export: bool = False,
) -> dict[str, list[Path]]:
    """Render review artifacts for every visualization artifact under ``run_dir``.

    Single entry point the orchestrator/CLI should call to guarantee that
    every Mermaid diagram, SVG, Graphviz ``.dot``, and structural artifact
    (state space, connections matrices, process, Markov blanket, GNN
    markdown, summary cover) has a matching PNG sibling. It also writes the
    inspection-dashboard HTML and graphical-abstract SVG/PNG companions so
    a completed run has a single human-facing review surface.

    ``state_space`` and ``process_model`` may be passed explicitly; if
    omitted, the orchestrator auto-discovers ``state_space.json`` and
    ``process_model.json`` under ``run_dir`` (including common
    ``gnn_package/``, ``gnn_pipeline/``, ``statespace/``, ``process/``
    subdirectories).

    A saved bundle reserves the original output tree. Later renders write to
    ``review/`` and read from the original inputs. Only the translation export
    stage sets ``for_export=True`` to produce a new receipt, including on reruns.

    Set ``layout_output=True`` for organized exports under ``data/``, or
    ``False`` for flat exports. Explicit selection excludes the opposite layout
    when discovering inputs. Supplied graph paths and model objects take
    precedence. Omitting this option preserves legacy discovery.

    Returns a mapping of category → list of paths written. Most categories are
    PNGs; ``inspection_dashboard`` and ``graphical_abstract`` may include HTML
    or SVG companions.

    ``strict_real_matrices`` is True by default because run-directory renders
    are publication/review artifacts: the A/B/C/D heatmap should come from the
    exported ``model.gnn.json`` matrix block, not shape proxies.
    """
    run_dir = Path(run_dir)
    destination = run_dir if for_export else review_root(run_dir)
    mirror = {"output_dir": destination} if for_export or destination != run_dir else {}

    def sibling(source: Path) -> Path:
        if destination == run_dir:
            return source.with_suffix(".png")
        relative = (
            source.relative_to(run_dir) if source.is_relative_to(run_dir) else Path(source.name)
        )
        if ".." in relative.parts:
            raise ValueError("Graph render paths cannot traverse parent directories")
        output = (destination / relative).with_suffix(".png")
        output.parent.mkdir(parents=True, exist_ok=True)
        return output

    cfg = cfg or DEFAULT_CONFIG
    # Capture renderer warnings so a partially-failed run is reported loudly
    # rather than as a silent success. Attach to the ``cogant.viz.png`` PACKAGE
    # logger (an ancestor of every sub-renderer module logger), not this
    # module's own logger: per Python logging, a record propagates UP to its
    # ancestors but never to siblings, so a handler on ``...png.orchestrator``
    # would miss failures logged by ``...png.program_graph`` etc. The package
    # logger sees both the orchestrator's own except-block warnings and the
    # sub-renderers' internally-handled warnings. (Strip any out-of-sync capturer
    # first to bound accumulation if a prior call left without cleanup.)
    _viz_logger = logging.getLogger("cogant.viz.png")
    _viz_logger.handlers = [
        h for h in _viz_logger.handlers if not isinstance(h, _RendererFailureCapture)
    ]
    _capture = _RendererFailureCapture()
    _viz_logger.addHandler(_capture)
    out: dict[str, list[Path]] = {
        "program_graph": [],
        "mermaid": [],
        "svg": [],
        "dot": [],
        "state_space": [],
        "connections": [],
        "process": [],
        "markov_blanket": [],
        "gnn_markdown": [],
        "summary_cover": [],
        "interpretability_overview": [],
        "graphical_abstract": [],
        "inspection_details": [],
        "inspection_dashboard": [],
    }

    # Omit the new keyword for callers using the original renderer signatures.
    layout: _LayoutOptions = {}
    if layout_output is not None:
        layout["layout_output"] = layout_output

    ss_json: Path | None = None
    if state_space is None:
        ss_json = discover_state_space_json(run_dir, **layout)
        if ss_json is not None:
            state_space = load_state_space_from_json(ss_json)
    if process_model is None:
        pm_json = discover_process_model_json(run_dir, **layout)
        if pm_json is not None:
            process_model = load_process_model_from_json(pm_json)

    pg_json = program_graph_path
    if pg_json is None:
        if layout_output is not None:
            pg_json = discover_layout_json(
                run_dir, "program_graph.json", layout_output=layout_output
            )
        else:
            pg_json = first_existing(
                run_dir,
                (
                    "data/program_graph.json",
                    "program_graph.json",
                    "gnn_package/program_graph.json",
                    "gnn_pipeline/program_graph.json",
                    "graph/program_graph.json",
                ),
            )
    if pg_json is not None and pg_json.is_file():
        pg_png = sibling(pg_json)
        try:
            if render_program_graph_png(pg_json, pg_png, cfg=cfg):
                out["program_graph"].append(pg_png)
            root_png = destination / "program_graph.png"
            if (
                pg_png != root_png
                and (destination != run_dir or layout_output is not None or not root_png.exists())
                and render_program_graph_png(pg_json, root_png, cfg=cfg)
            ):
                out["program_graph"].append(root_png)
        except Exception as e:  # noqa: BLE001
            logger.warning("program_graph PNG failed: %s", e)

    try:
        out["mermaid"] = render_all_mermaid_in_run(run_dir, cfg=cfg, **mirror)
    except Exception as e:  # noqa: BLE001
        logger.warning("render_all_mermaid_in_run failed: %s", e)

    try:
        out["svg"] = render_all_svg_in_run(run_dir, **mirror)
    except Exception as e:  # noqa: BLE001
        logger.warning("render_all_svg_in_run failed: %s", e)

    try:
        out["dot"] = render_all_dot_in_run(run_dir, **mirror)
    except Exception as e:  # noqa: BLE001
        logger.warning("render_all_dot_in_run failed: %s", e)

    if state_space is not None:
        try:
            png = destination / "state_space_factor.png"
            ss_label = str(ss_json.relative_to(run_dir)) if ss_json else "state_space"
            if render_state_space_factor_png(state_space, png, cfg=cfg, source_label=ss_label):
                out["state_space"].append(png)
        except Exception as e:  # noqa: BLE001
            logger.warning("state-space factor PNG failed: %s", e)

        try:
            cx_png = destination / "connections_matrix.png"
            matrix_json = (
                discover_layout_json(run_dir, "model.gnn.json", layout_output=layout_output)
                if layout_output is not None
                else first_existing(
                    run_dir,
                    ("gnn_package/model.gnn.json", "model.gnn.json", "data/model.gnn.json"),
                )
            )
            if render_connections_matrix_png(
                state_space,
                cx_png,
                cfg=cfg,
                source_label=ss_label,
                matrix_source_json=matrix_json,
                strict_real_matrices=strict_real_matrices,
            ):
                out["connections"].append(cx_png)
        except Exception as e:  # noqa: BLE001
            logger.warning("connections matrix PNG failed: %s", e)

    if process_model is not None:
        try:
            png = destination / "process_gantt.png"
            if render_process_gantt_png(process_model, png, cfg=cfg):
                out["process"].append(png)
        except Exception as e:  # noqa: BLE001
            logger.warning("process Gantt PNG failed: %s", e)

    mb_candidates = [
        run_dir / "markov_blanket.json",
        run_dir / "gnn_package" / "markov_blanket.json",
        run_dir / "gnn_pipeline" / "markov_blanket.json",
    ]
    for mb_json in mb_candidates:
        if mb_json.is_file():
            try:
                mb_png = sibling(mb_json)
                if render_markov_blanket_png(mb_json, mb_png, cfg=cfg):
                    out["markov_blanket"].append(mb_png)
                root_png = destination / "markov_blanket.png"
                if (
                    mb_png != root_png
                    and (destination != run_dir or not root_png.exists())
                    and render_markov_blanket_png(mb_json, root_png, cfg=cfg)
                ):
                    out["markov_blanket"].append(root_png)
            except Exception as e:  # noqa: BLE001
                logger.warning("markov blanket PNG failed for %s: %s", mb_json, e)
            break

    gnn_md_candidates = [
        run_dir / "model.gnn.md",
        run_dir / "gnn_package" / "model.gnn.md",
        run_dir / "gnn_pipeline" / "model.gnn.md",
    ]
    for gnn_md in gnn_md_candidates:
        if gnn_md.is_file():
            try:
                gnn_png = sibling(gnn_md).with_name("model_gnn.png")
                pages = render_gnn_markdown_png(gnn_md, gnn_png, cfg=cfg)
                if pages:
                    out["gnn_markdown"].extend(pages)
                    mosaic = render_gnn_markdown_mosaic_png(
                        gnn_md,
                        gnn_png.parent / "model_gnn_mosaic.png",
                        cfg=cfg,
                        page_pngs=pages,
                    )
                    if mosaic is not None:
                        out["gnn_markdown"].append(mosaic)
                root_png = destination / "model_gnn.png"
                if gnn_png != root_png and (destination != run_dir or not root_png.exists()):
                    root_pages = render_gnn_markdown_png(gnn_md, root_png, cfg=cfg)
                    if root_pages:
                        out["gnn_markdown"].extend(root_pages)
                        root_mosaic = render_gnn_markdown_mosaic_png(
                            gnn_md,
                            destination / "model_gnn_mosaic.png",
                            cfg=cfg,
                            page_pngs=root_pages,
                        )
                        if root_mosaic is not None:
                            out["gnn_markdown"].append(root_mosaic)
            except Exception as e:  # noqa: BLE001
                logger.warning("GNN markdown PNG failed: %s", e)
            break

    try:
        cover_png = destination / "summary_cover.png"
        if render_summary_cover_png(run_dir, cover_png, cfg=cfg, **layout):
            out["summary_cover"].append(cover_png)
    except Exception as e:  # noqa: BLE001
        logger.warning("summary cover PNG failed: %s", e)

    try:
        overview_png = destination / "interpretability_overview.png"
        if render_interpretability_overview_png(run_dir, overview_png, cfg=cfg, **layout):
            out["interpretability_overview"].append(overview_png)
    except Exception as e:  # noqa: BLE001
        logger.warning("interpretability overview PNG failed: %s", e)

    try:
        from cogant.viz.inspection_dashboard import write_inspection_artifacts

        inspection = (
            write_inspection_artifacts(run_dir, for_export=True, **layout)
            if for_export
            else write_inspection_artifacts(run_dir, **layout)
        )
        for key in ("graphical_abstract_svg", "graphical_abstract_png"):
            path = inspection.get(key)
            if path is not None:
                out["graphical_abstract"].append(path)
        for key, path in inspection.items():
            if key.endswith("_png") and key not in {"graphical_abstract_png"}:
                out["inspection_details"].append(path)
        dashboard = inspection.get("inspection_dashboard_html")
        if dashboard is not None:
            out["inspection_dashboard"].append(dashboard)
    except Exception as e:  # noqa: BLE001
        logger.warning("inspection dashboard generation failed: %s", e)

    total = sum(len(v) for v in out.values())
    logger.info("render_all_pngs wrote %d visualization files under %s", total, run_dir)

    _viz_logger.removeHandler(_capture)
    if _capture.messages:
        logger.error(
            "render_all_pngs: %d renderer warning(s)/failure(s) (run may be incomplete): %s",
            len(_capture.messages),
            "; ".join(_capture.messages),
        )
        if failures is not None:
            failures.extend(_capture.messages)
    return out
