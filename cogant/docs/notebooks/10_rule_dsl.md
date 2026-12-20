# 10 — Inspect the YAML rule DSL

Load four translation rules, score each node in a small graph and inspect which rule wins for each node. Use the [notebook setup](README.md) or start with the [introductory example](05_custom_rules.md).

## 1. The DSL schema

A YAML rule file has a single top-level key `rules`, whose value is a list of rule declarations. Each rule has:

| Field | Type | Purpose |
| --- | --- | --- |
| `name` | string | Human-readable identifier (unique per file). |
| `role` | string | Active Inference role the rule assigns on match. |
| `confidence` | float | Score in `(0, 1]` — higher wins in conflicts. |
| `description` | string | Optional free-text docs. |
| `conditions` | list | One or more conditions; **all** must match (AND). |

Supported condition keys are `node_kind`, `name_pattern` (a glob), `has_method`, and `edge_type`.


```python
from __future__ import annotations

RULES_YAML = """
rules:
  - name: HandlerMethodsAreActions
    role: ACTION
    confidence: 0.88
    description: Methods ending in _handler perform a side effect.
    conditions:
      - node_kind: method
        name_pattern: '*_handler'

  - name: SensorClassesAreObservations
    role: OBSERVATION
    confidence: 0.90
    description: Classes named Sensor* read from the environment.
    conditions:
      - node_kind: class
        name_pattern: 'Sensor*'

  - name: ValidatorFunctionsAreConstraints
    role: CONSTRAINT
    confidence: 0.80
    description: Module-level validate_* functions enforce invariants.
    conditions:
      - node_kind: function
        name_pattern: 'validate_*'

  - name: PlannerClassesArePolicies
    role: POLICY
    confidence: 0.75
    description: Classes ending in Planner select actions.
    conditions:
      - node_kind: class
        name_pattern: '*Planner'
"""
```

## 2. Load and compile

The loader turns a Python dict (or a YAML file path) into a `DSLRuleSet`. The compiler turns each declarative rule into a `CompiledRule` with a `match(node, graph) -> float` method.


```python
import yaml

from cogant.translate.dsl import compile_ruleset, load_rules_from_dict

ruleset = load_rules_from_dict(yaml.safe_load(RULES_YAML))
compiled = compile_ruleset(ruleset)

print(f"Loaded   : {len(ruleset.rules)} rules")
print(f"Compiled : {len(compiled)} CompiledRule objects")
for r in ruleset.rules:
    print(f"  - {r.name:<32} role={r.role:<10} conf={r.confidence}")
```

    Loaded   : 4 rules
    Compiled : 4 CompiledRule objects
      - HandlerMethodsAreActions         role=ACTION     conf=0.88
      - SensorClassesAreObservations     role=OBSERVATION conf=0.9
      - ValidatorFunctionsAreConstraints role=CONSTRAINT conf=0.8
      - PlannerClassesArePolicies        role=POLICY     conf=0.75


## 3. Build a small graph that exercises every rule

We hand-construct a `ProgramGraph` with five nodes: one match per rule plus one that should *not* match any rule. Hand-building lets us reason about ground truth without having to scan a repository.


```python
from cogant.schemas.core import Node, NodeKind
from cogant.schemas.graph import GraphMetadata, ProgramGraph

graph = ProgramGraph(metadata=GraphMetadata(repo_uri="synthetic://rule-dsl-demo"))

specs = [
    ("n_click", NodeKind.METHOD, "click_handler", "demo.Ui.click_handler"),
    ("n_temp", NodeKind.CLASS, "SensorTemperature", "demo.SensorTemperature"),
    ("n_val", NodeKind.FUNCTION, "validate_config", "demo.validate_config"),
    ("n_plan", NodeKind.CLASS, "RoutePlanner", "demo.RoutePlanner"),
    ("n_util", NodeKind.FUNCTION, "helper", "demo.helper"),
]
for nid, kind, name, qname in specs:
    graph.add_node(Node(id=nid, kind=kind, name=name, qualified_name=qname))

print(f"Graph: {len(graph.nodes)} nodes")
```

    Graph: 5 nodes


## 4. Apply the rules and record every firing

For every `(node, rule)` pair we compute a match score. Non-zero scores mean the rule *fired* on that node. Zero means no match. We record firings as a small table.


```python
firings: list[dict] = []
for node in graph.nodes.values():
    for rule in compiled:
        score = rule.match(node, graph)
        if score > 0.0:
            firings.append(
                {
                    "node": node.name,
                    "kind": node.kind.value,
                    "rule": rule.name,
                    "role": rule.role,
                    "score": round(score, 3),
                }
            )

print(f"Total firings: {len(firings)}")
header = f"{'node':<20} {'kind':<10} {'rule':<35} {'role':<12} {'score':>6}"
print(header)
print("-" * len(header))
for f in firings:
    print(f"{f['node']:<20} {f['kind']:<10} {f['rule']:<35} {f['role']:<12} {f['score']:>6.3f}")
```

    Total firings: 4
    node                 kind       rule                                role          score
    ---------------------------------------------------------------------------------------
    click_handler        method     HandlerMethodsAreActions            ACTION        0.880
    SensorTemperature    class      SensorClassesAreObservations        OBSERVATION   0.900
    validate_config      function   ValidatorFunctionsAreConstraints    CONSTRAINT    0.800
    RoutePlanner         class      PlannerClassesArePolicies           POLICY        0.750


## 5. Select a winning role for this example

Keep the highest scoring rule per node. In this example, tied scores retain the first match. The full translation engine can also use graph context and other rule families.


```python
winners: dict[str, dict] = {}
for f in firings:
    current = winners.get(f["node"])
    if current is None or f["score"] > current["score"]:
        winners[f["node"]] = f

print("Winning role per node:")
for node_name in sorted(n.name for n in graph.nodes.values()):
    if node_name in winners:
        w = winners[node_name]
        print(f"  {node_name:<20} -> {w['role']:<12} (rule={w['rule']}, score={w['score']:.2f})")
    else:
        print(f"  {node_name:<20} -> (no match)")
```

    Winning role per node:
      RoutePlanner         -> POLICY       (rule=PlannerClassesArePolicies, score=0.75)
      SensorTemperature    -> OBSERVATION  (rule=SensorClassesAreObservations, score=0.90)
      click_handler        -> ACTION       (rule=HandlerMethodsAreActions, score=0.88)
      helper               -> (no match)
      validate_config      -> CONSTRAINT   (rule=ValidatorFunctionsAreConstraints, score=0.80)


## 6. Assert the expected match set

Exactly four nodes should have matched — one per rule — and `helper` should have no match.


```python
expected = {
    "click_handler": "ACTION",
    "SensorTemperature": "OBSERVATION",
    "validate_config": "CONSTRAINT",
    "RoutePlanner": "POLICY",
}
actual = {name: w["role"] for name, w in winners.items()}

assert actual == expected, f"role mismatch: {actual} vs {expected}"
assert "helper" not in winners, "helper should not match any rule"
print("OK — every rule fired exactly once, on the expected node.")
```

    OK — every rule fired exactly once, on the expected node.


## 7. Experiment with overlapping rules

Add a second rule for methods whose names begin with `click`. Try a confidence above and below the existing handler rule. Compare the full list of firings with the selected roles and adjust the assertion when you intentionally change the result.
