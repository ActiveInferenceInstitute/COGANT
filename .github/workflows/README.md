# Workflows

| File | Role |
| --- | --- |
| [ci.yml](ci.yml) | CI pipeline |
| [docs.yml](docs.yml) | Docs workflow |
| [metrics.yml](metrics.yml) | METRICS.yaml regeneration drift check |
| [metrics-fresh.yml](metrics-fresh.yml) | METRICS.yaml freshness gate |
| [perf-smoke.yml](perf-smoke.yml) | Performance smoke |

Pull requests run only `static`, `typecheck` and the path-filtered
`gnn-conformance` job in `ci.yml`; `test`, `rust-build`, `clean-wheel` and
`pre-commit` run on pushes to `main`, the weekly schedule, `workflow_dispatch`,
or a pull request labeled `ci:full`. `metrics.yml` runs on pushes to `main`, the
weekly schedule and `workflow_dispatch`, while `metrics-fresh.yml` covers pull
requests. `docs.yml` and `perf-smoke.yml` are unchanged.

See [AGENTS.md](AGENTS.md), [../README.md](../README.md).
