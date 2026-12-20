# CLI Reference

Use `cogant --help` for the commands available in your installation.
See the [command index](cli/command_index.md) for the complete inventory
and [command examples](cli/commands.md) for individual workflows.

## `cogant inspect-run`

```text
cogant inspect-run BUNDLE [--against BASELINE] [--check-exports DIR]
                          [--baseline-exports DIR] [--format text|json|html]
                          [--output PATH] [--strict] [--fail-on-change]
```

Pass a JSON file for either run or a directory containing exactly one of
`bundle.json` and `data/bundle.json`. The report reads saved evidence.
To check exported bytes on disk, pass `--check-exports` for the current
run and `--baseline-exports` for the baseline. Without an explicit root,
the corresponding exports remain unchecked.

`--strict` requires verified exports and no evidence gaps on each run.
A matrix warning, unavailable artifact or degraded parser can fail this check
even when the files match. In JSON, inspect `strict_ready` and each run's
`gaps`. With `--fail-on-change`, evidence failures take priority over changes.

Use `--output` to write a **new file outside the checked directories**.
The [inspection guide](cli/inspect_run.md) covers strict verification,
baseline comparisons and examples.

## Analysis, Visualization, And Export Commands

Use these commands to analyze source or graph data and write artifacts for scripts or dashboards.

| Command | Behavior |
| --- | --- |
| `cogant analyze-static PATH --output report.json --format json\|table` | Runs static analyzers over Python source files and reports complexity, dead-code, Halstead, skipped-file, and hotspot data. |
| `cogant analyze-graph PATH_OR_BUNDLE --output graph.json --format json\|table` | Loads or builds a `ProgramGraph`, then reports graph metrics, centrality, cycles, hotspots, node kinds, and edge kinds. |
| `cogant visualize PATH_OR_RUN_DIR --format mermaid\|png\|svg\|pdf\|html --output PATH` | Renders a graph visualization artifact using the shipped visualization/export helpers. |
| `cogant export PATH_OR_BUNDLE --formats json,jsonlines,graphml,parquet,svg --output-dir DIR` | Writes requested graph export formats plus `exports_manifest.json`. |

Install the `viz` extra for native graph rendering without Graphviz. The
`visualize` command replaces its output only after a successful image render.
The `export` command records each produced path under `files` in the manifest.
A failed or unsupported format gives a nonzero exit status. Inspect `failed`
and `unsupported` for details. Request `dot` explicitly for Graphviz source.

## `cogant infer`

```bash
cogant infer MODEL.gnn.md [--steps N] [--observations indices.json]
                         [--output trace.json] [--overwrite] [--max-work-units N]
```

Executes the exported A/B/C/D values and writes a typed, source-bound trace.
The default uses modal model-generated observations; a JSON array supplies external
observation indices. Missing matrices, impossible observations, stale artifacts,
and resource-budget violations fail explicitly. See the
[inference API guide](api/inference.md) for timing, objective, and provenance.

## `cogant translate`

Run the full pipeline: ingest → static → normalize → graph → dynamic → translate → statespace → process → export → validate. The dynamic stage uses available coverage or trace data. Pass `--no-dynamic` to skip enrichment.

```bash
cogant translate <repo> [--output DIR] [--layout-output | --no-layout-output] [--no-dynamic]
                        [--coverage PATH] [--trace PATH]
                        [--preset NAME] [--config FILE] [--skip STAGES]
                        [--incremental REF] [--cache-dir DIR]
```

