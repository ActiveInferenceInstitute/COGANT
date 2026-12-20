# `upstream_bridge`

The bridge loads the optional **`generalized-notation-notation`** package
(import name `gnn`) on first use. The `upstream` extra selects the revision in
[the consumer pin](../../../../../.github/gnn-pin.json).
Follow the [GNN setup guide](../../../../../.github/GNN.md) to supply the
reviewed bootstrap and package manifest.

The default `COGANT_GNN_ORIGIN=installed` mode requires a PEP 610
`direct_url.json` recording the pinned Git repository and commit. The worker
checks that the loaded package belongs to that distribution and verifies its
files against the manifest. The installed identity test checks the finalized
`installed-vcs` receipt against the lock and the installation metadata.
Explicit `source` mode validates a selected source tree separately and leaves
the installed identity test skipped.

Callers should use this facade instead of a raw `import gnn`: the bridge
refuses an upstream older than 4.0 or a `gnn` package owned by another
distribution, and maps COGANT's facades onto the public API introduced in GNN 4.x
(`validate_gnn_syntax`, `validate_gnn_source`, `check_gnn_file_structure`).
The GNN 2.x `src.gnn` import surface no longer exists upstream.

Two independent surfaces:

* **Validation / parsing helpers** (`upstream_*` functions) — wrap
  individual upstream entry points (`validate_gnn_syntax`, `parse_gnn_file`,
  `process_gnn_directory`, …) with JSON-safe returns; validation reports an
  unavailable upstream instead of raising. Upstream validation is opt-in:
  `upstream_gnn=True`, `PipelineConfig.upstream_gnn_validation=True`, or a
  truthy `COGANT_ENABLE_UPSTREAM_GNN` when the caller leaves the choice open.
* **Pipeline driver** (`pipeline.py`) — runs the upstream **25-step
  pipeline** over a COGANT-built `gnn_package/` as one
  `python -m gnn.main --only-steps …` invocation. Steps `1_setup`, `2_tests`,
  `11_render`, and `12_execute` are skipped by default (`DEFAULT_SKIP_STEPS`);
  the bridge passes its skip list explicitly so these steps stay excluded even
  when a selected step declares them as prerequisites.

See [`AGENTS.md`](AGENTS.md) for the full `upstream_*` API surface,
the 25-step catalogue, the `UpstreamPipelineConfig` reference, the
opt-in `COGANT_ENABLE_UPSTREAM_GNN` / kill-switch `COGANT_DISABLE_UPSTREAM_GNN`
env flags (upstream validation is off by default), and the upstream
**Apache-2.0** license note (also tracked in `cogant/LICENSES.md`).
Current compatibility scope and retained historical results live in the
[upstream audit surface](../../../../docs/evaluation/GNN_UPSTREAM_AUDIT_SURFACE.md).
