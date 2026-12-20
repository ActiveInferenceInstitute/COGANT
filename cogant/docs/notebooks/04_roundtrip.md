# 04 — Measure a calculator round trip

Run COGANT’s repository verifier on the calculator. Inspect the forward model and regenerated package, compare role counts and check the structural invariants. The [setup guide](README.md) covers the environment and [notebook 03](03_reverse_synthesis.md) explains synthesis.

## 1. Forward: scan the calculator fixture → GNN


```python
from pathlib import Path

relative = Path("examples/control_positive/calculator")
FIXTURE = next(
    base / relative
    for base in (Path.cwd(), *Path.cwd().parents)
    if (base / relative).is_dir()
)
print("Fixture:", relative)
```

    Fixture: examples/control_positive/calculator



```python
from tempfile import TemporaryDirectory

from cogant.reverse import verify_repo_roundtrip

workspace = TemporaryDirectory()
workdir = Path(workspace.name)
result = verify_repo_roundtrip(FIXTURE, output_dir=workdir)
assert not result.errors, result.errors
assert not result.vacuous_roundtrip
original_path = workdir / "forward/model.gnn.md"
print("Forward model:", original_path.relative_to(workdir))
assert original_path.is_file()
```

    Forward model: forward/model.gnn.md


## 2. Inspect the synthesized Python package

The verifier plans the package from the emitted GNN model and the original role counts. List the files in its temporary output directory.


```python
package_files = sorted((workdir / "reverse").rglob("*.py"))
assert package_files
for path in package_files:
    print(path.relative_to(workdir / "reverse"))
```

    calculator/__init__.py
    calculator/act.py
    calculator/constraints.py
    calculator/context.py
    calculator/main.py
    calculator/matrices.py
    calculator/observe.py
    calculator/policy.py
    calculator/state.py
    calculator/tests/__init__.py
    calculator/tests/test_smoke.py


## 3. Compare both scans

The second scan targets generated Python. Count the nodes and edges added or removed between the original and generated graphs.


```python
for name in ("node_delta", "edge_delta"):
    print(f"{name}: {result.graph_delta[name]:+d}")
print("Generated code passed validation:", result.generated_code_ok)
```

    node_delta: +53
    edge_delta: +146
    Generated code passed validation: True


## 4. Compare the roles

For each role that occurs in either scan, divide the smaller count by the larger one. Average those ratios to reproduce the role-preservation score. A score of one only establishes that the counts match.


```python
roles_original = result.original_roles
roles_reconstructed = result.synthesized_roles
all_roles = sorted(set(roles_original) | set(roles_reconstructed))
ratios = []
print(f"{'Role':<20} {'Original':>10} {'Generated':>10}")
for role in all_roles:
    before = roles_original.get(role, 0)
    after = roles_reconstructed.get(role, 0)
    ratios.append(min(before, after) / max(before, after))
    print(f"{role:<20} {before:>10} {after:>10}")
```

    Role                   Original  Generated
    ACTION                        6          6
    CONSTRAINT                    1          1
    HIDDEN_STATE                  1          1
    OBSERVATION                   3          3



```python
from math import isclose

score = sum(ratios) / len(ratios)
assert isclose(score, result.role_preservation_score)
print(f"Role preservation: {score:.3f}")
```

    Role preservation: 1.000


### Inspect the verifier’s decision

Strict structural isomorphism additionally depends on graph, GNN and matrix checks. Read the verifier’s status directly.


```python
print("Status:", result.roundtrip_status)
print("Structurally isomorphic:", result.structurally_isomorphic)
for name, value in sorted(result.invariants.items()):
    print(f"  {name}: {value}")
workspace.cleanup()
```

    Status: ROLE_PRESERVED
    Structurally isomorphic: False
      edge_kinds_preserved: False
      forward_rerun_success: True
      generated_code_ok: True
      gnn_sections_preserved: True
      graph_edit_within_soft_bound: False
      graph_node_edge_preserved: False
      matrix_preserved: False
      matrix_shape_preserved: False
      matrix_values_preserved: False
      role_preserved: True
      role_threshold: 0.5
      state_space_shape_preserved: True


## 5. Visualise the role distributions side by side


```python
import matplotlib.pyplot as plt

all_roles = sorted(set(roles_original) | set(roles_reconstructed))
orig_counts = [roles_original.get(r, 0) for r in all_roles]
rec_counts = [roles_reconstructed.get(r, 0) for r in all_roles]

fig, ax = plt.subplots(figsize=(8, 4))
x = range(len(all_roles))
width = 0.35
ax.bar([i - width / 2 for i in x], orig_counts, width=width, label="original")
ax.bar([i + width / 2 for i in x], rec_counts, width=width, label="reconstructed")
ax.set_xticks(list(x))
ax.set_xticklabels(all_roles, rotation=30, ha="right")
ax.set_ylabel("count")
ax.set_title(f"Role distribution — {result.roundtrip_status}")
ax.legend()
plt.tight_layout()
plt.show()
```

## 6. Interpret the result

The two scans preserve the role counts while the graph and matrix comparisons expose differences. Use the invariant results to investigate those changes. Role agreement alone cannot establish equivalent program behavior.
