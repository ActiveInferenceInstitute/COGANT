# COGANT

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.20705351.svg)](https://doi.org/10.5281/zenodo.20705351)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Public home: <https://github.com/ActiveInferenceInstitute/COGANT> · Earlier manuscript deposit: [10.5281/zenodo.20705351](https://doi.org/10.5281/zenodo.20705351) (manuscript series: [10.5281/zenodo.20705350](https://doi.org/10.5281/zenodo.20705350)). The current computational artifact is identified by its Git commit.

Codebase-to-GNN translation — **package** under [`cogant/`](cogant/), **manuscript** under [`docs/manuscript/`](docs/manuscript/). This checkout is self-contained at the COGANT project root; when linked into `docxology/template`, the same tree is expected to appear at `projects/working/cogant/` and be rendered with the lifecycle-qualified project name `working/cogant`. See [`PROMOTION.md`](PROMOTION.md) for the render-location checklist.

Top-level [`src/`](src/), [`tests/`](tests/), and [`pyproject.toml`](pyproject.toml)
form a tiny compatibility shell for the parent `docxology/template` project
discovery contract. The actual installable COGANT package remains the nested
[`cogant/`](cogant/) tree.

## Contents

- [Documentation](#documentation)
- [Status](#status)
- [Location matrix](#location-matrix)
- [Explicit finite state-space models](#explicit-finite-state-space-models)
- [Execute exported GNN matrices](#execute-exported-gnn-matrices)
- [Manuscript variables (madlib)](#manuscript-variables-madlib)
- [Batch outputs (`run_all`)](#batch-outputs-run_all)
- [Setup — eval submodules](#setup--eval-submodules)
- [Tests](#tests)
- [See also](#see-also)
- [InstituteOS sidecar](#instituteos-sidecar)

## Documentation

The complete documentation ships with the package. Start at the
[documentation index](docs/README.md) for a map of every area, or jump straight
to the [docs site home](cogant/docs/index.md):
[Installation](cogant/docs/getting-started/installation.md) ·
[Quickstart](cogant/docs/getting-started/quickstart.md) ·
[CLI reference](cogant/docs/cli_reference.md) ·
[Inspect and compare saved runs](cogant/docs/cli/inspect_run.md) ·
[FAQ](cogant/docs/faq.md).

## Status

- **Works offline once installed:** the forward pipeline, CLI, export formats,
  finite-model compilation, and GNN validation are the supported surface today.
- **Not yet published:** COGANT is not on PyPI — install from source
  (run `uv sync --directory cogant` from this project root with Python 3.12+).
- **Needs network:** the default `run_all` batch shallow-clones two small public
  repos, and the optional upstream GNN conformance lane fetches a pinned external
  checkout (only when `COGANT_ENABLE_UPSTREAM_GNN` is set and the `upstream` extra
  is installed).
- **Needs extra setup:** the quantitative evaluation pipeline reads 12 vendored
  git submodules under [`cogant/evaluation/eval_repos/`](cogant/evaluation/eval_repos/)
  (`git submodule update --init --recursive`); empty checkouts make benchmarks
  skip rather than fail.
- **Authoritative completeness check:** [`tools/release_gate.py`](tools/release_gate.py)
  and the manuscript audits, run from this project root.

## Location matrix

| Context | COGANT project root | COGANT package root | Notes |
| --- | --- | --- | --- |
| Working sidecar checkout | `<cogant-sidecar>` | `<cogant-sidecar>/cogant` | Current local checkout; run project-local commands here. |
| Parent-template render path | `<template-checkout>/projects/working/cogant` | `<template-checkout>/projects/working/cogant/cogant` | Created by the sidecar/template linker; render with `--project working/cogant`. |

In this documentation, **COGANT project root** means the directory containing this README, `run_all.py`, `tools/`, `scripts/`, `docs/manuscript/`, and the nested package directory. **COGANT package root** means the inner [`cogant/`](cogant/) directory containing `pyproject.toml`, `py/cogant/`, package tests, docs, and Rust crates.

## Explicit finite state-space models

Alongside repository analysis, COGANT compiles authored finite state/action and
observation tables into A/B/C/D matrices and checks every declared coefficient.
The [finite-model guide](cogant/docs/api/finite_models.md) explains complete state
configurations, stochastic kernels, resource limits, and the agent-runtime handoff.
Its construction and reference-checking design draws on a
[pinned review of Handwired](cogant/docs/rnd/handwired.md).

GNN maintains a [downstream adoption guide](https://github.com/ActiveInferenceInstitute/Generalized_Notation_Notation/blob/main/docs/gnn/integration/downstream_adoption.md) for repositories that consume the notation.

From this project root:

```bash
uv run --directory cogant cogant finite compile examples/finite_models/toggle.json -o output/finite/toggle.json
uv run --directory cogant cogant finite verify examples/finite_models/toggle.json output/finite/toggle.json
```

In the [toggle declaration](cogant/examples/finite_models/toggle.json), the
initial state is `off`. The `toggle` action moves it to `on`, where the
observation is `lit`. Open `cogant/output/finite/toggle.json` to inspect the
compiled model. Verification reports `"passed": true`, 16 entries checked and
zero mismatches. That comparison tests fidelity to the authored tables.
The separate translation example below derives a candidate model from code.

## Execute exported GNN matrices

From this project root:

```bash
uv run --directory cogant cogant translate examples/control_positive/calculator -o output/calculator --no-dynamic --layout-output
uv run --directory cogant cogant infer output/calculator/gnn_package/model.gnn.md --steps 8 -o output/calculator/data/inference_trace.json
```

The [inference guide](cogant/docs/api/inference.md) describes supplied observations,
source-bound traces, action scores, admission limits, and native trajectory figures.
The batch runner performs this inference step for each enabled target.
It passes the same layout to visualization and inspection. To regenerate
the figures above, use `uv run --directory cogant cogant viz output/calculator --layout-output`.
For a flat run, use `--no-layout-output` instead.

## Manuscript variables (madlib)

Run these from the COGANT project root:

```bash
# 1. Regenerate METRICS.yaml from live test + benchmark runs.
uv run --directory cogant python ../tools/regenerate_metrics.py

# 2. Build manuscript_variables.json + output/manuscript/ + output/figures/.
uv run python scripts/z_generate_manuscript_variables.py

# 3. Validate local links + manuscript structure.
uv run --directory cogant python docs/verify_manuscript_links.py
uv run python tools/audit_manuscript_crossrefs.py
uv run python tools/audit_manuscript_citations.py
uv run python tools/audit_manuscript_numbers.py
```

When linked under the parent template as `projects/working/cogant/`, also run from the template root:

```bash
uv run python -m infrastructure.validation.cli markdown projects/working/cogant/docs/manuscript/
uv run python -m infrastructure.validation.cli markdown projects/working/cogant/output/manuscript/
```

Audit drift-sensitive docs and stubs:

```bash
uv run python tools/audit_docs_constants.py
uv run python tools/audit_folder_docs.py
uv run --directory cogant python ../tools/audit_stage_list.py
uv run python tools/audit_manuscript_crossrefs.py
uv run python tools/audit_manuscript_citations.py
uv run python tools/audit_manuscript_numbers.py
uv run --directory cogant python ../tools/audit_manuscript_module_refs.py
uv run python tools/check_coverage_table.py --strict
uv run python tools/check_metrics_fresh.py --fail-on-dirty
```

`tools/audit_stage_list.py` enforces `RUNNER_STAGES` vs. doc/CLI drift. `tools/audit_manuscript_module_refs.py` verifies every backticked `cogant.*` module/attribute cited in the manuscript still resolves in the installed package (run it from the inner `cogant/` env so the package's dependencies are importable); it catches references to deleted modules such as the former `cogant.viz.png_export`. `tools/check_metrics_fresh.py --fail-on-dirty` is a release gate that refuses uncommitted metric provenance.

**Coverage table (`{#tbl:coverage-stmt-modules}`).** Per-module `Stmts` / `Cover` rows in [`docs/manuscript/06_04_tests_mutation_and_benchmarks.md`](docs/manuscript/06_04_tests_mutation_and_benchmarks.md) are hand-copied from `coverage report`. After `uv run pytest tests/ --cov=py/cogant` in [`cogant/`](cogant/) (inner package root), run `uv run python tools/check_coverage_table.py` from this project root to compare the table to the report; use `--strict` to fail on drift. See [`docs/manuscript/AGENTS.md`](docs/manuscript/AGENTS.md) and [`PROMOTION.md`](PROMOTION.md).

Rendering uses `output/manuscript/` when present. The repository-local render
entry point is `scripts/render_manuscript.py`; it injects the variables,
validates the figure registry against the generated files, and runs one
pandoc command:

```bash
uv run --directory cogant python ../scripts/render_manuscript.py
```

Missing figure sources fail before rendering; generate them with
`cd cogant && uv run python ../run_all.py --targets calculator,flask_app`. Parent
template rendering (`scripts/pipeline/stage_03_render.py --project working/cogant`) still
applies when this tree is linked under `projects/working/cogant/`.

The same generator refreshes manuscript figures under `output/figures/` by
copying curated real run PNGs from `cogant/output/` (program graph,
state-space factor graph, A/B/C/D matrices, upstream GNN visualization, and
the roundtrip batch Gantt). After a new `run_all.py` batch, re-run step 2
above or run `uv run python tools/manuscript_figures.py --strict` to fail if
any publication figure is missing.

## Batch outputs (`run_all`)

Configurable orchestration at the project root (same level as this file):

- **`run_all.sh`** — resolves the project root (works from here or from inner [`cogant/`](cogant/)), then `cd` into the inner package and `uv run python ../run_all.py`
- **`run_all.py`** — reads **`run_all.json`** (optional; else built-in defaults), runs `cogant translate` → `scan`/`graph` → `export-gnn` → `infer` → `render` → `viz` → **`validate`** (full COGANT GNN package validation; the optional upstream `gnn` check runs only when `COGANT_ENABLE_UPSTREAM_GNN` is truthy and the `upstream` extra is installed, and `steps.validate_no_upstream_gnn` forces it off) per target
- **`run_all.example.json`** — copy to `run_all.json` and set `targets` / `steps`

**Per-target output folders:** everything for one run goes under **`<output_root>/<target_id>/`** (`data/bundle.json`, `gnn_package/`, `site/`, `figures/` PNGs, `diagrams/`, `analysis/`, `exports/`, `roundtrip/`, `reports/run_summary.md`). The shipped [`run_all.json`](run_all.json) and built-in no-config defaults set `output_root: "cogant/output"`, so corpus runs land at `cogant/output/<target_id>/`; the minimal [`run_all.example.json`](run_all.example.json) sets `output_root: "output"` for project-root-relative smoke tests. A **`<output_root>/run_manifest.json`** records top-level metadata (`started_at`, `staging_root`, `package_root`, `output_root`, `dry_run`) and a **`targets`** array: each entry has `id`, `run_dir`, `commands` (list of `{cmd, step, exit, wall_time_s}`), and for `path`/`git_url` targets the fields described in `run_all.py` (`path`, `absolute_target`, `git_url`, `source_dir`, …). **`summary`** includes `total_wall_time_s`, `target_count`, and `failed_steps` (step labels when a non-zero exit was recorded). A cross-target **`<output_root>/summary.md`** + **`<output_root>/summary.json`** is written at the end with real per-target counts (nodes, edges, mappings), score, GNN-package file count, and presence flags for each layout subdirectory.

**Logging:** `+` command lines go to stdout (or append to `--log`); timestamped `[run_all …]` lines go to stderr (and duplicate to `--log` when set). Each target prints a `=== target …` banner before work (including `git clone` for remotes). Non-dry runs record per-step wall time and exit status; failed captured commands append an output tail. Use `./run_all.sh --dry-run` to list commands without executing.

**Batch dashboard (`<output_root>/dashboard/`).** When `steps.batch_dashboard` is on (default), `run_all` finishes by invoking [`scripts/batch_dashboard.py`](scripts/batch_dashboard.py), which calls `cogant.viz.batch_dashboard.BatchDashboardGenerator` against the just-written manifest. It writes corpus-stratified target metrics, parser/fallback summaries, roundtrip status counts, artifact-completeness flags, `summary.csv`, `metrics_per_target.json`, `dashboard.md`, and Mermaid artifacts. Re-run manually any time:

```bash
uv run --directory cogant python ../scripts/batch_dashboard.py \
    --output-root cogant/output
```

The default `steps.inference: true` executes eight steps from each exported
`gnn_package/model.gnn.md` and writes `data/inference_trace.json` for organized
runs or `inference_trace.json` beside a flat bundle. Manifest and
summary entries record its source, matrix and trace SHA256 digests, step count,
mode and policy horizon. The summary verifies the trace against the current GNN.
These are model rollouts with modal predicted observations and one-step
risk-plus-ambiguity policy scores. Failed translation or GNN export stops that
target; previous output files remain on disk but are not admitted as current
results.

Full reference: [`cogant/docs/reference/batch_dashboard.md`](cogant/docs/reference/batch_dashboard.md). Opt out for a single batch via `"steps": { "batch_dashboard": false }` in `run_all.json`.

**Defaults (no `run_all.json`):** all three shipped [`examples/control_positive/`](cogant/examples/control_positive/) fixtures (`calculator`, `event_pipeline`, `flask_mini`) plus two small public repos cloned with shallow `git` into **`<output_root>/<target_id>/_git_source/`** (`remote_itsdangerous`, `remote_markupsafe`). The built-in default `output_root` is `cogant/output`; the example config uses `output`. Set `"remote": { "refresh": true }` in JSON to delete and re-clone; `"git_ref"` optional per target.

Optional `manuscript.enabled` runs `scripts/z_generate_manuscript_variables.py` into `output/` (variables + injected manuscript + copied manuscript figures), not under per-target run directories.

```bash
chmod +x run_all.sh
./run_all.sh --dry-run
./run_all.sh
```

Equivalent: `cd cogant && uv run python ../run_all.py --config ../run_all.json`

## Setup — eval submodules

Quantitative benchmarks under [`cogant/evaluation/`](cogant/evaluation/) read 12 third-party Python repositories vendored as git submodules under [`cogant/evaluation/eval_repos/`](cogant/evaluation/eval_repos/). Fresh clones leave them empty; populate them with either of:

```bash
git clone --recurse-submodules https://github.com/ActiveInferenceInstitute/COGANT.git
# or, for an existing clone:
git submodule update --init --recursive cogant/evaluation/eval_repos
```

Empty checkouts make benchmarks skip rather than fail, so this step is only required when running the evaluation pipeline. See [`cogant/evaluation/eval_repos/AGENTS.md`](cogant/evaluation/eval_repos/AGENTS.md) for per-submodule details.

## Tests

Every check runs through one entry point at the project root; the `CI` workflow
is written to invoke the same arms, so a command exists in exactly one place
([`docs/guides/RUN_GUIDE.md`](docs/guides/RUN_GUIDE.md) maps jobs to arms and records their
measured wall time):

```bash
python run_gate.py --list                    # arms and required extras
python run_gate.py --prepare lint types      # install required extras and check code
python run_gate.py --prepare test-fast       # one uv sync, then the default test arm
python run_gate.py all                       # everything
```

**Hosted CI is currently unavailable.** GitHub Actions is unavailable for the
organization, so the workflow does not run. Until hosted runs return, the merge
evidence is a local `python run_gate.py all` on the exact commit being merged.
When hosted Actions return, ordinary pull requests run only `static`,
`typecheck` and the path-filtered `gnn-conformance` job; `test`, `rust-build`,
`clean-wheel` and `pre-commit` run on pushes to `main`, the weekly schedule,
`workflow_dispatch`, or a pull request labeled `ci:full`. `metrics.yml` is
push/schedule/dispatch only and `metrics-fresh.yml` covers pull requests.

The installable package suite lives in the inner [`cogant/`](cogant/) package root (the tests run there pick up `cogant/py/cogant/`):

```bash
uv run --directory cogant pytest tests/ -q                                   # full suite
uv run --directory cogant pytest tests/unit/test_finite_models.py --no-cov   # toggle and related models
uv run --directory cogant pytest tests/ -q -m "not slow" --no-cov            # fast pass
```

The top-level compatibility shell under [`tests/`](tests/) has its own small suite (`uv run python -m pytest -q tests`); it exercises the manuscript tooling in `tools/` rather than the package.

## See also

- [`docs/manuscript/README.md`](docs/manuscript/README.md) — section index and validation commands
- [`cogant/README.md`](cogant/README.md) — package overview
- [`cogant/CONTRIBUTING.md`](cogant/CONTRIBUTING.md) — contribution guidelines and development setup
- Package tests and coverage policy: `cogant/pyproject.toml` (`pytest` defaults, `[tool.coverage.*]`)

## InstituteOS sidecar

This repository carries a committed [`.aii/`](.aii/README.md) sidecar with curated
InstituteOS metadata (`aii-sidecar/v1`): category, maturity, ecosystem relations,
key artifacts, provenance, and portable tasks. Internal InstituteOS tooling
reads it. The sidecar does not affect the project's build or runtime.

## Active Inference Skills

See the [repository skill bundle](skills/README.md) for portable procedures, their source revisions, and installation instructions.
