"""Recover an unambiguous declaration plan from pre-existing COGANT Markdown.

The ordinary tables lack scoped IDs. Admit one module, distinct bare names
and complete inventories. Never resolve overloads or infer truncated rows.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

_COUNT = re.compile(r"\| (\w+) \| ([0-9]{1,6}) \|")
_TOTAL = re.compile(r"\| \*\*Total\*\* \| \*\*([0-9]{1,6})\*\* \|")
_LINK = re.compile(r"\| (\w+) → (\w+) \| [^|]+ \| [^|]+ \|")


def _section(text: str, heading: str, end: str) -> str:
    if text.count(heading + "\n") != 1:
        return ""
    return text.partition(heading + "\n")[2].split(end, 1)[0]


def _inventory(text: str) -> dict[str, int]:
    pairs = _COUNT.findall(text)
    totals = _TOTAL.findall(text)
    counts = {key: int(n) for key, n in pairs}
    if len(pairs) != len(counts) or totals != [str(sum(counts.values()))]:
        return {}
    return counts


def table_plan(markdown: str) -> dict[str, Any] | None:
    """Decode the old single-module tables or report insufficient information."""
    coverage = _section(markdown, "## Source Coverage", "\n## ")
    kinds = _inventory(_section(coverage, "### Nodes by Kind", "\n### "))
    counts = _inventory(_section(coverage, "### Edges by Kind", "\n### "))
    if (
        kinds.get("module") != 1
        or kinds.keys() - {"module", "class", "method", "function"}
        or "contains" not in counts
        or counts.keys() - {"contains", "calls", "reads", "writes", "depends_on", "inherits"}
    ):
        return None
    section = _section(markdown, "## Program Graph Connections", "\n## ")
    links: list[tuple[str, str, str]] = []
    kind = ""
    for line in section.splitlines():
        if line.startswith("### "):
            kind = line[4:].strip().lower()
            if kind == "process flow connections":
                break
        elif line == "| Source → Target | Weight | Evidence |":
            continue
        elif match := _LINK.fullmatch(line):
            links.append((match[1], kind, match[2]))
    if Counter(k for _, k, _ in links) != counts:
        return None
    owners = {child: owner for owner, k, child in links if k == "contains"}
    roots = set(owners.values()) - owners.keys()
    if len(owners) != counts["contains"] or len(roots) != 1:
        return None
    module = roots.pop()
    classes = set(owners.values()) - {module}
    # An empty class and a free function look identical here. Require the
    # class inventory to be accounted for by actual method owners.
    if any(owners[c] != module for c in classes) or len(classes) != kinds.get("class", 0):
        return None
    names = {module: "module"}
    for name, owner in owners.items():
        if owner in classes:
            names[name] = "method"
        else:
            names[name] = "class" if name in classes else "function"
    if Counter(names.values()) != kinds:
        return None
    indices = {name: i for i, name in enumerate(names)}
    if any(a not in indices or b not in indices for a, _, b in links):
        return None
    return {
        "declarations": [[k, n, module + ".py", False] for n, k in names.items()],
        "relations": [[indices[a], k, indices[b]] for a, k, b in links],
    }
