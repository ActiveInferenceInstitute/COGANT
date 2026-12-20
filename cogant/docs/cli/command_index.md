## Command index

Run `cogant --help` to list the direct commands and groups in your installation.
Use `cogant COMMAND --help` for argument names and defaults.

| Command | Purpose |
|---------|---------|
| `init` | Initialize a new COGANT project (guided first-time setup; optional `--check`, `--run`). |
| `doctor` | Diagnose the COGANT runtime environment (Python, deps, Rust backend, tree-sitter, git). |
| `scan` | Scan a repository and print a quick summary (table or JSON). |
| `extract-static` | Summarize Python modules and symbols. Use `--output` to export artifacts. |
| `extract-dynamic` | Run dynamic analysis (coverage databases, runtime traces). |
| `graph` | Build and summarise the program dependency graph. |
| `translate` | Full pipeline: ingest → static → normalize → graph → dynamic → translate → statespace → process → export → validate. |
| `analyze` | Run the analysis pipeline with optional incremental reuse of an unchanged snapshot. |
| `infer` | Run the matrices from a GNN model and produce an [inference trace](../api/inference.md). |
| `statespace` | Compile an Active Inference state-space model (S, O, A, π). |
| `process` | Extract the pipeline / execution process model from a repository. |
| `export-gnn` | Re-export an existing bundle as JSON, a Markdown summary or both. |
| `render` | Render an interactive HTML site from a bundle. |
| `viz` | Rasterize every Mermaid / SVG / dot / network artifact under a run directory to PNG. |
| `validate` | Check the structure of a saved bundle or validate a GNN package. |
| `inspect-run` | [Inspect a saved run](inspect_run.md), compare a baseline and optionally verify exported files. |
| `diff` | Compare two bundles or output directories and report drift (full markdown drift report for directories). |
| `changed` | List files changed since a git ref (incremental analysis helper). |
| `explain` | Explain *why* a node was assigned its Active Inference role. |
| `benchmark` | Benchmark pipeline wall-clock performance over several runs. |
| `analyze-static` | Run only the static-analysis stages and report findings. |
| `analyze-graph` | Load or build a program graph and report metrics, centrality, cycles and hotspots. |
| `visualize` | Render a graph as Mermaid, PNG, SVG, PDF or HTML. |
| `export` | Write graph exports and a manifest for the requested formats. |
| `reverse` | Synthesize a Python package from a GNN markdown file. |
| `roundtrip` | Measure role preservation and check strict structural invariants separately. |
| `version` | Print the COGANT version and exit. |
| `upstream-gnn` | Re-run the Active Inference Institute 25-step upstream GNN pipeline (`python -m gnn.main`, optional `upstream` extra) on an existing `gnn_package/` directory. |
| `finite` | [Compile and verify authored finite models](../api/finite_models.md) with `finite compile` and `finite verify`. |
| `plugin` | Manage and inspect COGANT plugins (subcommands: `list`, `info`). |
| `migrate` | Use `cogant migrate migrate PATH` to update the GNN header. |

See [Commands](commands.md) for examples and [CLI reference](../cli_reference.md) for options and exit codes.