| Flag | Description |
| --- | --- |
| `--output`, `-o` | Output directory (default: `output`). |
| `--layout-output` / `--no-layout-output` | Override the configured layout in either direction. The organized layout groups artifacts into `data/`, `diagrams/`, `site/`, `reports/`, `figures/`. The batch runner (`run_all.py`) adds `analysis/`, `exports/`, `gnn_package/`, `roundtrip/` alongside these. |
| `--no-dynamic` | Skip the dynamic-analysis enrichment stage (coverage + trace). |
| `--coverage` | Path to a `.coverage` database or Cobertura `coverage.xml`. |
| `--trace` | Path to a Chrome DevTools trace JSON file. |
| `--preset` | Starting configuration before project, environment and command-line overrides. |
| `--config`, `-c` | YAML or JSON project configuration. Place runner settings under `pipeline`. |
| `--skip` | Comma-separated list of stage names to skip. |
| `--incremental` | Git reference for cache reuse. A changed input triggers whole-snapshot analysis. |
| `--cache-dir` | Override the incremental cache directory (default: `~/.cache/cogant`). |
| `--upstream-gnn-pipeline` / `--no-upstream-gnn-pipeline` | Enable/disable the upstream GNN 25-step pipeline pass after `validate` (default: disabled). |
| `--upstream-gnn-only-steps` | Comma-separated step indices `0`–`24` to run (e.g. `3,5,6`); subset of the upstream catalog. |
| `--upstream-gnn-skip-steps` | Comma-separated step indices to skip; default `1,2,11,12` (setup, tests, render, execute); `""` skips nothing. |
| `--upstream-gnn-frameworks` | Render/execute targets forwarded to upstream (default `lite`; e.g. `pymdp,rxinfer`). |
| `--upstream-gnn-llm-model` | Override LLM model identifier for upstream step 13 (only relevant when step 13 is enabled). |

Writes `bundle.json` under the output directory or its `data/` subdirectory and prints a per-stage status table.

## `cogant analyze`

The default run executes the full pipeline. With `--incremental REF`, the runner checks Git changes, input and configuration digests, stage results and the contents of the recorded exports. A complete hit restores the serialized bundle. A changed snapshot, invalid reference, or missing or modified output triggers a full run. Requested upstream checks always execute.

```bash
cogant analyze <repo> [--incremental REF] [--output DIR] [--cache-dir DIR]
                      [--no-dynamic] [--skip STAGES] [--quiet]
```

Incremental stats (`cache_hit`, `files_reparsed`, `files_total`, `reason`) are reported after the run and persisted on `bundle.metadata['incremental_stats']`.

## `cogant explain`

Explain *why* a given node was assigned its Active Inference role. Runs the minimal pipeline (ingest + static + normalize + graph + translate) and reports rules that fired, rules considered but not fired, and the Markov blanket role.

```bash
cogant explain <repo> <node_name> [--format text|json]
```

Resolution order for `node_name`: exact case-sensitive match → exact case-insensitive match → shortest case-insensitive substring match. If nothing matches, the CLI prints a sample of up to 25 candidate node names and exits non-zero.

Output fields:

- `assigned_role` — the final `MappingKind` (HIDDEN_STATE, OBSERVATION, ...).
- `rules_fired` — list of `RuleExplanation` objects sorted by priority (descending).
- `rules_considered` — rules that did not fire, with their reasons.
- `blanket_role` — one of `internal`, `sensory`, `active`, `external`.
- `blanket_rationale` — a one-line explanation from `MarkovBlanketExtractor`.

## `cogant changed`

List files changed since a git ref — the incremental-analysis helper. Emits a warning and exits non-zero when the target is not a git working tree.

```bash
cogant changed <repo> [--since HEAD~1] [--python-only] [--source-only] [--output FILE]
```

| Flag | Description |
| --- | --- |
| `--since`, `-s` | Git ref to compare against (default `HEAD~1`). |
| `--python-only` | Only list changed Python files. |
| `--source-only` | Only list changed source files in known languages. |
| `--output`, `-o` | Write the list of changed files to a path (one per line). |

## `cogant process`

Extract the process / execution model. Runs the pipeline with `export` and `validate` stages skipped, then prints a compact summary (stage and dependency counts).

```bash
cogant process <repo> [--no-dynamic]
```

## `cogant benchmark`

Benchmark pipeline performance across multiple runs. Prints per-run wall time and an aggregate average / min / max table.

```bash
cogant benchmark <repo> [--iterations N] [--no-dynamic]
```

Defaults to 3 iterations. Each iteration runs the pipeline with `export` and `validate` skipped to measure the analytical path.

## Other commands

