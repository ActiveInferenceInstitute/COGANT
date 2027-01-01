# Gate and CI run guide

[`run_gate.py`](../../run_gate.py) owns the check definitions. Run individual
arms during development and use the [release gate](../../tools/release_gate.py)
for a single go/no-go report. It composes the shared checks with the release
audits, including publication readiness and strict metrics freshness.

From the outer project root, after preparing the package and generating the
[manuscript artifacts](../manuscript/README.md), run

```bash
uv run --project cogant python tools/release_gate.py
```

Commit the reviewed changes and full render receipt before starting this
command. The gate records Git commit, tree and cleanliness at both ends.
Source changes, untracked files or an unavailable Git identity prevent a
pass. Ignored outputs remain local. A dry run or `--skip-tests` also cannot
qualify a release.

Read `output/reports/release_gate.json` for the first failed check and
`source.clean_and_unchanged`. An interrupted run leaves a `running` report.
The package test step records counts and SHA-256 digests for
`output/reports/package_tests.xml` and `output/reports/package_coverage.json`.
Check both digests against that step's `evidence` field before reusing the
reports. An unsuccessful run can leave files from an earlier pass.

The aggregate gate checks public exports against stubs. Use the separate
`gnn` arm for installed upstream conformance.

## Entry point

```bash
python run_gate.py --list                  # arms, their extras, one-line summaries
python run_gate.py lint                    # one arm
python run_gate.py lint types content docs # several arms, in order
python run_gate.py --prepare types         # one uv sync for the arm's extras, then run
python run_gate.py --dry-run test-full     # print the exact command
python run_gate.py                         # bare invocation: test-fast
python run_gate.py all                     # every arm
```

A bare invocation runs `test-fast`; `all` is explicit.

`--prepare` runs exactly one `uv sync` for the union of the selected arms'
extras. The arms themselves never install anything, never regenerate an
artifact they are supposed to check, and never run another arm's command.
`--keep-going` continues after a failure; by default the gate stops at the
first failing step so the first red check is the reported one.

Paths are anchored on `run_gate.py`, so the working directory does not matter.
CI invokes it from `cogant/` as `python ../run_gate.py ...`.

## Arms

| Arm | What it runs | Extras |
| --- | --- | --- |
| `lint` | `ruff check --no-fix` and `ruff format --check` over `py/cogant/` and `tests/` | `dev` |
| `types` | strict mypy over the installed package (viz interfaces installed) | `dev`, `viz` |
| `content` | repository fact gates covering docs constants, server API contracts and examples, folder docs, stage list, test names, manuscript module/math/link/robustness/coverage/figure checks, synthetic-surface classification | `dev` |
| `docs` | [Notebook exports](../../tools/check_notebook_exports.py), `mkdocs build --strict` and `docs/verify_doc_links.py` | `dev` |
| `test-fast` | default test arm with pytest-xdist `-n auto`, `--no-cov`, `--ignore=tests/property/`, `-m "not slow"` | `all` |
| `test-outer` | project-root `tests/` for the shell, `tools/` and gate definitions, without the audit-surface tests that `gnn` runs | `dev`, `viz` |
| `test-property` | Hypothesis law tests (also collected by `test-full`) | `all` |
| `test-full` | full suite with the coverage gate (`--cov=cogant --cov-fail-under=89`) | `all` |
| `gnn` | shared GNN-FEP pin/pointer/spec checker, pinned upstream conformance probe, bridge and integration tests, the audit-surface tests, release-integrity provenance audit | `upstream`, `dev` |
| `wheel` | `tools/wheel_smoke.py` clean-wheel build + isolated import smoke, then `audit_release_integrity.py --require-wheel --check-wheel-reproducibility` | `dev` |
| `rust` | `cargo fmt --check`, `check`, `test`, `clippy -D warnings` for `cogant/rust` | — |
| `manuscript` | inject variables, validate the figure registry, render the PDF, verify source and hydrated links | `dev`, `viz` |

