# COGANT Roundtrip Evaluation

The [native ledger](https://github.com/ActiveInferenceInstitute/COGANT/blob/main/cogant/evaluation/dataset/roundtrip_results.jsonl)
records one row per Python fixture. The `evaluation.roundtrip` section of
[`METRICS.yaml`](https://github.com/ActiveInferenceInstitute/COGANT/blob/main/cogant/evaluation/METRICS.yaml)
summarizes those rows. Its role-preservation threshold is 0.5.

## Current Summary

| Metric | Current value |
| --- | ---: |
| Targets | 24 |
| ROLE_PRESERVED | 24 |
| DRIFT | 0 |
| FAILED | 0 |
| Non-native rows excluded from current counts | 0 |
| Strict structural isomorphism | 22 |
| Mean role-preservation score | 1.0000 |
| Median role-preservation score | 1.0000 |
| Min / max role-preservation score | 1.0000 / 1.0000 |
| Score source | `current_native` |

The role-preserved aggregate includes strict successes. The individual
verdicts below are mutually exclusive. All targets had exact role counts,
correct assignment to named symbols and a typed graph bijection. The two
action-only controls, `data_pipeline` and `multi_package_workspace`, have
zero comparable A/B/C/D arrays. They remain below the strict tier.

## Current Native Target Table

| # | Group | Target | s_role | Status | Orig H/O/A | Synth H/O/A |
| ---: | --- | --- | ---: | --- | ---: | ---: |
| 1 | control_positive | `async_service` | 1.0000 | STRUCTURALLY_ISOMORPHIC | 1 / 2 / 2 | 1 / 2 / 2 |
| 2 | control_positive | `calculator` | 1.0000 | STRUCTURALLY_ISOMORPHIC | 1 / 3 / 6 | 1 / 3 / 6 |
| 3 | control_positive | `cli_tool` | 1.0000 | STRUCTURALLY_ISOMORPHIC | 1 / 2 / 1 | 1 / 2 / 1 |
| 4 | control_positive | `data_pipeline` | 1.0000 | ROLE_PRESERVED | 0 / 0 / 2 | 0 / 0 / 2 |
| 5 | control_positive | `event_pipeline` | 1.0000 | STRUCTURALLY_ISOMORPHIC | 3 / 8 / 9 | 3 / 8 / 9 |
| 6 | control_positive | `flask_mini` | 1.0000 | STRUCTURALLY_ISOMORPHIC | 5 / 2 / 12 | 5 / 2 / 12 |
| 7 | control_positive | `multi_package_workspace` | 1.0000 | ROLE_PRESERVED | 0 / 0 / 1 | 0 / 0 / 1 |
| 8 | control_positive | `notebook_module` | 1.0000 | STRUCTURALLY_ISOMORPHIC | 1 / 2 / 1 | 1 / 2 / 1 |
| 9 | control_positive | `plugin_architecture` | 1.0000 | STRUCTURALLY_ISOMORPHIC | 0 / 3 / 3 | 0 / 3 / 3 |
| 10 | real_world | `flask_app` | 1.0000 | STRUCTURALLY_ISOMORPHIC | 10 / 31 / 23 | 10 / 31 / 23 |
| 11 | real_world | `json_stdlib` | 1.0000 | STRUCTURALLY_ISOMORPHIC | 3 / 2 / 11 | 3 / 2 / 11 |
| 12 | real_world | `requests_lib` | 1.0000 | STRUCTURALLY_ISOMORPHIC | 7 / 44 / 15 | 7 / 44 / 15 |
| 13 | zoo | `01_simple_state` | 1.0000 | STRUCTURALLY_ISOMORPHIC | 1 / 1 / 2 | 1 / 1 / 2 |
| 14 | zoo | `02_observer` | 1.0000 | STRUCTURALLY_ISOMORPHIC | 1 / 3 / 1 | 1 / 3 / 1 |
| 15 | zoo | `03_actor` | 1.0000 | STRUCTURALLY_ISOMORPHIC | 1 / 0 / 4 | 1 / 0 / 4 |
| 16 | zoo | `04_pomdp_minimal` | 1.0000 | STRUCTURALLY_ISOMORPHIC | 1 / 2 / 3 | 1 / 2 / 3 |
| 17 | zoo | `05_multi_factor` | 1.0000 | STRUCTURALLY_ISOMORPHIC | 1 / 2 / 3 | 1 / 2 / 3 |
| 18 | zoo | `06_hierarchical` | 1.0000 | STRUCTURALLY_ISOMORPHIC | 2 / 2 / 4 | 2 / 2 / 4 |
| 19 | zoo | `07_event_driven` | 1.0000 | STRUCTURALLY_ISOMORPHIC | 0 / 4 / 3 | 0 / 4 / 3 |
| 20 | zoo | `08_preferences` | 1.0000 | STRUCTURALLY_ISOMORPHIC | 1 / 1 / 1 | 1 / 1 / 1 |
| 21 | zoo | `09_policy` | 1.0000 | STRUCTURALLY_ISOMORPHIC | 1 / 1 / 3 | 1 / 1 / 3 |
| 22 | zoo | `10_constraint` | 1.0000 | STRUCTURALLY_ISOMORPHIC | 1 / 1 / 1 | 1 / 1 / 1 |
| 23 | zoo | `11_sensor_fusion` | 1.0000 | STRUCTURALLY_ISOMORPHIC | 3 / 3 / 6 | 3 / 3 / 6 |
| 24 | zoo | `12_full_pomdp` | 1.0000 | STRUCTURALLY_ISOMORPHIC | 5 / 4 / 8 | 5 / 4 / 8 |

H/O/A denotes hidden states, observations and actions. The verifier also
compares the other roles present in either extraction.

## Method

| Measured Python output | Targets | Strict | Evidence used by the reconstruction |
| --- | ---: | ---: | --- |
| `gnn-tables` | 12 | 11 | The existing Source Coverage and Program Graph Connections tables |
| `gnn-structure-v1` | 12 | 11 | Extended GNN with scoped declarations, module paths and typed links |
| Runtime-only comparison, same cohort | 24 | 0 | Conventional reverse synthesis, including the minimal profile |

The first two rows partition the cohort. The final row repeats it as a
[paired comparison](https://github.com/ActiveInferenceInstitute/COGANT/blob/main/cogant/evaluation/dataset/roundtrip_runtime_only.jsonl).
In the runtime-only run, all targets changed graph counts and edge kinds.
The full runtime adds matrix helpers, control logic and other declarations.
The compact minimal profile can also lose relationships. A perfect count
of roles alone cannot establish a structural match.

The verifier selects the representation **before** scoring. A full set of
unique names and containment relationships in a single module can be
recovered directly. A second module, ambiguous names or the 50-row display
limit can discard essential identity information. The bounded structural
record supplies that information without Python bodies, role assignments or
answers from the verifier. Unsupported inputs use the runtime path. A
failed structural comparison never triggers a search for a better score.

The runtime remains under `reverse/`. For structural modes the second
forward pass analyzes only the Python declarations in `projection/`.
The [validation contract](ROUNDTRIP_VALIDATION.md) describes the independent
graph, matrix, role and compilation checks. A projection supports static
analysis. Use the runtime package for simulation. No target is certified
for behavioral equivalence.

Run the following from the package directory to inspect both paths.

```bash
uv run cogant roundtrip examples/control_positive/calculator --require-strict --json --output output/structural
uv run cogant roundtrip examples/control_positive/calculator --runtime-only --json --output output/runtime
```

Generate both ledgers over the same Python fixtures under `examples/zoo/`,
`examples/control_positive/` and `examples/real_world/`.

```bash
cd cogant
uv run python ../tools/regenerate_roundtrip_ledger.py
uv run python ../tools/regenerate_roundtrip_ledger.py --runtime-only --output evaluation/dataset/roundtrip_runtime_only.jsonl
uv run python ../tools/regenerate_metrics.py
```

For a single fixture, `--only calculator` prints JSONL without replacing the
full ledger. Inspect `synthesis_mode`, `invariants`, `failed_invariants`,
`graph_delta`, `matrix_delta` and `role_delta` in each row. Timings vary by run.
The freshness gate reconciles both shipped ledgers against the Python
fixtures and each other. It checks the original measurement counts and
the mode of each row. Strict rows must also substantiate their graph,
role, GNN section and matrix claims with matching recorded deltas.

## Scope Limits

These are in-sample fixtures, including local examples modeled on libraries.
The cohort excludes JS-only inputs and the separate external evaluation
repositories. The graph describes statically extracted relationships.
The check cannot establish equivalent return values, control flow, side
effects, or the semantics of arbitrary source code.
