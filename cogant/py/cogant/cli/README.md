# CLI — Command-Line Interface

The [package entry point](../../../pyproject.toml) exposes `cogant.cli.main:app`
as `cogant`. See the [command index](../../../docs/cli/command_index.md) or
run `cogant --help` for the available commands and groups.

## Commands

cogant init: Initialize a COGANT project scaffold in specified directory, creating .cogant config directory and config.json with default pipeline stages.

**`cogant doctor`** checks the runtime environment and dependencies.

cogant scan: Quick repository summary showing target, file count, language distribution, and symbol counts. Supports table and JSON output formats.

cogant extract-static: Extract static analysis from target repository, parsing Python files for AST, types, and symbols. Can optionally export full graph and layout output.

cogant extract-dynamic: Extract dynamic analysis (traces, coverage). Reserved runtime trace ingestion command; supports optional trace file paths.

cogant graph: Build program dependency graph from target, showing node and edge counts. Runs ingest and static stages as prerequisites.

cogant translate: Run full analysis pipeline (all stages) translating codebase to GNN. Shows the per-stage outcome table (success / partial / skipped / unavailable / failed), error summary, and saves bundle.json; exits 1 when any stage failed or errors were recorded. Supports --skip to exclude stages, --layout-output for organized exports and --no-layout-output to explicitly request flat exports.

**`cogant infer`** executes the matrices in a GNN file and returns a
[source-bound trace](../../../docs/api/inference.md).

**`cogant finite compile`** and **`cogant finite verify`** compile and check
[authored finite models](../../../docs/api/finite_models.md).

cogant statespace: Compile state space model showing states, observations, actions, and policies. Runs prerequisites through translate stage.

cogant process: Extract process/execution model showing stages and dependencies.

cogant export-gnn: Re-export an existing bundle JSON as JSON and/or a Markdown report covering target, repo, static analysis, per-stage counts (graph/translate/statespace/validate/…), errors and source commit. Reads `bundle.json`, writes `bundle.json` and/or `bundle.md` to the output directory.

cogant render: Generate interactive HTML site from bundle.json, creating index.html, graph/, models/, provenance/, and assets/ with CSS styling.

cogant viz: Walk a run/output directory and rasterize Mermaid, SVG, dot, and related artifacts to PNG (see `cogant.viz.png`).

cogant validate: Run validation checks on bundle.json, or on a directory containing `gnn_package/` (full GNN package validation when applicable). For a `gnn_package` directory, the optional Active Inference Institute upstream check (`gnn.validate_gnn_syntax` from the optional `upstream` extra) on `model.gnn.md` runs only when `COGANT_ENABLE_UPSTREAM_GNN` is truthy; `--no-upstream-gnn` forces it off while keeping COGANT structural validation. Add `--upstream-gnn-pipeline` to drive the upstream 25-step pass (default skip `1,2,11,12`).

**[`cogant inspect-run`](../../../docs/cli/inspect_run.md)** reads an existing
bundle, reports stage and parser evidence and optionally compares a baseline.
It reads the exported files only for explicitly supplied verification roots.

cogant diff: Compare two bundle.json files (errors and stages) or two run directories (structural, semantic, and state-space drift plus metrics). Supports baseline vs current analysis.

cogant changed: List source files that changed since a given git ref (used for incremental analysis scoping).

cogant explain: Show fixpoint engine rule-match explanations for a given output bundle — which rules fired and why.

cogant analyze: Full pipeline alias (translate + statespace + export); convenience shorthand for the common workflow.

cogant analyze-static: Run only the static-analysis stages (ingest + parse + symbol extract) and report findings.

cogant analyze-graph: Run the graph-construction stage on a pre-ingested source tree and print adjacency summary.

cogant visualize: Render interactive SVG/HTML visualizations of the program graph and GNN matrices.

**`cogant export`** writes the requested graph formats and an export manifest.

cogant reverse: Synthesize a runnable Python package from a GNN markdown file.

cogant roundtrip: Verify forward-reverse-forward roundtrip invariants, reporting `roundtrip_status`, `role_preservation_score`, strict structural checks, matrix/GNN preservation, and generated-code status.

cogant benchmark: Time pipeline performance across multiple runs, reporting average, min, and max execution times.

cogant version: Print the package version and exit.

cogant upstream-gnn: Re-run the Active Inference Institute 25-step upstream GNN pipeline (one `python -m gnn.main --only-steps …` invocation; requires the optional `upstream` extra) on an existing `gnn_package/` directory. Skips steps 1 (setup), 2 (tests), 11 (render), and 12 (execute) by default (`--skip-steps ""` runs all 25); exits 1 when upstream is unavailable or any requested step fails.

cogant plugin list / cogant plugin info: Enumerate discovered plugins and print details about a specific plugin.

cogant migrate migrate: Rewrite an old `GNN v2.0.0` header to `GNN v1` plus `cogant_schema: 2.0.0`; current files are unchanged.

## Usage Examples

```bash
cogant init ./my_project
cogant scan ./my_repo
cogant translate ./my_repo --output output/ --layout-output
cogant inspect-run output/ --check-exports output/ --format json
cogant render output/data/bundle.json --output site/
cogant viz output/
cogant diff output/baseline/bundle.json output/current/bundle.json
cogant benchmark ./my_repo --iterations 5
```

## Implementation

[`main.py`](main.py) imports the [direct command registry](commands/__init__.py)
and attaches the `finite`, `plugin` and `migrate` groups. The
[command modules](commands/README.md) handle CLI arguments and delegate
analysis to the package. For example, `inspect-run` calls
`cogant.api.inspect_run` from `cogant.api.inspection`.

_app.py: Shared console/app plus helpers used by the commands. `cli_path` resolves command-line paths containing `..` (for example `-o ../out`) to absolute paths, because `PipelineConfig` rejects traversal components from config files, the environment and server payloads; `report_invalid_options` turns rejected option values into one-line errors with exit code 1; `read_bundle_json` loads a bundle file for `validate` / `diff` / `export-gnn` / `render` and exits 2 with a message for missing, non-JSON or non-object input; `stage_status_label` / `pipeline_run_failed` drive the stage outcome tables and exit status of `translate` and `analyze`.

diff.py: Helper functions load_bundle and diff_command for comparing two run directories (flat, `--layout-output` `data/`, or `gnn_package/`) using DriftAnalyzer and CodebaseMetrics.

## Dependencies

Typer, Rich (for tables, panels, syntax highlighting, console output), and cogant.api (Session, PipelineRunner, Bundle, ReviewAPI).
