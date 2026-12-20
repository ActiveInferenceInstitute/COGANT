"""Render a portable inspection report from the public inspect_run schema."""

from __future__ import annotations

import base64
import hashlib
from html import escape
from typing import Any

from cogant.viz._inspection_assets import SCRIPT, STYLE
from cogant.viz._inspection_graph import explorer

type Record = dict[str, Any]


def _hash(value: str) -> str:
    return base64.b64encode(hashlib.sha256(value.encode()).digest()).decode()


def _text(value: object) -> str:
    return "—" if value is None else escape(str(value).replace("_", " "))


def _tag(status: str) -> str:
    tone = (
        "good"
        if status in ("verified", "success", "pass", "same")
        else ("bad" if status in ("invalid", "fail", "failed", "error") else "warn")
    )
    return f'<span class="tag {tone}">{_text(status)}</span>'


def _table(headings: tuple[str, ...], rows: list[str]) -> str:
    if not rows:
        return '<p class="note">No records available.</p>'
    head = "".join(f'<th scope="col">{title}</th>' for title in headings)
    return (
        f'<div class="scroll"><table><thead><tr>{head}</tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


def _tiles(current: Record, previous: Record | None) -> str:
    def measure(run: Record, key: str) -> int | None:
        g = run["graph"]
        if not g["available"] or (
            key in {"mappings", "mapped_nodes"} and not g["mappings_available"]
        ):
            return None
        return int(g[key])

    cards = []
    for key, label in (
        ("nodes", "Nodes"),
        ("edges", "Edges"),
        ("mappings", "Mappings"),
        ("mapped_nodes", "Mapped nodes"),
    ):
        new = measure(current, key)
        before = measure(previous, key) if previous else None
        subtitle = "Candidate"
        if previous:
            change = f" ({new - before:+})" if new is not None and before is not None else ""
            subtitle = f"Baseline {_text(before)}{change}"
        cards.append(
            f'<div class="tile"><p class="eyebrow">{label}</p><p class="big">{_text(new)}</p>'
            f'<p class="sub">{subtitle}</p></div>'
        )
    return '<div class="tiles">' + "".join(cards) + "</div>"


def _changes(delta: Record) -> str:
    tags = "".join(
        f"<span>{_text(k).title()} {_tag(v)}</span>" for k, v in delta["identities"].items()
    )
    parts = [
        '<section id="changes"><p class="eyebrow">Baseline → candidate</p><h2>What changed</h2>',
        f'<div class="box"><div class="tags">{tags}</div>',
        '<p class="note">Output paths and layout can affect the configuration digest.</p>',
    ]
    axes = " · ".join(
        f"{_text(axis)} {value:+d}" if value is not None else f"{_text(axis)} —"
        for axis, value in delta["dimension_changes"].items()
    )
    parts.append(f'<p class="note"><strong>Model counts</strong> · {axes}</p>')
    if not delta["available"]:
        parts.append('<p class="attention">Both runs need a graph for comparison.</p>')
    else:
        role_count = (
            delta["role_changes"] if delta["roles_available"] and delta["shared_nodes"] else None
        )
        parts.append(f"""<p><strong>{delta["shared_nodes"]} shared nodes</strong> ·
            Nodes <b class="plus">+{delta["added_nodes"]}</b> <b class="minus">−{delta["removed_nodes"]}</b> ·
            Edges <b class="plus">+{delta["added_edges"]}</b> <b class="minus">−{delta["removed_edges"]}</b> ·
            Shared nodes with new role sets <b>{_text(role_count)}</b></p>""")
        if not delta["edges_complete"] or not delta["roles_available"]:
            parts.append(
                '<p class="attention">Partial comparison. Check relationship kinds and mapping evidence.</p>'
            )
        if delta["changes"]:
            parts.append("""<div class="change">
            <div class="filters js"><label>Find a symbol or role<input type="search" placeholder="Filter displayed rows"></label>
            <label>Change type<select><option value="all">All changes</option><option value="node">Nodes</option>
            <option value="edge">Edges</option><option value="role">Roles</option></select></label>
            <output aria-live="polite"></output></div>""")
            rows = [
                f"""<tr data-kind="{escape(row["kind"])}"><td>{_text(row["kind"])}</td>
                  <td><code>{escape(row["symbol"])}</code></td>
                  <td data-label="Baseline">{_text(row["before"] or None)}</td>
                  <td data-label="Candidate">{_text(row["after"] or None)}</td></tr>"""
                for row in delta["changes"]
            ]
            parts.append(
                _table(("Change", "Symbol or relationship", "Baseline", "Candidate"), rows)
                + "</div>"
            )
            if delta["truncated"]:
                parts.append(
                    '<p class="attention">Only the first 40 ranked changes appear. Totals include all changes.</p>'
                )
        else:
            parts.append('<p class="note">No differences found in the comparable records.</p>')
        parts.append(
            '<p class="note">Matches use kind, relative file and qualified name. Moves can appear as removals and additions. Edge counts include multiplicity. A dash means unavailable.</p>'
        )
    return "".join(parts) + "</div></section>"


def _meter(value: float | None, peak: float) -> str:
    if value is None:
        return "—"
    return f'<meter aria-hidden="true" value="{float(value)}" min="0" max="{float(peak) or 1}"></meter>'


def _profile(run: Record, label: str) -> str:
    graph = run["graph"]
    parser = run["parsers"]
    component = "component" if graph["components"] == 1 else "components"
    dims = run["dimensions"]
    statuses = "".join(
        f"<span>{_text(name)} <strong>{_text(value)}</strong></span>"
        for name, value in dims.items()
    )
    languages = [
        f"""<tr><td>{_text(row["language"])}</td><td>{_text(row["files"])}</td>
               <td>{_text(row["mode"])}{" (degraded)" if row["degraded"] else ""}</td>
               <td>{_text(row["skipped_files"])}</td></tr>"""
        for row in parser["languages"]
    ]
    role_rows = []
    if graph["mappings_available"]:
        peak = max(graph["roles"].values(), default=1)
        for name, n in sorted(graph["roles"].items(), key=lambda pair: (-pair[1], pair[0])):
            role_rows.append(
                f'<tr><td>{_text(name)}</td><td class="meter">{_meter(n, peak)}</td><td class="time">{n}</td></tr>'
            )
    return f"""<div class="box">
      <p class="eyebrow">{label} · {_text(run["bundle_sha256"][:12])}</p>
      <h3>Model dimensions</h3><div class="tags">{statuses}</div>
      <p class="note">{graph["components"] if graph["available"] else "—"} weak {component} ·
      {graph["isolated_nodes"] if graph["available"] else "—"} isolated nodes ·
      {graph["multi_role_nodes"] if graph["mappings_available"] else "—"} nodes with multiple roles</p>
      <h3>Mappings by role</h3>{_table(("Role", "Relative count", "Total"), role_rows)}
      <p class="note">Bars scale to the most frequent role within this run.</p>
      <h3>Files encountered</h3>{_table(("Language", "Files", "Parser", "Skipped"), languages)}
      <p class="note">{_text(parser["unsupported_constructs"])} unsupported constructs · {_text(parser["static_errors"])} static errors</p>
    </div>"""


def _stages(run: Record, label: str, peak: float) -> str:
    rows = [
        f"""<tr><td>{_text(s["name"])}</td><td>{_tag(s["status"])}</td>
              <td class="meter">{_meter(s["ms"], peak)}</td><td class="time">{_text(s["ms"])}</td></tr>"""
        for s in run["stages"]
    ]
    return (
        f'<div class="box"><h3>{label}</h3><p class="note">Dynamic inputs · {_text(run["integrity"]["dynamic"])}</p>'
        + _table(("Stage", "Outcome", "Duration", "ms"), rows)
        + "</div>"
    )


def _proof(run: Record, label: str) -> str:
    audit = run["integrity"]
    rows = [
        f"<tr><td>{_tag(c['status'])}</td><td>{escape(c['message'])}</td></tr>"
        for c in audit["checks"]
    ]
    exports = [
        f"<tr><td>{_tag(item['status'])}</td><td><code>{escape(item['name'])}</code></td><td><code>{_text((item['observed_sha256'] or '')[:10] or None)}</code></td></tr>"
        for item in audit["export_checks"]
    ]
    fingerprints = {"bundle": run["bundle_sha256"], **run["identities"]}
    keys = "".join(
        f'<dt>{_text(k)}</dt><dd class="hash">{_text(v)}</dd>' for k, v in fingerprints.items()
    )
    return f"""<details open><summary>{label} · {_tag(audit["status"])}</summary>
        <p>{audit["artifact_count"]} artifacts · {audit["checked_exports"]} of {audit["export_count"]} exports checked</p>
        {_table(("Result", "Check"), rows)}
        {_table(("Result", "Export", "SHA-256 prefix"), exports) if exports else ""}
        <h3>SHA-256 fingerprints</h3><dl>{keys}</dl></details>"""


def render_inspection(report: dict[str, Any]) -> str:
    """Render inspect_run output as one offline HTML document with bounded SVG."""
    current = report["candidate"]
    previous = report["baseline"]
    pairs = [(current, "Candidate")]
    if previous:
        pairs.insert(0, (previous, "Baseline"))
    grid = "grid" if previous else "single"
    peak = max((stage["ms"] or 0 for run, _ in pairs for stage in run["stages"]), default=1)
    gap_rows = "".join(
        f'<p class="attention">{label} · ' + ", ".join(_text(g) for g in run["gaps"]) + "</p>"
        for run, label in pairs
        if run["gaps"]
    )
    explanations = {
        "verified": "Every declared export matched its recorded digest in the supplied directories.",
        "recorded": "The saved records agree. At least one export directory remains unchecked.",
        "incomplete": "Some evidence is missing or unsupported. See the checks below.",
        "invalid": "A contradiction or failed check needs review. Treat the displayed counts as provisional.",
    }
    status = report["status"]
    strict = "Strict checks passed." if report["strict_ready"] else "Strict checks unmet."
    link = '<a href="#changes">Changes</a>' if previous else ""
    policy = (
        f"default-src 'none'; script-src 'sha256-{_hash(SCRIPT)}'; style-src 'sha256-{_hash(STYLE)}'; "
        "base-uri 'none'; form-action 'none'"
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{policy}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>COGANT · Run inspection</title><style>{STYLE}</style></head>
<body id="top"><header><div>
  <div class="corner"><span class="brand">COGANT / {"COMPARISON" if previous else "SAVED RUN"}</span>
  <nav aria-label="Report">{link}<a href="#graph">Graph</a><a href="#model">Model</a>
  <a href="#stages">Stages</a><a href="#evidence">Evidence</a></nav></div>
  <div class="row headline"><h1>Run inspection</h1>{_tag(status)}</div>
  <p>{explanations[status]} <strong>{strict}</strong></p>
</div></header>
<main>
<section aria-label="Summary">{gap_rows}{_tiles(current, previous)}</section>
{_changes(report["comparison"]) if previous else ""}
<section id="graph"><p class="eyebrow">Candidate · directed relationships</p><h2>Graph explorer</h2>
<div class="box">{explorer(current["graph"])}
<p class="note">Up to 18 nodes and 60 grouped relationships. The index counts incoming and outgoing edges across the full graph. Node positions reflect degree rank.</p></div></section>
<section id="model"><p class="eyebrow">Semantic mapping</p><h2>Model and parser coverage</h2>
<div class="{grid}">{"".join(_profile(run, label) for run, label in pairs)}</div></section>
<section id="stages"><p class="eyebrow">Execution record</p><h2>Stage outcomes</h2>
<p class="note">Durations share one scale in milliseconds. These observations do not establish benchmark performance.</p>
<div class="{grid}">{"".join(_stages(run, label, peak) for run, label in pairs)}</div></section>
<section id="evidence"><p class="eyebrow">Provenance</p><h2>Evidence checks</h2>
<p class="note">These checks assess internal consistency and optionally file contents. They cannot authenticate the producer, certify a release or verify a live source tree.</p>
<div class="{grid}">{"".join(_proof(run, label) for run, label in pairs)}</div></section>
</main><footer class="row"><span>COGANT · Inspection schema {_text(report["schema_version"])} · Offline report</span><a href="#top">Back to top</a></footer>
<script>{SCRIPT}</script></body></html>"""
