# Notebooks

> Executable Jupyter notebook walkthroughs of every major COGANT workflow. Every numbered notebook ships as both an `.ipynb` (executable source) and an `.md` (rendered export for the MkDocs site); the `.md` links below are what renders on the site, and every corresponding `.ipynb` is checked in alongside. Use these when you want to step interactively through a workflow with all intermediate state visible.

## Contents

| Page | Description | Level |
|------|-------------|-------|
| [01 Forward Pipeline](01_forward_pipeline.md) | Scan Python source and inspect a program graph. Background: [program graph](../concepts/program_graph.md), [role assignment](../concepts/role_assignment.md) | Beginner |
| [02 Explore GNN](02_explore_gnn.md) | Inspecting and visualizing a generated GNN. Background: [GNN](../concepts/gnn.md), [Active Inference](../concepts/active_inference.md) | Beginner |
| [03 Reverse Synthesis](03_reverse_synthesis.md) | GNN -> Code reverse synthesis. Background: [roundtrip](../concepts/roundtrip.md), [reverse API](../api/reverse.md) | Intermediate |
| [04 Roundtrip](04_roundtrip.md) | Measure role preservation and inspect graph and matrix differences. Background: [roundtrip](../concepts/roundtrip.md), [Markov blanket](../concepts/markov_blanket.md) | Intermediate |
| [05 Custom Rules](05_custom_rules.md) | Writing and registering custom translation rules. Background: [translation rules reference](../reference/translation_rules.md), [rules overview](../rules/overview.md), [custom rules guide](../rules/custom_rules.md) | Intermediate |
| [06 Plugin Authoring](06_plugin_authoring.md) | Implement a parser and inspect plugin discovery. Background: [plugin API](../api/plugin_api.md), [rules overview](../rules/overview.md) | Advanced |
| [07 Real-World Flask](07_real_world_flask.md) | Inspect structural kinds and semantic roles in a Flask-style fixture | Intermediate |
| [08 Constraint Authoring](08_constraint_authoring.md) | Measure how adding a validation function changes constraint mappings | Advanced |
| [09 Plugin Authoring (Extended)](09_plugin_authoring.md) | Deeper plugin authoring patterns and edge cases | Advanced |
| [10 Rule DSL](10_rule_dsl.md) | Working with the rule DSL directly | Advanced |
| [11 Inference Learning](11_inference_learning.md) | Update a model prior across five episodes and inspect free energy | Advanced |
| [12 Cross Language](12_cross_language.md) | Compare role assignments across JavaScript and Python parsers | Advanced |

## Recommended Reading Order

1. [01 Forward Pipeline](01_forward_pipeline.md) — see the full pipeline run live.
2. [02 Explore GNN](02_explore_gnn.md) — learn to read the artifacts you just produced.
3. [03 Reverse Synthesis](03_reverse_synthesis.md) and [04 Roundtrip](04_roundtrip.md) — close the loop.
4. [05 Custom Rules](05_custom_rules.md) — your first customization.
5. [07 Real-World Flask](07_real_world_flask.md) — exercise everything on a non-trivial codebase.
6. [06 Plugin Authoring](06_plugin_authoring.md), [09 Plugin Authoring (Extended)](09_plugin_authoring.md), [10 Rule DSL](10_rule_dsl.md) — extension and authoring patterns.
7. [08 Constraint Authoring](08_constraint_authoring.md), [11 Inference Learning](11_inference_learning.md), [12 Cross Language](12_cross_language.md) — advanced topics.

## Running the notebooks

From the `cogant/` package directory, start JupyterLab with the visualization and parser dependencies.

```bash
uv run --extra viz --extra multilang --with pyyaml --with jupyterlab --with ipykernel jupyter lab docs/notebooks/
```

Open a notebook and choose **Restart Kernel and Run All Cells**.
The examples resolve fixtures from the checkout and use temporary directories for generated packages.
Each notebook runs independently. The JavaScript example requires the tree-sitter grammar from the `multilang` extra.

## Updating a notebook and its Markdown export

Edit the `.ipynb` source. Run every cell with a fresh kernel and inspect the assertions and plots.
Keep the text results and remove timing metadata, local paths and embedded chart images before committing.
The plotting code displays the charts in Jupyter. The Markdown pages show the corresponding values in text.

Generate the matching Markdown file from the saved notebook. Substitute the name of the notebook you changed.

```bash
uv run --with nbconvert jupyter nbconvert --to markdown docs/notebooks/01_forward_pipeline.ipynb
```

Commit both files together. Make corrections in the notebook and regenerate the Markdown.

## Related modules

- [../tutorials/README.md](../tutorials/README.md) — prose walkthroughs of
  many of the same workflows covered by these notebooks.
- [../cookbook/README.md](../cookbook/README.md) — shorter, outcome-first
  recipes.
- [../concepts/README.md](../concepts/README.md) — background theory
  referenced by the notebooks.
- [../api/README.md](../api/README.md) — canonical API reference.

Agent notes: [AGENTS.md](AGENTS.md) - Hub: [../index.md](../index.md)
