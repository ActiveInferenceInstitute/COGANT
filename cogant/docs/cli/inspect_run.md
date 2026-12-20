# Inspect a saved run

Use `cogant inspect-run` to check what a translation recorded, verify exported
files or compare two runs. Inspection works without the original checkout.
It does not rerun the pipeline or execute the analyzed project.

## 1. Choose a bundle

If you already have a run, skip translation. To create two runs for this
walkthrough, replace `./before` and `./after` with two versions of your
project. Keep the output directories separate and outside the source trees.

```bash
cogant translate ./before --output runs/base --no-layout-output --no-dynamic
cogant translate ./after --output runs/current --layout-output --no-dynamic
```

These [translation commands](commands.md#translate) skip dynamic enrichment
and keep the export and validation stages. The first writes a flat bundle at
`runs/base/bundle.json`. The second writes `runs/current/data/bundle.json`.
Either of the following commands inspects the second run.

```bash
cogant inspect-run runs/current
cogant inspect-run runs/current/data/bundle.json
```

A run directory must contain exactly one of `bundle.json` and
`data/bundle.json`. If both exist, name the intended JSON file explicitly.
The same rule applies to `--against`. Use regular files without symlinks.
Each bundle must be a UTF-8 JSON object of at most 64 MiB with unique keys
and finite numbers.

## 2. Check the evidence

The default text report summarizes the bundle, stage outcomes, parser
coverage, graph and semantic mappings. Start with the integrity checks.

| Status | What to do |
| --- | --- |
| `recorded` | The supported internal checks passed. Supply an export root to check the files. |
| `verified` | Declared exports also matched on disk. Check `strict_ready` for remaining gaps. |
| `incomplete` | Look for missing stage results, missing files, unavailable graphs or unsupported evidence. |
| `invalid` | Investigate failures, contradictory records, dangling references or a digest mismatch. |

Inspection reads exported files **only under roots you supply**. Use the
translation output directory, even when the bundle lives under `data/`.
If you copied the exports, point to the copy and preserve the relative
layout. Directory exports include their contents.

```bash
cogant inspect-run runs/current --check-exports runs/current --strict
```

Strict mode requires verified exports and no reported gaps. Review skipped
files, unsupported constructs, static errors, degraded or unknown parsers,
missing parser counts and unknown graph or mapping kinds. Also review export
warnings, artifacts marked unavailable, matrix warnings and missing upstream step
statuses. For example, a run with no hidden states can have matching files
and a `verified` status. Its `matrix_warnings` gap makes `--strict` exit 1.

The inspector checks stage summaries against the inventory, including parsed
modules, normalized facts, graph statistics and mapping IDs. It compares the
declared A, B, C and D shapes with the model. A truncated transition tensor B
uses its retained state indices. A and D still use the full state count.
The inspector reads saved validation results without recomputing matrix
entries or running upstream code. Verification cannot authenticate a producer,
confirm the source still matches or validate the model's scientific assumptions.

The stage list distinguishes explicit skips from missing outcomes.
`integrity.dynamic` records whether enrichment was disabled, omitted from
the plan, skipped for lack of data (`no_data`), or given coverage, traces
or both. An optional skip can pass the consistency checks. These checks do
not replay runtime data. Use the stage outcomes and parser counts to
decide which scientific claims the run can support.

A full incremental cache hit restores the previous graph without re-running
extraction. In that case the inspector can accept an absent extraction-time
capability report if the cache statistics record zero changed and reparsed
files and the remaining capability records and digest agree. Runtime traces
may add calls or increase their weights. They cannot rename a static node.

### Verify after visualization and publication

A translation records the files it wrote, including the complete
`gnn_package/` tree. Later steps have more evidence. For example, a batch
dashboard can show a roundtrip score that did not exist during translation.
The updated dashboard and figures go under `review/`. Keep the original
files in place.

```bash
cogant viz runs/current --layout-output
cogant inspect-run runs/current --check-exports runs/current --strict
```

Open `runs/current/review/site/inspection_dashboard.html` to see the newer
diagnostics. The dashboard at `runs/current/site/inspection_dashboard.html`
still describes the translation. The same separation applies to flat runs.
Select `--no-layout-output` for their input files.

| Question | Evidence to check |
| --- | --- |
| Did an original file change? | Run the strict command above against the run root. |
| Did the batch complete? | Check the target commands and failures in the batch's `run_manifest.json`. |
| Which figure went into the manuscript? | Read its source, digest and sidecar in the publication `output/figures/manifest.json`. |

The translation receipt covers only its declared exports. Editing a separate
review file cannot repair a broken receipt. Adding a file inside a declared
directory still invalidates the directory digest. For an older run whose
original files have already changed, recover the matching files from a known
copy or translate into a new directory. Running `viz` leaves the old
discrepancy visible.

Use the directory containing `bundle.json` or `data/bundle.json` for
`cogant viz`. For a batch, render each saved run separately. A batch parent
or an interior directory such as `gnn_package/` is rejected before rendering
so the recursive conversion cannot write into an existing export.

## 3. Compare a baseline

Put the candidate first. Changes run **from the baseline to the candidate**.
The two export checks are independent. Supplying one root leaves the other
run's exports unchecked.

```bash
cogant inspect-run runs/current --against runs/base
cogant inspect-run runs/current --against runs/base \
  --check-exports runs/current --baseline-exports runs/base \
  --format html --output review.html
```

Open `review.html` locally. Select a numbered node to explore its
neighborhood. The preview shows up to 18 nodes and 60 grouped edges.
Search and filter the displayed changes to find symbols of interest.
The report keeps full counts even when it shows only 40 change rows.

Read the comparison in this order.

1. **Identities.** Check source, configuration, parser and rule digests.
   Different output directories or layouts can change the configuration
   digest. An unknown identity means the evidence is insufficient to compare it.
2. **Nodes.** Matching uses kind, relative path and qualified name. Duplicate
   identities require matching IDs. A move or rename can appear as a removal
   and an addition. Shortened display labels never determine identity.
3. **Edges.** Direction, relationship kind and multiplicity matter. If
   `a → b` goes from `calls × 1` to `calls × 3`, that adds two edges even
   though it occupies one detail row.
4. **Roles.** A role change counts a shared node whose set of assigned roles
   changed. Check mapping availability and the number of shared nodes before
   interpreting zero changes. A confidence adjustment alone leaves the role
   set unchanged.

## 4. Use the report in automation

```bash
cogant inspect-run runs/current --against runs/base \
  --check-exports runs/current --baseline-exports runs/base \
  --format json --output review.json --strict --fail-on-change
```

Choose `--format text` (default), `json` or `html`. Output goes to stdout
unless you pass `--output` or `-o`. Choose a **new file** in an existing
directory outside both checked roots. Use a fresh name on subsequent runs.

| Exit | Meaning |
| --- | --- |
| `0` | Usable under the requested checks. This can include a recorded run or a comparison with changes. |
| `1` | Incomplete or invalid evidence, unmet strict checks, or insufficient comparison evidence for `--fail-on-change`. |
| `2` | Usage, input or write error. Both `--baseline-exports` and `--fail-on-change` require `--against`. |
| `3` | `--fail-on-change` found node, edge or shared-role changes in comparable runs. Identity differences alone do not trigger this exit. |

The CLI emits the report before returning `1` or `3`. Evidence failures take
precedence over change detection.

### JSON contract

The report uses `schema_version` `"1.0"`. Top-level `status` reflects the
least complete or most severe result across the inputs. `strict_ready`
summarizes whether all runs meet the strict checks, even without `--strict`.

- `candidate` and `baseline` each include `bundle_sha256`, `identities`,
  `integrity`, `stages`, `parsers`, `graph`, `dimensions` and `gaps`.
  Inspect `integrity.checks` for individual results and compare
  `checked_exports` with `export_count` inside `integrity`. Checked counts
  include mismatches. See `integrity.export_checks` for per-export status,
  one-based inventory position and expected and observed SHA-256 values.
  Only known core filenames appear by name. Other exports use a position
  label. Extra files inside a declared directory affect its digest. Unrelated
  siblings outside declared exports are out of scope.
- `comparison` includes `available`, `edges_complete`, `roles_available`,
  `shared_nodes`, addition and removal counts, `role_changes`, `changed`
  and `identities`. The `dimension_changes` fields are candidate counts minus
  baseline counts, or null when unavailable. The inspector calls the
  producer's `statespace.policies` list `preferences` because those IDs refer
  to the model's preferences. Model counts alone do not trigger exit 3.
  Use the counts for totals. The bounded `changes` list
  contains `kind`, `symbol`, `before` and `after`. Check `truncated` before
  treating the list as exhaustive.
- Without `--against`, both `baseline` and `comparison` are `null`.

### Python API

The [Python API](../api/README.md) returns the same report as a dictionary.
Callers choose how to act on its status.

```python
from cogant.api import inspect_run

report = inspect_run(
    "runs/current",
    against="runs/base",
    export_root="runs/current",
    baseline_root="runs/base",
)
print(report["status"], report["strict_ready"])
if report["comparison"]["available"]:
    print(report["comparison"]["added_nodes"])
```

Omit both root arguments for a bundle-only review. Invalid inputs can raise
`ValueError` or `OSError`. Inspect the report for evidence failures.

**Privacy.** Reports can expose symbol names, relationships, model details
and identifying digests. Review them before sharing, including HTML and
captured console output. Limit export roots to the run directories you
intend to check.
