"""Inspect serialized program graphs without opening any paths from the bundle."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from heapq import nsmallest
from typing import Any

from cogant.schemas.core import EdgeKind, NodeKind
from cogant.schemas.semantic import ConfidenceTier, MappingKind

_NODE_KINDS = frozenset(k.value for k in NodeKind)
_EDGE_KINDS = frozenset(k.value for k in EdgeKind)
_ROLES = frozenset(k.value for k in MappingKind)
_TIERS = frozenset(k.value for k in ConfidenceTier)
_SYMBOL = re.compile(r"[a-zA-Z_$][a-zA-Z0-9_$]*(?:(?:\.|::?)[a-zA-Z_$][a-zA-Z0-9_$]*)*")
_CHANGE_LIMIT = 40


def _label(value: object, vocabulary: frozenset[str]) -> str:
    return value if isinstance(value, str) and value in vocabulary else "unknown"


def _rows(value: object) -> dict[str, dict[str, Any]] | None:
    """Native bundle tables are keyed by ID. Never silently drop invalid records."""
    if not isinstance(value, dict):
        return None
    for key, row in value.items():
        if not isinstance(key, str) or not key or not isinstance(row, dict):
            return None
        if row.get("id", key) != key:
            return None
    return value


def _relative_path(value: object, prefix: str) -> str | None:
    """Return a lexical matching key only. Never display a file path."""
    if value is None or value == "":
        return ""
    if not isinstance(value, str):
        return None
    path = value.replace("\\", "/").removeprefix(prefix)
    if path.startswith("/") or ":" in path or ".." in path.split("/"):
        return None
    return path.removeprefix("./")


@dataclass(frozen=True)
class _Node:
    kind: str
    symbol: str
    path: str | None

    @property
    def matchable(self) -> bool:
        return self.kind != "unknown" and self.symbol != "(unnamed)" and self.path is not None


@dataclass
class _Graph:
    nodes: dict[str, _Node] = field(default_factory=dict)
    edges: Counter[tuple[str, str, str]] = field(default_factory=Counter)
    edge_kinds: Counter[str] = field(default_factory=Counter)
    incoming: Counter[str] = field(default_factory=Counter)
    outgoing: Counter[str] = field(default_factory=Counter)
    roles: Counter[str] = field(default_factory=Counter)
    tiers: Counter[str] = field(default_factory=Counter)
    assignments: dict[str, set[str]] = field(default_factory=dict)
    mappings_available: bool = False
    dangling_edges: int = 0
    dangling_mappings: int = 0

    def degree(self, node: str) -> int:
        return self.incoming[node] + self.outgoing[node]

    def role_text(self, node: str) -> str:
        return ", ".join(sorted(self.assignments.get(node, ()))) or "unmapped"


def _read_graph(bundle: dict[str, Any]) -> _Graph:
    graph = _Graph()
    if not isinstance(bundle, dict):
        return graph
    artifacts = bundle.get("artifacts", {})
    stages = bundle.get("stage_results", {})
    outcomes = bundle.get("stage_outcomes", {})
    if not isinstance(artifacts, dict) or not isinstance(outcomes, dict):
        return graph
    raw = artifacts.get("_program_graph", stages.get("graph") if isinstance(stages, dict) else None)
    if not isinstance(raw, dict) or outcomes.get("graph", "success") != "success":
        return graph
    nodes, edges = _rows(raw.get("nodes")), _rows(raw.get("edges"))
    if not nodes or edges is None:
        return graph
    root = bundle.get("target")
    prefix = root.replace("\\", "/").rstrip("/") + "/" if isinstance(root, str) and root else ""
    for key, row in nodes.items():
        name = row.get("qualified_name")
        if not isinstance(name, str) or len(name) > 160 or not _SYMBOL.fullmatch(name):
            name = "(unnamed)"
        graph.nodes[key] = _Node(
            _label(row.get("kind"), _NODE_KINDS),
            name,
            _relative_path(row.get("path"), prefix),
        )

    valid_edges: set[str] = set()
    for key, row in edges.items():
        kind = _label(row.get("kind"), _EDGE_KINDS)
        graph.edge_kinds[kind] += 1
        source, target = row.get("source_id"), row.get("target_id")
        if not (
            isinstance(source, str)
            and isinstance(target, str)
            and source in nodes
            and target in nodes
        ):
            graph.dangling_edges += 1
            continue
        valid_edges.add(key)
        graph.edges[source, kind, target] += 1
        graph.outgoing[source] += 1
        graph.incoming[target] += 1

    mappings = _rows(artifacts.get("_semantic_mappings"))
    if mappings is None or outcomes.get("translate", "success") != "success":
        return graph
    graph.mappings_available = True
    for row in mappings.values():
        kind = _label(row.get("kind"), _ROLES)
        graph.roles[kind] += 1
        graph.tiers[_label(row.get("confidence_tier"), _TIERS)] += 1
        node_refs = row.get("graph_fragment_node_ids", [])
        edge_refs = row.get("graph_fragment_edge_ids", [])
        if not isinstance(node_refs, list) or not isinstance(edge_refs, list):
            graph.dangling_mappings += 1
            continue
        dangling = not node_refs and not edge_refs
        for ref in node_refs:
            if isinstance(ref, str) and ref in nodes:
                graph.assignments.setdefault(ref, set()).add(kind)
            else:
                dangling = True
        if dangling or any(not isinstance(ref, str) or ref not in valid_edges for ref in edge_refs):
            graph.dangling_mappings += 1
    return graph


def _components(graph: _Graph) -> int:
    """Count weak components, including isolated vertices, without recursive traversal."""
    neighbors: dict[str, set[str]] = {node: set() for node in graph.nodes}
    for source, _, target in graph.edges:
        neighbors[source].add(target)
        neighbors[target].add(source)
    remaining = set(graph.nodes)
    count = 0
    while remaining:
        count += 1
        stack = [remaining.pop()]
        while stack:
            for adjacent in neighbors[stack.pop()]:
                if adjacent in remaining:
                    remaining.remove(adjacent)
                    stack.append(adjacent)
    return count


def _preview(graph: _Graph) -> dict[str, Any]:
    """Sample by full-graph degree, then show grouped edges within the sample."""
    ranked = nsmallest(
        18,
        graph.nodes,
        key=lambda key: (
            -graph.degree(key),
            graph.nodes[key].symbol,
            graph.nodes[key].kind,
            -graph.incoming[key],
            graph.role_text(key),
            graph.nodes[key].path or "",
            key,
        ),
    )
    # Index by identity, never by the display name: distinct symbols can share a label.
    indexes = {key: index for index, key in enumerate(ranked)}
    groups = (
        (indexes[source], indexes[target], kind, count)
        for (source, kind, target), count in graph.edges.items()
        if source in indexes and target in indexes
    )
    # Prefer larger multiplicities, then loops, with stable endpoint and kind ties.
    edges = nsmallest(60, groups, key=lambda row: (-row[3], row[0] != row[1], row[:3]))
    return {
        "nodes": [
            {
                "symbol": graph.nodes[key].symbol,
                "kind": graph.nodes[key].kind,
                "roles": sorted(graph.assignments.get(key, ())),
                "incoming": graph.incoming[key],
                "outgoing": graph.outgoing[key],
            }
            for key in ranked
        ],
        "edges": [
            {"source": source, "target": target, "kind": kind, "count": count}
            for source, target, kind, count in edges
        ],
    }


def summarize_graph(bundle: dict[str, Any]) -> dict[str, Any]:
    """Count graph records and explicit mapping references in a raw bundle.

    Missing translation evidence has no coverage denominator. Edge totals include
    broken records, while connectivity and degrees use only resolved endpoints.
    A mapping with multiple broken references counts as one dangling mapping.
    """
    graph = _read_graph(bundle)
    kinds = Counter(node.kind for node in graph.nodes.values())
    ranked = nsmallest(
        5,
        (key for key in graph.nodes if graph.degree(key)),
        key=lambda key: (
            -graph.degree(key),
            graph.nodes[key].symbol,
            graph.nodes[key].kind,
            -graph.incoming[key],
        ),
    )
    return {
        "available": bool(graph.nodes),
        "nodes": len(graph.nodes),
        "edges": graph.edge_kinds.total(),
        "mappings": graph.roles.total(),
        "node_kinds": dict(sorted(kinds.items())),
        "edge_kinds": dict(sorted(graph.edge_kinds.items())),
        "roles": dict(sorted(graph.roles.items())),
        "confidence_tiers": dict(sorted(graph.tiers.items())),
        "mappings_available": graph.mappings_available,
        "mapped_nodes": len(graph.assignments),
        "unmapped_nodes": len(graph.nodes) - len(graph.assignments)
        if graph.mappings_available
        else 0,
        "multi_role_nodes": sum(len(roles) > 1 for roles in graph.assignments.values()),
        "components": _components(graph),
        "isolated_nodes": sum(graph.degree(key) == 0 for key in graph.nodes),
        "dangling_edges": graph.dangling_edges,
        "dangling_mappings": graph.dangling_mappings,
        "preview": _preview(graph),
        "most_connected": [
            {
                "symbol": graph.nodes[key].symbol,
                "kind": graph.nodes[key].kind,
                "incoming": graph.incoming[key],
                "outgoing": graph.outgoing[key],
            }
            for key in ranked
        ],
    }


def _pairs(old: _Graph, new: _Graph) -> dict[str, str]:
    """Map old IDs to new IDs. Duplicate symbol identities require an exact ID."""
    old_counts = Counter(old.nodes.values())
    new_counts = Counter(new.nodes.values())
    unique = {node: key for key, node in new.nodes.items() if new_counts[node] == 1}
    pairs: dict[str, str] = {}
    for key, node in old.nodes.items():
        if node == new.nodes.get(key):
            pairs[key] = key
        elif node.matchable and old_counts[node] == 1 and node in unique:
            pairs[key] = unique[node]
    return pairs


def _relationships(graph: _Graph, index: dict[str, int]) -> Counter[tuple[int, str, int]]:
    return Counter(
        {
            (index[source], kind, index[target]): count
            for (source, kind, target), count in graph.edges.items()
        }
    )


def compare_graphs(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Compare role sets on shared symbols and multiplicities of directed relationships.

    Node identity is kind, relative file and qualified name. Unresolved references
    are excluded from edge deltas. Absent or broken mapping evidence on either
    side suppresses role comparisons. The detail cap never affects totals.
    """
    old, new = _read_graph(before), _read_graph(after)
    available = bool(old.nodes and new.nodes)
    roles_available = available and all(
        g.mappings_available and not g.dangling_mappings and "unknown" not in g.roles
        for g in (old, new)
    )
    result: dict[str, Any] = {
        "available": available,
        "edges_complete": available
        and all(not g.dangling_edges and "unknown" not in g.edge_kinds for g in (old, new)),
        "roles_available": roles_available,
        "added_nodes": 0,
        "removed_nodes": 0,
        "added_edges": 0,
        "removed_edges": 0,
        "role_changes": 0,
        "changes": [],
        "truncated": False,
    }
    if not available:
        return result

    rows: list[tuple[int, int, str, str, str, str]] = []
    pairs = _pairs(old, new)
    removed = old.nodes.keys() - pairs.keys()
    added = new.nodes.keys() - set(pairs.values())
    result["removed_nodes"], result["added_nodes"] = len(removed), len(added)
    if roles_available:
        for left, right in pairs.items():
            if old.assignments.get(left) != new.assignments.get(right):
                impact = max(old.degree(left), new.degree(right))
                rows.append(
                    (
                        0,
                        -impact,
                        old.nodes[left].symbol,
                        "role_changed",
                        old.role_text(left),
                        new.role_text(right),
                    )
                )
        result["role_changes"] = len(rows)
    for key in removed:
        node = old.nodes[key]
        rows.append((1, -old.degree(key), node.symbol, "node_removed", node.kind, ""))
    for key in added:
        node = new.nodes[key]
        rows.append((1, -new.degree(key), node.symbol, "node_added", "", node.kind))

    # Separate integer namespaces prevent a reused ID from joining unrelated symbols.
    left_index = {key: i for i, key in enumerate(old.nodes)}
    right_index = {right: left_index[left] for left, right in pairs.items()}
    right_index.update({key: i for i, key in enumerate(added, len(left_index))})
    symbols = {i: old.nodes[key].symbol for key, i in left_index.items()}
    symbols.update({right_index[key]: new.nodes[key].symbol for key in added})
    left_edges = _relationships(old, left_index)
    right_edges = _relationships(new, right_index)
    for edge in left_edges.keys() | right_edges.keys():
        delta = right_edges[edge] - left_edges[edge]
        if not delta:
            continue
        source, kind, target = edge
        result["added_edges" if delta > 0 else "removed_edges"] += abs(delta)
        rows.append(
            (
                2,
                -abs(delta),
                f"{symbols[source]} → {symbols[target]}",
                "edge_added" if delta > 0 else "edge_removed",
                f"{kind} × {left_edges[edge]}",
                f"{kind} × {right_edges[edge]}",
            )
        )
    result["changes"] = [
        {"kind": kind, "symbol": symbol, "before": left, "after": right}
        for _, _, symbol, kind, left, right in nsmallest(_CHANGE_LIMIT, rows)
    ]
    result["truncated"] = len(rows) > _CHANGE_LIMIT
    return result
