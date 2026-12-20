"""Verify native diagnostics and keep subset runs separate from release evidence."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import regenerate_roundtrip_ledger as ledger  # noqa: E402


@pytest.fixture
def full_ledger(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    group = tmp_path / "test_group"
    shutil.copytree(
        ROOT / "cogant/tests/integration/roundtrip_strict_minimal", group / "signal"
    )
    (group / "js_only").mkdir()
    (group / "js_only/main.js").write_text("const x = 1;")
    path = tmp_path / "roundtrip_results.jsonl"
    path.write_text("previous complete ledger\n")
    monkeypatch.setattr(ledger, "GROUPS", (("test_group", group),))
    monkeypatch.setattr(ledger, "LEDGER_PATH", path)
    return path


def test_full_run_records_the_native_invariants(full_ledger: Path) -> None:
    assert ledger.main([]) == 0
    row = json.loads(full_ledger.read_text())
    assert (row["rank"], row["group"], row["repo"]) == (1, "test_group", "signal")
    assert row["runtime_only"] is False
    assert row["roundtrip_status"] == "STRUCTURALLY_ISOMORPHIC"
    assert row["structurally_isomorphic"] is True
    assert row["failed_invariants"] == []
    assert row["invariants"]["graph_node_edge_preserved"] is True
    assert row["graph_delta"]["node_delta"] == row["graph_delta"]["edge_delta"] == 0
    assert row["matrix_delta"]["compared_count"] == 4
    assert row["matrix_delta"]["max_abs_delta"] == 0
    assert row["gnn_diff"]["missing_sections"] == []


def test_false_invariants_are_reported_without_treating_numeric_zero_as_false() -> None:
    result = ledger.RoundtripResult(
        original_roles={"ACTION": 1, "CONSTRAINT": 2},
        synthesized_roles={"ACTION": 1, "POLICY": 1},
        invariants={"typed_topology_preserved": False, "role_threshold": 0.0},
    )
    diagnostics = ledger._diagnostics(result)
    assert diagnostics["failed_invariants"] == ["typed_topology_preserved"]
    assert diagnostics["role_delta"] == {"CONSTRAINT": -2, "POLICY": 1}
    assert diagnostics["invariants"] == result.invariants


@pytest.mark.parametrize("to_file", [True, False])
def test_only_is_a_preview_by_default(
    full_ledger: Path, capsys: pytest.CaptureFixture[str], to_file: bool
) -> None:
    preview = full_ledger.with_name("report.jsonl")
    args = ["--only", "signal"]
    if to_file:
        args.extend(["--output", str(preview)])
    assert ledger.main(args) == 0
    data = preview.read_text() if to_file else capsys.readouterr().out
    assert json.loads(data)["repo"] == "signal"
    assert full_ledger.read_text() == "previous complete ledger\n"


@pytest.mark.parametrize("selection", ["unknown", "js_only"])
def test_unavailable_selection_rejected_before_any_run(
    full_ledger: Path, capsys: pytest.CaptureFixture[str], selection: str
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        ledger.main(["--only", "signal", "--only", selection])
    assert exit_info.value.code == 2
    output = capsys.readouterr()
    assert selection in output.err
    assert "[roundtrip]" not in output.err + output.out
    assert full_ledger.read_text() == "previous complete ledger\n"


@pytest.mark.parametrize("alias", ["direct", "symlink", "hardlink"])
def test_subset_cannot_replace_full_ledger(full_ledger: Path, alias: str) -> None:
    target = full_ledger.with_name("alias.jsonl")
    if alias == "direct":
        target = full_ledger
    elif alias == "symlink":
        target.symlink_to(full_ledger)
    else:
        target.hardlink_to(full_ledger)
    with pytest.raises(SystemExit) as exit_info:
        ledger.main(["--only", "signal", "--output", str(target)])
    assert exit_info.value.code == 2
    assert full_ledger.read_text() == "previous complete ledger\n"


def test_runtime_only_uses_same_fixtures_in_a_separate_report(full_ledger: Path) -> None:
    shutil.copytree(
        ROOT / "cogant/examples/control_positive/calculator",
        full_ledger.parent / "test_group/calculator",
    )
    companion = full_ledger.with_name("roundtrip_runtime_only.jsonl")
    assert ledger.main(["--runtime-only", "--output", str(companion)]) == 0
    rows = [json.loads(line) for line in companion.read_text().splitlines()]
    assert {row["repo"] for row in rows} == {"signal", "calculator"}
    assert all(row["runtime_only"] is True for row in rows)
    calculator = next(row for row in rows if row["repo"] == "calculator")
    assert calculator["synthesis_mode"] == "runtime"
    assert full_ledger.read_text() == "previous complete ledger\n"


@pytest.mark.parametrize(
    ("args", "destination"),
    [
        (["--runtime-only"], None),
        (["--runtime-only"], "roundtrip_results.jsonl"),
        (["--runtime-only", "--only", "signal"], "roundtrip_runtime_only.jsonl"),
        ([], "roundtrip_runtime_only.jsonl"),
    ],
)
def test_companion_output_must_be_explicit_and_unambiguous(
    full_ledger: Path, args: list[str], destination: str | None
) -> None:
    companion = full_ledger.with_name("roundtrip_runtime_only.jsonl")
    companion.write_text("previous companion\n")
    if destination:
        args = [*args, "--output", str(full_ledger.with_name(destination))]
    with pytest.raises(SystemExit) as exit_info:
        ledger.main(args)
    assert exit_info.value.code == 2
    assert full_ledger.read_text() == "previous complete ledger\n"
    assert companion.read_text() == "previous companion\n"
