# COGANT Release Evidence

This page remains as a stable link target. Current release-facing evidence lives
in:

- [V1.0 readiness](V1.0_READINESS.md)
- [Evaluation report](FINAL_REPORT.md)
- [Roundtrip evaluation](ROUNDTRIP_EVAL.md)
- [`evaluation/METRICS.yaml`](https://github.com/ActiveInferenceInstitute/COGANT/blob/main/cogant/evaluation/METRICS.yaml)

## Current Release Metrics

Use `package.version`, `testing` and `pipeline` in the linked `METRICS.yaml`
for the revision identified by `generator_git_sha`. See the
[roundtrip report](ROUNDTRIP_EVAL.md) for the native score and status
distribution. The filename is retained for existing links.

## Current Release Claim

COGANT supports a scoped artifact-generation claim for supported Python
repositories and fixture-level role preservation. It does not claim strict
structural isomorphism, arbitrary-program semantic equivalence, calibrated
probabilities, or held-out generalization.

## Release Gates

```bash
uv run --directory cogant pytest tests/ -q
uv run --directory cogant ruff check py/cogant tests
python run_gate.py types
uv run python tools/check_metrics_fresh.py
uv run python tools/audit_docs_constants.py
uv run --directory cogant python docs/verify_doc_links.py
```
