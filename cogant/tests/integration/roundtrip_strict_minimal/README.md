# Strict roundtrip control

A signal holds one level. The getter reads it and the update function changes it.
The constructor initializes the level, so the analyzer records two actions,
one hidden state and one observation.

From the inner package root, run both the original and renamed cases with

```sh
uv run pytest tests/integration/test_reverse_roundtrip_fixtures.py -k strict_minimal -q --no-cov
```

Both cases must preserve graph counts and edge kinds, the role multiset,
matrix shapes and values, and GNN sections. They also compile the generated
Python. This small regression control is separate from the evaluation corpus.
