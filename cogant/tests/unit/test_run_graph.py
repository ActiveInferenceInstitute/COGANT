"""Graph evidence comes from saved bundle records, independent of local source paths."""

import json
import re
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from cogant.api._run_graph import compare_graphs, summarize_graph, weak_components
from cogant.api.pipeline import PipelineConfig, PipelineRunner
from cogant.schemas.core import EdgeKind
from cogant.viz._inspection_graph import explorer

FIXTURES = Path(__file__).resolve().parents[2] / "examples" / "control_positive"


def _bundle(
    names: dict[str, str],
    edges: tuple[tuple[str, str, str], ...] = (),
    assignments: tuple[tuple[str, str], ...] = (),
) -> dict[str, Any]:
    return {
        "artifacts": {
            "_program_graph": {
                "nodes": {
                    key: {"kind": "function", "qualified_name": name, "path": "api.py"}
                    for key, name in names.items()
                },
                "edges": {
                    str(i): {"source_id": source, "kind": kind, "target_id": target}
                    for i, (source, kind, target) in enumerate(edges)
                },
            },
            "_semantic_mappings": {
                str(i): {
                    "kind": kind,
                    "confidence_tier": "static_only",
                    "graph_fragment_node_ids": [node],
                }
                for i, (node, kind) in enumerate(assignments)
            },
        }
    }


def test_real_saved_bundles_keep_graph_counts_separate_from_roles(tmp_path: Path) -> None:
    runs = []
    for fixture in ("calculator", "event_pipeline"):
        config = PipelineConfig(
            output_dir=str(tmp_path / fixture),
            skip_dynamic=True,
            render_visualizations=False,
        )
        result = PipelineRunner().run(str(FIXTURES / fixture), config)
        assert not result.errors
        runs.append(json.loads(result.to_json()))

    calculator, events = runs
    first = summarize_graph(calculator)
    second = summarize_graph(events)
    assert first["available"] and second["available"]
    assert first["nodes"] == 12 and first["edges"] == 27
    assert first["mappings"] == first["mapped_nodes"] == 11
    assert first["unmapped_nodes"] == 1
    assert first["roles"] == {"action": 6, "constraint": 1, "hidden_state": 1, "observation": 3}
    assert first["confidence_tiers"] == {"static_only": 11}
    assert first["most_connected"][0]["symbol"] == "calculator.Calculator"
    assert second["nodes"] == 24 and second["edges"] == 59
    assert second["mappings"] == 22 and second["unmapped_nodes"] == 2
    for summary in (first, second):
        assert summary["components"] == 1
        assert summary["dangling_edges"] == summary["dangling_mappings"] == 0
        assert sum(summary["node_kinds"].values()) == summary["nodes"]
        assert sum(summary["edge_kinds"].values()) == summary["edges"]

    same = compare_graphs(calculator, deepcopy(calculator))
    assert same["available"] and same["roles_available"]
    assert same["changes"] == [] and not same["truncated"]
    delta = compare_graphs(calculator, events)
    assert (delta["removed_nodes"], delta["added_nodes"]) == (12, 24)
    assert (delta["removed_edges"], delta["added_edges"]) == (27, 59)
    assert delta["role_changes"] == 0
    assert delta["truncated"] and len(delta["changes"]) == 40


@pytest.mark.parametrize(
    "invalid",
    [
        {},
        {"artifacts": []},
        {"artifacts": {"_program_graph": None}},
        {"artifacts": {"_program_graph": {"nodes": {"a": {"id": "b"}}, "edges": {}}}},
        {"artifacts": {"_program_graph": {"nodes": {"a": {}}, "edges": []}}},
        {"stage_results": {"graph": {"statistics": {"node_count": 20}}}},
        _bundle({}),
        {**_bundle({"x": "api.x"}), "stage_outcomes": {"graph": "failed"}},
    ],
)
def test_unavailable_is_not_wholesale_deletion(invalid: dict[str, Any]) -> None:
    valid = _bundle({"n": "api.calculate"})
    assert not summarize_graph(invalid)["available"]
    for delta in (compare_graphs(valid, invalid), compare_graphs(invalid, valid)):
        assert not delta["available"]
        assert delta["added_nodes"] == delta["removed_nodes"] == 0
        assert delta["changes"] == []


