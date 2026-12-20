# COGANT — Codebase-to-GNN Translation Engine

> **Translate software repositories into Active Inference generative models.**

COGANT converts Python, JavaScript, TypeScript, Rust, and Go codebases into
[Active Inference Institute](https://activeinference.org/) **Generalized Notation Notation (GNN)**
state-space models — complete with A/B/C/D probabilistic matrices, Markov blanket
partitions, and principled free-energy derivations.

Current release: **v0.8.0** (2026-10-27). **Tests:** run `uv run pytest tests/ -q` from this package root for the live count (skips/xfails vary by environment). **Coverage:** the line gate lives in `pyproject.toml` (`--cov-fail-under=89`, `branch = false`, omit rules for optional/static paths); run the suite with coverage for the current percentage instead of copying a number into docs. **`evaluation/METRICS.yaml`** (regenerated from the COGANT project root via `uv run --directory cogant python ../tools/regenerate_metrics.py`) holds manuscript-facing numbers and may lag the live suite — see `mypy_strict_errors`, `ruff_violations`, and `python_source_files` there for current counts; run `MYPYPATH=py uv run mypy --package cogant` and `uv run ruff check py/cogant/` for a live read. **Round-trip reporting now separates role preservation from strict structural isomorphism** via `roundtrip_status`.

---

## What it does

```text
repo/ ──[ingest]──► ProgramGraph ──[translate]──► SemanticMappings ──[statespace]──► GNN
  V=nodes            22 declarative rules             HIDDEN_STATE,                A/B/C/D
  E=typed edges      fixpoint to convergence          OBSERVATION,                 matrices
                                                      ACTION, POLICY, ...
```

- **Forward path**: source code → program dependence graph → fixpoint translation → semantic
  mappings → compiled state space → GNN markdown bundle (AII-spec compliant).
- **Explicit finite models**: `cogant finite compile` lowers authored state/action
  and observation tables into A/B/C/D matrices; `cogant finite verify` checks every
  coefficient and its source identity. These models use declared complete states
  and can run through `AgentRuntime`. See [the finite-model guide](docs/api/finite_models.md).
- **Reverse path**: `py/cogant/reverse/` synthesizes a runnable Python package from any GNN
  bundle and is exposed through the top-level `cogant reverse` and `cogant roundtrip` CLI
  subcommands. The v0.8.0 contract reports `STRUCTURALLY_ISOMORPHIC`, `ROLE_PRESERVED`,
  `DRIFT`, or `FAILED`; the current native ledger is role-preserved for 24 of 24 targets at the configured threshold, with
  no strict structural-isomorphism matches.
- **Incremental mode**: `cogant analyze --incremental <git-ref>` (or
  `PipelineConfig.incremental_since`) reuses the cached run when nothing changed and its outputs
  exist. The retained timing artifacts do not establish a current matched cold/warm speedup. Any source change
  re-analyses the full snapshot, so the model never drops unchanged files.
- **Packaged demo server**: `cogant.server.app` exposes HTTP endpoints including `/health`
  and `/translate`; a packaged `Dockerfile` (python:3.12-slim + uv, `EXPOSE 8080`) and
  `docker-compose.yml` make it runnable as a container. The default server is loopback-only;
  non-loopback binds require an auth token, and the service remains a local analysis boundary,
  not a sandbox for arbitrary code.

## Optional third-party GNN reference implementation

COGANT can validate against the Active Inference Institute
**generalized-notation-notation** package ([GNN v5.1.0](https://github.com/ActiveInferenceInstitute/Generalized_Notation_Notation/releases/tag/v5.1.0); Python import
`gnn`) through an explicit optional integration: `uv sync --extra upstream`.
It is not part of normal installation, routine tests, or the `all` extra because
the upstream install is large and network/disk-intensive. The `upstream` extra
pins the exact released commit (`cogant/pyproject.toml`, mirrored in `uv.lock`), and
the bridge reports an unavailable upstream separately from validation failure.
That package is licensed **Apache-2.0** (from GNN 5.4.0); see [`LICENSES.md`](LICENSES.md).
COGANT itself remains MIT. `## GNNVersionAndFlags` carries the upstream value
`GNN v1`; COGANT's own schema identifier travels separately as
`cogant_schema: 2.0.0` under `## ModelParameters`.

Upstream checks never run implicitly. Single-file upstream validation
(`gnn.validate_gnn_syntax` at the `standard` level) runs only when requested:
`GNNValidator.validate_package(..., upstream_gnn=True)`,
`PipelineConfig.upstream_gnn_validation=True`, or — for callers that leave the
choice open (`upstream_gnn=None`, e.g. `cogant validate`) — a truthy
`COGANT_ENABLE_UPSTREAM_GNN` (`1` / `true` / `yes`).

COGANT can also drive the upstream **25-step pipeline** (scripts `0_template.py`
through `24_intelligent_analysis.py`) over the produced `gnn_package/` as one
`python -m gnn.main --only-steps …` invocation. The pass is opt-in
(`--upstream-gnn-pipeline` on `analyze` / `translate` / `validate`, or the
standalone `cogant upstream-gnn <package_dir>` command) and skips steps
`1_setup`, `2_tests`, `11_render`, and `12_execute` by default: setup mutates
the caller's environment when run from an installed wheel, the upstream test
suite is not shipped in the wheel, and render/execute are framework-specific
(PyMDP / RxInfer / JAX / DisCoPy) code-generation and simulation steps. See
[`py/cogant/gnn/upstream_bridge/AGENTS.md`](py/cogant/gnn/upstream_bridge/AGENTS.md)
for the full step catalogue and `UpstreamPipelineConfig` surface, and
[`docs/evaluation/GNN_UPSTREAM_AUDIT_SURFACE.md`](docs/evaluation/GNN_UPSTREAM_AUDIT_SURFACE.md)
for the recorded per-step results against the pinned release.

## Quick start

```bash
uv sync --extra all
uv run cogant translate examples/control_positive/calculator \
    --output output/calculator \
    --layout-output
uv run cogant validate output/calculator/gnn_package
```

Expected: a populated `output/calculator/` tree with `bundle.json`, `gnn_package/model.gnn.md`,
and a validator report scoring **100.0 / 100** on the calculator fixture.

**Batch / all formats:** from the COGANT project root,
[`run_all.sh`](../run_all.sh) runs `translate`, `scan`, `graph`, `export-gnn`, `render`, `viz`, and
`validate` for each target in `run_all.json` (see [`run_all.example.json`](../run_all.example.json)).
Each target has its own folder under `<output_root>/<target_id>/`. The shipped `run_all.json` and
built-in no-config defaults use `output_root: "cogant/output"`; `run_all.example.json` uses
project-root `output` for smoke tests. Remote `git_url` targets clone into
`<output_root>/<target_id>/_git_source/`. The batch finishes with a cross-target dashboard under
`<output_root>/dashboard/` unless `steps.batch_dashboard` is disabled. You can run `../run_all.sh`
from this package root or `./run_all.sh` from the COGANT project root.

## Features (v0.8.0)

- **Language front ends** — Python via CPython `ast`; JavaScript / TypeScript with
  tree-sitter preferred when its grammar is installed and an explicit structural
  fallback otherwise; Rust and Go are experimental structural parsers. Runtime
  capability and degradation status are available from `cogant.parsers`.
- **22 translation rules** across five families (structural, semantic, control, behavioral,
  resilience; 5+5+3+4+5) — see `py/cogant/translate/rules/` — assigning seven Active Inference
  `MappingKind` labels (`HIDDEN_STATE`, `OBSERVATION`, `ACTION`, `POLICY`, `PREFERENCE`,
  `CONSTRAINT`, `CONTEXT`) plus supporting evidence roles such as `DATA_FLOW`,
  `ERROR_HANDLING`, `ORCHESTRATION`, and `CIRCUIT_BREAKER`. `ParameterRule` currently maps
  tunable constants to `CONTEXT`; `PARAMETER` is a program-graph node kind, not a
  `MappingKind`.
- **GNN A/B/C/D matrices** derived from program graph edges (READS → A matrix, WRITES/MUTATES/CALLS → B matrix, CONSTRAINT → C matrix, CONFIGURATION → D matrix). AII
  validator at **100 / 100** on all six shipped fixtures.
- **Principled state-space semantics** — Markov blanket partition, variational free energy
  computation, expected free energy optimization — not keyword heuristics.
- **Incremental analysis mode** — `cogant analyze --incremental <git-ref>` or
  `PipelineConfig.incremental_since` — caches unchanged complete runs; a source change
  re-analyses the full snapshot. Complements `cogant changed` git-diff helper for CI.
- **Multi-episode Bayesian learning**: `AgentRuntime.run_multi_episode`, `run_episode`,
  `update_D_from_posterior`, `update_A_from_counts`.
- **Packaged FastAPI server**: `cogant.server.app` with versioned HTTP endpoints,
  bounded request/archive bodies, safe workspace paths, authentication for
  non-loopback binds, timeouts, cancellation, concurrency controls, structured
  errors, and integration tests. The default bind remains loopback; this is not
  a sandbox or arbitrary-code execution boundary.
- **Forward-reverse-forward round-trip**: invariant-ledger reporting for 12 zoo fixtures,
  10 control-positive fixtures, and 3 real-world example fixtures (25 targets total), with
  `role_preservation_score`, strict structural-isomorphism status, matrix preservation,
  GNN-section preservation, generated-code compile status, and full JSON diagnostics.
- **Cross-language roundtrip**: `examples/zoo/13_js_observer` demonstrates a JavaScript
  observer round-trip with `role_preservation_score = 1.0`.
- **Rust acceleration** (optional, feature-gated: `COGANT_USE_RUST=1`): PyO3
  graph, rule, matrix-shape, GNN-format, artifact-store, and trace helpers; pure-Python
  fallback remains canonical unless the extension is installed and selected.
- Reverse synthesis: `cogant reverse` and `cogant roundtrip` subcommands synthesize a
  runnable Python package from any GNN bundle and verify forward-reverse-forward
  invariants.
- **Large test suite** (unit, integration, property, golden, fuzz); run `uv run pytest tests/ -q` for counts. Coverage policy is in **`pyproject.toml`** (line gate; optional paths omitted from measurement). Type stubs (`.pyi`) and `py.typed` ship with the package.
- `cogant doctor` — environment diagnostics with tree-sitter grammar
  checks, uv lockfile parity, and optional-dependency audit.

## CLI surface

Run `cogant --help` for the commands available in your installation.
The [command index](docs/cli/command_index.md) links to the full reference.
To review an existing translation, use [`cogant inspect-run`](docs/cli/inspect_run.md).

```bash
cogant inspect-run output/calculator
cogant inspect-run output/calculator --check-exports output/calculator --format json
```

| Command | Purpose |
| --- | --- |
| `init` | Initialize a new COGANT project (guided first-time setup). |
| `doctor` | Diagnose the COGANT runtime environment (Python, uv, tree-sitter, Rust, disk). |
| `scan` | Scan a repository and print a quick summary. |
| `extract-static` | Summarize Python modules and symbols. Use `--output` to export artifacts. |
| `extract-dynamic` | Run dynamic analysis (coverage databases, runtime traces). |
| `graph` | Build and summarise the program dependency graph. |
| `translate` | Full pipeline: ingest → static → normalize → graph → dynamic → translate → statespace → process → export → validate. |
| `analyze` | Run the analysis pipeline with optional incremental reuse of an unchanged snapshot. |
| `infer` | Run the matrices from a GNN model and produce an [inference trace](docs/api/inference.md). |
| `statespace` | Compile an Active Inference state-space model (S, O, A, π). |
| `process` | Extract the pipeline / execution process model from a repository. |
| `export-gnn` | Re-export an existing bundle as JSON, a Markdown summary or both. |
| `render` | Render an interactive HTML site from a bundle. |
| `viz` | Generate PNGs for every Mermaid / SVG / dot / network artifact in a run. |
| `validate` | Check the structure of a saved bundle or validate a GNN package. |
| `inspect-run` | [Inspect a saved run](docs/cli/inspect_run.md), compare a baseline and optionally verify exported files. |
| `diff` | Compare two bundles or output directories and report drift. |
| `changed` | List files changed since a git ref (incremental analysis helper). |
| `explain` | Explain why a node was assigned its Active Inference role. |
| `benchmark` | Benchmark pipeline wall-clock performance over several runs. |
| `analyze-static` | Run only the static-analysis stages and report findings. |
| `analyze-graph` | Load or build a program graph and report metrics, centrality, cycles and hotspots. |
| `visualize` | Render a graph as Mermaid, PNG, SVG, PDF or HTML. |
| `export` | Write graph exports and a manifest for the requested formats. |
| `reverse` | Synthesize a Python package from a GNN markdown file. |
| `roundtrip` | Measure role preservation and check strict structural invariants separately. |
| `version` | Print the COGANT version and exit. |
| `upstream-gnn` | Re-run the Active Inference Institute 25-step upstream GNN pipeline (`python -m gnn.main`) on an existing `gnn_package/` directory. |

The [CLI entry point](py/cogant/cli/main.py) also registers these groups.

| Group | Subcommands |
| --- | --- |
| `finite` | [`finite compile` and `finite verify`](docs/api/finite_models.md) |
| `plugin` | `plugin list`, `plugin info` |
| `migrate` | `migrate migrate` |

Both `analyze` and `translate` accept `--incremental <git-ref>`.
See the [analysis options](docs/cli/commands.md#analyze) for cache behavior.

## Architecture

The pipeline executes 10 ordered stages, each optional and reorderable via `PipelineConfig.stages`:

```
Source Code
    ↓
1.  ingest      — enumerate files
2.  static      — extract AST / symbols / types
3.  normalize   — canonicalize representations
4.  graph       — build ProgramGraph (V=nodes, E=typed edges)
5.  dynamic     — optional: merge coverage/traces
6.  translate   — apply 22 rules → SemanticMappings (core roles plus supporting evidence roles)
7.  statespace  — compile state-space model
8.  process     — extract process / execution model
9.  export      — emit GNN markdown (19 sections), JSON, companion artifacts
10. validate    — integrity checks, score bundle 0–100
    ↓
GNN Bundle (A/B/C/D matrices, role assignments, provenance)
    ↓ (optional reverse path)
Synthesized Python Package
    ↓ (verification)
Re-forward for Roundtrip Invariant Check
```

**Forward-reverse-forward round-trip:** v0.8.0 reports role preservation separately from strict structural isomorphism. The reverse synthesizer emits POLICY and CONTEXT scaffolding proportional to origin GNN role counts, and `cogant roundtrip --json` includes `roundtrip_status`, `role_preservation_score`, `structurally_isomorphic`, matrix/GNN/generated-code booleans, and the underlying invariant ledger.

See [docs/architecture/README.md](docs/architecture/README.md) for per-module deep dives and [docs/theory/roundtrip.md](docs/theory/roundtrip.md) for round-trip validation details.

## Documentation

- **Getting started**
  - [Installation](docs/getting-started/installation.md)
  - [Quickstart](docs/getting-started/quickstart.md)
- **Tutorials (numbered, in order)**
  - [1. Quickstart — 5 minute end-to-end](docs/tutorials/01_quickstart.md)
  - [2. Small repo walkthrough — `calculator`](docs/tutorials/02_small_repo_walkthrough.md)
  - [3. Flask app walkthrough](docs/tutorials/03_flask_walkthrough.md)
  - [4. Writing a custom translation rule](docs/tutorials/04_custom_rules.md)
  - [5. Reading A / B / C / D matrices](docs/tutorials/05_gnn_interpretation.md)
  - [6. Reverse mode — GNN → code](docs/tutorials/06_reverse_mode.md)
  - [7. Authoring a language plugin](docs/tutorials/07_plugin_authoring.md)
- **Theory**
  - [Code as a generative model](docs/theory/code_as_generative_model.md)
  - [Active Inference primer](docs/theory/active_inference_primer.md)
  - [Active Inference mapping (deep)](docs/theory/active_inference.md)
  - [GNN format reference](docs/theory/gnn_format_reference.md)
- **Reference**
  - [CLI reference (consolidated)](docs/cli_reference.md) • [CLI section index](docs/cli/README.md)
  - [Glossary](docs/reference/glossary.md)
  - [API reference](docs/api/README.md)
  - [Batch dashboard (cross-target sweeps)](docs/reference/batch_dashboard.md)
- [R&D status](docs/evaluation/R&D_LOG.md)

## Development

```bash
uv sync --extra all            # install everything (python + viz + tree-sitter + rust bindings)
uv run cogant doctor            # verify the environment
uv run pytest tests/ -q         # full suite; coverage gate per pyproject.toml
MYPYPATH=py uv run mypy --package cogant  # strict type check; see `evaluation/METRICS.yaml` (`mypy_strict_errors`, `python_source_files`)
uv run ruff check py/cogant/    # lint; see `evaluation/METRICS.yaml` (`ruff_violations`)
make build-rust                 # optional: compile the rust backend
```

Contributing guide: [CONTRIBUTING.md](CONTRIBUTING.md).

## Honest scope

COGANT prioritizes **transparent, reproducible graphs** over **complete semantics**. Whole-program
soundness is not the goal; provenance, deterministic output, and explicit uncertainty are. When
the pipeline lacks evidence for a rule or matrix entry, it emits a **validation finding** and a
documented fallback rather than silently guessing. Known limitations — identity-biased A matrix
fill, identity-fallback B tensor, uniform C/D when no constraint/configuration evidence exists —
are tracked in [`docs/theory/active_inference.md § Known limitations`](docs/theory/active_inference.md#known-limitations).

## License

MIT — see [`LICENSES.md`](LICENSES.md) for the COGANT license and third-party license notes (the optional upstream `generalized-notation-notation` package, import `gnn`, is Apache-2.0 from GNN 5.4.0).

## Citation

```bibtex
@software{cogant2026,
  title  = {COGANT: Codebase-to-GNN Translation Engine},
  author = {{COGANT contributors}},
  year   = {2026},
  url    = {https://github.com/ActiveInferenceInstitute/COGANT},
  version = {0.8.0}
}
```
