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
| `recorded` | The saved evidence agrees internally. Supply an export root to check the files. |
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
missing parser counts and unknown graph or mapping kinds. A matching digest
alone cannot establish parser coverage. Verification checks consistency with
the saved record. It cannot authenticate the producer or confirm that a
source checkout still matches.

The stage list distinguishes explicit skips from missing outcomes.
`integrity.dynamic` records whether enrichment was disabled, omitted from
the plan, skipped for lack of data (`no_data`), or given coverage, traces
or both. An optional skip can pass the consistency checks. These checks do
not replay runtime data. Use the stage outcomes and parser counts to
decide which scientific claims the run can support.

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
   and an addition.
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
