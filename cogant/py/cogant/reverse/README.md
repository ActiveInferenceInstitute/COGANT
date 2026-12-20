# reverse

GNN → Python synthesis and round-trip checks. See [AGENTS.md](AGENTS.md), [../AGENTS.md](../AGENTS.md).

## Inspect a repository roundtrip

The verifier writes a runtime under `reverse/` and, when supported, reconstructs
a Python structural projection under `projection/`. It analyzes that projection
from scratch. The `synthesis_mode` field tells readers which artifact the verdict
covers. Select `--runtime-only` to measure the runtime separately, or
`--require-strict` to require the stronger verdict at the CLI.

- `tables.py` recovers unambiguous single-module inventories from the existing GNN.
- `structure.py` validates a bounded optional record of declarations and typed relations.
- `projection.py` lowers the saved model into Python declarations for static analysis.
- `topology.py` checks a typed bijection, directed multiplicities and role subjects.
- `matrix_evidence.py` checks finite numeric arrays and the original factor tables.

See the [paired evaluation](../../../docs/evaluation/ROUNDTRIP_EVAL.md).