def test_distinguish_missing_translation_from_an_explicit_empty_assignment_set() -> None:
    baseline = _bundle({"a": "api.a"}, assignments=(("a", "policy"),))
    graph = baseline["artifacts"]["_program_graph"]
    graph_only = {"stage_results": {"graph": graph}}
    summary = summarize_graph(graph_only)
    assert summary["available"] and not summary["mappings_available"]
    assert summary["unmapped_nodes"] == 0
    for incomplete in (
        graph_only,
        {**baseline, "stage_outcomes": {"translate": "failed"}},
        {"artifacts": {"_program_graph": graph, "_semantic_mappings": {"bad": []}}},
    ):
        delta = compare_graphs(baseline, incomplete)
        assert delta["available"] and not delta["roles_available"]
        assert delta["role_changes"] == 0

    empty = _bundle({"a": "api.a"})
    assert summarize_graph(empty)["unmapped_nodes"] == 1
    assert compare_graphs(baseline, empty)["changes"] == [
        {"kind": "role_changed", "symbol": "api.a", "before": "policy", "after": "unmapped"}
    ]


def test_dangling_references_do_not_join_components_or_invent_assignments() -> None:
    bundle = _bundle(
        {"a": "api.a", "b": "api.b", "c": "api.c", "d": "api.d"},
        (("b", "calls", "a"), ("c", "reads", "c"), ("d", "calls", "missing")),
        (("a", "action"), ("a", "policy"), ("missing", "policy")),
    )
    mappings = bundle["artifacts"]["_semantic_mappings"]
    mappings["2"]["graph_fragment_edge_ids"] = ["2", "missing"]
    mappings["3"] = {"kind": "policy", "graph_fragment_edge_ids": ["0"]}
    mappings["4"] = {"kind": "policy", "graph_fragment_node_ids": [None, {}]}
    summary = summarize_graph(bundle)
    assert summary["edges"] == 3 and summary["components"] == 3
    assert summary["isolated_nodes"] == 1
    assert summary["mappings"] == 5 and summary["mapped_nodes"] == 1
    assert summary["multi_role_nodes"] == 1 and summary["unmapped_nodes"] == 3
    assert summary["dangling_edges"] == 1 and summary["dangling_mappings"] == 2
    assert not compare_graphs(bundle, bundle)["roles_available"]


def test_unique_relative_identity_survives_new_roots_and_ids() -> None:
    old = _bundle(
        {"a": "api.a", "b": "api.b"},
        (("a", "calls", "b"),),
        (("a", "policy"), ("a", "observation")),
    )
    new = _bundle(
        {"x": "api.a", "y": "api.b"},
        (("x", "calls", "y"),),
        (("x", "observation"), ("x", "action")),
    )
    for bundle, root in ((old, "/private/first"), (new, "/private/second")):
        bundle["target"] = root
        for node in bundle["artifacts"]["_program_graph"]["nodes"].values():
            node["path"] = f"{root}/pkg/api.py"
    snapshot = deepcopy(old)
    delta = compare_graphs(old, new)
    assert delta["added_nodes"] == delta["removed_nodes"] == 0
    assert delta["added_edges"] == delta["removed_edges"] == 0
    assert delta["role_changes"] == 1
    assert delta["changes"] == [
        {
            "kind": "role_changed",
            "symbol": "api.a",
            "before": "observation, policy",
            "after": "action, observation",
        }
    ]
    assert old == snapshot


def test_ambiguous_names_and_reused_ids_do_not_create_role_changes() -> None:
    old = _bundle({"1": "api.a", "2": "api.a", "3": "api.b"}, assignments=(("1", "policy"),))
    new = _bundle({"4": "api.a", "5": "api.a", "3": "api.b"}, assignments=(("4", "action"),))
    new["artifacts"]["_program_graph"]["nodes"]["3"]["kind"] = "class"
    delta = compare_graphs(old, new)
    assert delta["added_nodes"] == delta["removed_nodes"] == 3
    assert delta["role_changes"] == 0
    assert {row["kind"] for row in delta["changes"]} == {"node_removed", "node_added"}
    assert compare_graphs(old, old)["changes"] == []


def test_direction_kind_and_multiplicity_are_part_of_edge_evidence() -> None:
    nodes = {"a": "api.a", "b": "api.b"}
    old = _bundle(nodes, (("a", "calls", "b"),) * 3 + (("b", "reads", "a"),))
    new = _bundle(nodes, (("a", "calls", "b"), ("b", "calls", "a"), ("a", "reads", "b")))
    delta = compare_graphs(old, new)
    assert (delta["removed_edges"], delta["added_edges"]) == (3, 2)
    assert len(delta["changes"]) == 4
    assert delta["changes"][0] == {
        "kind": "edge_removed",
        "symbol": "api.a → api.b",
        "before": "calls × 3",
        "after": "calls × 1",
    }
    degrees = {
        row["symbol"]: (row["incoming"], row["outgoing"])
        for row in summarize_graph(old)["most_connected"]
    }
    assert degrees == {"api.a": (1, 3), "api.b": (3, 1)}


