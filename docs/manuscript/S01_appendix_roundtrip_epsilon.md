# Appendix A — Roundtrip Role Preservation {#sec:S01-appendix-roundtrip-epsilon}

This appendix reports the native v{{VERSION}} roundtrip ledger used by the main
text. The authoritative aggregate values are injected from
[`../cogant/evaluation/METRICS.yaml`](../../cogant/evaluation/METRICS.yaml); the
per-target rows are checked in at
[`../cogant/evaluation/dataset/roundtrip_results.jsonl`](../../cogant/evaluation/dataset/roundtrip_results.jsonl).

## A.1 Current aggregate ledger

| Metric | Value |
|---|---:|
| Total targets | {{TOTAL_TARGETS}} |
| Targets meeting the role threshold, including strict matches | {{ROLE_PRESERVED_COUNT}} |
| `DRIFT` targets | {{DRIFT_COUNT}} |
| `FAILED` targets | {{FAILED_COUNT}} |
| `STRUCTURALLY_ISOMORPHIC` targets | {{STRICT_ISOMORPHISM_COUNT}} |
| Mean role-preservation score | {{MEAN_ROLE_PRESERVATION_SCORE}} |
| Median role-preservation score | {{MEDIAN_ROLE_PRESERVATION_SCORE}} |
| Minimum role-preservation score | {{MIN_ROLE_PRESERVATION_SCORE}} |
| Maximum role-preservation score | {{MAX_ROLE_PRESERVATION_SCORE}} |
| Score source | `{{ROLE_PRESERVATION_SCORE_SOURCE}}` |

: Native v{{VERSION}} roundtrip aggregate ledger. {#tbl:fresh-v06-roundtrip}

Of {{TOTAL_TARGETS}} fixtures, {{ROLE_PRESERVED_COUNT}} meet the role
threshold. The {{STRICT_ISOMORPHISM_COUNT}} strict matches form a subset
of that total. Each row below has exactly one status. Its strict flag
provides a second way to find the subset.

## A.2 Per-target status

| Target | Group | `s_role` | Status | Strict structural? |
|---|---|---:|---|---|
{{ROUNDTRIP_TARGET_ROWS}}

: Native v{{VERSION}} per-target roundtrip status. {#tbl:roundtrip-per-target-current}

The control-positive fixtures `cli_tool` and `notebook_module` carry source
roles. The freshness gate rejects control-positive rows without original
hidden-state, observation or action evidence.

## A.3 Status definitions

| Status | Meaning in this manuscript |
|---|---|
| `STRUCTURALLY_ISOMORPHIC` | The role threshold and all strict checks described below pass. |
| `ROLE_PRESERVED` | The role threshold passes while at least one strict condition fails. |
| `DRIFT` | The roundtrip completes below the role threshold. |
| `FAILED` | An error prevents a successful roundtrip. |

The public role threshold is `s_role >= {{THRESHOLD_ROLE_PRESERVED}}`.
Strict verification additionally requires nonempty, equal role multisets,
matching roles by symbol, exact state, observation and action dimensions,
and a node bijection
that preserves node kinds and every directed edge's kind, endpoints and
multiplicity. For projections this correspondence also preserves module paths
and qualified names, so it cannot swap callees to hide a redirected call. The verifier compares the observed matrices, checks
the GNN sections and initial parameters, and requires generated Python to
compile. Missing numerical evidence cannot count as agreement.

**What the second pass measures.** The verifier selects a mode before
scoring and never retries based on the verdict. For an unambiguous single
module, `gnn-tables` reads the existing Source Coverage and Program Graph
Connections tables without additional metadata. Multiple modules,
ambiguous names or truncated tables can require the `gnn-structure-v1`
mode. Its bounded `cogant-structure-v1` fence retains relative module
paths, names, declaration kinds, async flags and typed links. It contains
no function bodies, role decisions or scores.

Both modes synthesize a Python projection and extract its graph and model
afresh. The verifier compares raw roles without a semantic-target filter.
The separately generated runtime package must also compile. Unsupported
inputs retain the runtime synthesis path. The
[per-target results](../../cogant/docs/evaluation/ROUNDTRIP_EVAL.md)
distinguish the modes. In each, an action-only fixture preserves its
roles but lacks observed matrices and therefore misses the strict tier.

**Paired comparison.** With `--runtime-only` the verifier skips the
projection and any added record. The
[runtime-only ledger](../../cogant/evaluation/dataset/roundtrip_runtime_only.jsonl)
covers the same fixtures and records no strict successes. Match rows by
group and target, since ranks can change. This comparison changes the
artifact under test and, for the fenced mode, the available information.
The result describes static reconstruction on the measured inputs. It
cannot establish behavioural equivalence or recovery from ordinary GNN.

## A.4 Reproducibility

Run the current freshness and manuscript-facing checks from the project root:

```bash
uv run python tools/check_metrics_fresh.py
uv run python tools/audit_manuscript_numbers.py
uv run python tools/claim_ledger.py --manuscript-dir docs/manuscript \
  --output-dir output/claim_ledger --fail-on-literal-numbers
```

When the ledger changes, regenerate `METRICS.yaml`, refresh the manuscript
variables, and rerun the docs/manuscript link audits before relying on the new
counts.
