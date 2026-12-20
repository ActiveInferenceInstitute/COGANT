# 02 — Explore a GNN model

Translate the calculator into Generalized Notation Notation (GNN), read the exported Markdown, then inspect the likelihood, transitions, preferences and prior. Start with the [notebook setup](README.md) and the [program graph](01_forward_pipeline.md).

## 1. Export the calculator

`PipelineRunner` builds the model in a temporary directory. Disabling automatic raster rendering keeps this exercise focused on the machine-readable package. We plot the parsed matrices below.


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

from cogant.api.pipeline import PipelineConfig, PipelineRunner

workspace = TemporaryDirectory()
workdir = Path(workspace.name)
config = PipelineConfig(output_dir=str(workdir), render_visualizations=False)
bundle = PipelineRunner().run(str(FIXTURE), config)
assert not bundle.errors, bundle.errors
gnn_path = workdir / "gnn_package/model.gnn.md"
assert gnn_path.is_file()
print("Exported:", gnn_path.relative_to(workdir))
```

    Exported: gnn_package/model.gnn.md


## 2. Identify the GNN sections

Print the headings to see the structure of the file without embedding local source paths.


```python
gnn_text = gnn_path.read_text(encoding="utf-8")
print("\n".join(line for line in gnn_text.splitlines() if line.startswith("## ")))
```

    ## GNNSection
    ## GNNVersionAndFlags
    ## ModelName
    ## ModelAnnotation
    ## StateSpaceBlock
    ## Connections
    ## InitialParameterization
    ## Equations
    ## Time
    ## ActInfOntologyAnnotation
    ## ModelParameters
    ## Footer
    ## Signature
    ## Model Metadata
    ## Repository Metadata
    ## Source Coverage
    ## State Space
    ## Observation Modalities
    ## Actions Policies
    ## Program Graph Connections
    ## Factors
    ## Transition Structure
    ## Likelihood Structure
    ## Preferences Constraints
    ## Time Settings
    ## Parameterization
    ## Ontology Mapping
    ## Markov Blanket
    ## Provenance
    ## Confidence Scores
    ## Rendering Hints
    ## Validation Notes


## 3. Parse the GNN file

`cogant.reverse.parse_gnn` is the canonical parser — the same one used by the reverse synthesis pipeline in notebook 03. It returns a `ReverseGNNModel` with structured access to every section.


```python
from cogant.reverse import parse_gnn

model = parse_gnn(gnn_path)

print(f"Model name     : {model.model_name}")
print(f"Hidden states  : {model.hidden_states}")
print(f"Observations   : {model.observations}")
print(f"Actions        : {model.actions}")
print(f"Policies       : {model.policies}")
print(f"Constraints    : {model.constraints}")
print(f"Cardinalities  : {model.cardinalities}")
```

    Model name     : calculator
    Hidden states  : ['s_f0']
    Observations   : ['o_m0', 'o_m1', 'o_m2']
    Actions        : ['u_c0', 'u_c1', 'u_c2', 'u_c3', 'u_c4', 'u_c5']
    Policies       : []
    Constraints    : ['C_m0']
    Cardinalities  : {'s_f0': 10, 'o_m0': 2, 'o_m1': 2, 'o_m2': 2, 'u_c0': 1, 'u_c1': 1, 'u_c2': 1, 'u_c3': 1, 'u_c4': 1, 'u_c5': 1, 'A_m0': 2, 'A_m1': 2, 'A_m2': 2, 'B_f0': 10, 'C_m0': 2, 'C_m1': 2, 'C_m2': 2, 'D_f0': 10, 'G': 1, 't': 1}


### StateSpaceBlock and ActInfOntologyAnnotation

These two sections are the semantic backbone of a GNN file. `StateSpaceBlock` declares every variable with its cardinality and numeric type; `ActInfOntologyAnnotation` maps each variable to an Active Inference role (`HiddenState`, `LikelihoodMatrix`, `PriorBelief`, …).


```python
def extract_section(text: str, header: str) -> str:
    lines = text.splitlines()
    out: list[str] = []
    in_section = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("## "):
            if in_section:
                break
            if stripped[3:].strip() == header:
                in_section = True
            continue
        if in_section:
            out.append(line)
    return "\n".join(out).strip()