def test_large_change_set_is_bounded_stable_and_prioritizes_role_changes() -> None:
    names = {str(i): f"api.fn{i}" for i in range(1500)}
    old = _bundle({"0": names["0"]}, assignments=(("0", "observation"),))
    edges = tuple((str(i), "calls", str(i + 1)) for i in range(1499))
    new = _bundle(names, edges, (("0", "policy"),))
    delta = compare_graphs(old, new)
    assert delta["role_changes"] == 1 and delta["changes"][0]["kind"] == "role_changed"
    assert delta["added_nodes"] == delta["added_edges"] == 1499
    assert len(delta["changes"]) == 40 and delta["truncated"]
    assert summarize_graph(new)["components"] == 1
    reordered = _bundle(dict(reversed(names.items())), edges[::-1], (("0", "policy"),))
    assert delta == compare_graphs(old, reordered)
    assert summarize_graph(new) == summarize_graph(reordered)


def test_never_emit_paths_embedded_markup_or_raw_ids() -> None:
    private = "/home/localuser/private"
    hostile = "<script>alert(1)</script>"
    old = _bundle({"id-secret": private, "x": hostile}, (("id-secret", hostile, "x"),))
    old["artifacts"]["_semantic_mappings"] = {
        "id-secret": {
            "kind": private,
            "confidence_tier": hostile,
            "graph_fragment_node_ids": ["x"],
        }
    }
    old["artifacts"]["_program_graph"]["nodes"]["x"]["kind"] = hostile
    new = _bundle({"y": "C:\\Users\\private\\main.py"})
    for report in (summarize_graph(old), compare_graphs(old, new)):
        rendered = json.dumps(report)
        for forbidden in ("private", "localuser", "script", "id-secret"):
            assert forbidden not in rendered


def test_preview_preserves_duplicate_labels_directed_edges_and_loops() -> None:
    names = {"raw-left": "api.same", "raw-right": "api.same", "raw-alone": "api.alone"}
    edges = (
        ("raw-left", "calls", "raw-right"),
        ("raw-left", "calls", "raw-right"),
        ("raw-left", "reads", "raw-right"),
        ("raw-right", "calls", "raw-left"),
        ("raw-left", "writes", "raw-left"),
        ("raw-alone", "calls", "missing"),
    )
    roles = (("raw-left", "policy"), ("raw-left", "action"), ("raw-left", "policy"))
    preview = summarize_graph(_bundle(names, edges, roles))["preview"]
    assert preview == {
        "nodes": [
            {
                "symbol": "api.same",
                "kind": "function",
                "roles": ["action", "policy"],
                "incoming": 2,
                "outgoing": 4,
            },
            {
                "symbol": "api.same",
                "kind": "function",
                "roles": [],
                "incoming": 3,
                "outgoing": 1,
            },
            {
                "symbol": "api.alone",
                "kind": "function",
                "roles": [],
                "incoming": 0,
                "outgoing": 0,
            },
        ],
        "edges": [
            {"source": 0, "target": 1, "kind": "calls", "count": 2},
            {"source": 0, "target": 0, "kind": "writes", "count": 1},
            {"source": 0, "target": 1, "kind": "reads", "count": 1},
            {"source": 1, "target": 0, "kind": "calls", "count": 1},
        ],
    }
    reordered = _bundle(dict(reversed(names.items())), edges[::-1], roles[::-1])
    assert summarize_graph(reordered)["preview"] == preview
    assert summarize_graph({})["preview"] == {"nodes": [], "edges": []}


def test_preview_caps_dense_graph_with_stable_local_indexes_and_full_degrees() -> None:
    names = {f"raw-{i}": f"api.fn{i:02d}" for i in range(20)}
    edges = tuple((source, "calls", target) for source in names for target in names)
    edges += (("raw-19", "calls", "raw-19"),)
    preview = summarize_graph(_bundle(names, edges))["preview"]
    assert [node["symbol"] for node in preview["nodes"]] == [
        "api.fn19",
        *(f"api.fn{i:02d}" for i in range(17)),
    ]
    assert preview["nodes"][0]["incoming"] == preview["nodes"][0]["outgoing"] == 21
    assert len(preview["edges"]) == 60
    assert preview["edges"][0] == {"source": 0, "target": 0, "kind": "calls", "count": 2}
    assert all(0 <= edge[k] < 18 for edge in preview["edges"] for k in ("source", "target"))
    assert "raw-" not in json.dumps(preview)
    reordered = _bundle(dict(reversed(names.items())), edges[::-1])
    assert summarize_graph(reordered)["preview"] == preview


