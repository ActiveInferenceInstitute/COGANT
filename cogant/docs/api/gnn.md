# `cogant.gnn`

The `cogant.gnn` package builds, formats, and validates Generalized Notation Notation packages. The on-disk artifact is produced by `GNNPackageBuilder`; `GNNValidator` produces a 0–100 score and an error/warning table.

## Package

::: cogant.gnn

## Package builder

::: cogant.gnn.package

## Matrix builder

Builds the A / B / C / D generative-model matrices from the rule output and the Markov blanket.

::: cogant.gnn.matrices

## Runner

::: cogant.gnn.runner

## Validator

::: cogant.gnn.validator

## JSON export

::: cogant.gnn.json_export

## Upstream bridge

Use the public functions on `cogant.gnn`, such as `run_upstream_validate_gnn`,
`parse_upstream_model_gnn_md`, and `run_upstream_pipeline`, to call the optional
upstream `gnn` package. Install the exact release selected by COGANT's
`upstream` extra as described in the [CLI reference](../cli_reference.md#upstream-gnn-25-step-pipeline).

The bridge loads the package on demand and checks its declared distribution
version and import ownership when ownership metadata is present. Its API floor
is GNN 4.0. The repository's [audit reference](../evaluation/GNN_UPSTREAM_AUDIT_SURFACE.md#pinned-upstream-release)
records the exact pinned version and what the conformance job verifies.

::: cogant.gnn.upstream_bridge

## Examples

Every public symbol exported by `cogant.gnn` (`GNNPackageBuilder`, `GNNValidator`, the matrix builder, the runner, the JSON exporter, and upstream bridge helpers) is exercised by the following references:

- **Zoo:** [`examples/zoo/01_simple_state/`](https://github.com/ActiveInferenceInstitute/COGANT/tree/main/cogant/examples/zoo/01_simple_state) — produces the smallest valid on-disk package (1 hidden state, 0 observations).
- **Zoo:** [`examples/zoo/04_pomdp_minimal/`](https://github.com/ActiveInferenceInstitute/COGANT/tree/main/cogant/examples/zoo/04_pomdp_minimal) — produces a complete A / B / C / D quadruple via the matrix builder.
- **Zoo:** [`examples/zoo/12_full_pomdp/`](https://github.com/ActiveInferenceInstitute/COGANT/tree/main/cogant/examples/zoo/12_full_pomdp) — full validator score = 100 / 100 reference.
- **Cookbook:** [Recipe 14: Validating a hand-written GNN against AII spec](../cookbook/14_gnn_validation.md) — `GNNValidator` walk-through.
- **Cookbook:** [Recipe: Interpret GNN output](../cookbook/interpret_gnn_output.md) — reading A / B / C / D from a real bundle.
- **Tutorial:** [Tutorial 5: Reading the A / B / C / D matrices](../tutorials/05_gnn_interpretation.md) — full narrative on the matrix builder + validator.
