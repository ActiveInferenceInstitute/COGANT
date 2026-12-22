# Template Shell Tests

This directory lets `docxology/template` discover COGANT as a structurally valid
active project after promotion. It does not replace the real package tests under
`../cogant/tests/`.

Run:

```bash
python run_gate.py --prepare test-outer
```

The arm runs these tests against the installable package, because many import
`cogant` and `tools`. It leaves out `test_gnn_upstream_audit_surface.py`, which
the `gnn` arm runs after the [GNN setup](../.github/GNN.md).
