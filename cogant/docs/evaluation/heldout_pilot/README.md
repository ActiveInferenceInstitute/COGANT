# Held-out roundtrip pilot (out-of-sample)

The June 9, 2026 pilot recorded a forward, reverse and second forward pass
on three external package directories. These exploratory results are
separate from the [native Python ledger](../ROUNDTRIP_EVAL.md). They do
not enter manuscript metrics.

The pilot selected packages outside the shipped fixture set. Establishing
an independent test split also requires recording source digests, fixture
selection and when rule tuning stopped.

## Pilot targets

| Repo | Ref | Target package |
|------|-----|----------------|
| `tqdm/tqdm` | v4.66.5 | `tqdm/` |
| `dateutil/dateutil` | 2.9.0.post0 | `src/dateutil/` |
| `yaml/pyyaml` | 6.0.2 | `lib/yaml/` |

`requests` is intentionally excluded — a reduction of it (`requests_lib`) is a
shipped fixture, so it is not held out.

## Results

| Target | `role_preservation_score` | `role_preserved` | `structurally_isomorphic` | `matrix_score` | `structural_score` | `generated_code_ok` |
|--------|:--:|:--:|:--:|:--:|:--:|:--:|
| tqdm | 1.0 | yes | **no** | 0.601 | 0.622 | yes |
| dateutil | 1.0 | yes | **no** | 0.658 | 0.583 | yes |
| pyyaml | 1.0 | yes | **no** | 0.600 | 0.642 | yes |

The table preserves the reported pilot measurements. The checkout does
not include the raw per-target JSON reports. A fresh run must record the
resolved commits, configuration, generator revision and raw output before
these results can be independently verified.

## Interpretation

Each pilot package reached a role-preservation score of 1.0. None met the
strict structural checks in the June pilot. The current in-sample
[native ledger](../ROUNDTRIP_EVAL.md) uses a
[structural projection](../ROUNDTRIP_IMPROVEMENT.md) for supported inputs.
These pilot results predate that method. Running the commands below with a
current checkout measures a new revision and may select a different profile.

Role counts measure the consistency of the translation and synthesis
cycle. Assessing semantic-role accuracy requires independent labels for
the original packages and an explicit evaluation of false positives and
false negatives. The pilot cannot establish generalization.

## Reproduce

```bash
mkdir -p /tmp/cogant_heldout && cd /tmp/cogant_heldout
git clone --depth 1 --branch v4.66.5     https://github.com/tqdm/tqdm.git tqdm
git clone --depth 1 --branch 2.9.0.post0 https://github.com/dateutil/dateutil.git dateutil
git clone --depth 1 --branch 6.0.2       https://github.com/yaml/pyyaml.git yaml
cd <cogant checkout>
uv run --directory cogant cogant roundtrip /tmp/cogant_heldout/tqdm/tqdm --json
uv run --directory cogant cogant roundtrip /tmp/cogant_heldout/dateutil/src/dateutil --json
uv run --directory cogant cogant roundtrip /tmp/cogant_heldout/yaml/lib/yaml --json
```
