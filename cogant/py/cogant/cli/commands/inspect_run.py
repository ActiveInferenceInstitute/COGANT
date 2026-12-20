"""Inspect existing runs without invoking the pipeline."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any, Literal

import typer

from cogant.api.inspection import inspect_run
from cogant.cli._app import app

type _Report = dict[str, Any]


def _lines(report: _Report) -> list[str]:
    lines = [
        f"Run evidence   {report['status'].upper()}",
        "Strict checks  " + ("pass" if report["strict_ready"] else "incomplete"),
    ]
    for key in ("baseline", "candidate"):
        run = report[key]
        if run is None:
            continue
        graph, check = run["graph"], run["integrity"]
        lines += [
            "",
            f"{key.title()}   {run['bundle_sha256'][:12]}   {check['status']}",
            f"  {check['artifact_count']} artifacts   {check['checked_exports']}/{check['export_count']} exports checked",
        ]
        lines.append("  Dynamic inputs   " + check["dynamic"].replace("_", " "))
        if graph["available"]:
            lines.append(
                f"  {graph['nodes']} nodes   {graph['edges']} edges   {graph['components']} weak components"
            )
            if graph["mappings_available"]:
                lines.append(
                    f"  {graph['mappings']} mappings   {graph['mapped_nodes']}/{graph['nodes']} nodes referenced"
                )
        lines.extend(
            f"  {p['language']}   {p['mode']}   {p['skipped_files']} files omitted from graph"
            for p in run["parsers"]["languages"]
        )
        lines.extend(
            f"  {s['name']}   {s['status']}" for s in run["stages"] if s["status"] != "success"
        )
        lines.extend(
            f"  {row['status']}   {row['message']}"
            for row in check["checks"]
            if row["status"] != "pass"
        )
        lines.extend(
            f"  {row['status']}   {row['name']} (export {row['position']})"
            for row in check["export_checks"]
            if row["status"] != "pass"
        )
        lines.extend(f"  Review   {gap.replace('_', ' ')}" for gap in run["gaps"])
    if delta := report["comparison"]:
        lines += ["", "Baseline → candidate"]
        if delta["available"]:
            lines += [
                f"  Nodes  +{delta['added_nodes']} / -{delta['removed_nodes']}   shared {delta['shared_nodes']}",
                f"  Edges  +{delta['added_edges']} / -{delta['removed_edges']}",
                "  Shared role changes  "
                + (
                    str(delta["role_changes"])
                    if delta["roles_available"] and delta["shared_nodes"]
                    else "unavailable"
                ),
            ]
            lines.extend(
                f"  {row['kind'].replace('_', ' ')}   {row['symbol']}"
                for row in delta["changes"][:5]
            )
        else:
            lines.append("  No comparable graphs.")
        lines.append(
            "  Model counts  "
            + "   ".join(
                f"{k} {v:+d}" if v is not None else f"{k} unknown"
                for k, v in delta["dimension_changes"].items()
            )
        )
        lines.extend(
            f"  {name.title()} identity   {state}" for name, state in delta["identities"].items()
        )
    return lines


def _render(report: _Report, fmt: str) -> str:
    if fmt == "json":
        return json.dumps(report, sort_keys=True, indent=2, allow_nan=False)
    if fmt == "html":
        from cogant.viz.run_inspection import render_inspection

        return render_inspection(report)
    return "\n".join(_lines(report))


def _write(path: Path, text: str, *roots: Path | None) -> None:
    resolved = path.resolve()
    for root in roots:
        if root is None:
            continue
        # A case-insensitive volume can resolve two spellings of the same directory.
        if resolved.is_relative_to(root.resolve()) or (
            root.exists()
            and any(parent.exists() and parent.samefile(root) for parent in resolved.parents)
        ):
            raise ValueError("Save the report outside the checked export directories.")
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(text + "\n")


@app.command("inspect-run")
def inspect_run_command(
    bundle: Annotated[Path, typer.Argument(help="Candidate bundle JSON or run directory.")],
    against: Annotated[Path | None, typer.Option(help="Earlier bundle or run directory.")] = None,
    check_exports: Annotated[
        Path | None, typer.Option(help="Check candidate exports under this local root.")
    ] = None,
    baseline_exports: Annotated[
        Path | None, typer.Option(help="Check baseline exports under this local root.")
    ] = None,
    fmt: Annotated[
        Literal["text", "json", "html"], typer.Option("--format", help="Select the report format.")
    ] = "text",
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Write a new report file. Defaults to stdout."),
    ] = None,
    strict: Annotated[
        bool,
        typer.Option(
            "--strict",
            help="Require verified exports and no reported evidence gaps on both inputs.",
        ),
    ] = False,
    fail_on_change: Annotated[
        bool,
        typer.Option(
            "--fail-on-change", help="Exit 3 for graph or role changes. Requires --against."
        ),
    ] = False,
) -> None:
    """Inspect stage, parser and graph evidence. No source code is executed."""
    if fail_on_change and against is None:
        typer.echo("--fail-on-change requires --against.", err=True)
        raise typer.Exit(2)
    try:
        report = inspect_run(
            bundle, against=against, export_root=check_exports, baseline_root=baseline_exports
        )
        text = _render(report, fmt)
        if output is not None:
            _write(output, text, check_exports, baseline_exports)
        else:
            typer.echo(text)
    except FileExistsError as exc:
        typer.echo("Output already exists. Choose a new file.", err=True)
        raise typer.Exit(2) from exc
    except (OSError, ValueError, RecursionError, RuntimeError) as exc:
        message = (
            str(exc)
            if type(exc) is ValueError
            else "Cannot read the input or write the requested report."
        )
        typer.echo(message, err=True)
        raise typer.Exit(2) from exc
    if report["status"] in {"invalid", "incomplete"}:
        raise typer.Exit(1)
    if strict and not report["strict_ready"]:
        typer.echo(
            "Strict checks require verified exports and no reported evidence gaps on either run.",
            err=True,
        )
        raise typer.Exit(1)
    if fail_on_change:
        delta = report["comparison"]
        if not delta["available"] or not delta["roles_available"] or not delta["edges_complete"]:
            typer.echo("Comparable graph and mapping evidence is required.", err=True)
            raise typer.Exit(1)
        if delta["changed"]:
            raise typer.Exit(3)
