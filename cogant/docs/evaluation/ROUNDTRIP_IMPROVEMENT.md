# COGANT Roundtrip Synthesis Status

**Current source of truth:** [`evaluation/METRICS.yaml`](https://github.com/ActiveInferenceInstitute/COGANT/blob/main/cogant/evaluation/METRICS.yaml) and [`evaluation/dataset/roundtrip_results.jsonl`](https://github.com/ActiveInferenceInstitute/COGANT/blob/main/cogant/evaluation/dataset/roundtrip_results.jsonl).

## Current Result

The [native target table](ROUNDTRIP_EVAL.md) shows that each measured
fixture reaches the role-preservation threshold. Some role counts still
differ, and no row satisfies all the strict structural checks.

## Current Reverse-Synthesis Mechanism

The `reverse` command and a `roundtrip` run on a standalone GNN file
use the full Python package generator. It supplies the runtime, matrices,
generated tests and a manifest of semantic targets. Policy, context and
constraint scaffolds fill gaps in the declared role counts.

For a **repository roundtrip**, the first forward pass supplies the source
role counts. When the model has one state, one observation, two actions and
neutral preferences, the verifier can emit a single Python module. Its
constructor and update function supply the two actions. The second forward
pass classifies this code directly, without a role filter. The same
[strict structural checks](ROUNDTRIP_VALIDATION.md) still decide the result.
Use a fresh output directory when changing inputs. The minimal writer
accepts an identical rerun and rejects leftover code or a role manifest.

The original and renamed `tests/integration/roundtrip_strict_minimal` cases
exercise this behavior separately from the [native ledger](ROUNDTRIP_EVAL.md).
Run them from the package root with

```bash
uv run pytest tests/integration/test_reverse_roundtrip_fixtures.py -k strict_minimal -q --no-cov
```

## Current Failure Modes

The previous DRIFT rows, `cli_tool` and `notebook_module`, now carry source
HIDDEN_STATE, OBSERVATION, and ACTION roles and roundtrip as `ROLE_PRESERVED`.
They remain useful controls because `tools/check_metrics_fresh.py` still rejects
zero-origin control-positive rows that would otherwise launder generated
scaffolding into a saturated pass rate.

## Validation Commands

```bash
cd cogant
uv run python ../tools/regenerate_roundtrip_ledger.py
uv run python ../tools/regenerate_metrics.py
uv run python ../tools/check_metrics_fresh.py
```

For local smoke checks:

```bash
uv run pytest tests/integration/test_reverse_roundtrip.py -q --no-cov
uv run pytest tests/integration/test_reverse_roundtrip_fixtures.py -q --no-cov
uv run pytest tests/unit/test_metrics_api.py -q --no-cov
```

## What Remains

- Promote the existing held-out pilot into a frozen metrics/claim pipeline with no rule tuning after selection.
- Add JS/TS targets to the native roundtrip ledger, or keep cross-language
  evidence separate from Python-front-end release claims.
- Add one more small permissively licensed held-out fixture to test the limits of the in-sample result.
- Establish strict structural fidelity on the current fixtures without weakening
  the invariant definition.
