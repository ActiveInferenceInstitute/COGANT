"""A bounded SVG view with a keyboard-accessible node index."""

from __future__ import annotations

import math
from html import escape
from typing import Any

type Point = tuple[float, float]
type Record = dict[str, Any]


def _point(x: float, y: float) -> str:
    return f"{x:.2f},{y:.2f}"


def _route(start: Point, end: Point, repeat: int) -> str:
    x, y = start
    # Distinct kinds can link the same pair or loop back to one vertex.
    # Fan them out with a bounded radius, even at the top of the outer ring.
    spread = repeat / (repeat + 2)
    if start == end:
        width, height = 28 + 26 * spread, 36 + 24 * spread
        return (
            f"M{_point(x - 10, y - 12)} C{_point(x - width, y - height)} "
            f"{_point(x + width, y - height)} {_point(x + 11, y - 14)}"
        )
    u, v = end
    length = math.hypot(u - x, v - y)
    dx, dy = (u - x) / length, (v - y) / length
    # Curve reciprocal relationships in opposite directions. Clip to node rims.
    offset = 14 + 44 * spread
    control = ((x + u) / 2 - dy * offset, (y + v) / 2 + dx * offset)

    def rim(a: float, b: float, r: int) -> str:
        theta = math.atan2(control[1] - b, control[0] - a)
        return _point(a + r * math.cos(theta), b + r * math.sin(theta))

    return f"M{rim(x, y, 16)} Q{_point(*control)} {rim(u, v, 19)}"


def _positions(n: int) -> list[Point]:
    if n == 1:
        return [(240.0, 238.0)]
    if n == 2:
        return [(136.0, 238.0), (344.0, 238.0)]
    # Keep the hub central. Number the surrounding nodes clockwise.
    return [(240.0, 238.0)] + [
        (240 + 177 * math.sin(t), 238 - 177 * math.cos(t))
        for t in (2 * math.pi * i / (n - 1) for i in range(n - 1))
    ]


def explorer(graph: Record) -> str:
    """Show counts for the whole graph and interactions for the sample only."""
    nodes = graph["preview"]["nodes"]
    edges = graph["preview"]["edges"]
    if not nodes:
        return '<p class="note">No graph preview is available.</p>'
    positions = _positions(len(nodes))
    lines = []
    vertices = []
    buttons = []
    repeats: dict[tuple[int, int], int] = {}
    for edge in edges:
        left, right = int(edge["source"]), int(edge["target"])
        repeat = repeats.get((left, right), 0)
        repeats[left, right] = repeat + 1
        path = _route(positions[left], positions[right], repeat)
        label = escape(f"{left + 1} → {right + 1} {edge['kind']} × {edge['count']}")
        lines.append(
            f'<path class="edge" d="{path}" marker-end="url(#tip)" data-from="{left}" '
            f'data-to="{right}" data-label="{label}"><title>{label}</title></path>'
        )
    for i, node in enumerate(nodes):
        x, y = positions[i]
        name = escape(node["symbol"])
        role = ", ".join(node["roles"]) or (
            "unmapped" if graph["mappings_available"] else "roles unavailable"
        )
        extra = escape(
            f"{node['kind']} · {role.replace('_', ' ')} · {node['incoming']} in / {node['outgoing']} out"
        )
        cls = "vertex" if node["roles"] else "vertex free"
        vertices.append(
            f'<g data-vertex="{i}" class="{cls}" transform="translate({_point(x, y)})">'
            f'<title>{name} · {extra}</title><circle r="16"/><text y="5">{i + 1}</text></g>'
        )
        buttons.append(
            f'<button type="button" data-pick="{i}" data-label="{name}" aria-pressed="false">'
            f'<span class="num">{i + 1:02}</span><span><code>{name}</code><small>{extra}</small></span></button>'
        )
    included = sum(edge["count"] for edge in edges)
    return f"""
<div class="split explorer">
  <div class="plot">
    <svg viewBox="0 0 480 464" role="img" aria-label="Directed graph. Use the numbered node list to inspect relationships.">
      <defs>
        <marker id="tip" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto"><path d="M0 0L6 3L0 6Z" fill="#83b9c8"/></marker>
        <marker id="tip-hot" markerWidth="5" markerHeight="5" refX="4" refY="2.5" orient="auto"><path d="M0 0L5 2.5L0 5Z" fill="#ffbe70"/></marker>
      </defs>
      {"".join(lines)}{"".join(vertices)}
    </svg>
    <p class="sub">{len(nodes)} of {graph["nodes"]} nodes · {included} of {graph["edges"]} edges · {len(edges)} groups</p>
  </div>
  <div>
    <div class="row"><h3>Node index</h3><button class="js" data-reset type="button">Show all</button></div>
    <p class="note">Ranked by total degree. Select a node to trace its links in the preview.</p>
    <div class="nodes">{"".join(buttons)}</div>
    <div class="info"><output aria-live="polite">Arrows show direction. Mint nodes have assigned roles.</output></div>
  </div>
</div>"""