@pytest.mark.parametrize("name", ["api.α", "nested." + "a" * 161, "hyphenated-module.f"])
def test_redaction_preserves_identity_across_relocation_and_rename(name: str) -> None:
    old = _bundle({"left": name}, (("left", "calls", "left"),), (("left", "action"),))
    relocated = _bundle({"right": name}, (("right", "calls", "right"),), (("right", "policy"),))
    delta = compare_graphs(old, relocated)
    assert delta["added_nodes"] == delta["removed_nodes"] == 0
    assert delta["added_edges"] == delta["removed_edges"] == 0
    assert delta["role_changes"] == 1
    assert delta["changes"][0]["symbol"] == "(unnamed)"
    renamed = _bundle({"left": name + "x"}, (("left", "calls", "left"),))
    delta_renamed = compare_graphs(old, renamed)
    assert delta_renamed["added_nodes"] == delta_renamed["removed_nodes"] == 1
    assert delta_renamed["added_edges"] == delta_renamed["removed_edges"] == 1
    assert delta_renamed["role_changes"] == 0
    summary = summarize_graph(old)
    assert name not in json.dumps([summary, delta, delta_renamed], ensure_ascii=False)
    assert name not in explorer(summary)


def test_relative_target_does_not_strip_a_real_directory_prefix() -> None:
    old = _bundle({"a": "api.fn"})
    old["target"] = "pkg"
    old["artifacts"]["_program_graph"]["nodes"]["a"]["path"] = "pkg/api.py"
    moved = _bundle({"a": "api.fn"})
    moved["target"] = "pkg"
    delta = compare_graphs(old, moved)
    assert delta["added_nodes"] == delta["removed_nodes"] == 1
    relocated = _bundle({"b": "api.fn"})
    relocated["target"] = r"C:\project"
    relocated["artifacts"]["_program_graph"]["nodes"]["b"]["path"] = r"C:\project\pkg\api.py"
    assert not compare_graphs(old, relocated)["changes"]


def test_out_of_root_path_differences_do_not_collapse_to_an_equal_id() -> None:
    old, new = _bundle({"k": "api.x"}), _bundle({"k": "api.x"})
    for bundle, directory in ((old, "secret"), (new, "private")):
        bundle["target"] = "/project"
        bundle["artifacts"]["_program_graph"]["nodes"]["k"]["path"] = f"/{directory}/api.py"
    delta = compare_graphs(old, new)
    assert delta["added_nodes"] == delta["removed_nodes"] == 1
    assert "secret" not in json.dumps(delta) and "private" not in json.dumps(delta)


@pytest.mark.parametrize("n", [39, 40, 41, 500])
def test_change_limit_counts_groups_separately_from_multiplicity(n: int) -> None:
    names = {str(i): f"module.f{i}" for i in range(n)}
    edges = tuple((k, "calls", k) for k in names)
    old = _bundle(names, edges)
    new = _bundle(names, edges * 3)
    forward = compare_graphs(old, new)
    reverse = compare_graphs(new, old)
    assert forward["added_edges"] == reverse["removed_edges"] == n * 2
    assert forward["removed_edges"] == reverse["added_edges"] == 0
    for delta in (forward, reverse):
        assert delta["truncated"] == (n > 40)
        assert len(delta["changes"]) == min(n, 40)
    assert all(
        row["before"] == "calls × 1" and row["after"] == "calls × 3" for row in forward["changes"]
    )


def test_weak_components_count_isolates_with_one_pass_over_directed_edges() -> None:
    assert weak_components([], []) == 0
    edges = [("a", "b"), ("b", "a"), ("a", "c"), ("d", "d"), ("d", "missing")]
    assert weak_components(iter("abcde"), iter(edges)) == 3
    assert weak_components(iter("abcde"), reversed(edges)) == 3


def test_svg_distinguishes_parallel_loop_kinds_without_clipping() -> None:
    names = {"hub": "api.hub", "top": "api.top", "bottom": "api.bottom"}
    loops = tuple(("top", kind.value, "top") for kind in EdgeKind)
    # Put the vertex with the nested loops at the top of the outer ring.
    edges = (("hub", "calls", "hub"),) * (len(loops) + 1) + loops
    summary = summarize_graph(_bundle(names, edges))
    assert summary["preview"]["nodes"][1]["symbol"] == "api.top"
    html = explorer(summary)
    routes = re.findall(r'<path class="edge" d="([^"]+)"', html)
    assert len(set(routes)) == len(routes) == len(loops) + 1
    for route in routes:
        for x, y in re.findall(r"(-?[\d.]+),(-?[\d.]+)", route):
            assert 0 <= float(x) <= 480 and 0 <= float(y) <= 464
