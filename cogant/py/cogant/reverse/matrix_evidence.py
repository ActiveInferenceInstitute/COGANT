"""Independent comparison of parsed matrices and forward parameter literals."""

from __future__ import annotations

import math
import re
from typing import TypeGuard

from cogant.reverse.parser import ReverseGNNModel

_INDEXED_MATRIX = re.compile(r"(?:A_m|B_f|C_m|D_f)\d+")
_SECTION = re.compile(r"##[ \t]+(.+)")
_TOKEN = re.compile(r"[\w.+-]+|\S")


def _finite(value: object) -> TypeGuard[int | float]:
    if not isinstance(value, int | float) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _matching_shape(
    left: object, right: object, rank: int, tolerance: float
) -> tuple[int, ...] | None:
    """Return a common rectangular shape only after checking every scalar."""
    if rank == 0:
        if _finite(left) and _finite(right) and abs(left - right) <= tolerance:
            return ()
        return None
    if not isinstance(left, list) or not isinstance(right, list) or not left:
        return None
    if len(left) != len(right):
        return None
    shape = _matching_shape(left[0], right[0], rank - 1, tolerance)
    if shape is None:
        return None
    for i in range(1, len(left)):
        if _matching_shape(left[i], right[i], rank - 1, tolerance) != shape:
            return None
    return (len(left), *shape)


def _declarations(model: ReverseGNNModel) -> dict[str, tuple[int | None, str | None, str | None]]:
    """Include the indexed matrix declarations retained by the parser."""
    keys = model.cardinalities.keys() | model.types.keys() | model.annotations.keys()
    return {
        key: (model.cardinalities.get(key), model.types.get(key), model.annotations.get(key))
        for key in keys
        if _INDEXED_MATRIX.fullmatch(key)
    }


def model_matrices_preserved(
    original: ReverseGNNModel, regenerated: ReverseGNNModel | None, tolerance: float
) -> bool:
    """Check all A/B/C/D entries with an absolute bound and no projections.

    An empty axis may leave an entire matrix absent. At least one numeric
    array must survive, and neither pass may substitute degraded defaults.
    """
    if regenerated is None or not _finite(tolerance) or tolerance < 0:
        return False
    if (
        original.matrix_source != regenerated.matrix_source
        or original.degraded
        or regenerated.degraded
    ):
        return False
    if _declarations(original) != _declarations(regenerated):
        return False

    shapes: dict[str, tuple[int, ...]] = {}
    for key, rank in (("A", 2), ("B", 3), ("C", 1), ("D", 1)):
        left, right = getattr(original, key), getattr(regenerated, key)
        if isinstance(left, list) and isinstance(right, list) and not left and not right:
            continue
        shape = _matching_shape(left, right, rank, tolerance)
        if shape is None:
            return False
        shapes[key] = shape

    if not shapes or original.validate() or regenerated.validate():
        return False
    states = len(original.D)
    observations = len(original.C)
    if states and observations:
        if shapes.get("A") != (observations, states):
            return False
    elif "A" in shapes:
        return False
    if "B" in shapes:
        return shapes["B"][:2] == (states, states)
    return not (states and (original.actions or regenerated.actions))


def _initial_parameters(markdown: str) -> list[list[str]]:
    sections: list[list[str]] = []
    collecting = False
    for line in markdown.splitlines():
        heading = _SECTION.fullmatch(line.strip())
        if heading:
            collecting = heading[1].strip() == "InitialParameterization"
            if collecting:
                sections.append([])
        elif collecting:
            sections[-1].extend(_TOKEN.findall(line))
    return sections


def initial_parameters_preserved(original_markdown: str, regenerated_markdown: str) -> bool:
    """Check the factor tables that a complete matrix fence otherwise hides.

    Preserve every token, including ordering and numeric spelling, ignoring
    whitespace between tokens. Mutual absence is allowed here because matrix
    evidence must be independently established by model_matrices_preserved.
    """
    original = _initial_parameters(original_markdown)
    return len(original) <= 1 and original == _initial_parameters(regenerated_markdown)
