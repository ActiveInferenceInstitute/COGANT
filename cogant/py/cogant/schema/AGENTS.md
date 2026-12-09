# Agents — py/cogant/schema

## Owner

GNN Lead

## Responsibilities

Current GNN format detection: `COGANT_SCHEMA_ID`, `UPSTREAM_GNN_VERSION_ID`,
`CURRENT_GNN_VERSION` (alias of the schema id), `UNSUPPORTED_GNN_VERSION`,
`GNN_V2_REQUIRED_SECTIONS`, and `detect_version`.

## Coordination

Upstream of `gnn/validator` and markdown export; keep section constants aligned with specs and docs.

## Files

- `versions.py` — `COGANT_SCHEMA_ID`, `UPSTREAM_GNN_VERSION_ID`, `CURRENT_GNN_VERSION`, `UNSUPPORTED_GNN_VERSION`, `GNN_V2_REQUIRED_SECTIONS`.
- `detector.py` — `detect_version` accepts the old `GNN v2.0.0` header and the current `GNN v1` plus `cogant_schema: 2.0.0` form.
- `__init__.py` — public exports.
