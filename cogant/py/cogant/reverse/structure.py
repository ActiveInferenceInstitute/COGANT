"""A bounded, source-free Python declaration plan for the extended GNN format.

The human connections table displays at most 50 rows per edge kind and uses
bare names. The additional fenced record uses local ordinal references, so
homonyms and isolated declarations survive. No input program, expressions,
rule outcomes, matrix targets or verifier results travel with the plan.
"""

from __future__ import annotations

import json
import keyword
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cogant.reverse.tables import table_plan
from cogant.schemas.graph import ProgramGraph

_FENCE = "```cogant-structure-v1"
_MAX_BYTES = 4 * 1024 * 1024
_MAX_NODES = 10_000
_MAX_LINKS = 50_000
_KINDS = {"module", "class", "function", "method", "event"}
_CALLABLE = {"method", "function"}
_DECORATORS = {"dataclass", "property", "classmethod", "staticmethod"}


@dataclass(frozen=True)
class Declaration:
    kind: str
    name: str
    module: str
    asynchronous: bool


@dataclass
class Structure:
    declarations: list[Declaration]
    children: dict[int, list[int]]
    parent: dict[int, int]
    relations: dict[int, dict[str, list[int]]]


def _identifier(value: Any) -> bool:
    return (
        isinstance(value, str)
        and value.isascii()
        and value.isidentifier()
        and not keyword.iskeyword(value)
        and value != "__debug__"
        and len(value) <= 180
    )


def _module_path(value: Any) -> bool:
    if not isinstance(value, str) or not value.endswith(".py") or len(value) > 512:
        return False
    parts = value[:-3].split("/")
    return len(parts) <= 32 and all(_identifier(part) for part in parts)


def _declaration(row: Any) -> Declaration:
    if not isinstance(row, list) or len(row) != 4:
        raise ValueError("Invalid declaration record")
    kind, name, path, asynchronous = row
    if (
        not isinstance(kind, str)
        or kind not in _KINDS
        or not _identifier(name)
        or not _module_path(path)
        or not isinstance(asynchronous, bool)
        or (asynchronous and kind not in _CALLABLE)
        or (kind == "event" and name not in _DECORATORS)
        or (kind == "module" and name != Path(path).stem)
    ):
        raise ValueError("Unsupported Python declaration")
    return Declaration(kind, name, path, asynchronous)


def _decode(data: Any) -> Structure:
    if not isinstance(data, dict) or data.keys() != {"declarations", "relations"}:
        raise ValueError("Invalid structure record")
    rows, links = data["declarations"], data["relations"]
    if (
        not isinstance(rows, list)
        or not 0 < len(rows) <= _MAX_NODES
        or not isinstance(links, list)
        or len(links) > _MAX_LINKS
    ):
        raise ValueError("Invalid structure dimensions")
    nodes = [_declaration(row) for row in rows]
    children: dict[int, list[int]] = defaultdict(list)
    parent: dict[int, int] = {}
    relations: dict[int, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    for link in links:
        if not isinstance(link, list) or len(link) != 3:
            raise ValueError("Invalid relation")
        u, kind, v = link
        if not all(type(i) is int and 0 <= i < len(nodes) for i in (u, v)):
            raise ValueError("Unknown declaration")
        a, b = nodes[u], nodes[v]
        if kind == "contains":
            if (
                v in parent
                or a.module != b.module
                or (a.kind, b.kind)
                not in {("module", "class"), ("module", "function"), ("class", "method")}
            ):
                raise ValueError("Invalid lexical scope")
            children[u].append(v)
            parent[v] = u
        elif kind == "triggers" and a.kind == "event" and b.kind in _CALLABLE | {"class"}:
            relations[v]["decorators"].append(u)
        elif (
            (kind in ("calls", "async_calls") and a.kind in _CALLABLE and b.kind in _CALLABLE)
            or (kind in ("reads", "writes") and a.kind == "method" and b.kind == "class")
            or (kind == "inherits" and a.kind == b.kind == "class")
            or (kind == "depends_on" and a.kind in _CALLABLE | {"class"} and b.kind == "class")
            or (kind == "imports" and a.kind == b.kind == "module")
        ):
            relations[u][kind].append(v)
        else:
            raise ValueError("Unsupported relation")
    paths: set[str] = set()
    for i, node in enumerate(nodes):
        if node.kind == "module":
            if node.module.casefold() in paths:
                raise ValueError("Ambiguous module path")
            paths.add(node.module.casefold())
        elif node.kind != "event" and i not in parent:
            raise ValueError("Unowned declaration")
        if len({nodes[n].name for n in children[i]}) != len(children[i]):
            raise ValueError("Duplicate declaration")
        for target in relations[i]["reads"] + relations[i]["writes"]:
            if target != parent[i]:
                raise ValueError("Unresolved state owner")
        if relations[i]["async_calls"] and not node.asynchronous:
            raise ValueError("Await outside async function")
    if not paths:
        raise ValueError("No Python modules")
    return Structure(nodes, dict(children), parent, dict(relations))


def with_structure(markdown: str, graph: ProgramGraph) -> str:
    """Extend repository roundtrip GNNs when the whole Python plan is representable.

    Unsupported front ends and over-budget graphs keep the runtime-only path.
    No partial connection table is ever used to infer missing endpoints.
    """
    if _FENCE in markdown:
        raise ValueError("Conflicting structural record")
    if len(graph.nodes) > _MAX_NODES or len(graph.edges) > _MAX_LINKS:
        return markdown
    index = {key: i for i, key in enumerate(graph.nodes)}
    if any(n.language != "python" for n in graph.nodes.values()):
        return markdown
    # The original tables suffice when every symbol is unique and their
    # counts close. Restrict to files whose module path they can recover.
    if (
        all(
            _module_path(n.path)
            and n.path
            and "/" not in n.path
            and _identifier(n.name)
            and not n.metadata.get("is_async")
            for n in graph.nodes.values()
        )
        and table_plan(markdown) is not None
    ):
        return markdown
    try:
        data = {
            "declarations": [
                [n.kind.value, n.name, n.path, n.metadata.get("is_async", False)]
                for n in graph.nodes.values()
            ],
            "relations": [
                [index[e.source_id], e.kind.value, index[e.target_id]] for e in graph.edges.values()
            ],
        }
        _decode(data)
    except (KeyError, ValueError):
        return markdown
    line = json.dumps(data, separators=(",", ":"))
    if len(line) > _MAX_BYTES:
        return markdown
    return f"{markdown.rstrip()}\n\n### Python structural plan\n\n{_FENCE}\n{line}\n```\n"


def read_structure(markdown: str) -> Structure | None:
    """Decode only the complete final record of the supported version."""
    if _FENCE not in markdown:
        data = table_plan(markdown)
        if data is None:
            return None
        try:
            return _decode(data)
        except ValueError:
            return None
    if markdown.count(_FENCE) != 1:
        raise ValueError("Multiple structural records")
    _, sep, payload = markdown.partition("\n" + _FENCE + "\n")
    line, end, tail = payload.partition("\n```")
    if not sep or not end or tail.strip() or len(line) > _MAX_BYTES or "\n" in line:
        raise ValueError("Malformed structural record")
    try:
        return _decode(json.loads(line))
    except RecursionError as exc:
        raise ValueError("Excessive structural nesting") from exc
