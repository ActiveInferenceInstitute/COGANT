## Commands

The [command index](command_index.md) groups the available workflows.
Use `cogant --help` for the commands registered in your installation.

### init

Initialize a new COGANT project with configuration. Safe to re-run: creates `.cogant/config.json` if missing and refuses to clobber an existing config.

```bash
cogant init <path>
cogant init my_project
cogant init my_project --check --run -y
```

**Arguments:**
- `path`: Path to initialize (created if it does not exist). Required.

**Options:**
- `--quiet, -q`: Minimal output (suppresses confirmation summary).
- `--check / --no-check`: Run `cogant doctor` before touching the filesystem. Default: `--no-check`.
- `--run`: After initializing, also run `cogant translate` on the newly created project.
- `--yes, -y`: Skip the confirmation prompt before running `translate`.

### doctor

Diagnose the COGANT runtime environment. Prints a Rich panel listing the Python version, every runtime dependency (core, viz, multilang), the optional Rust backend, and external tooling such as `git`. Exits with code `1` when any required check fails so it can gate CI setups.

```bash
cogant doctor
```

### version

Run `cogant version` to print the COGANT, Python and Rust extension versions
as JSON.

### scan

Scan a repository and display summary information.

```bash
cogant scan <target>
cogant scan ./my_repo
cogant scan ./my_repo --format json
```

**Arguments:**
- `target`: Path to repository (default: current directory)

**Options:**
- `--format, -f`: Output format: `table` (default) or `json`

**Table columns:** ingest file count, Python modules parsed, symbol summary (the static stage uses module lists rather than empty AST `nodes`/`edges` placeholders).

### extract-static

Extract static analysis (AST, types, symbols).

```bash
cogant extract-static <target>
cogant extract-static ./my_repo
cogant extract-static ./my_repo --output ./exports
```

**Arguments:**
- `target`: Path to repository

