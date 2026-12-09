# GNN interoperability

COGANT can translate a codebase into its own GNN package and optionally check
the output with the upstream Generalized Notation Notation tools. Choose the
check that answers your question.

| Task | Where to start |
| --- | --- |
| Build and validate a COGANT package | [Read and interpret the exported matrices](../../cogant/docs/tutorials/05_gnn_interpretation.md) |
| Run selected upstream steps on an exported package | [Upstream CLI commands](../../cogant/docs/cli_reference.md#upstream-gnn-25-step-pipeline) |
| Call the upstream validator or pipeline from Python | [COGANT bridge API](../../cogant/docs/api/gnn.md#upstream-bridge) |
| Verify the repository's current dependency and model declarations | [Run the GNN gate](RUN_GUIDE.md#gnn-conformance-pin) |

The optional `upstream` extra selects the exact source revision recorded in
[the importer pin](../../.github/gnn-pin.json). A COGANT-generated document's
`GNNVersionAndFlags` field carries the upstream value `GNN v1`; COGANT's schema
id is `cogant_schema: 2.0.0` under `## ModelParameters`. The
[GNN audit reference](../../cogant/docs/evaluation/GNN_UPSTREAM_AUDIT_SURFACE.md)
explains which results belong to which upstream revision.

The [conformance job pointer](../../.github/GNN.md) names what the repository
checks. The GNN arm exercises the shared importer, emits and validates a
calculator package, and runs upstream Steps 3, 5 and 6 on it. This evidence
covers parsing, typing, and validation for the selected example. For runtime
results, select and run the relevant upstream steps and inspect their reported
outcomes.