`test-fast` lets pytest-xdist select the worker count. Set
`PYTEST_XDIST_AUTO_NUM_WORKERS=4` to cap it on a shared machine. Each worker
has its own session working directory and temporary files. Keep generated
outputs there and avoid depending on test or failure order.

`test-property` is a diagnostic arm for iterating on Hypothesis failures. It is
not run separately in CI because `test-full` collects the property tree.

### Checking links

Run `python run_gate.py --prepare docs content` for a guide change. The full
[folder audit](../../tools/audit_folder_docs.py) checks public guides against
Git's index, including the package module indexes, the
[module map](../../cogant/docs/reference/documentation_modules.md) and the
tracked InstituteOS pages. A local build cannot supply a missing public
target. For example, link to the
[variable generator](../../scripts/z_generate_manuscript_variables.py)
and show `output/data/manuscript_variables.json` as a path. A path-scoped
folder audit only checks the local files.

After `python run_gate.py manuscript`, recheck a retained render without
regenerating anything with
`uv run --directory cogant python docs/verify_manuscript_links.py --staged`.
This reads the chapters in `output/manuscript/` and resolves their image
links against the promoted files in `output/figures/`. Use trailing slashes
for directory links in chapters. Staged paths must resolve directly to the
declared file or directory without symlinks. The check covers the figure
registry, manifest, sidecars and [render receipt](../manuscript-render.json),
including the PDF. The release gate runs the same check. Omit `--staged` to
check source links and generated figure availability during authoring.

Run `uv run --project cogant pytest tests/test_document_links.py --no-cov`
from the outer root to exercise both checks on disposable files.

## CI mapping

**Hosted CI is currently unavailable.** GitHub Actions is turned off for the
ActiveInferenceInstitute organization, so the workflows below do not run and a
hosted run is not evidence. The evidence for a change is a local
`python run_gate.py all`. The workflows stay as the contract for when hosted
CI returns.

When hosted CI returns, the workflow shape keeps ordinary pull requests cheap:

- `ci.yml`: pull requests run only `static`, `typecheck`, the git-only `changes`
  path filter, and `gnn-conformance` when `changes` reports a changed GNN
  conformance input. The heavy `test`, `rust-build`, `clean-wheel` and
  `pre-commit` jobs run on pushes to `main`, the weekly schedule (Mondays 05:17
  UTC), `workflow_dispatch`, or a pull request labeled `ci:full`. The `push`
  trigger covers `main` only; `feat/**` and `fix/**` pushes no longer duplicate
  the pull-request run.
- `metrics.yml`: full regeneration runs on pushes to `main`, the weekly schedule
  (Mondays 05:43 UTC) and `workflow_dispatch` only. `metrics-fresh.yml` covers
  pull requests.
- `docs.yml`: deploy serialization is unchanged. `perf-smoke.yml`: weekly
  schedule plus `workflow_dispatch`, unchanged.

| Workflow job (key / display) | Gate invocation |
| --- | --- |
| `static` / Static gates (lint, content, docs) | `python ../run_gate.py --prepare lint content docs` |
| `typecheck` / Typecheck (mypy) | `python ../run_gate.py --prepare types test-outer` |
| `test` / `test (3.12)` | `python ../run_gate.py --prepare test-full` |
| `test` / `test (3.13)`, `test (3.14)` | `python ../run_gate.py --prepare test-fast` |
| `rust-build` / Rust backend checks | `python3 ../run_gate.py rust` |
| `clean-wheel` / Clean wheel install smoke | `python ../run_gate.py --prepare wheel` |
| `gnn-conformance` / gnn conformance (pinned) | `python ../run_gate.py --prepare gnn` |
| `pre-commit` / Pre-commit hooks | third-party file-hygiene hooks only; ruff is not a hook |

`pre-commit` is the one check job that does not run a gate arm: it executes
third-party hygiene hooks (trailing whitespace, end-of-file, YAML syntax, large
files) that no arm covers. Ruff was removed from the hook set so the repository
has exactly one ruff invocation, `run_gate.py lint`. The `changes` job also runs
no gate arm; it only computes the `gnn` changed-path output for
`gnn-conformance` on pull requests.

