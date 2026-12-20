# PNG Rendering

PNG renderer package for COGANT graph, GNN, state-space, process, Mermaid, and
summary figures.

| Module | Role |
|---|---|
| `orchestrator.py` | Coordinates renderers and writes output bundles. |
| `config.py` / `discovery.py` | Renderer configuration and artifact discovery. |
| `program_graph.py`, `state_space.py`, `markov_blanket.py` | Domain-specific matplotlib renderers. |
| `gnn_markdown.py`, `mermaid.py`, `svg.py`, `dot.py` | Diagram and format-specific renderers. |
| `process_gantt.py`, `summary.py` | Process timeline and summary figures. |

Rendered figures must be valid PNG files and should include enough labels,
legends, and metadata to be interpretable in the manuscript output tree.

## Graphviz diagrams

`render_graphviz_dot_to_png` uses the Graphviz `dot` executable on PATH. When
that executable is absent, it can use a discoverable PyGraphviz 2 or newer
distribution with the native Graphviz dot layout and PNG plugin. The binding
runs in a separate Python process with a timeout. Neither backend is required
for the rest of the PNG pipeline. If neither is available, DOT files remain
usable as source and no PNG is reported for them.

`render_all_dot_in_run(run_dir, output_dir=review)` mirrors relative paths under
the supplied review directory, skipping previous review output. Without
`output_dir`, saved runs use `review/` and standalone inputs use sibling PNGs. Only successful renders replace existing images.
A failure leaves the last image in place, so check the returned paths to see
which diagrams were refreshed.
