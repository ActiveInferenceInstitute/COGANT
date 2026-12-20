# 12 — Compare JavaScript and Python role assignments

Parse a JavaScript example using tree-sitter, then apply the same three rules to an independently parsed Python counterpart. We compare the names and roles selected by those rules. The comparison cannot establish program equivalence.

Use the [notebook setup](README.md) with the `multilang` extra installed.

## 1. Initialize the JavaScript plugin

The JavaScript grammar is required for this exercise. Stop if the parser cannot extract the symbols from the sample.


```python
from __future__ import annotations

from cogant.plugins.js_plugin import JsLanguagePlugin
from cogant.static import treesitter_parser as _ts

plugin = JsLanguagePlugin()
plugin.initialize({})

print(f"Plugin          : {plugin.metadata.name} v{plugin.metadata.version}")
print(f"Supports        : {sorted(plugin.supported_languages)}")
print(f"tree-sitter OK  : {_ts.HAS_TREESITTER}")
```

    Plugin          : cogant.plugins.js v0.1.0
    Supports        : ['javascript', 'jsx', 'tsx', 'typescript']
    tree-sitter OK  : True


## 2. Parse a JavaScript snippet

Inspect the class, its method, the validation function and the imported dependency.


```python
JS_SNIPPET = """
import { compute } from './core.js';

export class SensorReader {
    read() { return compute(42); }
}

export function validateReading(value) {
    return value >= 0 && value < 1000;
}
""".strip()

ast = plugin.parse(JS_SNIPPET)
print("AST envelope keys :", sorted(ast.keys()))
print("language          :", ast.get("language"))
print("parsed available  :", ast.get("available"))

symbols = plugin.extract_symbols(ast)
imports = plugin.resolve_imports(ast)

print(f"Symbols ({len(symbols)}):")
for s in symbols:
    print(f"  - {s.get('kind', '?'):<10} {s.get('name', '?')}")
print(f"Imports ({len(imports)}):")
for imp in imports:
    print(f"  - {imp}")
assert ast.get("available") and symbols, "Install the multilang extra and restart the kernel."
```

    AST envelope keys : ['available', 'language', 'parsed']
    language          : javascript
    parsed available  : True
    Symbols (3):
      - class      SensorReader
      - method     read
      - function   validateReading
    Imports (1):
      - import { compute } from './core.js';


## 3. Construct a `ProgramGraph`

Map the symbols produced by the parser to graph nodes. Use a module node to hold the declarations and an `IMPORTS` edge for the external dependency.


```python
from cogant.schemas.core import Edge, EdgeKind, Node, NodeKind
from cogant.schemas.graph import GraphMetadata, ProgramGraph

KIND_MAP = {
    "class": NodeKind.CLASS,
    "function": NodeKind.FUNCTION,
    "method": NodeKind.METHOD,
    "const": NodeKind.VARIABLE,
}
DEFAULT_KIND = NodeKind.VARIABLE

graph = ProgramGraph(metadata=GraphMetadata(repo_uri="synthetic://js-snippet"))

mod_id = "mod:snippet"
graph.add_node(Node(id=mod_id, kind=NodeKind.MODULE, name="snippet", qualified_name="snippet.js"))

for i, sym in enumerate(symbols):
    nid = f"sym:{i}:{sym['name']}"
    kind = KIND_MAP.get(str(sym.get("kind", "")).lower(), DEFAULT_KIND)
    graph.add_node(
        Node(id=nid, kind=kind, name=sym["name"], qualified_name=f"snippet.{sym['name']}")
    )
    graph.add_edge(
        Edge(id=f"e:contains:{i}", source_id=mod_id, target_id=nid, kind=EdgeKind.CONTAINS)
    )

import re as _re


def _clean_import_target(raw: str) -> str:
    """Pull the quoted module path out of a raw JS import line."""
    if not raw:
        return raw
    m = _re.search(r"(?P<quote>['\"])(?P<target>[^'\"]+)(?P=quote)", raw)
    return m.group("target") if m else raw


for i, raw_target in enumerate(imports):
    target = _clean_import_target(raw_target)
    tid = f"ext:{i}:{target}"
    graph.add_node(Node(id=tid, kind=NodeKind.MODULE, name=target, qualified_name=target))
    graph.add_edge(
        Edge(id=f"e:imports:{i}", source_id=mod_id, target_id=tid, kind=EdgeKind.IMPORTS)
    )

print(f"Graph: {len(graph.nodes)} nodes, {len(graph.edges)} edges")
for n in graph.nodes.values():
    print(f"  {n.id:<28} kind={n.kind.value:<10} name={n.name}")
```

    Graph: 5 nodes, 4 edges
      mod:snippet                  kind=module     name=snippet
      sym:0:SensorReader           kind=class      name=SensorReader
      sym:1:read                   kind=method     name=read
      sym:2:validateReading        kind=function   name=validateReading
      ext:0:./core.js              kind=module     name=./core.js


