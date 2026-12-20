# COGANT Scope and Readiness Report

**Current package version:** v0.8.0
**Primary numeric source:** `cogant/evaluation/METRICS.yaml`
**Roundtrip ledger:** `cogant/evaluation/dataset/roundtrip_results.jsonl`

This report states the current scope of the project and the release evidence
that is checked into the repository. It intentionally avoids release
archaeology; use `git log` for provenance.

## Current Scope

COGANT translates software repositories into Active Inference-oriented GNN
artifacts through a reproducible static-analysis pipeline:

1. ingest source files;
2. parse and normalize a typed program graph;
3. apply 22 declarative translation rules to produce semantic mappings;
4. compile state-space variables and A/B/C/D matrices;
5. export GNN, JSON, GraphML, Parquet, HTML, and dashboard artifacts;
6. validate generated artifacts and expose provenance.

A separate [finite-model interface](../api/finite_models.md) compiles authored
transition and observation tables into checked A/B/C/D matrices. Its coefficient
checks and independent toggle/counter reference tests concern the declared model;
they do not increase the repository roundtrip success counts.

The project is strongest for Python static analysis and GNN export. JavaScript
and TypeScript support exist as forward parsers and cross-language fixtures, but
the native roundtrip ledger covers Python fixtures.

## Current Evidence Snapshot

Read [`METRICS.yaml`](https://github.com/ActiveInferenceInstitute/COGANT/blob/main/cogant/evaluation/METRICS.yaml)
at its recorded source revision. The `testing` section reports test counts,
coverage, lint and type checks. The `codebase` section records source files
and lines. The [roundtrip report](ROUNDTRIP_EVAL.md) summarizes
`evaluation.roundtrip` and shows the corresponding native fixture rows.

## Supported Claims

- The package has a deterministic Python pipeline from repository input to
  validated GNN bundle output.
- The default translation engine registers 22 concrete rules across structural,
  semantic, control, behavioral, and resilience families.
- The [native ledger](ROUNDTRIP_EVAL.md) reports the role threshold and
  the stricter graph and model checks separately. On supported inputs the
  verifier scores a Python projection derived from the Markdown tables
  or a bounded structural record. The runtime package compiles separately.
- The dated [external forward evaluation](REAL_WORLD_EVAL.md) covers a
  separate library sample. Its Dulwich row needs a new scaling measurement.

## Out of Scope for Current Claims

- Whole-program semantic soundness.
- General claims about all Python repositories or all programming languages.
- Learned confidence calibration against a human-labeled corpus.
- Strict PutGet/GetPut lens laws.
- Production security for the packaged demo server; it requires deployment
  behind the user's own TLS, authentication, and reverse proxy.

## Release Gaps

| Gap | Why it matters | Needed evidence |
|---|---|---|
| Scope of structural recovery | The projection has access to typed links and declarations | Evaluate paired profiles on frozen unseen fixtures and disclose any missing matrix evidence |
| External-repository fixture needs refresh | The checked-in fixture predates the post-fix dulwich scaling target | Rerun `REAL_WORLD_EVAL.md` fixture and commit updated JSON |
| Confidence calibration remains unlearned | Rule scores are principled defaults, not empirical precision estimates | Human-labeled corpus and calibration report |
| JS/TS release evidence is incomplete | Cross-language docs should not imply parity with Python | Native JS/TS roundtrip ledger and CI gate |

## Validation Commands

```bash
uv run python tools/check_metrics_fresh.py
uv run python tools/audit_docs_constants.py
uv run python tools/audit_manuscript_numbers.py
uv run python tools/audit_manuscript_crossrefs.py
uv run python tools/audit_manuscript_citations.py
uv run --directory cogant python docs/verify_doc_links.py
uv run --directory cogant python docs/verify_manuscript_links.py
uv run python tools/claim_ledger.py --manuscript-dir docs/manuscript --output-dir output/reports/claim_ledger --fail-on-literal-numbers
```
