# 07 — Analyze a Flask-style application

Run the forward pipeline on a local web application fixture. Compare graph node kinds with semantic mappings, then inspect the source symbols associated with each role. Use the [notebook setup](README.md).

## 1. Locate the Flask fixture

The fixture is a deliberately framework-free Flask lookalike — it reimplements routing, middleware, request/response objects, and error handling in a few hundred lines so you can run COGANT on it without needing Flask installed. This keeps the notebook hermetic across environments.


```python
from pathlib import Path

relative = Path("examples/real_world/flask_app")
FIXTURE = next(
    base / relative
    for base in (Path.cwd(), *Path.cwd().parents)
    if (base / relative).is_dir()
)
print("Fixture:", relative)

from cogant.api.session import Session

print("Python files:", sorted(p.name for p in FIXTURE.glob("*.py")))
```

    Fixture: examples/real_world/flask_app
    Python files: ['__init__.py', 'app.py', 'config.py', 'models.py', 'services.py', 'utils.py']


## 2. Build the program graph

`Session.build_graph()` runs ingestion, static analysis, normalization and graph construction on the fixture’s Python files.


```python
session = Session(repo_path=FIXTURE)
graph = session.build_graph()

nodes = graph.get("nodes", {})
edges = graph.get("edges", {})

print(f"Graph type  : {graph.get('type')}")
print(f"Nodes       : {len(nodes)}")
print(f"Edges       : {len(edges)}")
print(f"Languages   : {graph.get('metadata', {}).get('languages')}")
```

    Graph type  : program_graph
    Nodes       : 101
    Edges       : 226
    Languages   : ['python']


## 3. Count node kinds

How many classes, methods and functions did the scanner identify? These counts summarize structure before semantic translation.


```python
from collections import Counter

kind_counts = Counter(n.get("kind", "unknown") for n in nodes.values())
print("Kind distribution:")
for kind, count in kind_counts.most_common():
    print(f"  {kind:<12} {count}")
```

    Kind distribution:
      method       57
      class        25
      function     10
      module       6
      event        3


## 4. Inspect semantic mappings

`translate_to_gnn()` returns a summary. To trace mappings to graph nodes in this exercise, inspect the session’s internal `_semantic_mappings` artifact. Its structure can change between releases.


```python
gnn = session.translate_to_gnn()
print(f"GNN type       : {gnn.get('type')}")
print(f"Top-level keys : {sorted(gnn.keys())}")
print(f"Mapping count  : {gnn.get('mapping_count')}")

# Pull the full SemanticMapping dict from the session's internal
# bundle. Each value has a `.kind` (MappingKind enum) plus a list of
# graph node ids the mapping covers.
semantic_mappings: dict = session._bundle.artifacts.get("_semantic_mappings", {})  # noqa: SLF001
print(f"SemanticMappings: {len(semantic_mappings)}")
```

    GNN type       : gnn_model
    Top-level keys : ['edge_indices', 'embeddings', 'filtered_out_count', 'mapping_count', 'mapping_ids', 'min_confidence', 'node_features', 'type']
    Mapping count  : 74
    SemanticMappings: 74


## 5. Count mappings by role

One mapping can refer to several graph nodes. Count the mappings first, then resolve the node identifiers in the next step.


```python
def _role_of(mapping) -> str:
    """Read the role from a mapping object or dictionary."""
    kind = getattr(mapping, "kind", None)
    if kind is None and isinstance(mapping, dict):
        kind = mapping.get("kind")
    return getattr(kind, "value", str(kind)).upper() if kind is not None else "UNKNOWN"


role_counts = Counter(_role_of(m) for m in semantic_mappings.values())
if role_counts:
    print("Role distribution:")
    for role, count in role_counts.most_common():
        print(f"  {role:<15} {count}")
else:
    print("(no semantic mapping returned for this fixture)")
```

    Role distribution:
      OBSERVATION     31
      ACTION          23
      HIDDEN_STATE    10
      CONTEXT         5
      POLICY          4
      CONSTRAINT      1


## 6. Which symbols contributed to each role?

Resolve the graph fragments associated with each mapping. Show a sample of the distinct symbol names for each role and compare the names with the source. A name alone cannot establish that the inferred role is correct.


```python
from collections import defaultdict

by_role: dict[str, list[str]] = defaultdict(list)
for mapping in semantic_mappings.values():
    role = _role_of(mapping)
    fragment_ids = getattr(mapping, "graph_fragment_node_ids", None) or []
    if not fragment_ids:
        label = getattr(mapping, "semantic_label", "") or "<unlabeled>"
        by_role[role].append(label)
        continue
    for nid in fragment_ids:
        node = nodes.get(nid, {})
        qname = node.get("qualified_name") or node.get("name") or nid
        by_role[role].append(qname)

for role in sorted(by_role):
    names = sorted(set(by_role[role]))
    print(f"{role} ({len(names)}):")
    for name in names[:6]:
        print(f"    - {name}")
    if len(names) > 6:
        print(f"    ... +{len(names) - 6} more")
```

    ACTION (23):
        - app.Application.__init__
        - app.Application._handle_error
        - app.Application.dispatch
        - app.AuthMiddleware.__init__
        - app.Route.__init__
        - app.create_app
        ... +17 more
    CONSTRAINT (1):
        - models.Model.validate
    CONTEXT (5):
        - config.BaseConfig
        - config.ConfigError
        - config.DevelopmentConfig
        - config.ProductionConfig
        - config.TestingConfig
    HIDDEN_STATE (11):
        - app.Application
        - app.AuthMiddleware
        - app.Route
        - models.Field
        - models.Post
        - models.User
        ... +5 more
    OBSERVATION (30):
        - app.Application._finalise
        - app.Application.errorhandler
        - app.AuthMiddleware.before_request
        - app.LoggingMiddleware.__init__
        - app.LoggingMiddleware.before_request
        - app.Request.get_header
        ... +24 more
    POLICY (4):
        - app.Application.route
        - app.LoggingMiddleware
        - app.Middleware
        - utils.retry


## 7. Check for an incomplete scan

Require at least ten graph nodes, an edge and a semantic mapping. These are lower bounds for this fixture.


```python
assert len(nodes) >= 10, f"Expected >=10 nodes, got {len(nodes)}"
assert len(edges) >= 1, f"Expected >=1 edge, got {len(edges)}"
assert len(semantic_mappings) >= 1, f"Expected >=1 semantic mapping, got {len(semantic_mappings)}"
print(f"OK — {len(nodes)} nodes, {len(edges)} edges, {len(semantic_mappings)} semantic mappings.")
```

    OK — 101 nodes, 226 edges, 74 semantic mappings.


## 8. Next step

Pick one mapped function and inspect its implementation. If the role looks surprising, try testing a more specific name or edge condition in [notebook 10](10_rule_dsl.md).