**Options:**
- `--output, -o`: Output **directory** for JSON artifacts. When set, runs the full export path (graph/GNN/state space) into that directory; omit for a short summary panel (modules parsed and symbols).
- `--layout-output`: After export, move artifacts into `data/`, `diagrams/`, `site/`, `reports/`, `figures/` subdirectories for easier downstream consumption. The batch runner (`run_all.py`, see [`README.md`](https://github.com/ActiveInferenceInstitute/COGANT/blob/main/cogant/README.md)) adds `analysis/`, `exports/`, `gnn_package/`, and `roundtrip/` alongside these.

### extract-dynamic

Extract dynamic analysis (traces, coverage).

```bash
cogant extract-dynamic <target>
cogant extract-dynamic ./my_repo
cogant extract-dynamic ./my_repo --traces trace.json
```

**Arguments:**
- `target`: Path to repository

**Options:**
- `--traces, -t`: Path to trace file

### graph

Build program dependency graph.

```bash
cogant graph <target>
cogant graph ./my_repo
cogant graph ./my_repo --output graph.json
```

**Arguments:**
- `target`: Path to repository

**Options:**
- `--output, -o`: Reserved for future file export; graph counts are printed to the panel.

### translate

Run the full pipeline translation from code to GNN.

```bash
cogant translate <target>
cogant translate ./my_repo
cogant translate ./my_repo --output output/ --skip dynamic,export
```

**Arguments:**
- `target`: Path to repository (default: current directory)

**Options:**
- `--preset` selects a starting profile from the [configuration guide](configuration_file.md#choosing-a-preset).
- `--config, -c`: YAML or JSON project config file (`pipeline`, `export`, `validation`, ... sections; see `configuration_file.md`). Values sit below `COGANT_<SECTION>__<FIELD>` environment variables and CLI flags. The per-stage `pipeline.ingest` / `graph` / `translate` / `statespace` / `gnn` / `reverse` sections are reserved and only emit a `ReservedConfigWarning`.
- `--skip`: Comma-separated list of stages to skip (e.g. `'dynamic,validate'`). Whitespace around names is trimmed.
- `--output, -o`: Directory where `bundle.json` and derived artifacts are written. Default: `pipeline.output_dir` from `--config` / `COGANT_PIPELINE__OUTPUT_DIR`, else `output`. A relative path containing `..` is resolved to an absolute path.
- `--layout-output` / `--no-layout-output`: Select organized or flat output. Default: `pipeline.layout_output` from `--config` / the environment, else off.
- `--no-dynamic`: Skip enrichment from coverage and trace data.
- `--coverage`: Path to a coverage database (`.coverage`) or Cobertura `coverage.xml`.
- `--trace`: Path to a Chrome DevTools trace JSON file for dynamic analysis.
- `--incremental`: Git ref (e.g. `HEAD~1`, a commit hash, or a tag) to use as the incremental baseline. An unchanged snapshot can reuse complete cached outputs; source changes trigger full-snapshot analysis. See `analyze` below for the cache contract.
- `--cache-dir`: Override the incremental cache directory. Defaults to `~/.cache/cogant`. Useful for tests and benchmarks that need an isolated cache state.

The command writes `bundle.json` in the output directory or, with
`--layout-output`, under `data/`. Use [`inspect-run`](inspect_run.md)
to review stage outcomes and check the recorded exports.

**Exit status:** The results table shows each stage's recorded outcome (success, partial, skipped, unavailable, failed). The command exits `1` when any stage failed or errors were recorded; the bundle is still written for inspection.

**Stages:** ingest, static, normalize, graph, dynamic, translate, statespace, process, export, validate. Dynamic enrichment can be skipped with `--no-dynamic`.

### analyze

Canonical entry point for running the COGANT pipeline on a codebase, with first-class incremental support. In its default form it is equivalent to `cogant translate`. With `--incremental <commit>` it checks Git changes and compares a content hash against a cache entry. A full hit requires matching inputs and verified exports in the requested layout. The saved JSON bundle retains its artifacts on a hit. Requested upstream validation and pipeline runs always execute afresh. Any source change, cache miss, or stale cached output re-analyses the full snapshot and refreshes the cache; per-file patching of cached graphs is not implemented, so a changed-files-only run never drops unchanged files.

```bash
cogant analyze <target>
cogant analyze ./my_repo
cogant analyze ./my_repo --incremental HEAD~1 --no-dynamic
```

**Arguments:**
- `target`: Path of the repository to analyze. Default: `.`.

**Options:**
- `--incremental`: Git commit SHA, tag, branch, or relative ref (e.g. `HEAD~1`) to use as the incremental baseline. Omit to run a full cold analysis.
- `--output, -o`: Directory where `bundle.json` and derived artifacts are written. Default: `output`.
- `--cache-dir`: Override the incremental cache directory. Defaults to `~/.cache/cogant`.
- `--no-dynamic`: Skip the dynamic-analysis enrichment stage. Recommended for incremental runs.
- `--skip`: Comma-separated list of stages to skip (e.g. `'dynamic,validate'`).
- `--quiet, -q`: Suppress per-stage progress output (still prints summary).

Incremental stats (`cache_hit`, `files_reparsed`, `files_total`, `reason`) are reported after the run and persisted on `bundle.metadata['incremental_stats']`.

### analyze-static

Run `cogant analyze-static PATH --format json` to review Python source
metrics, skipped files and hotspots.

### analyze-graph

Run `cogant analyze-graph PATH_OR_BUNDLE --format table` to inspect graph
metrics, centrality and cycles. See the [analysis options](../cli_reference.md#analysis-visualization-and-export-commands).

### infer

Run `cogant infer MODEL.gnn.md` to execute the exported matrices. Supply
`--observations indices.json` to condition on recorded observations.
The [inference guide](../api/inference.md) describes the trace and limits.

### finite

Compile and check an explicitly authored finite generative model. Run from the
inner package root:

```bash
cogant finite compile examples/finite_models/toggle.json -o output/finite/toggle.json
cogant finite verify examples/finite_models/toggle.json output/finite/toggle.json
```

Compilation validates total transition and observation kernels before allocating
the immutable A/B/C/D artifact. `--max-entries` bounds dense allocation, and an
output path must be new. Verification checks source identity and every matrix
coefficient. See the [finite-model contract](../api/finite_models.md) for schema,
axes, exit codes, Python runtime use, and evidence limits.

### statespace

Compile semantic state space model.

```bash
cogant statespace <target>
cogant statespace ./my_repo
cogant statespace ./my_repo --output statespace.json
```

**Arguments:**
- `target`: Path to repository

**Options:**
- `--output, -o`: Output file

### process

Extract the pipeline / execution process model from a repository. Runs the pipeline without the `export` and `validate` stages so you get the process graph quickly.

```bash
cogant process <target>
cogant process ./my_repo
cogant process ./my_repo --no-dynamic
```

**Arguments:**
- `target`: Path to the repository whose execution / process model to extract. Default: `.`.

**Options:**
- `--no-dynamic`: Skip the dynamic-analysis enrichment stage (coverage + trace).

### export

Run `cogant export PATH_OR_BUNDLE --formats json,graphml --output-dir DIR`
to write graph exports and an `exports_manifest.json` recording the results.

### export-gnn

Re-export an existing bundle as JSON, Markdown, or both. The Markdown
report (`bundle.md`) summarises target, repository, static analysis, and
per-stage counts (graph, translate, statespace, validate, …) plus
source-commit metadata. The JSON output (`bundle.json`) is the verbatim
input bundle.

```bash
cogant export-gnn <bundle_path>
cogant export-gnn output/bundle.json
cogant export-gnn output/bundle.json --format all --output exports/
```

**Arguments:**
- `bundle_path`: Path to bundle JSON file

**Options:**
- `--output, -o`: Output directory
- `--format, -f`: Export format: `all` (default), `markdown`, `json`

### render

Generate interactive HTML site from bundle.

```bash
cogant render <bundle_path>
cogant render output/bundle.json
cogant render output/bundle.json --output html_site/
```

**Arguments:**
- `bundle_path`: Path to bundle JSON file

**Options:**
- `--output, -o`: Output directory

Creates:
- `index.html` - Overview page
- `graph/program_graph.html` - Interactive graph visualization
- `models/state_space.html` - State space visualization
- `models/process.html` - Process model Gantt chart
- `provenance/` - Lineage inspector
- `assets/` - CSS, JavaScript, data files

### visualize

Run `cogant visualize PATH_OR_RUN_DIR --format svg --output graph.svg` to
render one graph. Other formats include Mermaid, PNG, PDF and HTML.

### viz

Render review visualizations under a pipeline output directory. This rasterizes
diagram and graph artifacts to PNG files and also writes the artifact-first
inspection dashboard plus graphical abstract.

```bash
cogant viz <run_dir> [--layout-output | --no-layout-output]
cogant viz output/my_repo_run/ --layout-output
```

**Arguments:**

- `run_dir`: Directory containing `program_graph.json`, `.mermaid`, `.dot`, `.svg`, or other assets produced by analysis (walks recursively).

When the same directory contains multiple runs, use `--layout-output` to
read the graph and inference trace under `data/`, or `--no-layout-output`
to read those files at the run root. The batch runner passes the producing
layout to visualization and inspection. Without either flag, the CLI uses
automatic discovery for existing runs.

Uses [`cogant.viz.png.render_all_pngs`](https://github.com/ActiveInferenceInstitute/COGANT/blob/main/cogant/py/cogant/viz/png/orchestrator.py). On a saved run it writes refreshed images and the dashboard to `review/`, leaving the translation exports intact. In a directory without a saved bundle it writes beside the original inputs. See [verification after visualization](inspect_run.md#verify-after-visualization-and-publication).

### validate

Run validation checks on a bundle file or on a directory (run output, `gnn_package`, or hybrid). Implementation: [`py/cogant/cli/commands/export_validate.py`](https://github.com/ActiveInferenceInstitute/COGANT/blob/main/cogant/py/cogant/cli/commands/export_validate.py).

```bash
cogant validate <bundle_or_dir>
cogant validate output/bundle.json
cogant validate output/run_dir/                 # see routing table below
cogant validate output/gnn_package/            # directory that *is* a package
```

**Routing** (first match wins):

| Input | Behavior |
|-------|----------|
| **File** (e.g. `…/bundle.json`) | Lightweight JSON checks: `target`, `artifacts`, `stage_results`, empty `errors`. |
| **Directory** whose path **is** a GNN package (`manifest.json` + `model.gnn.md` at that path) | Full [`GNNValidator`](https://github.com/ActiveInferenceInstitute/COGANT/blob/main/cogant/py/cogant/gnn/validator.py): score, errors, warnings. |
| **Directory** containing `gnn_package/manifest.json` | Same GNN validator on `…/gnn_package/`. |
| **Directory** with **`bundle.json`** but no resolvable GNN package above | Same lightweight checks on `dir/bundle.json` (run-directory fallback). |
| **Directory** with neither `gnn_package/` nor `bundle.json` | Exit **2** with an error message. |

**Exit codes:** **0** — checks passed (bundle) or GNN package `valid`; **1** — bundle checks failed or GNN package invalid; **2** — path not found, or unusable directory layout.

**Bundle JSON checks** (file or `dir/bundle.json`):

- Bundle has `target`
- Bundle has `artifacts`
- Bundle has `stage_results`
- No entries in `errors`

**GNN package checks** include upstream headers and COGANT-specific sections.
The validator prints its score, errors and warnings. For an organized run
without a GNN package, pass `data/bundle.json` directly to check its structure.

**Troubleshooting:** Validating a **run directory** after `cogant translate` expects `gnn_package/` once the export stage built it (requires program graph, state-space model, process model, and semantic mappings dict on the bundle). If `gnn_package/` is missing, inspect `bundle.json` / stage artifacts for `export_warnings` and see [SPEC § Implementation status](../reference/README.md).

### inspect-run

Review a saved bundle without rerunning analysis. Supply a JSON file or a
run directory containing exactly one of `bundle.json` and `data/bundle.json`.
If both exist, pass the intended file explicitly. The same rule applies to
the baseline.

```bash
cogant inspect-run output/current
cogant inspect-run output/current --against output/baseline --format json
cogant inspect-run output/current --check-exports output/current --strict
```

Only `--check-exports` and `--baseline-exports` request reads of exported files.
See the [inspection guide](inspect_run.md) for comparison rules, exit codes
and report formats.

### diff

Compare two bundles or output directories and report drift. When both arguments are directories containing COGANT output (with `program_graph.json`, `semantic_mappings.json`, and/or `model.gnn.json`), the full [`cogant.cli.diff.diff_command`](https://github.com/ActiveInferenceInstitute/COGANT/blob/main/cogant/py/cogant/cli/diff.py) is invoked: it runs `DriftAnalyzer` and `CodebaseMetrics` and prints / writes a full markdown drift report. When both arguments are bundle JSON files, a lightweight shallow diff is shown.

```bash
cogant diff <path_a> <path_b>
cogant diff output/bundle_v1.json output/bundle_v2.json
cogant diff output/run_v1/ output/run_v2/ --output drift.md
```

**Arguments:**
- `path_a`: Baseline bundle JSON or output directory. Required.
- `path_b`: Current bundle JSON or output directory. Required.

**Options:**
- `--output, -o`: Write the full drift report to this markdown file.

### benchmark

Benchmark pipeline wall-clock performance over several runs. Prints average / min / max across `iterations`. The `export` and `validate` stages are skipped so the measurement focuses on the translation core rather than IO.

```bash
cogant benchmark <target>
cogant benchmark ./my_repo
cogant benchmark ./my_repo --iterations 5 --no-dynamic
```

**Arguments:**
- `target`: Path of the repository to benchmark. Default: `.`.

**Options:**
- `--iterations, -n`: Number of independent pipeline runs to time. Default: `3`.
- `--no-dynamic`: Skip the dynamic-analysis enrichment stage (coverage + trace). Use this to measure pure static-analysis throughput.

### changed

List files changed since a git ref — the incremental-analysis helper. Emits a warning and exits non-zero when the target is not a git working tree.

```bash
cogant changed <path>
cogant changed ./my_repo --since HEAD~3 --python-only
cogant changed ./my_repo --output changed.txt
```

**Arguments:**
- `path`: Repository path (must be a git working tree). Default: `.`.

**Options:**
- `--since, -s`: Git ref to compare against. Default: `HEAD~1`.
- `--python-only`: Only list changed Python files.
- `--source-only`: Only list changed source files in known languages.
- `--output, -o`: Write the list of changed files to this path (one per line).

### explain

Explain *why* a given node was assigned its Active Inference role. Runs the static pipeline (ingest → static → normalize → graph → translate) against `repo_path`, resolves `node_name` to a concrete node in the program graph, then asks every registered translation rule whether it fired on that node and why.

```bash
cogant explain <repo_path> <node_name>
cogant explain ./my_repo MyService.handle_request
cogant explain ./my_repo handle --format json
```

**Arguments:**
- `repo_path`: Path to the repository to analyze. Required.
- `node_name`: Node name (or substring) to explain. Required.

**Options:**
- `--format, -f`: Output format: `text` (rich console) or `json`. Default: `text`.

**Resolution order** for `node_name`: exact case-sensitive match → exact case-insensitive match → shortest case-insensitive substring match. If nothing matches, the CLI prints a sample of up to 25 candidate node names and exits non-zero.

**Exit codes:** `0` success; `1` pipeline / IO errors; `2` when the node name cannot be resolved.

### reverse

Synthesize a Python package from a GNN markdown file.

```bash
cogant reverse <gnn_file>
cogant reverse output/gnn_package/model.gnn.md --output synthesized/
cogant reverse output/model.gnn.md --json
```

**Arguments:**
- `gnn_file`: Path to a GNN markdown file produced by COGANT (or any conforming emitter). Required.

**Options:**
- `--output, -o`: Directory where the synthesized Python package will be written. Default: `reverse_output`.
- `--json`: Print a machine-readable JSON summary instead of the Rich table.

### roundtrip

Verify forward-reverse-forward roundtrip invariants. Accepts either a GNN markdown file or a repository directory.

```bash
cogant roundtrip <target>
cogant roundtrip ./my_repo --threshold 0.8 --keep-tmp
cogant roundtrip output/model.gnn.md --json
cogant roundtrip ./my_repo --output output/my_repo/roundtrip
```

**Arguments:**
- `target`: Either a GNN markdown file or a repository directory to round-trip. Required.

**Options:**
- `--output, -o`: Directory where intermediate GNN + synthesized package are stored.
- `--threshold`: Minimum `role_preservation_score` for the roundtrip to be flagged `ROLE_PRESERVED`. Default: `0.5`.
- `--json`: Print a JSON summary of the round-trip instead of the Rich table.
- `--keep-tmp`: Preserve the synthesized package on disk for inspection.

When `--output` is supplied, COGANT also writes `metrics.json` in that
directory. The file records the same machine-readable payload as `--json`,
including `roundtrip_status`, role preservation, matrix, structural, shape-parity, threshold, artifact
paths, role-confusion rows, role edit distance, a dashboard-facing
`graph_edit_distance` field, generated-code compile/test status, and warnings
for downstream dashboards and `run_all.py` reports. The current
`graph_edit_distance` value is a transparent role-multiset edit-distance proxy;
structural graph/GNN side-by-side diffs are tracked separately in the visual
inspection dashboard.

### plugin

Manage and inspect COGANT plugins. A Typer command group with two subcommands.

```bash
cogant plugin list
cogant plugin info <name>
```

**Subcommands:**
- `plugin list`: List all discovered COGANT plugins.
- `plugin info <name>`: Show detailed information about a specific plugin. `name` is required.

### migrate

Migrate GNN files to the current header form. A Typer command group whose single subcommand is itself named `migrate` (so the full invocation is `cogant migrate migrate <path>`). The rewrite changes the old `GNN v2.0.0` value under `## GNNVersionAndFlags` to `GNN v1` and ensures `cogant_schema: 2.0.0` appears under `## ModelParameters`; a file that already uses the current form is left byte-identical.

```bash
cogant migrate migrate <path>
cogant migrate migrate output/model.gnn.md --dry-run
```

**Subcommand `migrate`:**
- `path`: Path to GNN markdown file to migrate. Required.
- `--dry-run`: Report the rewrite without modifying the file.

### upstream-gnn

Run selected steps of the [pinned upstream GNN implementation](../evaluation/GNN_UPSTREAM_AUDIT_SURFACE.md#pinned-upstream-release)
against an existing `gnn_package/`. This command requires the optional
`upstream` extra. The bridge runs one `python -m gnn.main --only-steps …`
invocation and passes its skip list explicitly. The default excludes setup,
upstream tests, render and execute.

```bash
cogant upstream-gnn output/gnn_package
cogant upstream-gnn output/gnn_package --output-dir output/upstream
cogant upstream-gnn output/gnn_package --only-steps 3,5,6 --frameworks pymdp,rxinfer
cogant upstream-gnn output/gnn_package --skip-steps 1,2,11,12,13 --verbose
```

**Arguments:**
- `package_dir`: Path to a `gnn_package/` directory (typically produced by `cogant translate`), or a parent directory containing one. Required.

**Options:**
- `--output-dir, -o`: Where upstream artifacts are written (per-step `<step>_output/`, `00_pipeline_summary/`, `upstream_pipeline.log`, `upstream_pipeline_summary.json`). Default: `output/upstream_pipeline`.
- `--only-steps`: Comma-separated step indices `0`–`24` to run (the numeric prefix of each upstream script).
- `--skip-steps`: Comma-separated step indices to skip. The default excludes steps `1,2,11,12`. Use `--skip-steps ""` to clear the exclusions.
- `--frameworks`: Render/execute targets forwarded to upstream (default `lite`; e.g. `all`, `pymdp,rxinfer`).
- `--llm-model`: `OLLAMA_MODEL` for upstream step 13, set only in the upstream child environment.
- `--verbose, -v`: Forward `--verbose` to the upstream invocation.

The same wiring is also exposed as opt-in flags on `cogant translate`, `cogant analyze`, and `cogant validate` via `--upstream-gnn-pipeline` (and the matching `--upstream-gnn-only-steps` / `--upstream-gnn-skip-steps` / `--upstream-gnn-frameworks` / `--upstream-gnn-llm-model` knobs); see `cogant translate --help` for the full surface.

**Exit codes:** `0` on success; `1` if upstream is unavailable or any requested step is not successful (including `NOT_RUN` steps upstream never planned); `2` if the package directory or `model.gnn.md` is missing.