## GNN conformance pin

- Pin file: [`.github/gnn-pin.json`](../../.github/gnn-pin.json), schema
  `gnn-importer-pin/v1`, repository
  `ActiveInferenceInstitute/Generalized_Notation_Notation`, tag `v6.0.0`,
  revision `fe5f9cc0d717e71e3855e0029843da4cc98ef3d4`, version `6.0.0`,
  `spec_directory` `cogant/examples/zoo`, and three declared `spec_files`.
- Workflow job: key `gnn-conformance`, display name
  `gnn conformance (pinned)`, in
  [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml).
- Probe: [`cogant/scripts/gnn_conformance_probe.py`](../../cogant/scripts/gnn_conformance_probe.py)
  emits a package from `cogant/examples/control_positive/calculator`, validates
  it at the `standard` and `strict` levels, and runs upstream steps 3, 5 and 6.
  What the job parses is recorded in [`.github/GNN.md`](../../.github/GNN.md).
- The job prepares the upstream environment through the `upstream` extra in
  [`cogant/pyproject.toml`](../../cogant/pyproject.toml), then calls
  `cogant/scripts/check_gnn_importer.py` on the project root with `--require-pointer`,
  `--workflow .github/workflows/ci.yml` and `--job gnn-conformance`.
  The wrapper verifies the reviewed producer inputs before invoking the shared
  reader for pin, pointer, and specification checks. The audit surface reads
  the expected revision through the reviewed bootstrap;
  `cogant/uv.lock` supplies dependency observations, not another expected pin.
  Shared-reader adoption arrived with the pin advance from `v5.0.3`
  (`8f293d9b`) to `v5.1.0` (`75c834bd`); the interim local readers are gone,
  as [`.github/GNN.md`](../../.github/GNN.md) records.

All workflows that set up Python use the Institute composite action
`ActiveInferenceInstitute/.github/.github/actions/setup-python-uv@7159e67315330aac8e414aebae0ad1e999a41448`.

## Prerequisites for the non-Python arms

Two render-filter contracts in `tests/test_render_manuscript_receipt.py` carry
the `pandoc` marker; the test legs install Pandoc so they run, and `-m "not pandoc"`
selects the suite without them.

- `manuscript`: `pandoc`, `pandoc-crossref`, `latexmk`, `xelatex`, and
  `bibtex` on `PATH`, plus generated run artifacts. Latexmk runs BibTeX
  and requires all references and citations to resolve. The preamble
  uses `algorithm2e.sty`, `siunitx.sty`, TikZ and `fvextra.sty` for wrapped
  code listings. Verify each file with `kpsewhich` before rendering. The
  bundled Pandoc Lua filter adds break opportunities in long paths.
  Pandoc 3.6 with pandoc-crossref 0.3.18.0 is a tested pair. Ubuntu 24.04's
  Pandoc 3.1.3 with pandoc-crossref 0.3.17.0 stops on undefined equation
  references such as `eq:confidence-core`.
  Missing figure sources fail the arm. Prepare the `dev` and `viz` extras with
  `cd cogant && uv sync --extra dev --extra viz`, generate the figures with
  `uv run python ../run_all.py --targets calculator,flask_app`, then re-run
  the arm from the project root.
- `gnn`: the `upstream` extra builds `h5py`, which needs the HDF5 system
  library on macOS/Python versions without a prebuilt wheel. CI uses Python
  3.12, where the wheel is available; on this host the arm can run under 3.12
  with `UV_PYTHON=3.12 UV_PROJECT_ENVIRONMENT=.venv-gnn`. Prepare the reviewed
  inputs listed in [the GNN setup guide](../../.github/GNN.md) before
  running that arm.
