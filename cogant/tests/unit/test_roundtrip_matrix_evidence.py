"""Strict matrix evidence across every row, factor and action slice."""

from __future__ import annotations

from copy import deepcopy

import pytest

from cogant.reverse.matrix_evidence import initial_parameters_preserved, model_matrices_preserved
from cogant.reverse.parser import ReverseGNNModel, parse_gnn

TOLERANCE = 1e-9

# The forward formatter emits factor declarations alongside the authoritative
# aggregate fence. Both have information that the other does not contain.
DOCUMENT = """## StateSpaceBlock
s_f0[2,1,type=int]
s_f1[2,1,type=int]
o_m0[2,1,type=int]
o_m1[2,1,type=int]
u_c0[1,1,type=int]
u_c1[1,1,type=int]
D_f0[2,1,type=float]
D_f1[2,1,type=float]

## InitialParameterization
D_f0={ (0.5, 0.5) }
D_f1={ (0.5, 0.5) }

## State Space
```gnn-matrices
A[[rows=2][cols=2]]
0.75 0.25
0.25 0.75
B[[rows=2][cols=2][depth=2]]
# action=0
1 0
0 1
# action=1
0 1
1 0
C[[rows=2]]
0
-0.5
D[[rows=2]]
0.4
0.6
```
"""


def test_all_parsed_arrays_match_without_mutating_either_model() -> None:
    left = parse_gnn(DOCUMENT)
    right = parse_gnn(DOCUMENT)
    assert left.matrix_source == "fenced"
    assert left.B[1][1] == [1.0, 0.0]
    before = deepcopy((left, right))
    assert model_matrices_preserved(left, right, TOLERANCE)
    assert (left, right) == before


@pytest.mark.parametrize("key", list("ABCD"))
def test_late_entry_drift_and_one_sided_absence_are_rejected(key: str) -> None:
    left = parse_gnn(DOCUMENT)
    right = deepcopy(left)
    row = getattr(right, key)
    while isinstance(row[-1], list):
        row = row[-1]
    row[-1] += 0.1
    assert not model_matrices_preserved(left, right, TOLERANCE)
    setattr(right, key, [])
    assert not model_matrices_preserved(left, right, TOLERANCE)
    assert not model_matrices_preserved(right, left, TOLERANCE)


def test_tolerance_is_absolute_and_inclusive() -> None:
    left = parse_gnn(DOCUMENT)
    right = deepcopy(left)
    right.C[0] = TOLERANCE
    assert model_matrices_preserved(left, right, TOLERANCE)
    assert not model_matrices_preserved(left, right, 0)
    left.C[0] = 1e12
    right.C[0] = 1e12 + 1
    assert not model_matrices_preserved(left, right, TOLERANCE)


@pytest.mark.parametrize("tolerance", [float("inf"), float("nan"), -1.0, True])
def test_invalid_tolerance_is_rejected(tolerance: float) -> None:
    model = parse_gnn(DOCUMENT)
    assert not model_matrices_preserved(model, model, tolerance)


@pytest.mark.parametrize(
    "invalid", [float("inf"), float("-inf"), float("nan"), True, None, "0.0", 10**500]
)
def test_matching_invalid_cells_are_rejected(invalid: object) -> None:
    model = parse_gnn(DOCUMENT)
    model.B[1][1][1] = invalid  # type: ignore[assignment]
    assert not model_matrices_preserved(model, model, TOLERANCE)


@pytest.mark.parametrize(
    ("key", "bad"),
    [
        ("A", [[1.0], [0.5, 0.5]]),
        ("A", [[1.0, 0.0]]),
        ("A", []),
        ("B", [[[1.0, 0.0], [0.0, 1.0]], [[0.0], [1.0, 0.0, 1.0]]]),
        ("B", [[[1.0]]]),
        ("C", [[1.0], [0.0]]),
        ("D", None),
    ],
)
def test_matching_malformed_shapes_are_rejected(key: str, bad: object) -> None:
    model = parse_gnn(DOCUMENT)
    setattr(model, key, bad)
    assert not model_matrices_preserved(model, model, TOLERANCE)


def test_absent_axes_are_allowed_but_all_empty_evidence_is_rejected() -> None:
    for model in (ReverseGNNModel(C=[0.0]), ReverseGNNModel(D=[1.0])):
        assert model_matrices_preserved(model, model, TOLERANCE)
    empty = ReverseGNNModel(actions=["move"])
    assert not model_matrices_preserved(empty, empty, TOLERANCE)
    assert not model_matrices_preserved(parse_gnn(DOCUMENT), None, TOLERANCE)


def test_projected_source_or_changed_factor_declaration_cannot_prove_preservation() -> None:
    left = parse_gnn(DOCUMENT)
    right = deepcopy(left)
    right.matrix_source = "parameterization"
    assert not model_matrices_preserved(left, right, TOLERANCE)
    right = parse_gnn(DOCUMENT.replace("D_f1[2", "D_f1[3"))
    assert not model_matrices_preserved(left, right, TOLERANCE)
    left.degraded = True
    assert not model_matrices_preserved(left, left, TOLERANCE)


def test_factor_values_hidden_by_the_fence_are_checked_separately() -> None:
    changed = DOCUMENT.replace("D_f1={ (0.5, 0.5)", "D_f1={ (0.6, 0.4)")
    assert model_matrices_preserved(parse_gnn(DOCUMENT), parse_gnn(changed), TOLERANCE)
    assert not initial_parameters_preserved(DOCUMENT, changed)
    assert not initial_parameters_preserved(DOCUMENT, DOCUMENT.replace("D_f1=", "D_f2="))


def test_parameters_preserve_token_boundaries_and_unambiguous_presence() -> None:
    assert initial_parameters_preserved(DOCUMENT, DOCUMENT.replace("={ (", " = {\n\t("))
    assert initial_parameters_preserved(DOCUMENT, DOCUMENT.replace("## State Space", "## Other"))
    assert initial_parameters_preserved("## Other", "## Elsewhere")
    assert not initial_parameters_preserved("## Other", DOCUMENT)
    assert not initial_parameters_preserved(DOCUMENT, "## Other")
    assert not initial_parameters_preserved(DOCUMENT, DOCUMENT.replace("0.5", "0. 5"))
    duplicate = DOCUMENT + "\n## InitialParameterization\nD_f0={ (0.5, 0.5) }"
    assert not initial_parameters_preserved(duplicate, duplicate)
