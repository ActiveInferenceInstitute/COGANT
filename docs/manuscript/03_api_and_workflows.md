# API and Workflows {#sec:03-api-and-workflows}

This section describes the programmatic surface that the shipped Python package exposes in practice, aligned with `../cogant/docs/api/README.md` and the inventory-style notes under `../cogant/docs/reference/`. It is **not** an empirical benchmark section; COGANT does not ship comparative timing claims in the manuscript layer. Instead, it records the **surface area** users can rely on: two complementary entry points (a Session for stepwise work and a Pipeline for batch runs), the Bundle accessors that expose their artifacts, a command-line interface, and a Review API for human-in-the-loop curation.

**Scope snapshot.** For what is implemented, staged, or omitted in v{{VERSION}} (Rust paths, optional parsers, CLI flags), treat the package implementation-status table under `../cogant/docs/reference/` as the live boundary; if this section lags a release, follow the package table first.

## End-to-end data flow

```mermaid
flowchart TB
  subgraph sourceRoute [Repository_analysis]
    direction LR
    SE[Session] --> DAG[ingest_to_validate_DAG]
    PR[PipelineRunner] --> PC[PipelineConfig]
    PC --> DAG
    DAG --> BU[Bundle]
    BU --> GP[gnn_package]
  end
  subgraph finiteModels [Authored_finite_models]
    direction LR
    FS[FiniteModelSpec] --> FC[compile_finite_model]
    FC --> FM[FiniteModel]
    FS --> VF[verify_finite_model]
    FM --> VF
    FM -->|matrix_copies| RT[AgentRuntime]
  end
  sourceRoute ~~~ finiteModels
```

*Repository analysis and authored finite-model construction. Verification compares the declaration with its artifact; runtime handoff copies the matrices.*

`Session` exposes stepwise methods (`extract_static`, `build_graph`, …) up to `export_all`; `PipelineRunner` executes the full ingest-to-validate DAG — including the `validate` gate that the stepwise `Session` path does not run — under one `PipelineConfig`. Exported files (`model.gnn.md`, JSON companions, `manifest.json`) materialize under the configured output tree. The authoritative command and flag list lives in `../cogant/docs/cli/README.md`.

## Session-oriented workflow

Use `Session` for interactive exploration, notebook-driven debugging, and incremental re-runs where you want to materialize each stage's output as a Python attribute. It is the right choice when a user wants to inspect intermediate artifacts between stages, iterate on a single repository in a notebook, or debug a specific extraction step without committing to a full scripted run. Each call returns control to the caller so that the graph, mappings, or state-space model can be examined before the next stage is invoked.

`Session.from_target` accepts a local path or URL, then supports a stepwise workflow:

- `extract_static` — AST-oriented extraction for supported languages.
- `extract_dynamic` — traces and coverage when inputs exist.
- `build_graph` — program graph construction.
- `translate_to_gnn` — Generalized Notation Notation (GNN) representation.
- `compile_state_space` — behavioral model when the pipeline has sufficient data.
- `export_all` — writes JSON artifacts under a chosen output directory.

This path suits interactive notebooks and incremental debugging.

## Pipeline-oriented workflow

Use `PipelineRunner` for scripted, reproducible batch runs where all stages are configured up front and the end-state is a single `Bundle`. It is the right choice when a user wants to process many repositories with a fixed configuration, wire COGANT into CI, or make ordered stage execution and plugin settings explicit enough to review. Because the whole run is described by a single `PipelineConfig`, it can be checked into version control and replayed without manual intervention on the same inputs and environment.

`PipelineRunner` with `PipelineConfig` runs an ordered list of {{STAGE_COUNT}} stages (`ingest`, `static`, `normalize`, `graph`, `dynamic`, `translate`, `statespace`, `process`, `export`, `validate`). The `dynamic` stage is optional (`PipelineConfig.skip_dynamic` or `--no-dynamic` CLI flag) and merges coverage/traces to enrich confidence and mappings. Configuration can skip stages, supply dynamic evidence paths, set `output_dir`, verbosity, and dry-run mode. Results aggregate into a **Bundle** with `stage_results`, error lists, and accessors described below.

