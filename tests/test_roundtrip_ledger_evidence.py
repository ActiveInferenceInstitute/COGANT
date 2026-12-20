"""Strict roundtrip claims need their own affirmative evidence."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.check_metrics_fresh import read_roundtrip_ledger  # noqa: E402


@pytest.fixture
def row() -> dict:
    checks = (
        "role_preserved state_space_shape_preserved graph_node_edge_preserved "
        "edge_kinds_preserved matrix_preserved matrix_shape_preserved "
        "matrix_values_preserved gnn_sections_preserved generated_code_ok "
        "forward_rerun_success typed_topology_preserved roles_exact roles_aligned "
        "states_observed parsed_matrices_preserved initial_parameters_preserved"
    )
    return {
        "group": "zoo", "repo": "signal", "roundtrip_status": "STRUCTURALLY_ISOMORPHIC",
        "synthesis_mode": "gnn-structure-v1", "structurally_isomorphic": True,
        "generated_code_ok": True, "role_preservation_score": 1.0, "role_delta": {},
        "invariants": dict.fromkeys(checks.split(), True), "failed_invariants": [],
        "graph_delta": {"node_delta": 0, "edge_delta": 0, "edge_kind_delta": {"calls": 0}},
        "matrix_delta": {"compared_count": 4, "length_mismatch": False},
    }


def _read(tmp_path: Path, row: dict) -> list[dict]:
    path = tmp_path / "ledger.jsonl"
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    return read_roundtrip_ledger(path)


def test_strict_rows_require_all_observed_checks(tmp_path: Path, row: dict) -> None:
    assert _read(tmp_path, row) == [row]
    for check in list(row["invariants"]):
        row["invariants"].pop(check)
        with pytest.raises(ValueError, match=check):
            _read(tmp_path, row)
        row["invariants"][check] = True


@pytest.mark.parametrize("mode", ["gnn-tables", "gnn-structure-v1"])
def test_matching_role_totals_cannot_replace_alignment(tmp_path: Path, row: dict, mode: str) -> None:
    row["synthesis_mode"] = mode
    row["invariants"]["roles_aligned"] = False
    with pytest.raises(ValueError, match="roles_aligned"):
        _read(tmp_path, row)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("synthesis_mode", None), ("generated_code_ok", False), ("errors", ["forward failed"]),
        ("invariants.typed_topology_preserved", 1), ("failed_invariants", ["roles_exact"]),
        ("role_delta", {"POLICY": 1}), ("graph_delta.node_delta", -1),
        ("graph_delta.edge_delta", 1), ("graph_delta.edge_kind_delta", {"reads": 1, "calls": -1}),
        ("matrix_delta.compared_count", 0), ("matrix_delta.compared_count", True),
        ("matrix_delta.length_mismatch", True),
    ],
)
def test_strict_flag_cannot_override_contradictory_evidence(
    tmp_path: Path, row: dict, path: str, value: object
) -> None:
    parent, separator, child = path.partition(".")
    if separator:
        row[parent][child] = value
    else:
        row[parent] = value
    with pytest.raises(ValueError, match="line 1"):
        _read(tmp_path, row)


def test_nonprojected_and_historical_rows_remain_readable(tmp_path: Path, row: dict) -> None:
    row["synthesis_mode"] = "minimal"
    del row["invariants"]["roles_aligned"]
    assert _read(tmp_path, row) == [row]
    legacy = {k: row[k] for k in ("group", "repo", "roundtrip_status", "role_preservation_score")}
    assert _read(tmp_path, legacy) == [legacy]
