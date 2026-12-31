from __future__ import annotations

import json
import logging
from collections.abc import Iterable
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def read_json(p: Path) -> Any | None:
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None
    except (OSError, ValueError):
        return None


def load_state_space_from_json(p: Path) -> Any | None:
    """Load a state_space JSON into an object that ``_state_space_entities``
    can read via ``getattr``. Returns ``None`` when not found or invalid."""
    from types import SimpleNamespace

    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    return SimpleNamespace(
        variables=data.get("variables") or data.get("state_variables") or [],
        observations=data.get("observations") or data.get("observation_modalities") or [],
        actions=data.get("actions") or [],
        model_id=data.get("model_id"),
        kind=data.get("kind"),
    )


def load_process_model_from_json(p: Path) -> Any | None:
    """Load a process_model JSON into an attribute-accessible object."""
    from types import SimpleNamespace

    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    return SimpleNamespace(
        process_id=data.get("process_id") or data.get("id"),
        entry_stage_id=data.get("entry_stage_id"),
        exit_stage_ids=data.get("exit_stage_ids") or [],
        stages=data.get("stages") or [],
        connections=data.get("connections") or [],
        policies=data.get("policies") or [],
        timelines=data.get("timelines") or [],
    )


def discover_layout_json(run_dir: Path, name: str, *, layout_output: bool) -> Path | None:
    """Limit discovery to the selected export and its self-contained GNN package."""
    selected = f"data/{name}" if layout_output else name
    package = f"gnn_package/{name}"
    # The package owns the compiled matrices used by the heatmap.
    candidates = (package, selected) if name == "model.gnn.json" else (selected, package)
    return first_existing(run_dir, candidates)


def discover_state_space_json(run_dir: Path, *, layout_output: bool | None = None) -> Path | None:
    if layout_output is not None:
        return discover_layout_json(run_dir, "state_space.json", layout_output=layout_output)
    return first_existing(
        run_dir,
        (
            "state_space.json",
            "gnn_package/state_space.json",
            "gnn_pipeline/state_space.json",
            "statespace/state_space_model.json",
        ),
    )


def discover_process_model_json(run_dir: Path, *, layout_output: bool | None = None) -> Path | None:
    if layout_output is not None:
        return discover_layout_json(run_dir, "process_model.json", layout_output=layout_output)
    return first_existing(
        run_dir,
        (
            "process_model.json",
            "gnn_package/process_model.json",
            "gnn_pipeline/process_model.json",
            "process/process_model.json",
        ),
    )


def first_existing(run_dir: Path, relative_candidates: Iterable[str]) -> Path | None:
    """Return the first existing artifact under ``run_dir`` from a candidate list."""
    for candidate in relative_candidates:
        path = run_dir / candidate
        if path.is_file():
            return path
    return None
