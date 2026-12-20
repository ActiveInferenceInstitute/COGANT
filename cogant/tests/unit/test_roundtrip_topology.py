"""Exact graph witnesses for repository roundtrips."""

from __future__ import annotations

import sys
from collections.abc import Iterable
from itertools import permutations

import pytest

from cogant.reverse.topology import typed_topology_preserved
from cogant.schemas.core import Edge, EdgeKind, Node, NodeKind
from cogant.schemas.graph import GraphMetadata, ProgramGraph


def _graph(
    kinds: Iterable[NodeKind],
    links: Iterable[tuple[int, int, EdgeKind]],
    prefix: str = "a",
) -> ProgramGraph:
    graph = ProgramGraph(GraphMetadata(repo_uri=prefix))
    for i, kind in enumerate(kinds):
        name = f"item{i}"
        graph.add_node(Node(f"{prefix}{i}", kind, name, name, path="module.py"))
    for i, (src, dst, kind) in enumerate(links):
        graph.add_edge(Edge(f"e{i}", f"{prefix}{src}", f"{prefix}{dst}", kind))
    return graph


def test_path_distinguishes_like_named_definitions_across_repositories() -> None:
    kinds = (NodeKind.MODULE, NodeKind.FUNCTION, NodeKind.FUNCTION)
    links = [(0, 1, EdgeKind.CONTAINS), (1, 2, EdgeKind.CALLS)]
    first = _graph(kinds, links)
    second = _graph(kinds, reversed(links), prefix="b")
    for graph in (first, second):
        for i, node in enumerate(graph.nodes.values()):
            node.name = node.qualified_name = "shared"
            node.path = f"{i}.py"
    assert typed_topology_preserved(first, second)
    # Sending the call back to the same identifier changes topology even if
    # both endpoints have the same qualified name and kind.
    second.edges["e0"].target_id = "b1"
    assert not typed_topology_preserved(first, second)


def test_renaming_reordering_and_parallel_self_loops_preserve_typed_graph() -> None:
    first = _graph(
        [NodeKind.CLASS, NodeKind.METHOD, NodeKind.FUNCTION],
        [(0, 1, EdgeKind.CONTAINS), (1, 1, EdgeKind.CALLS), (1, 1, EdgeKind.CALLS)],
    )
    second = _graph(
        [NodeKind.FUNCTION, NodeKind.METHOD, NodeKind.CLASS],
        [(1, 1, EdgeKind.CALLS), (2, 1, EdgeKind.CONTAINS), (1, 1, EdgeKind.CALLS)],
        prefix="other",
    )
    for node in second.nodes.values():
        node.name = node.qualified_name = "renamed"
        node.path = None
    assert typed_topology_preserved(first, second)
    second.nodes["other0"].kind = NodeKind.METHOD
    assert not typed_topology_preserved(first, second)


def test_equal_counts_kinds_and_degrees_do_not_prove_connectivity() -> None:
    kinds = [NodeKind.FUNCTION] * 6
    cycle = _graph(kinds, ((i, (i + 1) % 6, EdgeKind.CALLS) for i in range(6)))
    triangles = _graph(kinds, ((i, 3 * (i // 3) + (i + 1) % 3, EdgeKind.CALLS) for i in range(6)))
    assert not typed_topology_preserved(cycle, triangles)


def test_edge_direction_and_per_pair_kind_multiplicity_are_significant() -> None:
    kinds = (NodeKind.CLASS, NodeKind.METHOD)
    reads, writes = EdgeKind.READS, EdgeKind.WRITES
    links = [(0, 1, reads), (0, 1, reads), (0, 1, writes), (1, 0, reads), (1, 0, writes)]
    first = _graph(kinds, links)
    reversed_edge = _graph(kinds, [(1, 0, reads), *links[1:]])
    swapped = _graph(kinds, [(0, 1, writes), *links[1:-1], (1, 0, reads)])
    assert not typed_topology_preserved(first, reversed_edge)
    assert not typed_topology_preserved(first, swapped)


def test_edgeless_graph_requires_nonempty_matching_node_kinds() -> None:
    first = _graph([NodeKind.FUNCTION, NodeKind.CLASS], [])
    assert typed_topology_preserved(first, _graph([NodeKind.CLASS, NodeKind.FUNCTION], []))
    assert not typed_topology_preserved(first, _graph([NodeKind.CLASS] * 2, []))
    assert not typed_topology_preserved(first, _graph([NodeKind.FUNCTION], []))
    assert not typed_topology_preserved(_graph([], []), _graph([], []))
    assert not typed_topology_preserved(None, first)
    assert not typed_topology_preserved(first, None)


def test_three_vertex_digraphs_against_exhaustive_permutations() -> None:
    """Cross-check all loop-free three-vertex pairs without a graph library."""
    pairs = list(permutations(range(3), 2))
    graphs = []
    for mask in range(1 << len(pairs)):
        edges = [(u, v) for i, (u, v) in enumerate(pairs) if mask & (1 << i)]
        graph = _graph([NodeKind.FUNCTION] * 3, ((u, v, EdgeKind.CALLS) for u, v in edges))
        canonical = min(
            sorted((order[u], order[v]) for u, v in edges) for order in permutations(range(3))
        )
        graphs.append((graph, canonical))
    for first, a in graphs:
        for second, b in graphs:
            assert typed_topology_preserved(first, second) == (a == b)


@pytest.mark.parametrize(
    ("field", "value"),
    [("target_id", "absent"), ("source_id", None), ("id", "wrong"), ("kind", "bogus")],
)
def test_matching_malformed_edges_are_never_evidence(field: str, value: str | None) -> None:
    graph = _graph([NodeKind.CLASS], [(0, 0, EdgeKind.INHERITS)])
    setattr(graph.edges["e0"], field, value)
    assert not typed_topology_preserved(graph, graph)


def test_unaligned_node_id_is_rejected_before_matching() -> None:
    graph = _graph([NodeKind.CLASS], [])
    graph.nodes["a0"].id = "different"
    assert not typed_topology_preserved(graph, graph)


def test_renamed_long_chain_does_not_change_recursion_limit() -> None:
    limit = sys.getrecursionlimit()
    n = 600
    kinds = [NodeKind.FUNCTION] * n
    first = _graph(kinds, ((i, i + 1, EdgeKind.CALLS) for i in range(n - 1)))
    second = _graph(kinds, ((i + 1, i, EdgeKind.CALLS) for i in range(n - 1)), "b")
    assert typed_topology_preserved(first, second)
    assert sys.getrecursionlimit() == limit


def test_projection_binds_the_witness_to_named_declarations() -> None:
    kinds = [NodeKind.FUNCTION] * 3
    first = _graph(kinds, [(0, 1, EdgeKind.CALLS)])
    same = _graph(kinds, [(0, 1, EdgeKind.CALLS)], prefix="other")
    redirected = _graph(kinds, [(0, 2, EdgeKind.CALLS)])
    # These graphs are abstractly isomorphic by swapping item1 and item2.
    # A projection expressly reconstructs names, so it must also match the callee.
    assert typed_topology_preserved(first, redirected)
    assert typed_topology_preserved(first, same, require_names=True)
    assert not typed_topology_preserved(first, redirected, require_names=True)
    isolated = _graph(kinds, [])
    moved = _graph(kinds, [])
    moved.nodes["a2"].path = "other.py"
    assert not typed_topology_preserved(isolated, moved, require_names=True)