print("## StateSpaceBlock")
print(extract_section(gnn_text, "StateSpaceBlock") or "(empty)")
print("## ActInfOntologyAnnotation")
print(extract_section(gnn_text, "ActInfOntologyAnnotation") or "(empty)")
```

    ## StateSpaceBlock
    s_f0[10,1,type=int] # state factor
    o_m0[2,1,type=int] # observation modality
    o_m1[2,1,type=int] # observation modality
    o_m2[2,1,type=int] # observation modality
    u_c0[1,1,type=int] # action control
    u_c1[1,1,type=int] # action control
    u_c2[1,1,type=int] # action control
    u_c3[1,1,type=int] # action control
    u_c4[1,1,type=int] # action control
    u_c5[1,1,type=int] # action control
    A_m0[2,10,type=float]
    A_m1[2,10,type=float]
    A_m2[2,10,type=float]
    B_f0[10,10,6,type=float]
    C_m0[2,1,type=float]
    C_m1[2,1,type=float]
    C_m2[2,1,type=float]
    D_f0[10,1,type=float]
    G[1,type=float] # expected free energy
    t[1,1,type=int]
    ## ActInfOntologyAnnotation
    s_f0=HiddenState
    D_f0=PriorBelief
    B_f0=TransitionMatrix
    A_m0=LikelihoodMatrix
    A_m1=LikelihoodMatrix
    A_m2=LikelihoodMatrix
    o_m0=Observation
    C_m0=PreferenceVector
    o_m1=Observation
    C_m1=PreferenceVector
    o_m2=Observation
    C_m2=PreferenceVector
    u_c0=Action
    u_c1=Action
    u_c2=Action
    u_c3=Action
    u_c4=Action
    u_c5=Action
    G=ExpectedFreeEnergy
    t=Time


## 4. Inspect A, B, C and D

Check the shapes before plotting the arrays. The transition tensor has a separate action axis. We flatten its trailing axes for the heatmap.


```python
import numpy as np

matrices = {
    "A (likelihood)": np.asarray(model.A, dtype=float),
    "B (transitions)": np.asarray(model.B, dtype=float),
    "C (preferences)": np.asarray(model.C, dtype=float),
    "D (prior)": np.asarray(model.D, dtype=float),
}
for name, array in matrices.items():
    assert array.size and np.isfinite(array).all()
    print(f"{name:<20} shape={array.shape} range=[{array.min():.3f}, {array.max():.3f}]")
workspace.cleanup()
```

    A (likelihood)       shape=(3, 1) range=[0.333, 0.333]
    B (transitions)      shape=(1, 1, 6) range=[1.000, 1.000]
    C (preferences)      shape=(3,) range=[0.000, 0.000]
    D (prior)            shape=(1,) range=[1.000, 1.000]



```python
import matplotlib.pyplot as plt

fig, axes = plt.subplots(2, 2, figsize=(9, 8))
for ax, (name, array) in zip(axes.flat, matrices.items()):
    view = array.reshape(array.shape[0], -1)
    image = ax.imshow(view, aspect="auto", cmap="viridis")
    fig.colorbar(image, ax=ax, fraction=0.046, pad=0.04)
    ax.set_title(name)
plt.tight_layout()
plt.show()
```

## 5. Interpret the shapes

The executable prior `D` contains one entry, whereas `StateSpaceBlock` describes the cardinality of the individual factor. Keep the two representations separate when interpreting the array shapes. The calculator still has multiple observations and action choices. Compare it with the larger state space in [notebook 11](11_inference_learning.md).
