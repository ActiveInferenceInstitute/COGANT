# COGANT Research and Development Status

This page records the current evaluation posture for release-facing readers.

## Current Metrics

[`METRICS.yaml`](https://github.com/ActiveInferenceInstitute/COGANT/blob/main/cogant/evaluation/METRICS.yaml)
records the package version, source revision, tests, coverage, lint,
typing and pipeline configuration for the measured run. See the
[roundtrip report](ROUNDTRIP_EVAL.md) for native fixture scores and
strict structural results.

## Current Gate Status

| Gate | Status |
| --- | --- |
| Forward Python pipeline | Complete for supported fixtures |
| Reverse package synthesis | Complete with role-preservation caveat |
| Roundtrip role ledger | Current native JSONL and generated metrics |
| Strict structural roundtrip | [Native scores](ROUNDTRIP_EVAL.md) measure fresh graph extraction from a structural projection when available. [Runtime package synthesis](ROUNDTRIP_IMPROVEMENT.md) remains separate. |
| Dynamic enrichment | Implemented, operator workflow needs documentation |
| Rust backend | Partial acceleration path, not full parity |
| Documentation link integrity | Check with `docs/verify_doc_links.py` for the candidate |
| Manuscript number/citation/crossref checks | Check the candidate release report |

## Active Work Needed

1. Promote the existing held-out pilot into a frozen Python repository corpus and rerun the native ledger.
2. Add native JS/TS roundtrip rows or keep cross-language results separate.
3. Evaluate the contribution of the extended structural record on unseen
   inputs with a paired runtime-only comparison.
4. Document dynamic enrichment end to end with trace fixtures.
5. Build a reviewer-labeled corpus for confidence and matrix calibration.

## Canonical Evidence Pages

- [V1.0 readiness](V1.0_READINESS.md)
- [Evaluation report](FINAL_REPORT.md)
- [Roundtrip evaluation](ROUNDTRIP_EVAL.md)
- [Roundtrip validation contract](ROUNDTRIP_VALIDATION.md)
- [Current reverse-synthesis status](ROUNDTRIP_IMPROVEMENT.md)
- [`evaluation/METRICS.yaml`](https://github.com/ActiveInferenceInstitute/COGANT/blob/main/cogant/evaluation/METRICS.yaml)
