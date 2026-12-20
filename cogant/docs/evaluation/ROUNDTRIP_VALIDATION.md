# Roundtrip Validation Contract

**Current source of truth:** [`ROUNDTRIP_EVAL.md`](ROUNDTRIP_EVAL.md), [`evaluation/METRICS.yaml`](https://github.com/ActiveInferenceInstitute/COGANT/blob/main/cogant/evaluation/METRICS.yaml), and [`evaluation/dataset/roundtrip_results.jsonl`](https://github.com/ActiveInferenceInstitute/COGANT/blob/main/cogant/evaluation/dataset/roundtrip_results.jsonl).

## Claim Under Test

For each supported Python fixture, COGANT measures whether semantic roles survive:

```text
source repo -> forward bundle -> reverse synthesized package -> forward bundle
```

The primary release metric is `role_preservation_score`, classified by
`roundtrip_status`.

## Current Classification

`cogant.reverse.idempotency` checks the following conditions in order.
The first match determines the public status.

| Status | Rule |
| --- | --- |
| `FAILED` | The roundtrip reports errors. |
| `STRUCTURALLY_ISOMORPHIC` | The role threshold and every strict structural check pass. |
| `ROLE_PRESERVED` | The symmetric score meets the configured threshold, which defaults to 0.5. |
| `DRIFT` | The score falls below the threshold. |

The score averages the smaller count divided by the larger count for each
role in the union of the two multisets. A role that appears on only one
side contributes zero. The scorer flags an empty union as vacuous. The
freshness gate rejects control-positive rows with no original role evidence.

Strict structural checks cover state-space shapes, graph node and edge
counts, edge-kind counts, matrix preservation, GNN sections, generated code
and a successful second forward pass.

## Current Result

The [native target table](ROUNDTRIP_EVAL.md) reports scores, statuses and
role counts for the Python fixtures. A passing score can coexist with
different role counts or a failed structural check.

## Validation Procedure

```bash
cd cogant
uv run python ../tools/regenerate_roundtrip_ledger.py
uv run python ../tools/regenerate_metrics.py
uv run python ../tools/check_metrics_fresh.py
```

The generated JSONL rows must contain:

- `roundtrip_status`
- `role_preservation_score`
- original and synthesized HIDDEN_STATE / OBSERVATION / ACTION counts
- graph node and edge counts
- generated-code status
- strict structural flags

`tools/check_metrics_fresh.py` re-derives the aggregate counts from the JSONL
and fails if `METRICS.yaml` reports incompatible values.

## Interpretation Boundaries

Roundtrip validation is evidence for role-population preservation on the measured
fixtures. It is not evidence for arbitrary-program semantic equivalence,
reference-device runtime behavior, calibrated probabilities, or strict graph
identity on the current fixture set.

## Required Extensions

- Promote the existing held-out pilot into a frozen metrics/claim pipeline selected before any further rule changes.
- Add native JS/TS roundtrip rows or keep cross-language evidence in a separate
  table.
- Track strict graph, matrix, GNN-section, and generated-code deltas as release
  criteria rather than relying on role counts alone.
