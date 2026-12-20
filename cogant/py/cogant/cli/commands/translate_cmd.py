"""CLI command registrations."""

from pathlib import Path

import typer
from pydantic import ValidationError
from rich.panel import Panel
from rich.table import Table

from cogant.api.pipeline import PipelineRunner
from cogant.cli._app import (
    app,
    console,
)
from cogant.cli._app import (
    apply_upstream_pipeline_flags as _apply_upstream_pipeline_flags,
)
from cogant.cli._app import (
    cli_path as _cli_path,
)
from cogant.cli._app import (
    friendly_pipeline_error as _friendly_pipeline_error,
)
from cogant.cli._app import (
    pipeline_run_failed as _pipeline_run_failed,
)
from cogant.cli._app import (
    report_invalid_options as _report_invalid_options,
)
from cogant.cli._app import (
    run_pipeline_with_progress as _run_pipeline_with_progress,
)
from cogant.cli._app import (
    stage_status_label as _stage_status_label,
)
from cogant.config import ConfigLoader, ConfigLoadError, list_presets


@app.command()
def translate(
    target: str = typer.Argument(
        ".",
        help="Path to the repository to translate (must contain Python/JS/TS sources).",
    ),
    config_file: str | None = typer.Option(
        None,
        "--config",
        "-c",
        help=(
            "YAML or JSON project config file (pipeline, export, validation, ... "
            "sections). Values sit below the environment and CLI flags."
        ),
    ),
    skip_stages: str | None = typer.Option(
        None,
        "--skip",
        help="Comma-separated list of stages to skip (e.g. 'dynamic,validate').",
    ),
    output_dir: str | None = typer.Option(
        None,
        "--output",
        "-o",
        help=(
            "Directory where bundle.json and derived artifacts are written. "
            "Defaults to pipeline.output_dir from --config or "
            "COGANT_PIPELINE__OUTPUT_DIR, else 'output'."
        ),
    ),
    layout_output: bool | None = typer.Option(
        None,
        "--layout-output/--no-layout-output",
        help=(
            "After export, move artifacts into data/, diagrams/, site/, "
            "reports/, figures/ subdirectories. Defaults to "
            "pipeline.layout_output from --config or the environment."
        ),
    ),
    no_dynamic: bool = typer.Option(
        False,
        "--no-dynamic",
        help=(
            "Skip the dynamic-analysis enrichment stage "
            "(coverage + trace). Faster but less accurate."
        ),
    ),
    coverage_path: str | None = typer.Option(
        None,
        "--coverage",
        help="Path to a coverage database (.coverage) or Cobertura coverage.xml.",
    ),
    trace_path: str | None = typer.Option(
        None,
        "--trace",
        help="Path to a Chrome DevTools trace JSON file for dynamic analysis.",
    ),
    incremental: str | None = typer.Option(
        None,
        "--incremental",
        help=(
            "Git ref (e.g. HEAD~1, a commit hash, or a tag) to use as the "
            "incremental baseline. Reuse a complete cached run when inputs "
            "and exports match. Otherwise analyze the full snapshot."
        ),
    ),
    cache_dir: str | None = typer.Option(
        None,
        "--cache-dir",
        help=(
            "Override the incremental cache directory. Defaults to "
            "~/.cache/cogant. Useful for tests and benchmarks that need "
            "an isolated cache state."
        ),
    ),
    upstream_gnn_pipeline: bool | None = typer.Option(
        None,
        "--upstream-gnn-pipeline/--no-upstream-gnn-pipeline",
        help=(
            "After validate, drive the upstream GNN 25-step pipeline "
            "over the produced gnn_package/. Render (11) and Execute (12) "
            "are skipped by default."
        ),
    ),
    upstream_gnn_only_steps: str | None = typer.Option(
        None,
        "--upstream-gnn-only-steps",
        help="Restrict the upstream pass to these step indices, e.g. '3,5,7'.",
    ),
    upstream_gnn_skip_steps: str | None = typer.Option(
        None,
        "--upstream-gnn-skip-steps",
        help=(
            "Override the upstream skip list (default '1,2,11,12'). Pass '' to run all 25 steps."
        ),
    ),
    upstream_gnn_frameworks: str | None = typer.Option(
        None,
        "--upstream-gnn-frameworks",
        help="Frameworks for upstream render/execute (e.g. 'lite', 'all').",
    ),
    upstream_gnn_llm_model: str | None = typer.Option(
        None,
        "--upstream-gnn-llm-model",
        help="Override OLLAMA_MODEL for upstream step 13 (LLM).",
    ),
    min_confidence: float | None = typer.Option(
        None,
        "--min-confidence",
        help="Minimum mapping confidence in [0.0, 1.0]; mappings scoring "
        "below this are excluded from state-space/process/export "
        "(default: pipeline default, 0.40).",
    ),
    preset: str = typer.Option(
        "default",
        "--preset",
        help=(
            f"Starting configuration before file and environment overrides: {', '.join(list_presets())}. "
            "The minimal and security presets stop at graph analysis before export and validation."
        ),
    ),
) -> None:
    """Translate a repository into an Active Inference GNN state-space model.

    The default pipeline runs ingest → static → normalize → graph
    → dynamic → translate → statespace → process → export → validate.
    The ``dynamic`` enrichment stage runs by default. Omit it with
    ``--no-dynamic`` or configure the stage list. On failure, the bundle is
    still written with ``errors`` populated so you can post-mortem the run,
    and the command exits with code 1.
    """
    console.print(
        Panel(
            f"[bold]COGANT Pipeline[/bold]\nTranslating [cyan]{target}[/cyan] to GNN...",
            expand=False,
        )
    )

    # Fast-fail with a friendly error if the target does not exist.
    # PipelineRunner.run() otherwise produces a bundle full of stage
    # errors and exits 0, which hides the real problem from users.
    target_path = Path(target)
    if not target_path.exists():
        _friendly_pipeline_error(FileNotFoundError(target), target_path)
        raise typer.Exit(code=1)
    if target_path.is_file():
        _friendly_pipeline_error(NotADirectoryError(target), target_path)
        raise typer.Exit(code=1)

    if min_confidence is not None and not 0.0 <= min_confidence <= 1.0:
        console.print("[red]--min-confidence must be between 0.0 and 1.0[/red]")
        raise typer.Exit(code=1)

    # Only flags the user actually passed belong to the CLI layer; otherwise
    # pipeline.output_dir / layout_output from --config or the environment
    # (lower-precedence layers) would be silently overridden by defaults.
    cli_pipeline: dict[str, object] = {}
    if output_dir is not None:
        cli_pipeline["output_dir"] = _cli_path(output_dir)
    if layout_output is not None:
        cli_pipeline["layout_output"] = layout_output
    if min_confidence is not None:
        cli_pipeline["min_confidence"] = min_confidence
    try:
        project_config = ConfigLoader.load_project_config(
            config_file,
            preset=preset,
            cli={"pipeline": cli_pipeline},
        )
    except ConfigLoadError as exc:
        console.print(f"[red]Invalid configuration: {exc}[/red]")
        raise typer.Exit(code=1) from exc
    config = project_config.pipeline
    if config_file:
        console.print(f"[dim]Loaded config from {config_file}[/dim]")
    # The config validates every assignment; a rejected CLI value is
    # reported as a one-line error instead of a pydantic traceback.
    try:
        if skip_stages:
            config.skip_stages = [s.strip() for s in skip_stages.split(",") if s.strip()]

        # CLI overrides for dynamic-analysis wiring. ``--no-dynamic`` takes
        # precedence over any coverage / trace paths the user may have
        # supplied; we still record them on the config so a subsequent call
        # without ``--no-dynamic`` still has them.
        if no_dynamic:
            config.skip_dynamic = True
            console.print("[dim]--no-dynamic: skipping dynamic analysis stage[/dim]")
        if coverage_path:
            config.coverage_path = _cli_path(coverage_path)
        if trace_path:
            config.trace_path = _cli_path(trace_path)
        if incremental:
            config.incremental_since = incremental
            console.print(
                f"[dim]--incremental {incremental}: checking snapshot cache against ref[/dim]"
            )
        if cache_dir:
            config.cache_dir = _cli_path(cache_dir)
        _apply_upstream_pipeline_flags(
            config,
            enable=(
                config.upstream_gnn_pipeline
                if upstream_gnn_pipeline is None
                else upstream_gnn_pipeline
            ),
            only=upstream_gnn_only_steps,
            skip=upstream_gnn_skip_steps,
            frameworks=upstream_gnn_frameworks,
            llm_model=upstream_gnn_llm_model,
        )
    except ValidationError as exc:
        _report_invalid_options(exc)
        raise typer.Exit(code=1) from exc

    runner = PipelineRunner()
    try:
        bundle = _run_pipeline_with_progress(runner, target, config, description_prefix="translate")
    except FileNotFoundError as exc:
        _friendly_pipeline_error(exc, Path(target))
        raise typer.Exit(code=1) from exc
    except PermissionError as exc:
        _friendly_pipeline_error(exc, Path(target))
        raise typer.Exit(code=1) from exc
    except NotADirectoryError as exc:
        _friendly_pipeline_error(exc, Path(target))
        raise typer.Exit(code=1) from exc
    except Exception as exc:  # noqa: BLE001 — CLI boundary
        _friendly_pipeline_error(exc, Path(target))
        raise typer.Exit(code=1) from exc

    # Show results
    console.print("\n[bold green]Pipeline Results[/bold green]")
    results_table = Table()
    results_table.add_column("Stage", style="cyan")
    results_table.add_column("Status", style="magenta")

    skipped = set(config.skip_stages) | ({"dynamic"} if config.skip_dynamic else set())
    for stage in config.stages:
        results_table.add_row(stage, _stage_status_label(bundle, stage, skipped))

    console.print(results_table)

    if bundle.errors:
        console.print("\n[red bold]Errors:[/red bold]")
        for error in bundle.errors:
            console.print(f"  • {error}")

    inc_stats = bundle.metadata.get("incremental_stats") if bundle.metadata else None
    if inc_stats and inc_stats.get("enabled"):
        hit = "hit" if inc_stats.get("cache_hit") else "miss"
        console.print(
            f"\n[bold]Incremental:[/bold] cache {hit} "
            f"(since {inc_stats.get('since')}, "
            f"{inc_stats.get('files_reparsed', 0)}/"
            f"{inc_stats.get('files_total', 0)} files re-parsed)"
        )
        if inc_stats.get("reason"):
            console.print(f"[dim]  {inc_stats['reason']}[/dim]")

    out = Path(config.output_dir)
    # Export owns layout. A second directory-wide move could replace a
    # verified cache hit with an unrelated file left in the run root.
    bundle_dir = out / "data" if config.layout_output else out
    bundle_dir.mkdir(parents=True, exist_ok=True)
    bundle_path = bundle_dir / "bundle.json"
    bundle.save_json(str(bundle_path))

    if config.layout_output:
        from cogant.tools.organize_example_outputs import refresh_run_summary

        refresh_run_summary(out)

    if _pipeline_run_failed(bundle):
        console.print("\n[red bold]✗ Translation failed[/red bold] — see the errors above")
        console.print(f"Output: {config.output_dir}")
        console.print(f"[dim]Saved bundle: {bundle_path}[/dim]")
        raise typer.Exit(code=1)

    console.print("\n[green]✓ Translation complete[/green]")
    console.print(f"Output: {config.output_dir}")
    console.print(f"[dim]Saved bundle: {bundle_path}[/dim]")
