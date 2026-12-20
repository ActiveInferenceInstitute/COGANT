"""Inspect serialized program graphs without opening any paths from the bundle."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Iterator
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
type _RankedChange = tuple[int, int, str, str, str, str]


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
    path = value.replace("\\", "/")
    # The graph producer already stores repo-relative paths. For target "pkg",
    # "pkg/api.py" denotes a nested file, distinct from the root "api.py".
    if path.startswith("/") or re.match(r"^[A-Za-z]:/", path):
        path = path.removeprefix(prefix)
    return path.removeprefix("./")


@dataclass(frozen=True, slots=True)
class _Node:
    kind: str
    # Paths and unabridged names are private comparison keys. Only the
    # bounded, display-safe symbol may appear in previews and change rows.
    qualified_name: str | None = field(repr=False)
    path: str | None = field(repr=False)
    symbol: str = field(compare=False)

    @property
    def matchable(self) -> bool:
        return (
            self.kind != "unknown"
            and bool(self.qualified_name)
            and self.path is not None
            and not self.path.startswith("/")
            and ":" not in self.path
            and ".." not in self.path.split("/")
        )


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
        symbol = (
            name
            if isinstance(name, str) and len(name) <= 160 and _SYMBOL.fullmatch(name)
            else "(unnamed)"
        )
        graph.nodes[key] = _Node(
            _label(row.get("kind"), _NODE_KINDS),
            name if isinstance(name, str) else None,
            _relative_path(row.get("path"), prefix),
            symbol,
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


def weak_components(nodes: Iterable[str], edges: Iterable[tuple[str, str]]) -> int:
    """Count weak components and isolates with O(nodes) auxiliary storage."""
    parent = {node: node for node in nodes}
    size = dict.fromkeys(parent, 1)
    count = len(parent)

    def root(key: str) -> str:
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    for source, target in edges:
        if source not in parent or target not in parent:
            continue
        left, right = root(source), root(target)
        if left == right:
            continue
        if size[left] < size[right]:
            left, right = right, left
        parent[right] = left
        size[left] += size[right]
        count -= 1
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
        "components": weak_components(graph.nodes, ((s, t) for s, _, t in graph.edges)),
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


def _changes(old: _Graph, new: _Graph, result: dict[str, Any]) -> Iterator[_RankedChange]:
    """Accumulate full totals as the ranking heap consumes the detail stream."""
    pairs = _pairs(old, new)
    reverse = {right: left for left, right in pairs.items()}
    result["removed_nodes"] = len(old.nodes) - len(pairs)
    result["added_nodes"] = len(new.nodes) - len(pairs)
    if result["roles_available"]:
        for left, right in pairs.items():
            if old.assignments.get(left) != new.assignments.get(right):
                result["role_changes"] += 1
                impact = max(old.degree(left), new.degree(right))
                yield (
                    0,
                    -impact,
                    old.nodes[left].symbol,
                    "role_changed",
                    old.role_text(left),
                    new.role_text(right),
                )

    # Visit each side once. Match edges only through paired endpoints, so
    # reused IDs cannot join unrelated symbols. Emit only excess multiplicity
    # on this side, without building a second pair of graph-sized edge tables.
    for graph, other, paired, adding in ((old, new, pairs, False), (new, old, reverse, True)):
        for key, node in graph.nodes.items():
            if key in paired:
                continue
            yield (
                1,
                -graph.degree(key),
                node.symbol,
                "node_added" if adding else "node_removed",
                "" if adding else node.kind,
                node.kind if adding else "",
            )
        for (source, kind, target), count in graph.edges.items():
            matched = 0
            if source in paired and target in paired:
                matched = other.edges[paired[source], kind, paired[target]]
            if count <= matched:
                continue
            excess = count - matched
            result["added_edges" if adding else "removed_edges"] += excess
            before, after = (matched, count) if adding else (count, matched)
            yield (
                2,
                -excess,
                f"{graph.nodes[source].symbol} → {graph.nodes[target].symbol}",
                "edge_added" if adding else "edge_removed",
                f"{kind} × {before}",
                f"{kind} × {after}",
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

    rows = nsmallest(_CHANGE_LIMIT + 1, _changes(old, new, result))
    result["changes"] = [
        {"kind": kind, "symbol": symbol, "before": left, "after": right}
        for _, _, symbol, kind, left, right in rows[:_CHANGE_LIMIT]
    ]
    result["truncated"] = len(rows) > _CHANGE_LIMIT
    return result