| Command | Purpose |
| --- | --- |
| `cogant init <path>` | Initialize a new COGANT project (creates `.cogant/config.json`; supports `--check`, `--run`, `-y`). |
| `cogant version` | Print COGANT semver, Python version, and Rust extension metadata as JSON. |
| `cogant doctor` | Diagnose the runtime environment (Python, deps, tree-sitter, Rust, git). Exits `1` on any required check failure. |
| `cogant scan <target>` | Scan repository and print a summary table (`--format table\|json`). |
| `cogant extract-static <target>` | Run only the static-analysis stages. `--output DIR` triggers the full export path; `--layout-output` reorganizes artifacts. |
| `cogant extract-dynamic <target>` | Run only the dynamic-analysis stage. `--traces PATH` merges a pre-recorded trace. |
| `cogant graph <target>` | Build the program graph and print node / edge counts. |
| `cogant finite compile` / `cogant finite verify` | [Compile an authored finite model and verify the resulting artifact](api/finite_models.md). |
| `cogant statespace <target>` | Compile the state-space model and print state / observation / action / policy counts. |
| `cogant export-gnn <bundle>` | Export an existing bundle as Markdown / JSON / both (`--format all\|markdown\|json`). |
| `cogant render <bundle>` | Render an interactive HTML site from a bundle. |
| `cogant viz <run_dir>` | Render diagrams and inspection figures. Use `--layout-output` for organized data or `--no-layout-output` for flat data when both are present. |
| `cogant validate <target>` | Check bundle structure or run `GNNValidator` on a GNN package. See [input routing](cli/commands.md#validate). |
| `cogant diff <a> <b>` | Compare two bundles or two output directories (drift report in Markdown; `--output FILE`). |
| `cogant reverse <gnn_file>` | Synthesize a Python package from a GNN markdown file (`--output DIR`, `--json`). |
| `cogant roundtrip <target>` | Verify forward-reverse-forward roundtrip invariants (`--threshold FLOAT`, `--keep-tmp`, `--json`). JSON reports `roundtrip_status`, `role_preservation_score`, strict structural checks, matrix/GNN preservation, and generated-code status. |
| `cogant plugin list` / `cogant plugin info <name>` | Manage and inspect COGANT plugins. |
| `cogant migrate migrate <path>` | Migrate an old `GNN v2.0.0` header to `GNN v1` plus `cogant_schema: 2.0.0` (`--dry-run`). |
| `cogant upstream-gnn <package_dir>` | Drive the upstream GNN 25-step pipeline (`generalized-notation-notation`) against an existing `gnn_package/` (`--only-steps`, `--skip-steps`, `--output-dir`, `--frameworks`, `--llm-model`, `--verbose`). |
| `cogant analyze-static` / `analyze-graph` / `visualize` / `export` | Real artifact-producing commands; see [analysis, visualization, and export commands](#analysis-visualization-and-export-commands). |

## Upstream GNN 25-step pipeline

For `cogant upstream-gnn`, install the optional, commit-pinned
`generalized-notation-notation` dependency from the package root with
`uv sync --locked --extra upstream`. Include `upstream` explicitly when you
also install `all`. See the [pinned upstream release](evaluation/GNN_UPSTREAM_AUDIT_SURFACE.md#pinned-upstream-release).

The bridge uses the active interpreter to run one `python -m gnn.main`
invocation and reads per-step results in
`00_pipeline_summary/pipeline_execution_summary.json`. It passes the skip list
explicitly, so Steps 1 (`setup`), 2 (`tests`), 11 (`render`), and 12 (`execute`)
are excluded by default, even when a selected step declares a skipped step as
a prerequisite. Use `--skip-steps ""` to clear the exclusions when requesting
the whole pipeline. The command exits `1` if upstream is unavailable or a
requested step fails. `cogant translate`, `cogant analyze`, and `cogant validate`
also expose the opt-in `--upstream-gnn-pipeline` flag.

```bash
cogant upstream-gnn output/gnn_package
cogant upstream-gnn output/gnn_package --only-steps 3,5,6 --output-dir output/upstream
cogant upstream-gnn output/gnn_package --frameworks pymdp,rxinfer --verbose
```

## Exit codes

For [`inspect-run`](cli/inspect_run.md), use these statuses in scripts.

| Code | Meaning |
| --- | --- |
| `0` | The report is usable under the requested checks. |
| `1` | Evidence is incomplete or invalid, or checked bytes differ. Strict mode also rejects missing disk verification or parser gaps. |
| `2` | Usage, input or report-writing error. |
| `3` | With `--fail-on-change`, comparable runs show graph or role changes. |

For other commands, see their [individual options and exit codes](cli/commands.md).

## See also

- [Quick Start](getting-started/quickstart.md)
- [Flask app walkthrough](tutorials/flask.md)
- [API Reference — `cogant.translate`](api/translate.md)
