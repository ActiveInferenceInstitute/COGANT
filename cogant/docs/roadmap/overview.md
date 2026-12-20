# COGANT roadmap overview

COGANT translates a software repository into a program graph and a Generalized
Notation Notation (GNN) bundle for Active Inference. The package declares its
version in `cogant/pyproject.toml`. See the [changelog](../changelog.md) for
release history and the repository's `TODO.md` and `tasks.yaml` for active work,
dependencies and acceptance criteria.

## Current capabilities and limits

| Area | What you can use | What to verify |
|---|---|---|
| Parsers | Python AST, JavaScript and TypeScript with a structural fallback, and experimental Rust and Go support | Check parser mode, skipped files and confidence before comparing languages. Java has no registered parser. |
| Graph evidence | Static analysis and enrichment from supplied runtime data | The pipeline does not run the target to collect traces. A missing trace leaves runtime behavior unobserved. |
| Translation | Rule-based role assignment, state-space compilation, GNN export and inspection dashboards | Check stage outcomes and artifact provenance. Roundtrip role preservation and structural isomorphism measure different properties. |
| Incremental analysis | Reuse of validated cached results | Verify equivalence with a full run for the language and changes under study. |
| Upstream validation | Separate, pinned GNN conformance checks | Record whether the optional validator ran. An unavailable validator supplies no validation result. |

See [known limitations](known_limitations_010.md) for details.

## Work towards release

1. Finish the pipeline, cache and server contracts and verify equivalent
   results across the supported language fixtures.
2. Extend robustness tests and held-out evaluation with source provenance,
   licensing, negative controls and explicit limits on generalization.
3. Measure memory and cancellation behavior on larger graphs. Check symbol
   identity across repository boundaries before combining results.
4. Verify upstream conformance independently, complete license review and
   qualify the release candidate with the aggregate gate.

The [0.6 series plan](version_060_planned.md) records earlier proposals.
The [1.0 plan](version_100_planned.md) describes longer-term goals. The task
board tracks which proposals are active.

## Quality bar

Read `cogant/evaluation/METRICS.yaml` for measurements at the recorded source
revision. For a particular run, check its manifest, configuration, selected
targets and [benchmark protocol](cogant_benchmarks.md). Keep in-sample results
separate from held-out results and consult the [evaluation notes](../evaluation/README.md)
before citing a score.

Run `uv run python tools/release_gate.py` from the repository root for the candidate
under review. Inspect the report, generated manuscript artifacts and figure
QA together. Hosted CI results and human license review need separate evidence.
