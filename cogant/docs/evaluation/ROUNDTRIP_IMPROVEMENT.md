# COGANT Roundtrip Synthesis Status

**Current source of truth:** [`evaluation/METRICS.yaml`](https://github.com/ActiveInferenceInstitute/COGANT/blob/main/cogant/evaluation/METRICS.yaml) and [`evaluation/dataset/roundtrip_results.jsonl`](https://github.com/ActiveInferenceInstitute/COGANT/blob/main/cogant/evaluation/dataset/roundtrip_results.jsonl).

## Current Result

The [native target table](ROUNDTRIP_EVAL.md) records the outcome for each
shipped Python fixture. Read the strict column alongside the
[validation contract](ROUNDTRIP_VALIDATION.md). A role count alone cannot
show which method updates a state or which function calls another.

## Why the earlier runtime missed every strict target

In a replay of `7e2ff012`, all 24 runtime graphs changed node or edge
totals and the distribution of edge types. On `calculator` the runtime
expanded 12 nodes and 27 edges to 65 and 173. The minimal
`01_simple_state` kept five nodes but lost two of nine edges. The matrix
check also failed on 23 targets. Satisfying the role threshold could
never compensate for these graph changes.

The paired ledgers use one version of the forward extractor. Older
checkouts could break semantic conflicts by path-dependent identifiers.
The revised ordering uses the rule and qualified symbols while keeping
the priority and confidence comparison. In the recorded replay, the
selected inheritance mapping in `flask_app` changed from `NotFoundError`
to `AuthorizationError`. In `requests_lib`, the `MockAdapter` mapping
dropped out and the hidden-state count fell from eight to seven. These
changes affect the input to the comparison. A strict result tests
agreement between the two current passes. It cannot establish that
historic mapping choices or historical numerical values were preserved.

## Current Reverse-Synthesis Mechanism

A runtime package and a structural projection answer different questions.

| Artifact | What the generator uses | What the check establishes |
| --- | --- | --- |
| Runtime package | The parsed GNN, matrix declarations and role plan | The generated model code compiles. Runtime helpers can add declarations and edges absent from the original graph. |
| Projection from tables (`gnn-tables`) | Existing Source Coverage and Program Graph Connections tables for a single unambiguous Python module | A new extraction checks the reconstructed declarations, relations, roles and derived model without additional metadata. |
| Projection from a record (`gnn-structure-v1`) | A bounded `cogant-structure-v1` fence for supported graphs with multiple modules, ambiguous names or truncated tables | The same checks run on a projection that uses explicit module paths and link endpoints. |

COGANT chooses the mode before scoring. It never retries a failed verdict
with a different mode. The ordinary Markdown connections table groups relations by kind, limits
displayed rows and names endpoints without fully identifying their owners.
Two classes can each define `update`. A row that names `update` alone loses
the distinction. The fenced record assigns local references to declarations
and retains their relative module paths, names, kinds and async flags. It
records typed links between those references. Unconnected declarations
remain visible even when they have no links.

For example, when a method reads and writes its owning class, the projection
emits a state access and a state assignment. It discards the original
expression and its data. Re-extracting that module must recover both directed
links. The verifier also compares the complete typed graph, the roles of
each symbol and independently derived matrices. No source code, original role verdicts or
target scores are copied into the record.

For a supported repository, COGANT retains and compiles the runtime package
separately. The new forward pass runs on the projection without runtime
helpers or a semantic-target manifest. Unsupported or over-budget input keeps
the runtime path. A standalone GNN file passed to `reverse` does not acquire
the repository's structural evidence. Use a fresh output directory when
changing inputs.

## Current Failure Modes

- The [runtime-only comparison](https://github.com/ActiveInferenceInstitute/COGANT/blob/main/cogant/evaluation/dataset/roundtrip_runtime_only.jsonl)
  on the same fixtures did not reach the strict tier. Wrappers, matrix
  functions and policy scaffolding change node and
  link counts even when the role threshold passes. Compare rows by group
  and repository name, since ranking can change. The comparison changes
  the artifact that the verifier scores and, for the fenced mode, the
  available evidence.
- Each structural mode has a stateless action-only case with no observed
  A/B/C/D entries. See the [per-target results](ROUNDTRIP_EVAL.md).
  Matching graph structure does not supply the missing numerical evidence.
- A match covers only relationships the front end extracted. Application
  logic, input values and side effects remain outside this representation.
- The `cli_tool` and `notebook_module` fixtures carry source roles. The
  freshness gate rejects control-positive rows that have no original role
  evidence. Generated helpers cannot supply that evidence.

## Validation Commands

```bash
cd cogant
uv run python ../tools/regenerate_roundtrip_ledger.py
uv run python ../tools/regenerate_metrics.py
uv run python ../tools/check_metrics_fresh.py
```

For local smoke checks:

```bash
uv run pytest tests/integration/test_reverse_roundtrip.py -q --no-cov
uv run pytest tests/integration/test_reverse_roundtrip_fixtures.py -q --no-cov
uv run pytest tests/unit/test_metrics_api.py -q --no-cov
```

## What Remains

- Promote the existing held-out pilot into a frozen metrics/claim pipeline with no rule tuning after selection.
- Add JS/TS targets to the native roundtrip ledger, or keep cross-language
  evidence separate from Python-front-end release claims.
- Add one more small permissively licensed held-out fixture to test the limits of the in-sample result.
- Extend the supported projection subset while retaining independent graph
  and matrix checks. Report unsupported structures separately.
