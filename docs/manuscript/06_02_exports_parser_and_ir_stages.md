# Exports, parser capabilities, and progressive IR stages {#sec:06-02-exports-parser-and-ir-stages}


## Export targets

The primary export targets are the **Generalized Notation Notation (GNN)** canonical Markdown (`model.gnn.md`) and the equivalent companion JSON files described in `../cogant/docs/export/README.md`. Optional interop targets (GraphML, Parquet) support analysis in Gephi/yEd and DuckDB, and optional tensor views for PyTorch Geometric [@fey2019pyg], DGL [@wang2019dgl], or HDF5 [@hdfgroup2026hdf5spec] can be selected when downstream graph neural network training pipelines need to consume the program graph as a relational tensor. Ensure the Python environment includes optional dependencies for these tensor exports when those code paths are used.

For a graph export, inspect `exports_manifest.json` to identify the files produced by that run. The CLI returns a nonzero exit status if a requested format fails or is unsupported. On systems without Graphviz, the visualization extra can render SVG and PNG from the program graph. Request DOT separately to inspect the graph description. A failed render preserves the previous image, so its presence alone does not establish success.

## Python AST parser capabilities

The v{{VERSION}} front end relies on `cogant.static.parser.PythonASTParser`, which processes Python source through the standard-library `ast` module at the CPython version available in the runtime (3.12+ required, consistent with the `requires-python = ">=3.12"` declared in `../cogant/pyproject.toml`). The parser extracts the following construct categories:

- **Module-level entities**: module docstrings, `__all__` exports, top-level assignments.
- **Functions and methods**: `def` and `async def`, including signatures with positional, keyword, variadic (`*args`, `**kwargs`), and positional-only parameters. Default values are recorded as constant expressions where statically evaluable.
- **Classes**: class definitions, base classes, metaclasses, and the `__init__` / `__new__` boundary.
- **Decorators**: `@staticmethod`, `@classmethod`, `@property`, `@dataclass`, and arbitrary user-defined decorators. Decorator arguments are captured as attribute metadata.
- **Type annotations**: PEP 484 / 526 / 604 annotations on function parameters, return types, and variable assignments. Generic subscripts (`List[int]`, `Dict[str, Any]`) are preserved as type strings.
- **Comprehensions and generators**: list, set, dict comprehensions and generator expressions are represented as anonymous `FUNCTION` nodes with `READS`/`WRITES` edges (`cogant.schemas.core.EdgeKind`) to their enclosing scope.
- **Control flow**: `if`/`elif`/`else`, `for`/`while`/`else`, `try`/`except`/`finally`, `with`/`async with`, and `match`/`case` (Python 3.10+) are recognized as control-flow structure that informs `CONTROL_FLOW` semantic mappings (`cogant.schemas.semantic.MappingKind`); they are not assigned a dedicated `NodeKind`.
- **Imports**: `import` and `from ... import` statements produce `EdgeKind.IMPORTS` edges to the resolved module node when discoverable on the file system.
- **Constants**: module-level and class-level assignments to `Final` or ALL_CAPS names are represented as `VARIABLE` nodes (`cogant.schemas.core.NodeKind` has no separate constant kind).

Constructs that require runtime evaluation (for example `exec`, `importlib.import_module`, or dynamic `__getattr__`) cannot be fully resolved by the static front end and are therefore captured with correspondingly lower confidence rather than asserted as resolved structure.

## Progressive IR stages

Processing advances through six intermediate representations, each adding semantic detail atop its predecessor. The pipe table below is the canonical @tbl:progressive-ir-stages.

| Stage | IR name | Key additions | Typical output size (10K-function repo) |
|-------|---------|---------------|----------------------------------------|
| 1 | Repo IR | Raw entities and relationships per file; deduplication; merged type info | ~15 MB JSON |
| 2 | Program Graph IR | Consolidated directed graph $G=(V,E)$; stable identifiers; confidence and provenance on every node and edge | ~20 MB JSON |
| 3 | Semantic Mapping IR | Translation rules applied; semantic roles assigned; confidence adjusted by rule engine | ~22 MB JSON (graph + mapping log) |
| 4 | State Space IR | Variables, actions, transitions, observations; dynamic traces integrated where available | ~5 MB JSON (behavioral model) |
| 5 | Process Model IR | Higher-level control patterns (request--response, producer--consumer, state machines) | ~2 MB JSON |
| 6 | Validation IR | Coverage metrics, confidence distribution, schema compliance, consistency checks, reproducibility hashes | ~1 MB JSON (report) |

: Progressive IR stages and their contributions. {#tbl:progressive-ir-stages}

Stages 4 and 5 are **partial** for many repositories: the state-space compiler requires either execution traces or sufficient static structure (for example annotated state machines) to produce meaningful output. Where dynamic evidence is available, COGANT's ingestion pipeline follows the established pattern of attaching runtime observations (coverage, call frequencies, traces) to static program elements --- dynamic instrumentation frameworks such as Pin [@luk2005pin] and invariant detectors such as Daikon [@ernst2007daikon] established this general approach of augmenting static program structure with execution-time evidence. The pipeline tolerates missing stages gracefully; the Validation IR records which stages completed and which were skipped.

Run these checks from the repository root to verify parsing and exports.

```bash
uv run --directory cogant pytest --no-cov \
  tests/unit/test_analysis_graph_exports.py \
  tests/unit/test_export_formats.py tests/unit/test_export_bundle_contract.py \
  tests/unit/test_static_types_calls_gnn_json_export_type_targeted.py \
  tests/integration/test_export_pipeline.py -q
```

This checks export formats, bundle contracts, typed static extraction, and the
integration export path. These tests validate artifact shape and parser coverage
for the shipped fixtures; they do not establish complete Python semantic
resolution.