On an incremental run, COGANT checks the Git reference, input snapshot, effective configuration and exported files. A cache hit restores the serialized bundle. Python callers that need live graph objects should run the pipeline without reuse. A source change or a modified export triggers a full analysis so that unchanged modules still contribute to the graph. The tests in `cogant/tests/unit/test_incremental_full_hit_requires_exported_outputs.py` exercise this distinction.

## Bundle accessors

The bundle API exposes stage summaries and convenience render/export helpers, including:

- `repo_summary`, `program_graph`, `state_space_model`, `process_model`
- `gnn_markdown` — compact markdown summary built from `stage_results["translate"]`
- `validation_report`
- `render_site` — static HTML site with graph and model views
- `to_json` / `save_json`

For Generalized Notation Notation artifacts with upstream headers and COGANT-specific sections (`model.gnn.md` plus companion JSON), use the export outputs documented in `../cogant/docs/export/README.md`; `Bundle.gnn_markdown()` is intentionally a lightweight report surface.

## Command-line interface

The CLI entry point (`cogant.cli.main`) exposes direct commands and command groups (`cogant --help`). The high-traffic paths are `cogant translate` (full pipeline, equivalent to `cogant analyze`; accepts `--incremental <git-ref>` for checked reuse of prior results), `cogant validate`, `cogant reverse`, `cogant roundtrip`, and `cogant doctor` (environment diagnostics). Other commands cover scanning (`scan`, `extract-static`, `extract-dynamic`, `graph`), compilation (`statespace`, `process`, `finite`), re-export (`export-gnn`, `export`), static/graph analytics (`analyze-static`, `analyze-graph`), visualization (`render`, `viz`, `visualize`, `diff`), review (`explain`), upstream interop (`upstream-gnn` — drives the upstream `generalized-notation-notation` 25-step pipeline against an existing `gnn_package/`, also exposed as `--upstream-gnn-pipeline` on `translate` / `analyze` / `validate`), and lifecycle management (`init`, `plugin`, `migrate`, `benchmark`, `changed`). Exact flags live in `../cogant/docs/cli/README.md` and `../cogant/docs/cli_reference.md`; the manuscript does not duplicate them to avoid drift.

`cogant finite compile` accepts an authored finite-model declaration;
`cogant finite verify` compares its compiled artifact against that declaration.
These commands expose the model-construction contract in
@sec:02-03-explicit-finite-models without running repository analysis. Python
callers use `compile_finite_model` and hand independent matrix copies to the
runtime through `FiniteModel.to_runtime()`.

**Per-command stage coverage.** Not every
subcommand exercises all {{STAGE_COUNT}} runner stages. `cogant translate` and
`cogant analyze` (default form) run the full sequence enforced by
`cogant.pipeline.RUNNER_STAGES` (and pinned by
`tools/audit_stage_list.py`). `cogant explain` runs the
*minimal-pipeline* path
`ingest → static → normalize → graph → translate` (no `dynamic`,
`statespace`, `process`, `export`, `validate`); this is documented in
its CLI docstring (`py/cogant/cli/explain.py`). `cogant statespace`
runs `static → graph → translate → statespace` and prints a count.

`cogant validate` operates on existing artifacts. A bundle file receives
structural checks for its target, artifacts, stage results and errors. A GNN
package, supplied directly or found inside a run directory, receives the
package validator’s checks. Neither path requires a new source analysis.

When a directory contains results from several runs, select the layout used
for the current translation. The batch runner carries that choice into
`cogant viz` and the inspection dashboard. To check a plotted trajectory,
compare the source, matrix and trace digests in
`figures/inference_trace.figure.json` with the run manifest.

## Review API

`ReviewAPI` supports interactive curation: load a bundle, present mappings, accept, reject, or edit, then save a curated bundle. This closes the loop when human review is part of the ML dataset construction.
