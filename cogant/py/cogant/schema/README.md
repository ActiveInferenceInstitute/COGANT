# schema

Current GNN schema detection and validation. COGANT emits the upstream header
value `GNN v1` under `## GNNVersionAndFlags` and carries its own schema id as
`cogant_schema: 2.0.0` under `## ModelParameters`. The detector accepts that
form and the old `GNN v2.0.0` header, and rejects unsupported GNN headers
instead of guessing. `cogant migrate migrate <file>` rewrites an old header to the
current form and is idempotent on current files. The schema id is independent of the optional
upstream `generalized-notation-notation` package release. See [AGENTS.md](AGENTS.md),
[../AGENTS.md](../AGENTS.md). For Pydantic program-graph schemas see `schemas/`.
