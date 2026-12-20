"""Strict roundtrip claims need their own affirmative evidence."""

from __future__ import annotations

import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import check_metrics_fresh as gate
from tools.check_metrics_fresh import read_roundtrip_ledger


@pytest.fixture
def row() -> dict:
    # Only C is present. Strict runs may have empty axes, but need real values.
    slots = {
        k: {
            "original_shape": shape,
            "synthesized_shape": shape,
            "shape_match": bool(shape),
            "original_values": sum(shape),
            "synthesized_values": sum(shape),
            "max_abs_delta": 0.0 if shape else None,
            "length_mismatch": False,
        }
        for k, shape in (("A", []), ("B", []), ("C", [2]), ("D", []))
    }
    checks = (
        "role_preserved state_space_shape_preserved graph_node_edge_preserved "
        "edge_kinds_preserved matrix_preserved matrix_shape_preserved "
        "matrix_values_preserved gnn_sections_preserved generated_code_ok "
        "forward_rerun_success typed_topology_preserved roles_exact roles_aligned "
        "states_observed parsed_matrices_preserved initial_parameters_preserved"
    )
    return {
        "group": "zoo",
        "repo": "signal",
        "roundtrip_status": "STRUCTURALLY_ISOMORPHIC",
        "synthesis_mode": "gnn-structure-v1",
        "structurally_isomorphic": True,
        "generated_code_ok": True,
        "role_preservation_score": 1.0,
        "role_delta": {},
        "invariants": dict.fromkeys(checks.split(), True),
        "failed_invariants": [],
        "runtime_only": False,
        "fixture_group": "zoo",
        "file_count": 1,
        "loc": 1,
        "node_count": 2,
        "edge_count": 1,
        "orig_n_obs": 2,
        "synth_n_obs": 2,
        "orig_n_hidden": 0,
        "synth_n_hidden": 0,
        "orig_n_actions": 0,
        "synth_n_actions": 0,
        "shape_match": {"n_states": True, "n_obs": True, "n_actions": True},
        "graph_delta": {
            "node_delta": 0,
            "edge_delta": 0,
            "edge_kind_delta": {"calls": 0},
            "node_kind_delta": {"function": 0},
        },
        "matrix_delta": {
            "compared_count": 1,
            "shape_match_count": 1,
            "shape_score": 1.0,
            "max_abs_delta": 0.0,
            "finite_values": True,
            "length_mismatch": False,
            "matrices": slots,
        },
        "gnn_diff": {
            "original_section_count": 3,
            "synthesized_section_count": 3,
            "common_section_count": 3,
            "missing_sections": [],
            "extra_sections": [],
            "section_score": 1.0,
            "byte_delta": -10,
        },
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
def test_matching_role_totals_cannot_replace_alignment(
    tmp_path: Path, row: dict, mode: str
) -> None:
    row["synthesis_mode"] = mode
    row["invariants"]["roles_aligned"] = False
    with pytest.raises(ValueError, match="roles_aligned"):
        _read(tmp_path, row)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("synthesis_mode", None),
        ("generated_code_ok", False),
        ("errors", ["forward failed"]),
        ("invariants.typed_topology_preserved", 1),
        ("failed_invariants", ["roles_exact"]),
        ("role_delta", {"POLICY": 1}),
        ("graph_delta.node_delta", -1),
        ("graph_delta.edge_delta", 1),
        ("graph_delta.edge_kind_delta", {"reads": 1, "calls": -1}),
        ("matrix_delta.compared_count", 0),
        ("matrix_delta.compared_count", True),
        ("matrix_delta.length_mismatch", True),
        ("matrix_delta.finite_values", False),
        ("matrix_delta.max_abs_delta", 1.0),
        ("matrix_delta.matrices.C.max_abs_delta", float("nan")),
        ("matrix_delta.matrices.C.synthesized_shape", [4]),
        ("matrix_delta.matrices.C.synthesized_values", 1),
        ("shape_match.n_obs", False),
        ("synth_n_obs", 1),
        ("graph_delta.node_kind_delta", {"method": 1, "function": -1}),
        ("gnn_diff.missing_sections", ["ModelName"]),
    ],
)
def test_strict_flag_cannot_override_contradictory_evidence(
    tmp_path: Path, row: dict, path: str, value: object
) -> None:
    *parents, key = path.split(".")
    target = row
    for name in parents:
        target = target[name]
    target[key] = value
    with pytest.raises(ValueError, match="line 1"):
        _read(tmp_path, row)


def test_nonprojected_and_historical_rows_remain_readable(tmp_path: Path, row: dict) -> None:
    row["synthesis_mode"] = "minimal"
    del row["invariants"]["roles_aligned"]
    assert _read(tmp_path, row) == [row]
    legacy = {k: row[k] for k in ("group", "repo", "roundtrip_status", "role_preservation_score")}
    assert _read(tmp_path, legacy) == [legacy]


def test_removing_mode_cannot_disguise_new_evidence_as_historical(
    tmp_path: Path, row: dict
) -> None:
    del row["synthesis_mode"]
    with pytest.raises(ValueError, match="synthesis_mode"):
        _read(tmp_path, row)


@pytest.mark.parametrize(
    "change", ["missing", "substitution", "truncation", "copied", "wrong_mode", "source_counts"]
)
def test_shipped_ledgers_share_a_complete_fixture_cohort(
    tmp_path: Path, row: dict, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    monkeypatch.setattr(gate, "COGANT_DIR", tmp_path)
    for group in ("zoo", "real_world", "control_positive"):
        (tmp_path / "examples" / group).mkdir(parents=True)
    for name in ("signal", "other"):
        fixture = tmp_path / "examples/zoo" / name
        fixture.mkdir()
        (fixture / "sample.py").write_text("x = 1\n")
    main = tmp_path / "evaluation/dataset/roundtrip_results.jsonl"
    main.parent.mkdir(parents=True)
    companion = main.with_name("roundtrip_runtime_only.jsonl")
    primary = [row, dict(row, repo="other")]
    controls = [deepcopy(r) for r in reversed(primary)]
    for sample in controls:
        sample.update(runtime_only=True, synthesis_mode="minimal")
        del sample["invariants"]["roles_aligned"]

    def save() -> None:
        for path, rows in ((main, primary), (companion, controls)):
            path.write_text("".join(json.dumps(record) + "\n" for record in rows))

    save()
    assert read_roundtrip_ledger(main) == primary
    if change == "substitution":
        controls[0]["repo"] = "unknown"
    elif change == "truncation":
        primary.pop()
        controls.pop(0)
    elif change == "copied":
        controls = primary
    elif change == "wrong_mode":
        controls[0]["synthesis_mode"] = "gnn-tables"
        controls[0]["invariants"]["roles_aligned"] = True
    elif change == "source_counts":
        controls[0]["loc"] += 1
    save()
    if change == "missing":
        companion.unlink()
    with pytest.raises((ValueError, FileNotFoundError)):
        read_roundtrip_ledger(main)
