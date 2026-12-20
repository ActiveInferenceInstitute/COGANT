## Output Files

A flat translation puts `bundle.json` and its model JSON files at the run
root. With `--layout-output`, look under `data/` instead. The available
artifacts depend on the selected stages and rendering backends.

```text
output/calculator/
├── data/                  # Organized bundle and graph
├── gnn_package/           # Model, package metadata and nested exports
├── figures/               # Original translation figures
├── site/                  # Original inspection dashboard and rendered site
├── roundtrip/             # Later batch diagnostics, when requested
└── review/                # Refreshed visuals for a saved bundle
    ├── site/inspection_dashboard.html
    ├── figures/           # Updated abstract, diagnostics and inference trace
    └── gnn_package/       # Re-rendered model pages and diagram images
```

Both `bundle.json` and `data/bundle.json` mark a saved run. A review
refresh reads the selected input layout and preserves the original
translation. It can replace previous review files, so keep separate run
directories for comparisons. The [inspection guide](inspect_run.md)
explains how to verify the original exports.

After running `render`, the HTML site contains:

```
html_site/
├── index.html              # Overview
├── graph/
│   └── program_graph.html  # Interactive graph
├── models/
│   ├── state_space.html    # State space view
│   └── process.html        # Process model
├── provenance/
│   └── index.html          # Lineage inspector
└── assets/
    ├── style.css           # Styling
    ├── graph-vis.js        # D3.js visualizations
    └── data.json           # Embedded bundle data
```