- A successful `manuscript` render writes
  [`manuscript-render.json`](../manuscript-render.json). Run
  `python tools/check_render_receipt.py` to verify declared sources after
  cloning. Supply `--pdf PATH` for a retained PDF. The aggregate gate requires
  the matching local PDF, hydrated chapters and figures. Follow the
  [render instructions](../manuscript/README.md#check-a-render) before rerunning it.
- `wheel`: network access for `uv build` dependencies and the isolated install.

## How the suite protects local results

Run pytest from the package root so coverage resolves `py/cogant`. During
execution the shared [test fixture](../../cogant/tests/conftest.py) gives
default-path clients a temporary working directory. Otherwise a pipeline
test that renders diagrams recursively can overwrite a real batch in
`cogant/output/`. Tests that need fixtures should resolve paths from
`__file__`. Give each test its own output path whenever the path itself
is outside the behavior under test.

Both the metrics generator and the full gate clear inherited pytest
options and select the full suite. The
[measurement](../../cogant/evaluation/METRICS.yaml) records the run time,
coverage, pass and skip counts, and source commit. Its Python 3.12 run
at `7aa3bda7` used the locked core environment with outbound access
disabled. Results from optional dependency runs are separate.

## Historical timing comparison on the estate workstation

One run per arm, macOS arm64, 18 cores, Python 3.15.2 for the Python arms
(`gnn` under 3.12 because the `h5py` wheel for 3.15 is not published), warm uv
environment. The host load average during these runs was 25–34 from other
repositories' suites, so the absolute numbers are pessimistic; the relative
comparison still holds because every arm ran under the same conditions.

"Before" is the command as it stood in the workflow that owned it, measured
directly before the gate was introduced where the command changed. For arms
whose command is unchanged, one measurement serves both columns — the change is
where the command lives and how many times a job runs it.

| Arm | Before | After | Notes |
| --- | --- | --- | --- |
| `lint` | 0.22 s | 0.23 s | same two ruff commands |
| `types` | 5.15 s | 0.40 s | before cold `.mypy_cache`, after warm; a cold after-run is ~5 s |
| `content` | 7.19 s | 7.7 s | before also ran `check_metrics_fresh`, now owned by `metrics-fresh.yml` |
| `docs` | 17.9 s | 22.6 s | after adds `--strict` and the relative-link check |
| `test-fast` | same command | not run (bounded) | stopped after 25 min at ~2 % under host contention |
| `test-full` | same command | not run (bounded) | not started; same suite plus property and coverage |
| `gnn` | same three commands | 96.9 s | plus one `uv sync` (~110 s) on a fresh environment; probe moved from an inline workflow heredoc to `cogant/scripts/gnn_conformance_probe.py` |
| `rust` | same four commands | 24.8 s | warm `rust/target` |
| `wheel` | CI only (pip wheel + target install) | 13.6 s | now `tools/wheel_smoke.py` + the wheel-reproducibility audit |
| `manuscript` | n/a | 121.5 s | no repository-local render command existed before |

Job-level deduplication (the part that saves the most runner time):

- the full-suite test leg ran the suite three times (fast, property, coverage); it now
  runs once (`test-full`), and the other legs run `test-fast` once each;
- lint, typecheck, and the documentation/content audits previously occupied
  four jobs with four checkouts and four `uv sync` runs; they now share one;
- ruff previously ran twice per pull request (the lint job and the
  `pre-commit` job); it now runs once.

### Limits of the original timing comparison

The original timing comparison lacked full test timings. The host was running
six other repositories' suites (load average 34 on 18 cores); `test-fast`
reached ~2 % of 10,018 selected tests after 25 minutes with the pytest process
at 0 % CPU, so it was stopped under the estate's 10-minute-per-arm bound.
`test-full` was not started.

Bounded commands that were run:

```bash
cd cogant && uv run pytest tests/ --collect-only -q --no-cov
# 10,091 tests collected in 15.8 s

cd cogant && uv run pytest tests/integration/test_full_pipeline.py -q --no-cov -o addopts=
# 69 passed in 50.4 s (one file, not the arm)
```
