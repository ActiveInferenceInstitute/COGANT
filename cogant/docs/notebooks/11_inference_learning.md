# 11 — Update the prior across episodes

Translate a multi-state fixture and run five deterministic episodes through `AgentRuntime`. Inspect the prior `D` and mean variational free energy (VFE) after each episode. Use the [notebook setup](README.md).

## 1. Export a multi-state model

The Flask-style fixture from [notebook 07](07_real_world_flask.md) provides several hidden states. A one-state model has a fixed prior, so it cannot demonstrate redistribution of probability mass.


```python
from pathlib import Path

relative = Path("examples/real_world/flask_app")
FIXTURE = next(
    base / relative
    for base in (Path.cwd(), *Path.cwd().parents)
    if (base / relative).is_dir()
)
print("Fixture:", relative)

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

    Fixture: examples/real_world/flask_app
    Exported: gnn_package/model.gnn.md


## 2. Read the exported matrices

Load the actual GNN file. Check that the prior includes multiple states and that the matrices contain observations and transitions.


```python
from cogant.reverse import parse_gnn

model = parse_gnn(gnn_path)
workspace.cleanup()
matrices = {name: getattr(model, name) for name in "ABCD"}
assert all(matrices.values())
assert len(model.D) > 1
print("Model:", model.model_name)
print("Executable states:", len(model.D))
print("Observation outcomes:", len(model.A))
print("Action choices:", len(model.B[0][0]))
```

    Model: flask_app
    Executable states: 11
    Observation outcomes: 31
    Action choices: 27


## 3. Create an `AgentRuntime`

`AgentRuntime.from_matrices_dict` builds a runtime from a plain dict with keys `A`, `B`, `C`, `D` and attaches sensible default helpers for likelihood, transition, and preference scoring.


```python
from cogant.runtime import AgentRuntime

runtime = AgentRuntime.from_matrices_dict(matrices)
initial_D = list(runtime.D)
print("Initial D:", [round(p, 4) for p in initial_D])
```

    Initial D: [0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.05, 0.05]


## 4. Run five episodes and update `D`

Set the learning rate for the likelihood `A` to zero. The runtime still updates `D` to the running mean of the final corrected posteriors. Observations come from the model’s own predicted distribution. These are simulated episodes, independent of web traffic.


```python
N_EPISODES = 5
result = runtime.run_multi_episode(N_EPISODES, steps_per_episode=12, learning_rate=0.0)
D_trajectory = [initial_D, *result.D_trajectory]
vfe_trajectory = result.vfe_trajectory

for i, (mean_vfe, prior) in enumerate(zip(vfe_trajectory, result.D_trajectory), start=1):
    print(f"Episode {i}   Mean VFE {mean_vfe:.4f}   D {[round(p, 3) for p in prior]}")
```

    Episode 1   Mean VFE 1.9647   D [0.0, 0.0, 0.0, 0.0, 0.001, 0.0, 0.0, 0.0, 0.999, 0.0, 0.0]
    Episode 2   Mean VFE 1.8721   D [0.0, 0.0, 0.0, 0.0, 0.499, 0.0, 0.0, 0.0, 0.501, 0.0, 0.0]
    Episode 3   Mean VFE 1.9287   D [0.0, 0.0, 0.0, 0.0, 0.665, 0.0, 0.0, 0.0, 0.335, 0.0, 0.0]
    Episode 4   Mean VFE 1.9613   D [0.0, 0.0, 0.0, 0.0, 0.748, 0.0, 0.0, 0.0, 0.252, 0.0, 0.0]
    Episode 5   Mean VFE 1.8955   D [0.0, 0.0, 0.0, 0.0, 0.599, 0.0, 0.0, 0.0, 0.401, 0.0, 0.0]


## 5. Compare the trajectories

The left panel shows the mean VFE per episode. Each bar on the right stacks the probabilities of the hidden states, starting with the initial prior. The mean VFE can increase or decrease as the prior changes.


```python
import matplotlib.pyplot as plt

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, 4))

# Left: mean VFE per episode.
ax1.plot(range(1, N_EPISODES + 1), vfe_trajectory, marker="o")
ax1.set_xlabel("episode")
ax1.set_ylabel("mean VFE")
ax1.set_title("Mean VFE per episode")
ax1.grid(True, alpha=0.3)

# Right: D prior as a stacked bar across episodes.
n_s = len(D_trajectory[0])
episodes = list(range(len(D_trajectory)))
bottom = [0.0] * len(D_trajectory)
for s in range(n_s):
    heights = [d[s] for d in D_trajectory]
    ax2.bar(episodes, heights, bottom=bottom, label=f"state {s}")
    bottom = [b + h for b, h in zip(bottom, heights)]
ax2.set_xlabel("episode (0 = initial)")
ax2.set_ylabel("D prior mass")
ax2.set_title("Prior D across episodes")
ax2.legend(loc="upper left", bbox_to_anchor=(1, 1), fontsize=8)

plt.tight_layout()
plt.show()
```

## 6. Sanity checks

- Every `D` snapshot should sum to ~1 (normalised distribution).
- The length of `vfe_trajectory` should equal `N_EPISODES`.
- VFE values should be finite — no NaN, no infinities.


```python
import math

assert len(D_trajectory) == N_EPISODES + 1
assert len(vfe_trajectory) == N_EPISODES
assert all(math.isfinite(v) for v in vfe_trajectory)
for prior in D_trajectory:
    assert all(math.isfinite(p) and p >= 0 for p in prior)
    assert math.isclose(sum(prior), 1.0, abs_tol=1e-6)
for i, probability in enumerate(runtime.D):
    expected = sum(ep.final_posterior[i] for ep in result.episodes) / N_EPISODES
    assert math.isclose(probability, expected, abs_tol=1e-6)
print("Validated the priors and reproduced the final update from posterior values.")
```

    Validated the priors and reproduced the final update from posterior values.


## 7. Interpret the update

The last check reconstructs the prior from the corrected posterior at the end of each episode. The next-state prediction in `AgentStep.state_dist` also includes the effect of the selected action. These two distributions can differ.
