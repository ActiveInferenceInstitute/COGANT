# Roundtrip Validation Contract

**Current source of truth:** [`ROUNDTRIP_EVAL.md`](ROUNDTRIP_EVAL.md), [`evaluation/METRICS.yaml`](https://github.com/ActiveInferenceInstitute/COGANT/blob/main/cogant/evaluation/METRICS.yaml), and [`evaluation/dataset/roundtrip_results.jsonl`](https://github.com/ActiveInferenceInstitute/COGANT/blob/main/cogant/evaluation/dataset/roundtrip_results.jsonl).

## Claim Under Test

A repository roundtrip asks how much of an extracted Python program graph
survives a write, synthesis and fresh analysis cycle. The verifier selects
a reconstruction method before scoring and never retries based on the result.

- `gnn-tables` uses the existing Source Coverage and Program Graph Connections
  tables for an unambiguous single Python module. No extra record is needed.
- `gnn-structure-v1` uses a bounded `cogant-structure-v1` fence when the
  tables are ambiguous, span modules or omit rows. It carries relative
  module paths, declaration kinds and names, async flags and typed links.
  It contains no function bodies, source expressions, role verdicts or scores.

```text
repository -> first extraction -> GNN Markdown
                                  |-- runtime package -> compile
                                  |-- structural Python projection -> compile
                                      -> fresh extraction -> compare with first extraction
```

Read `synthesis_mode` to identify what the second pass analysed. Both
structural modes measure the **projection** at `projection_path`.
The runtime package at `package_path` must compile separately.
The `runtime` and `minimal` modes analyse their generated package directly.
For unsupported structures the verifier retains the runtime synthesis path.
See [how the profiles differ](ROUNDTRIP_IMPROVEMENT.md) before comparing
results from repository, runtime-only and standalone GNN runs.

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

For a repository to reach the strict tier, the following checks must all pass.

1. Both extractions succeed and the generated Python compiles. When the
   projection is present, the runtime code must also compile.
2. The compared role multisets agree exactly and contain evidence. On the
   structural path the verifier uses raw roles from both extractions,
   without a semantic-target filter. The assigned roles must also agree
   for each symbol. Swapping roles could preserve their totals.
3. The state, observation and action dimensions agree exactly.
4. Node and edge totals and edge-kind counts agree. A bijection between
   nodes must preserve node kinds, edge directions, endpoints, kinds and
   multiplicities. For projections, the same correspondence must preserve
   relative paths and qualified names. Swapping two same-kind callees
   cannot rescue a redirected call.
5. Both parsed models contain comparable, finite numerical evidence. The
   verifier checks matrix source, declarations, shapes and values within
   its absolute tolerance. Empty axes can make a matrix inapplicable, but
   a run with no comparable arrays or degraded parsing cannot pass.
6. The regenerated GNN preserves the section headings and their multiplicities.
   The verifier also compares the ordered `InitialParameterization` tokens,
   ignoring intervening whitespace.

The aggregate `role_preserved_count` includes strict rows. The status
`ROLE_PRESERVED` on a single row means that the role score passed while
at least one strict check did not.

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
- the synthesis mode, named invariant results and graph and matrix deltas
  for completed comparisons

`tools/check_metrics_fresh.py` re-derives the aggregate counts from the JSONL
and fails if `METRICS.yaml` reports incompatible values.

For a paired check from the package root, use separate output directories.

```bash
uv run cogant roundtrip examples/control_positive/calculator --json -o output/paired/default
uv run cogant roundtrip examples/control_positive/calculator --runtime-only --json -o output/paired/runtime
```

Compare `synthesis_mode`, `roundtrip_status`, `graph_delta` and `invariants`
in the two `metrics.json` files. The command's success exit code checks
role preservation. A strict requirement needs the explicit
`STRUCTURALLY_ISOMORPHIC` status.

## Interpretation Boundaries

A strict match applies to the static graph and observed model data at the
recorded revision. Both structural modes use COGANT-specific information. The score cannot establish that the plain GNN recovers the
graph, that the runtime package has the same topology, or that executing
either generated artifact reproduces the original program's behaviour.
Matrix agreement measures consistency of the derivation. Calibration
requires independent observations.

## Required Extensions

- Promote the existing held-out pilot into a frozen metrics/claim pipeline selected before any further rule changes.
- Add native JS/TS roundtrip rows or keep cross-language evidence in a separate
  table.
- Compare the projection and runtime-only profiles on the same unseen inputs
  and retain the failed invariants for each profile.