## 4. Assign roles using three shared rules

The rules match a sensor class, its read method and the validation function by kind and name. Use the highest confidence when more than one rule matches.


```python
import yaml

from cogant.translate.dsl import compile_ruleset, load_rules_from_dict

RULES_YAML = """
rules:
  - name: SensorClassObservation
    role: OBSERVATION
    confidence: 0.90
    conditions:
      - node_kind: class
        name_pattern: 'Sensor*'

  - name: ValidateFunctionConstraint
    role: CONSTRAINT
    confidence: 0.85
    conditions:
      - node_kind: function
        name_pattern: 'validate*'

  - name: ReadMethodObservation
    role: OBSERVATION
    confidence: 0.70
    conditions:
      - node_kind: method
        name_pattern: 'read*'
"""

compiled = compile_ruleset(load_rules_from_dict(yaml.safe_load(RULES_YAML)))

def assign_roles(program_graph):
    assignments = {}
    for node in program_graph.nodes.values():
        for rule in compiled:
            score = rule.match(node, program_graph)
            if score > 0 and score > assignments.get(node.name, ("", 0))[1]:
                assignments[node.name] = (rule.role, score)
    return assignments


js_roles = assign_roles(graph)
for name, (role, score) in sorted(js_roles.items()):
    print(f"{name:<20} {role:<15} {score:.2f}")
```

    SensorReader         OBSERVATION     0.90
    read                 OBSERVATION     0.70
    validateReading      CONSTRAINT      0.85


## 5. Parse a Python counterpart

Build a Python graph independently and reuse the same rules. These small examples have unique names, so a direct comparison by name is possible. Real repositories also require module and class context to disambiguate symbols.


```python
from pathlib import Path
from tempfile import TemporaryDirectory

from cogant.api.session import Session

python_source = """
from core import compute

class SensorReader:
    def read(self):
        return compute(42)

def validateReading(value):
    return 0 <= value < 1000
"""
with TemporaryDirectory() as directory:
    source = Path(directory)
    (source / "snippet.py").write_text(python_source, encoding="utf-8")
    session = Session(repo_path=source)
    session.build_graph()
    # The public summary is a dict. The rule API expects the typed graph.
    python_roles = assign_roles(session._bundle.artifacts["_program_graph"])

print(f"{'Symbol':<20} {'JavaScript':<15} {'Python'}")
for name in sorted(set(js_roles) | set(python_roles)):
    print(f"{name:<20} {js_roles.get(name, ('-',))[0]:<15} {python_roles.get(name, ('-',))[0]}")
```

    Symbol               JavaScript      Python
    SensorReader         OBSERVATION     OBSERVATION
    read                 OBSERVATION     OBSERVATION
    validateReading      CONSTRAINT      CONSTRAINT


## 6. Validate both sets of assignments

Verify which symbols were recognized and compare their assigned roles and scores.


```python
assert set(js_roles) == {"SensorReader", "read", "validateReading"}
assert js_roles == python_roles
print("Both parsers supplied matching names and kinds for the three rules.")
plugin.shutdown()
```

    Both parsers supplied matching names and kinds for the three rules.


## 7. Interpret the comparison

These two snippets were written separately. The result tests a shared rule set across the two parsers. It leaves behavior, control flow and reverse synthesis untested. See [notebook 04](04_roundtrip.md) for an actual Python round trip.
