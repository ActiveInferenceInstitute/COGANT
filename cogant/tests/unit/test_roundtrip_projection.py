"""Exercise source-free reconstruction, fallback and the strict verdict boundary."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cogant.reverse import idempotency
from cogant.reverse.idempotency import _run_forward, verify_repo_roundtrip
from cogant.reverse.projection import synthesize_projection
from cogant.reverse.structure import read_structure, with_structure
from cogant.reverse.tables import table_plan
from cogant.reverse.topology import roles_aligned, typed_topology_preserved

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
CALCULATOR = EXAMPLES / "control_positive/calculator"


def _record(rows: list[list[object]], links: list[list[object]]) -> str:
    return (
        "\n```cogant-structure-v1\n"
        + json.dumps({"declarations": rows, "relations": links})
        + "\n```\n"
    )


def _one() -> str:
    return _record([["module", "sample", "sample.py", False]], [])


def test_replay_preexisting_tables_without_source_or_runtime(tmp_path: Path) -> None:
    source = _run_forward(CALCULATOR)
    markdown = source["gnn_markdown"]
    assert "cogant-structure" not in markdown
    assert with_structure(markdown, source["program_graph"]) == markdown
    path = tmp_path / "detached"
    assert synthesize_projection(markdown, path) == path
    assert synthesize_projection(markdown, path) == path
    assert {p.name for p in path.iterdir()} == {"calculator.py"}
    result = _run_forward(path)
    assert result["error"] is None
    assert typed_topology_preserved(source["program_graph"], result["program_graph"])
    assert roles_aligned(
        source["program_graph"], source["mappings"], result["program_graph"], result["mappings"]
    )
    assert not table_plan(markdown.replace("### Reads", "### Omitted"))
    assert not table_plan(markdown.replace("| calls | 2 |", "| calls | 3 |"))
    assert not table_plan(markdown.replace("→ equals", "→ clear"))
    assert not table_plan(markdown.replace("→ _execute_operation |", "→ unknown |", 1))
    assert not table_plan(markdown + "\n## Program Graph Connections\n")
    assert synthesize_projection("## ModelName\nexample", tmp_path / "absent") is None


def test_homonyms_and_truncated_tables_replay_from_saved_markdown(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    file = source / "signals.py"
    file.write_text(
        "".join(
            f"class Sensor{i}:\n    def observe(self):\n        return self.reading + 483929\n"
            for i in range(31)
        )
    )
    forward = _run_forward(source)
    graph = forward["program_graph"]
    assert len(graph.nodes) == 63
    assert not table_plan(forward["gnn_markdown"])
    markdown = with_structure(forward["gnn_markdown"], graph)
    assert "483929" not in markdown
    assert "cogant-structure-v1" in markdown
    file.unlink()
    destination = tmp_path / "replay"
    assert synthesize_projection(markdown, destination)
    assert "483929" not in (destination / "signals.py").read_text()
    assert typed_topology_preserved(graph, _run_forward(destination)["program_graph"])


@pytest.mark.parametrize(
    "path",
    [
        "../sample.py",
        "/sample.py",
        "a//sample.py",
        ".git/sample.py",
        "a\\sample.py",
        "a/x.py;print(2)",
        "a.pyc",
        "class.py",
    ],
)
def test_unsafe_filenames_rejected_before_writes(tmp_path: Path, path: str) -> None:
    out = tmp_path / "out"
    with pytest.raises(ValueError):
        synthesize_projection(_record([["module", "sample", path, False]], []), out)
    assert not out.exists()


@pytest.mark.parametrize(
    "link",
    [
        [0, "contains", 0],
        [0, "contains", -1],
        [0, "calls", 1],
        [0, "contains", True],
        [0, "bad", 0],
        [1, "imports"],
        ["a", "contains", 0],
    ],
)
def test_unknown_relations_rejected(link: list[object]) -> None:
    with pytest.raises(ValueError):
        read_structure(_record([["module", "m", "m.py", False]], [link]))


@pytest.mark.parametrize(
    "record",
    [
        _one() + _one(),
        _one() + "extra",
        _one()[:-3],
        _one().replace("sample", "x()"),
        _one().replace("false", "0"),
        _record([], []),
        _record([[]], []),
        _record([["event", "custom", "m.py", False]], []),
        _record([["method", "f", "m.py", False]], []),
    ],
)
def test_invalid_extension_cannot_fall_back_to_partial_tables(record: str) -> None:
    with pytest.raises(ValueError):
        read_structure(record)


def test_rerun_cannot_follow_links_or_mix_different_outputs(tmp_path: Path) -> None:
    original = tmp_path / "original"
    original.mkdir()
    link = tmp_path / "link"
    link.symlink_to(original)
    with pytest.raises(ValueError, match="Unsafe"):
        synthesize_projection(_one(), link)
    assert not list(original.iterdir())
    out = tmp_path / "out"
    out.mkdir()
    (out / "sample.py").write_text("existing")
    with pytest.raises(ValueError, match="different"):
        synthesize_projection(_one(), out)
    assert (out / "sample.py").read_text() == "existing"
    (out / "alias").symlink_to(original)
    with pytest.raises(ValueError, match="Unsafe"):
        synthesize_projection(_one(), out)


@pytest.mark.parametrize(
    ("target", "mode"),
    [
        ("control_positive/calculator", "gnn-tables"),
        ("control_positive/async_service", "gnn-structure-v1"),
        ("real_world/requests_lib", "gnn-structure-v1"),
        ("real_world/flask_app", "gnn-structure-v1"),
    ],
)
def test_projection_requires_real_forward_evidence(tmp_path: Path, target: str, mode: str) -> None:
    result = verify_repo_roundtrip(EXAMPLES / target, tmp_path)
    assert result.roundtrip_status == "STRUCTURALLY_ISOMORPHIC", result.invariants
    assert result.synthesis_mode == mode
    assert result.projection_path == tmp_path / "projection"
    assert result.package_path and result.package_path.is_relative_to(tmp_path / "reverse")
    assert result.role_preservation_score == 1.0
    assert result.matrix_delta["compared_count"] > 0
    assert result.invariants["typed_topology_preserved"]
    assert result.invariants["roles_aligned"]
    assert all(result.invariants.values())
    assert not result.errors


@pytest.mark.parametrize("name", ["data_pipeline", "multi_package_workspace"])
def test_no_matrix_evidence_cannot_certify_strict(tmp_path: Path, name: str) -> None:
    result = verify_repo_roundtrip(EXAMPLES / "control_positive" / name, tmp_path)
    assert result.invariants["typed_topology_preserved"]
    assert result.invariants["roles_aligned"]
    assert result.matrix_delta["compared_count"] == 0
    assert result.roundtrip_status == "ROLE_PRESERVED"
    assert not result.structurally_isomorphic


def test_runtime_only_keeps_its_actual_verdict(tmp_path: Path) -> None:
    result = verify_repo_roundtrip(CALCULATOR, tmp_path, runtime_only=True)
    assert result.roundtrip_status == "ROLE_PRESERVED"
    assert result.projection_path is None and result.synthesis_mode == "runtime"
    assert result.graph_delta["node_delta"] > 0
    assert not result.invariants["typed_topology_preserved"]


def test_rewiring_after_synthesis_blocks_strict_without_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def rewire(markdown: str, destination: Path) -> Path:
        assert synthesize_projection(markdown, destination)
        file = destination / "calculator.py"
        text = file.read_text()
        assert "self._execute_operation(" in text
        file.write_text(text.replace("self._execute_operation(", "self.get_history(", 1))
        return destination

    monkeypatch.setattr(idempotency, "synthesize_projection", rewire)
    result = verify_repo_roundtrip(CALCULATOR, tmp_path)
    assert result.invariants["graph_node_edge_preserved"]
    assert result.invariants["edge_kinds_preserved"]
    assert result.synthesis_mode == "gnn-tables"
    assert not result.invariants["typed_topology_preserved"]
    assert not result.structurally_isomorphic


def test_role_previews_are_capped_by_label_independent_of_checkout(tmp_path: Path) -> None:
    def preview(path: Path) -> str:
        markdown = _run_forward(path)["gnn_markdown"]
        return markdown.split("### Role Members", 1)[1].split("### Aggregate", 1)[0]

    def populate(root: Path) -> None:
        root.mkdir()
        root.joinpath("analysis.py").write_text(
            "".join(f"def sample{i:02}():\n    return {i}\n" for i in reversed(range(25)))
        )

    first, second = tmp_path / "first", tmp_path / "second"
    populate(first)
    populate(second)
    rendered = preview(first)
    assert rendered == preview(second)
    assert "more" in rendered
    for section in rendered.split("#### "):
        labels = [line for line in section.splitlines() if line.startswith("- `")]
        assert labels == sorted(labels) and len(labels) <= 8
