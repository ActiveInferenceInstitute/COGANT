# COGANT Cross-Language Roundtrip: JavaScript Observer

## Claim

The April 2026 JavaScript Observer study exercised the tree-sitter parser,
GNN export, Python synthesis and a second forward pass. It recorded a
one-sided overlap between the JavaScript and synthesized Python roles.
The [native evaluation](ROUNDTRIP_EVAL.md) covers a separate set of
Python fixtures and uses a symmetric score.

## Fixture

`examples/zoo/13_js_observer/observer.js` — minimal Observer class:

```javascript
class Observer {
  constructor(n_states) {
    this.state = new Array(n_states).fill(1 / n_states);
    this.observations = [];
  }
  update(obs) { this.observations.push(obs); }
  getState() { return this.state; }
  checkValid() { return this.state.every((s) => s >= 0); }
}
module.exports = { Observer };
```

Semantic intent (same as `zoo/02_observer` in Python):

| Method | Behaviour | Expected role |
| --- | --- | --- |
| `constructor(n_states)` | initialises a uniform belief over `n_states` and an empty observation log | HIDDEN_STATE scaffold |
| `update(obs)` | mutates the observation log; pure state mutation | ACTION |
| `getState()` | pure read-only getter | OBSERVATION |
| `checkValid()` | returns a boolean simplex invariant | CONSTRAINT |

A `package.json` with `{"name":"observer","version":"1.0.0"}` sits
next to the source so anything that keys off repo metadata still finds
an anchor.

## Forward Pipeline (JS → GNN)

The integration fixture in `tests/integration/test_cross_lang_roundtrip.py`
builds the JavaScript graph with a test helper before invoking the translation,
compilation and formatting stages. This diagnostic describes that specific
path.

```
observer.js
  → JavaScriptLanguageParser (tree-sitter-javascript)
  → ProgramGraphBuilder      (reuses _build_javascript_graph helper)
  → TranslationEngine        (shipping structural + semantic rules)
  → StateSpaceCompiler       (schema_name='js_observer')
  → GNNMatrices              (A/B/C/D)
  → ProcessExtractor         (ProcessModel)
  → GNNMarkdownFormatter     (model.gnn.md)
```

The April study recorded the following results.

| Stage | Output |
| --- | --- |
| Parser symbols | 1 class (`Observer`), 4 methods (`constructor`, `update`, `getState`, `checkValid`) |
| Program graph | 10 nodes / 19 edges (module, class, 4 methods, 4 variable / attr nodes) |
| Semantic mappings | 6 |
| Role multiset | `HIDDEN_STATE: 1, OBSERVATION: 2, ACTION: 2, CONSTRAINT: 1` |
| State-space | n_states=1, n_obs=2, n_actions=2 |
| Matrix A (2×1) | `[[1.0], [1.0]]` |
| Matrix B (1×1×2) | identity per action |
| Matrix C (len 2) | `[0.0, 0.0]` (no preference gradient) |
| Matrix D (len 1) | `[1.0]` |
| GNN markdown | 14 477 chars, all six canonical sections present |

Sections verified in the emitted GNN markdown:
`StateSpaceBlock`, `Connections`, `ActInfOntologyAnnotation`,
`InitialParameterization`, `ModelParameters`, `Time`.

## Roundtrip (role-preservation)

```
R1 (JS forward)    = {HIDDEN_STATE: 1, OBSERVATION: 2, ACTION: 2, CONSTRAINT: 1}
R2 (re-forward)    = {HIDDEN_STATE: 1, OBSERVATION: 8, ACTION: 5,
                      POLICY: 2, CONSTRAINT: 10, CONTEXT: 3}
```

The integration test `test_js_forward_reverse_forward_role_match_above_threshold`
divides the multiset intersection by the number of original JS role
assignments. It requires one-sided overlap greater than 0.5. For the recorded
counts this gives `6 / 6 = 1.0`. Each original role is present at least as
often in R2. The additional synthesized roles do not reduce this measure.

The native scorer in `cogant.reverse.idempotency._role_preservation_score`
averages the smaller count divided by the larger count over the **union**
of roles. POLICY and CONTEXT appear only in R2 and each contributes zero.
Applying the symmetric calculation to the same recorded counts gives

```text
(1 + 2/8 + 2/5 + 1/10 + 0 + 0) / 6 ≈ 0.2917
```

That value falls below the public threshold of 0.5. It is a calculation on
the April counts. The JavaScript fixture has no row or release status in
the native Python ledger.

## Active Inference Cycle (10-step trajectory)

Feeding the JS-derived matrices into `cogant.runtime.loop.AgentRuntime`:

```
  t  obs  action     state_dist   free_energy
---  ---  ------  ------------  ------------
  0    0    u_c0        [1.000]     -0.000000
  1    0    u_c0        [1.000]     -0.000000
  2    0    u_c0        [1.000]     -0.000000
  3    0    u_c0        [1.000]     -0.000000
  4    0    u_c0        [1.000]     -0.000000
  5    0    u_c0        [1.000]     -0.000000
  6    0    u_c0        [1.000]     -0.000000
  7    0    u_c0        [1.000]     -0.000000
  8    0    u_c0        [1.000]     -0.000000
  9    0    u_c0        [1.000]     -0.000000
```

The recorded trajectory has a single hidden state and flat preferences.
It demonstrates that this model could run through the perception-action
loop. It provides no evidence of how closely the matrices capture the
JavaScript program's behavior.

## Python Twin Comparison

The Python fixture `examples/zoo/02_observer/sensor.py` and JavaScript fixture
`examples/zoo/13_js_observer/observer.js` both model an observer. Their
methods and role populations differ. The JavaScript example includes a
`checkValid()` constraint and an `update(obs)` mutator. See the
[Python fixture table](ROUNDTRIP_EVAL.md) for the measured `02_observer`
score and role counts.

## Interpretation

The example exercises multiple front ends and checks recovery of the
original role assignments by count. It cannot establish graph identity,
matrix calibration or cross-language semantic equivalence. In particular,
the single hidden-state representation does not enumerate every possible
value of the JavaScript constructor argument.

## Reproduction

From the package root, run the integration checks with the optional grammar
installed.

```bash
uv run --extra dev --extra multilang pytest tests/integration/test_cross_lang_roundtrip.py -v --no-cov
```

The tests cover parsing, role mappings, matrix shapes, GNN sections,
one-sided overlap and runtime execution. They can skip when the grammar
is unavailable. The overlap test checks a lower bound and does not assert
the exact April counts.

## File Manifest

- `examples/zoo/13_js_observer/observer.js` — JavaScript Observer fixture
- `examples/zoo/13_js_observer/package.json` — minimal npm package metadata
- `examples/zoo/13_js_observer/README.md` — fixture description
- `tests/integration/test_cross_lang_roundtrip.py` — six-test suite
- `CROSS_LANG_ROUNDTRIP.md` — this document
