"""``cogant migrate`` — rewrite old GNN headers to COGANT's current form.

Usage::

    cogant migrate migrate path/to/file.gnn.md

The command rewrites the old ``## GNNVersionAndFlags`` value ``GNN v2.0.0`` to
the upstream value ``GNN v1`` and ensures ``cogant_schema: 2.0.0`` appears under
``## ModelParameters``. Files that already use the current form are left
byte-identical.
"""

from __future__ import annotations

import re
from pathlib import Path

import typer
from rich.console import Console

from cogant.schema import COGANT_SCHEMA_ID, CURRENT_GNN_VERSION
from cogant.schema.detector import detect_version

console = Console()

migrate_app = typer.Typer(name="migrate", help="Migrate GNN files to the current header form.")

MIGRATED = "migrated"
CURRENT = "current"
UNSUPPORTED = "unsupported"

_SECTION_LINE_RE = re.compile(r"^##[ \t]+(?P<header>[^\n]*?)[ \t]*(?:\r?\n)?$")
_OLD_VERSION_VALUE_RE = re.compile(r"^(?P<prefix>[ \t]*)GNN[ \t]+v2\.0\.0(?=[ \t]|\r?\n|$)")
_SCHEMA_LINE_RE = re.compile(r"^[ \t]*cogant_schema[ \t]*:[ \t]*2\.0\.0[ \t]*(?:\r?\n)?$")


def _section_bounds(lines: list[str], header: str) -> tuple[int, int] | None:
    """Return ``(header_index, next_section_index)`` for ``## header``."""
    start: int | None = None
    for index, line in enumerate(lines):
        match = _SECTION_LINE_RE.match(line)
        if match is None:
            continue
        if start is None:
            if match.group("header").strip() == header:
                start = index
        else:
            return start, index
    if start is None:
        return None
    return start, len(lines)


def _section_body(lines: list[str], bounds: tuple[int, int]) -> str:
    start, end = bounds
    return "".join(lines[start + 1 : end])


def migrate_text(gnn_text: str) -> tuple[str, str]:
    """Return ``(migrated_text, status)`` for a GNN markdown document.

    Status is ``"migrated"`` when the old header was rewritten, ``"current"``
    when the document already uses the current form and is returned unchanged,
    and ``"unsupported"`` when neither accepted header form is present.
    """
    lines = gnn_text.splitlines(keepends=True)
    version_bounds = _section_bounds(lines, "GNNVersionAndFlags")
    if version_bounds is None:
        return gnn_text, UNSUPPORTED

    start, end = version_bounds
    old_index = next(
        (index for index in range(start + 1, end) if _OLD_VERSION_VALUE_RE.match(lines[index])),
        None,
    )
    if old_index is None:
        if detect_version(gnn_text) == CURRENT_GNN_VERSION:
            return gnn_text, CURRENT
        return gnn_text, UNSUPPORTED

    lines[old_index] = _OLD_VERSION_VALUE_RE.sub(r"\g<prefix>GNN v1", lines[old_index], count=1)

    footer_bounds = _section_bounds(lines, "Footer")
    if footer_bounds is not None:
        for index in range(footer_bounds[0] + 1, footer_bounds[1]):
            lines[index] = lines[index].replace("targets GNN v2.0.0", "targets GNN v1")

    parameters_bounds = _section_bounds(lines, "ModelParameters")
    if parameters_bounds is not None:
        if not _SCHEMA_LINE_RE.search(_section_body(lines, parameters_bounds)):
            header_index = parameters_bounds[0]
            if not lines[header_index].endswith(("\n", "\r")):
                lines[header_index] += "\n"
            lines.insert(header_index + 1, f"cogant_schema: {COGANT_SCHEMA_ID}\n")
    else:
        footer_bounds = _section_bounds(lines, "Footer")
        insert_at = footer_bounds[0] if footer_bounds is not None else len(lines)
        block = ["## ModelParameters\n", f"cogant_schema: {COGANT_SCHEMA_ID}\n", "\n"]
        if insert_at == len(lines) and lines and not lines[-1].endswith(("\n", "\r")):
            lines[-1] += "\n"
        if insert_at > 0 and lines[insert_at - 1].strip():
            block.insert(0, "\n")
        lines[insert_at:insert_at] = block

    return "".join(lines), MIGRATED


@migrate_app.command()
def migrate(
    path: Path = typer.Argument(..., help="Path to GNN markdown file to migrate."),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Report the rewrite without modifying the file.",
    ),
) -> None:
    """Rewrite an old GNN header to ``GNN v1`` plus the COGANT schema id."""
    if not path.exists():
        console.print(f"[red]Error:[/red] File not found: {path}")
        raise typer.Exit(code=1)

    original = path.read_text(encoding="utf-8")
    migrated, status = migrate_text(original)

    if status == CURRENT:
        console.print(f"Detected schema version: [bold]{CURRENT_GNN_VERSION}[/bold]")
        console.print("[green]GNN file already uses the current schema.[/green]")
        return
    if status == UNSUPPORTED:
        console.print(
            "[red]Unsupported GNN schema:[/red] expected GNN v1 with "
            f"cogant_schema: {COGANT_SCHEMA_ID} (or the old GNN v2.0.0 header)."
        )
        raise typer.Exit(code=1)

    if dry_run:
        console.print(f"Would migrate {path}: GNNVersionAndFlags becomes GNN v1.")
        return

    path.write_text(migrated, encoding="utf-8")
    console.print(
        f"[green]Migrated[/green] {path}: GNNVersionAndFlags is now GNN v1; "
        f"cogant_schema: {COGANT_SCHEMA_ID} is under ModelParameters."
    )


__all__ = ["CURRENT", "MIGRATED", "UNSUPPORTED", "migrate", "migrate_app", "migrate_text"]
