# 01 — Forward pipeline from code to a program graph

Build the program graph of COGANT’s calculator fixture. Inspect its nodes and edges, then compare counts by node kind. A class or method is a structural kind. Semantic roles enter during translation in [notebook 02](02_explore_gnn.md).

Follow the [notebook setup instructions](README.md) and open this example in the checkout.

## 1. Find the calculator

Search the working directory and its parents so the same cells run from the package root and from `docs/notebooks/`.


```python
import cogant
from cogant.api.session import Session

print("COGANT version:", cogant.__version__)
```

    COGANT version: 0.8.0



```python
from pathlib import Path

relative = Path("examples/control_positive/calculator")
FIXTURE = next(
    base / relative
    for base in (Path.cwd(), *Path.cwd().parents)
    if (base / relative).is_dir()
)
print("Fixture:", relative)
print("Python files:", sorted(p.name for p in FIXTURE.rglob("*.py")))
```

    Fixture: examples/control_positive/calculator
    Python files: ['calculator.py']


## 2. Run the forward pipeline

The `Session` object is COGANT's high-level entry point. `build_graph()` automatically runs the prerequisite stages: ingest → static analysis → normalize → graph. The returned dict is a JSON-friendly serialisation of the underlying `ProgramGraph`.


```python
session = Session(repo_path=FIXTURE)
graph = session.build_graph()

nodes = graph.get("nodes", {})
edges = graph.get("edges", {})

print(f"Graph type: {graph.get('type')}")
print(f"Node count: {len(nodes)}")
print(f"Edge count: {len(edges)}")
print(f"Languages : {graph.get('metadata', {}).get('languages')}")
```

    Graph type: program_graph
    Node count: 12
    Edge count: 27
    Languages : ['python']


## 3. Count node kinds

Count structural units before assigning any roles. The chart displays the same counts in an interactive session.


```python
from collections import Counter

kind_counts = Counter(n.get("kind", "unknown") for n in nodes.values())
print("Node kinds:")
for role, count in kind_counts.most_common():
    print(f"  {role:<12} {count}")
```

    Node kinds:
      method       10
      module       1
      class        1



```python
# Pie chart of node-kind distribution.


import matplotlib.pyplot as plt

fig, ax = plt.subplots(figsize=(5, 5))
if kind_counts:
    labels, sizes = zip(*kind_counts.most_common())
    ax.pie(sizes, labels=labels, autopct="%1.0f%%", startangle=90)
    ax.set_title(f"Node kinds in {FIXTURE.name}")
else:
    ax.text(0.5, 0.5, "(empty graph)", ha="center", va="center")
    ax.set_axis_off()

plt.tight_layout()
plt.show()
```

## 4. Inspect five nodes

Sorting by qualified name gives a stable sample. The name shows which methods belong to the calculator class.


```python
sample = sorted(nodes.values(), key=lambda node: node["qualified_name"])[:5]
for node in sample:
    print(f"{node['kind']:<10} {node['qualified_name']}")
```

    module     calculator
    class      calculator.Calculator
    method     calculator.Calculator.__init__
    method     calculator.Calculator._execute_operation
    method     calculator.Calculator.assert_display


## 5. Smoke assertion

If the graph has zero nodes, something is broken upstream (ingest, parsing, or the fixture itself). Fail loudly so CI catches it.


```python
node_count = len(nodes)
assert node_count > 0, f"Expected a non-empty ProgramGraph, got {node_count} nodes"
print(f"OK — scan produced {node_count} nodes and {len(edges)} edges.")
```

    OK — scan produced 12 nodes and 27 edges.


Next, [export this graph as a GNN model](02_explore_gnn.md).
