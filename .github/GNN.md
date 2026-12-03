# GNN conformance

`gnn conformance (pinned)` is defined in `.github/workflows/ci.yml` (job key
`gnn-conformance`, which runs the `gnn` arm of the root `run_gate.py`) and
`.github/gnn-pin.json` records
`ActiveInferenceInstitute/Generalized_Notation_Notation` at `v5.4.0`
(`e2bba8ae2bb5c656558a59cfa5927229f3f4e436`). The arm invokes the producer's shared reader through
`cogant/scripts/check_gnn_importer.py`. Its explicit checkout path and arguments
select this repository's pin, pointer and specification files.

The job runs `uv sync --extra upstream --extra dev`, emits a package from
`cogant/examples/control_positive/calculator` with the pipeline runner, and
validates the resulting `gnn_package/model.gnn.md` at the `standard` and
`strict` levels of the pinned parser before running upstream steps 3, 5 and 6.
That probe is `cogant/scripts/gnn_conformance_probe.py`. It then runs `tests/unit/test_gnn_upstream_bridge.py`,
`tests/unit/test_gnn_upstream_bridge_contract.py`,
`tests/unit/test_upstream_pipeline_resolution.py` and
`tests/integration/test_upstream_gnn_pipeline.py`, then the audit-surface tests
in `tests/test_gnn_upstream_audit_surface.py`, and finishes with
`python ../tools/audit_release_integrity.py --no-openapi`. The shared reader
also discovers the repository's `*.gnn.md` specifications, including the zoo
examples. The probe reads the same pin through the reviewed producer bootstrap and
rejects a `standard`/`strict` run whose installed distribution records a
different PEP 610 commit; `cogant/uv.lock` remains observed dependency metadata
that the audit cross-checks against the `upstream` extra, not an independent
expected revision.

## Reviewed sources for hosted and local runs

The hosted job verifies both reviewed artifacts against their SHA-256 digests
before running the arm. The source manifest binds the v5.4.0 commit installed
by the `upstream` extra. The bootstrap and manifest come from the immutable
[producer release delivery](https://github.com/ActiveInferenceInstitute/Generalized_Notation_Notation/tree/e0ea668cb11c2d941675c24f2c91a91368258901).

For local use, run from the root of the COGANT checkout:

```bash
proof_dir="$(mktemp -d)"
producer="https://raw.githubusercontent.com/ActiveInferenceInstitute/Generalized_Notation_Notation/e0ea668cb11c2d941675c24f2c91a91368258901"
curl -fLSs "$producer/gnn_bootstrap.py" -o "$proof_dir/gnn_bootstrap.py"
curl -fLSs "$producer/v5.4.0-source-manifest.json" -o "$proof_dir/v5.4.0-source-manifest.json"
(
  cd "$proof_dir"
  sha256sum --check --strict <<'SUMS'
e04e9114c860a622f26ee8d323ac44b77c6484f5a29bdc7654fb298a9b58c3b2  gnn_bootstrap.py
aa843ab98c383d08788c7372bc5fc50131c32d2ba58964154ace656489eee193  v5.4.0-source-manifest.json
SUMS
)
export COGANT_GNN_BOOTSTRAP="$proof_dir/gnn_bootstrap.py"
export COGANT_GNN_MANIFEST="$proof_dir/v5.4.0-source-manifest.json"
export COGANT_GNN_PIN="$PWD/.github/gnn-pin.json"
python run_gate.py --prepare gnn
```

Keep those environment variables for direct optional API or CLI calls. An
editable source checkout can resolve its own pin. A COGANT wheel installed
outside that checkout needs `COGANT_GNN_PIN` to point to the canonical pin.
`COGANT_GNN_ORIGIN` defaults to `installed` and checks the genuine VCS origin
as well as the manifest's package files. Explicit `source` mode additionally
needs `COGANT_GNN_SOURCE_ROOT`. The core COGANT workflow needs neither the
optional upstream installation nor these variables.

## Cutover record

The pin moved from `v5.0.3` at `8f293d9ba810e6eda5c09842d9c7ed9ffa5f92c1` to
`v5.1.0` at `75c834bd8519dc7b5adc4d24f16bf393cfd1ecdf`, the first release whose
tree contains `src/gnn/importers.py` (added upstream in `e6a9d3917`). That
revision is the boundary the
[GNN–FEP contract](https://github.com/ActiveInferenceInstitute/Generalized_Notation_Notation/blob/main/docs/workflows/gnn-fep.md)
sets: before it, the arm could not call `python -m gnn.importers`; with it, the
interim local readers are deleted in the same change.

- `tools/gnn_upstream_audit_surface.py` read the expected revision from the
  `upstream` extra in `cogant/pyproject.toml` and the version from
  `cogant/uv.lock`. It now calls `gnn.importers.read_pin` on this pin.
- `tools/audit_release_integrity.py` held a second copy of pin-shape and
  pointer-token validation and `tests/test_release_integrity_pin.py` was its
  only subject. Both are deleted; `check_importer` and `check_pointer` report
  those findings, and the audit keeps the dependency facts it alone observes.
- No reader is vendored, and the pin advance is the only change to the
  revision the arm installs.
