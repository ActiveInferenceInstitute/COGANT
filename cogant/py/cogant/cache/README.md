# Incremental cache

Set `PipelineConfig.incremental_since` to a Git revision to enable reuse.
An unchanged snapshot can recover complete stage results. When an input changes,
the runner analyzes the whole snapshot so unchanged modules remain in the graph.
An invalid Git revision, a dry run, or a missing export cannot yield a full hit.

## Identity and storage

`CacheKey` binds the repository path, content hash, COGANT version and digests
of the effective configuration, parser capabilities and translation rules.
The content hash covers ingest languages, the root ignore file and dependency
manifests. Dynamic evidence and the requested export layout affect reuse.
The runner checks the destination and current file and directory digests
before accepting a cached export.

`get_cache_dir()` chooses `$XDG_CACHE_HOME/cogant` when the environment value
is absolute and otherwise uses `~/.cache/cogant`. Set `PipelineConfig.cache_dir`
to isolate a run. Each entry lives at `<root>/<digest[:2]>/<digest>.json`.
Writes use a temporary file and atomic replacement. Readers check the key,
location, age and payload checksum. Legacy entries without the checksum cause
a miss and are replaced on a successful run. Use a trusted cache directory.
The checksum detects corruption and supplies no authentication.

## Inspecting a run

Read `bundle.metadata["incremental_stats"]` for `cache_hit`, `files_total`,
`files_changed`, `files_reparsed` and `reason`. A full hit reports zero files
reparsed. A cached bundle restores stage results and export evidence.
Callers that require live in-memory graph objects should run without
`incremental_since`.

`CacheStore` exposes `get`, `get_latest`, `put`, `invalidate`, `stats` and
`clear`. A `CacheEntry` holds the key, timestamp, stage results and hit flag.
See the [pipeline API](../api/README.md) and [cache guide](AGENTS.md).
