# Export

Orchestrates full export to multiple formats with manifest creation. Writes GNN markdown, JSON, GraphML, Parquet, HTML, and complete provenance bundles with checksums and metadata.

## API

BundleExporter orchestrates full export to multiple formats and creates a complete bundle with manifest. Initialize with program_graph, state_space_model, process_model, semantic_mappings, and output_dir, then call export() with optional format list. Produces BundleManifest with bundle_id, schema_name, created_at, files dict, checksums dict, and metadata.

TypedExporter exports program graphs in typed JSON, DOT, Cytoscape.js, and adjacency matrix formats with full type information preserved.

GraphMLExporter exports graphs in GraphML format for visualization tools (Gephi, Cytoscape, yEd).

ParquetExporter exports graphs as columnar PyArrow tables for ML training and data analysis.

`render_bundle_markdown(data)` renders a bundle dict to a Markdown report (target, repo, static analysis, per-stage counts, validation, source commit). Backs `cogant export-gnn --format markdown` and is safe to run over partially-populated bundles.

## Usage

```python
from cogant.export import BundleExporter
from pathlib import Path

exporter = BundleExporter(graph, state_space, process_model, mappings, output_dir=Path("output"))

# Export to all formats
output_path = exporter.export()

# Or specific formats
output_path = exporter.export(["json", "graphml", "html"])

print(f"Exported to: {output_path}")
```

## DOT and SVG

`SVGExporter` prefers the Graphviz `dot` executable. If unavailable, it
can render with a discoverable PyGraphviz 2 or newer distribution through
native Graphviz. Without either backend the exporter writes a DOT file and
returns its path. A failed render raises `RuntimeError` and preserves any
previous SVG.

Both SVG and typed DOT exports quote node identifiers, including numeric
prefixes that DOT would otherwise parse as separate tokens. The exporters
keep the original spelling of identifiers that would collide when normalized.
