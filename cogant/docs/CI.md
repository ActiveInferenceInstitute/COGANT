# Deploying the Documentation Site

COGANT uses [MkDocs Material](https://squidfunk.github.io/mkdocs-material/) for documentation.

The package root is the directory containing `mkdocs.yml`, `docs/`, and `pyproject.toml`.
Run the commands below from that directory. The checked-in deployment workflow is
`.github/workflows/docs.yml` at the repository root.

## Local development

Install the development dependencies, then serve the site:

```bash
uv sync --extra dev
uv run mkdocs serve
```

Open <http://127.0.0.1:8000> in a browser. The generated site is written to the
git-ignored `site/` directory.

## Building locally

The gate's `docs` arm runs the build that CI deploys, plus the relative-link
check:

```bash
python run_gate.py docs        # from the COGANT project root
```

Equivalently, from the package root: `uv run mkdocs build --strict` followed by
`uv run python docs/verify_doc_links.py`. The strict build tolerates the
documentation-only `AGENTS.md` pages and the generated changelog that are
outside the MkDocs `nav`; it fails on a broken internal link or unknown page
anchor.

## GitHub Pages deployment

On pushes to `main`, after a successful `CI` workflow, or through manual dispatch,
`.github/workflows/docs.yml` runs `python ../run_gate.py --prepare docs` (one
`uv sync`, then the strict build and link check) and deploys `site/` with
`peaceiris/actions-gh-pages` pinned at v4.1.0 (a
Node 24 release). Each Python workflow uses the Institute's
`setup-python-uv` action at commit
`7159e67315330aac8e414aebae0ad1e999a41448`. The workflows bind
`UV_PYTHON` to the requested interpreter and set `UV_LOCKED=1` so that
uv checks the committed lockfile. The deploy job disables the dependency
cache, including for runs triggered by `workflow_run`.
The workflow defaults to `contents: read`; only the deploy job grants
`contents: write`, because the action publishes the generated site to the
`gh-pages` branch. Deploys are serialized with a job-level
`concurrency: docs-deploy` group so overlapping `push` and post-CI
`workflow_run` runs never race each other.

For the exact triggers, paths, permissions, and deployment settings, treat the
workflow file as authoritative rather than copying an independent workflow snippet.

The docs arm compares the Python blocks, prose and saved text results in
each numbered tutorial to its executed notebook before building the
site. Regenerate both files using the [notebook setup](notebooks/README.md).

## Pull request evidence checks

The `check-metrics` job in `metrics-fresh.yml` runs on pull requests and
validates the recorded metrics and roundtrip ledger, then checks the source
files declared by the manuscript receipt. The full `metrics.yml` regeneration
(which runs the pytest suite and pipeline probes) is limited to pushes to
`main`, a weekly schedule and manual dispatch. A fresh checkout can run
`uv run python ../tools/check_render_receipt.py` from `cogant/`. The PDF stays
outside Git. The full release gate also requires the generated chapters,
figures and exact PDF bytes.

In `ci.yml`, ordinary pull requests run only `static`, `typecheck` and the
path-filtered `gnn-conformance` job; the heavy `test`, `rust-build`,
`clean-wheel` and `pre-commit` jobs run on pushes to `main`, the weekly
schedule, `workflow_dispatch`, or a pull request labeled `ci:full`.

## Reproduce the metrics environment

The metrics job installs every extra, including the pinned GNN distribution. The
installed-origin check also needs the verified bootstrap and source manifest.
Both the conformance and metrics jobs fetch them through
`.github/prepare-gnn-inputs.sh` and export paths only after both SHA-256 checks pass.
For local work, follow the preparation steps in `.github/GNN.md` from the
repository root. Keep those environment variables in the shell, then run

```bash
cd cogant
uv sync --locked --all-extras
uv run --locked python ../tools/regenerate_metrics.py
uv run --locked python ../tools/check_metrics_fresh.py
```

Review the generated coverage report and metrics together. A failed origin
check stops regeneration. Check the two input paths and their digests before
retrying with the same locked version.
