"""Verify a typed, directed graph bijection between two forward extractions."""

from __future__ import annotations

from collections import Counter
from typing import Any

from cogant.schemas.core import Edge, EdgeKind, Node, NodeKind
from cogant.schemas.graph import ProgramGraph


def _well_formed(graph: ProgramGraph) -> bool:
    """Reject missing evidence before a graph library can create implicit nodes."""
    if not isinstance(graph, ProgramGraph) or not isinstance(graph.nodes, dict) or not graph.nodes:
        return False
    if not isinstance(graph.edges, dict):
        return False
    for key, node in graph.nodes.items():
        if not (
            isinstance(key, str)
            and key
            and isinstance(node, Node)
            and node.id == key
            and isinstance(node.kind, NodeKind)
            and isinstance(node.name, str)
            and isinstance(node.qualified_name, str)
            and isinstance(node.path, str | None)
        ):
            return False
    return all(
        isinstance(key, str)
        and key
        and isinstance(edge, Edge)
        and edge.id == key
        and isinstance(edge.kind, EdgeKind)
        and isinstance(edge.source_id, str)
        and edge.source_id in graph.nodes
        and isinstance(edge.target_id, str)
        and edge.target_id in graph.nodes
        for key, edge in graph.edges.items()
    )


def _named_nodes(graph: ProgramGraph) -> dict[tuple[NodeKind, str | None, str, str], str]:
    return {
        (node.kind, node.path, node.qualified_name, node.name): key
        for key, node in graph.nodes.items()
    }


def _is_witness(left: ProgramGraph, right: ProgramGraph, mapping: dict[str, str]) -> bool:
    """Check a proposed correspondence directly on the two original graphs."""
    if mapping.keys() != left.nodes.keys() or set(mapping.values()) != right.nodes.keys():
        return False
    if any(left.nodes[u].kind != right.nodes[v].kind for u, v in mapping.items()):
        return False
    return Counter(
        (mapping[e.source_id], mapping[e.target_id], e.kind) for e in left.edges.values()
    ) == Counter((e.source_id, e.target_id, e.kind) for e in right.edges.values())


def _incidence_graph(graph: ProgramGraph) -> Any:
    """Encode each edge as a distinct, typed vertex for node-labelled VF2++."""
    import networkx as nx

    result = nx.DiGraph()
    result.add_nodes_from(graph.nodes)
    # Integer edge vertices cannot collide with the validated string node IDs.
    # u -> edge -> v preserves direction, self-loops and parallel occurrences.
    for index, edge in enumerate(graph.edges.values()):
        result.add_node(index, label=("edge", edge.kind))
        result.add_edge(edge.source_id, index)
        result.add_edge(index, edge.target_id)
    # Degree labels give VF2++ rare anchors (for example, chain endpoints)
    # without assigning any fixed semantic meaning to a node's original ID.
    for node in graph.nodes.values():
        result.nodes[node.id]["label"] = (
            "node",
            node.kind,
            result.in_degree(node.id),
            result.out_degree(node.id),
        )
    return result


def typed_topology_preserved(
    original: ProgramGraph | None, regenerated: ProgramGraph | None, *, require_names: bool = False
) -> bool:
    """Require a node-kind bijection preserving the full directed edge multiset.

    Projection mode requires the same relative paths and qualified names for
    the edge witness and the role check. General graph comparison permits
    renaming. Both modes allow IDs, line numbers and evidence metadata to vary.
    A second, independent extraction must supply both nodes and their links.
    """
    if original is None or regenerated is None:
        return False
    if not _well_formed(original) or not _well_formed(regenerated):
        return False
    if Counter(n.kind for n in original.nodes.values()) != Counter(
        n.kind for n in regenerated.nodes.values()
    ):
        return False
    if Counter(e.kind for e in original.edges.values()) != Counter(
        e.kind for e in regenerated.edges.values()
    ):
        return False
    if not original.edges and not require_names:
        return True  # Without names, isolated vertices need only the node-kind counts.

    left = _named_nodes(original)
    right = _named_nodes(regenerated)
    if len(left) == len(original.nodes) and left.keys() == right.keys():
        if _is_witness(original, regenerated, {node: right[key] for key, node in left.items()}):
            return True

    if require_names:
        return False

    # The iterative VF2++ search allows arbitrary renaming without adjusting
    # the process-wide Python recursion limit. Recheck its witness on raw edges.
    import networkx as nx

    match = nx.vf2pp_isomorphism(
        _incidence_graph(original), _incidence_graph(regenerated), node_label="label"
    )
    if match is None:
        return False
    mapping = {key: match[key] for key in original.nodes if key in match}
    return _is_witness(original, regenerated, mapping)


def roles_aligned(
    left: ProgramGraph,
    mappings: dict[str, Any],
    right: ProgramGraph | None,
    regenerated: dict[str, Any],
) -> bool:
    """Check which named declarations carry each role, independently of IDs."""

    def subjects(
        graph: ProgramGraph, rows: dict[str, Any]
    ) -> Counter[tuple[str, tuple[tuple[str, str, str], ...]]]:
        result: Counter[tuple[str, tuple[tuple[str, str, str], ...]]] = Counter()
        for row in rows.values():
            members = tuple(
                (
                    graph.nodes[i].path or "",
                    graph.nodes[i].qualified_name,
                    graph.nodes[i].kind.value,
                )
                for i in row.graph_fragment_node_ids
            )
            if not members:
                raise ValueError("Unanchored role")
            # The first node is the subject. Supporting nodes can be traversed
            # in a different order after relocation.
            result[(row.kind.value, (members[0], *sorted(members[1:])))] += 1
        return result

    if right is None or not mappings or not regenerated:
        return False
    try:
        return subjects(left, mappings) == subjects(right, regenerated)
    except (AttributeError, KeyError, TypeError, ValueError):
        return False
