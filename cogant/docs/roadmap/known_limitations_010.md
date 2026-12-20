# Known limitations

See the [overview](overview.md) and the repository's `TODO.md` for current
priorities. Proposed improvements have no guaranteed release date.

---

## Active Limitations

### 1. Language Support: Parsers for Python/JS/TS Plus Experimental Rust/Go

Registered parsers cover Python (CPython `ast`), JavaScript / TypeScript
(tree-sitter-preferred with a structural fallback), and experimental structural
parsers for Rust and Go. Java, C/C++, Ruby, PHP, and other languages have no
parser, though file enumeration recognizes their extensions.

File discovery can also send Cython files to Python's AST parser. For
example, PyYAML's `yaml/_yaml.pyx` contains Cython syntax and fails to
parse even when the rest of the repository yields a graph. Check each
file's parse errors before treating the graph as complete.

The repository roundtrip verifier uses the Python-oriented
`Session.extract_static()` path. Use the language plugin directly for the
[JavaScript and Python comparison](../notebooks/12_cross_language.md).

Manual annotations do not establish parser coverage. The [feature
backlog](feature_backlog.md) describes proposed extensions.

---

### 2. No Self-Generated Runtime Traces

COGANT does not execute the analyzed code. The `dynamic` stage can enrich the
graph with runtime evidence (coverage databases, execution traces) when such data
is supplied. Set `coverage_path` or `trace_path` on `PipelineConfig` or use a
target with a `.coverage` file. The stage reports a skip when no data is
available.

**Impact:** Dynamic dispatch, monkey-patching, and probabilistic runtime branching are not modeled.
OBSERVATION false negatives occur when a value is conditionally observed only at runtime.

Supply coverage or traces collected separately. A change since a Git revision
provides no evidence that the changed lines executed.

---

### 3. Single-Repository Analysis

`ProgramGraph` models one repo at a time. Cross-service relationships (microservices, monorepos
with multiple packages) are invisible to the Markov blanket partition.

Analyze each repository separately and retain its identity. Cross-repository
analysis still needs explicit package boundaries and collision checks.

---

### 4. Limited Type Inference

Translation rules use type annotations where present. Un-annotated Python code (Django,
Flask scripts, data science notebooks) has lower rule confidence due to missing type evidence.

**Impact:** `ObservationRule` and `ActionRule` false negatives increase without type hints.

**Workaround:** Add `from __future__ import annotations` + minimal type hints to critical paths.

Intra-procedural type inference remains a proposal.

---

### 5. Dulwich Edge-Density Regression Risk

Dense graphs can increase time and memory costs. Compare runs on the same
Dulwich revision and record graph size, machine details, elapsed time and
peak memory before drawing conclusions about a regression.

**Workaround:** Use `cogant analyze --incremental <git-ref>` for unchanged-snapshot cache reuse.
Split large monorepos by module: `cogant translate --include src/core/`.

**Target fix:** Keep Dulwich-class fixtures in the performance suite and add streaming graph/export
paths for larger held-out repositories.

---

### 6. No IDE Integration

No bundled VS Code or JetBrains plugin is available.

**Workaround:** Use `cogant visualize` to generate PNG/PDF/HTML reports for manual review.

**Target fix:** VSCode extension planned for v1.0 (depends on API freeze).

---

### 7. Alias Analysis Missing

Assignment aliasing (`x = y`) creates spurious WRITES edges. This inflates node degree
and can cause `MutatingSubsystemRule` false positives.

Alias analysis remains a proposal.

---

### 8. Sandbox Environment Constraints

Restricted environments may prevent dependency downloads, Git writes or
network access. Use a prepared offline environment for core tests. Document
which optional checks require additional resources and which checks ran.

---

### 9. Metrics provenance

Run `uv run python ../tools/regenerate_metrics.py` from `cogant/` when
refreshing measurements. Verify the recorded source revision and run the
metrics freshness gate before using `evaluation/METRICS.yaml` in manuscript
claims.

## Resolved limitations

See the [changelog](../changelog.md) for shipped fixes. For roundtrip results,
consult the native ledger and `evaluation/METRICS.yaml` at the relevant
revision. Report role preservation separately from strict structural
isomorphism.
