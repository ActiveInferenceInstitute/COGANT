"""
SVG diagram export for program graphs and Markov blankets.

Exports program graphs and Markov blanket partitions as SVG diagrams using
graphviz DOT format with graceful fallback when graphviz is unavailable.
"""

import logging
from pathlib import Path

from cogant import _graphviz
from cogant.markov.blanket import BlanketRole, MarkovBlanket
from cogant.schemas.graph import ProgramGraph

logger = logging.getLogger(__name__)


class SVGExporter:
    """Export program graphs and Markov blankets as SVG diagrams."""

    def __init__(self) -> None:
        """Initialize the SVGExporter."""
        self._graphviz_available = self._check_graphviz()

    def export_program_graph(self, graph: ProgramGraph, output_path: str) -> str:
        """
        Export a ProgramGraph as SVG diagram.

        Converts the program graph to graphviz DOT format and renders it as SVG.
        If Graphviz is unavailable, writes a DOT file and logs a warning.

        Args:
            graph: ProgramGraph to export.
            output_path: Path where SVG file should be written.

        Returns:
            Path to the generated SVG file or its DOT fallback.
        """
        logger.info(f"Exporting program graph to SVG: {output_path}")

        dot_string = self.graph_to_dot(graph)

        if self._graphviz_available:
            return self._render_dot_to_svg(dot_string, output_path)
        else:
            logger.warning(
                "graphviz not available; returning DOT format. Install graphviz to render as SVG."
            )
            dot_path = Path(output_path).with_suffix(".dot")
            dot_path.parent.mkdir(parents=True, exist_ok=True)
            dot_path.write_text(dot_string, encoding="utf-8")
            return str(dot_path)

    def export_markov_blanket(self, blanket: MarkovBlanket, output_path: str) -> str:
        """
        Export a Markov blanket partition as SVG diagram with colored regions.

        Renders the blanket with subgraph clusters for each partition region,
        color-coded to distinguish different roles.

        Args:
            blanket: MarkovBlanket partition to export.
            output_path: Path where SVG file should be written.

        Returns:
            Path to the generated SVG file or its DOT fallback.
        """
        logger.info(f"Exporting Markov blanket to SVG: {output_path}")

        dot_string = self.blanket_to_dot(blanket)

        if self._graphviz_available:
            return self._render_dot_to_svg(dot_string, output_path)
        else:
            logger.warning(
                "graphviz not available; returning DOT format. Install graphviz to render as SVG."
            )
            dot_path = Path(output_path).with_suffix(".dot")
            dot_path.parent.mkdir(parents=True, exist_ok=True)
            dot_path.write_text(dot_string, encoding="utf-8")
            return str(dot_path)

    def graph_to_dot(self, graph: ProgramGraph) -> str:
        """
        Convert a ProgramGraph to graphviz DOT language format.

        Creates a directed graph with nodes colored by kind and edges labeled
        by relationship type and weighted by edge weight.

        Args:
            graph: ProgramGraph to convert.

        Returns:
            DOT format string representation of the graph.
        """
        lines = ["digraph program_graph {", "    rankdir=LR;", "    node [shape=box];"]

        names = _graphviz.identifiers(node.id for node in graph.nodes.values())
        # Add nodes with colors and labels
        for node in graph.nodes.values():
            safe_id = names[node.id]
            label = _graphviz.quote(node.name)
            color = self._get_node_color(str(node.kind))
            lines.append(
                f'    {safe_id} [label={label}, shape=box, color="{color}", style=filled];'
            )

        # Add edges with labels and weights
        for edge in graph.edges.values():
            source_safe = names[edge.source_id]
            target_safe = names[edge.target_id]
            label = edge.kind.value
            width = max(0.5, min(3.0, edge.weight))
            lines.append(f'    {source_safe} -> {target_safe} [label="{label}", penwidth={width}];')

        lines.append("}")
        return "\n".join(lines)

    def blanket_to_dot(self, blanket: MarkovBlanket) -> str:
        """
        Convert a Markov blanket partition to graphviz DOT with subgraph clusters.

        Creates subgraph clusters for each partition region with distinct colors.
        Nodes are colored by their role within the partition.

        Args:
            blanket: MarkovBlanket partition to convert.

        Returns:
            DOT format string representation with subgraph clusters.
        """
        lines = ["digraph markov_blanket {", "    rankdir=LR;"]
        lines.append("    graph [bgcolor=white];")

        # Define cluster colors
        cluster_colors = {
            "core": "lightblue",
            "internal": "lightblue",
            "sensory": "lightgreen",
            "active": "lightsalmon",
            "markov": "lightgreen",
            "external": "lightgray",
        }

        # Add nodes grouped by partition region
        partitions = getattr(blanket, "partitions", None)
        if partitions is None:
            partitions = {role.value: sorted(blanket.ids_by_role(role)) for role in BlanketRole}
        edges = list(getattr(blanket, "edges", ()))
        members = {node for group in partitions.values() for node in group}
        members.update(node for edge in edges for node in (edge.source_id, edge.target_id))
        names = _graphviz.identifiers(members)
        for cluster_id, (region_name, nodes) in enumerate(partitions.items()):
            color = cluster_colors.get(region_name, "white")
            lines.append(f"    subgraph cluster_{cluster_id} {{")
            lines.append(f"        label={_graphviz.quote(region_name)};")
            lines.append("        style=filled;")
            lines.append(f'        color="{color}";')
            lines.append(f'        fillcolor="{color}";')

            for node_id in nodes:
                safe_id = names[node_id]
                lines.append(f"        {safe_id};")

            lines.append("    }")

        for edge in edges:
            source_safe = names[edge.source_id]
            target_safe = names[edge.target_id]
            lines.append(f"    {source_safe} -> {target_safe};")

        lines.append("}")
        return "\n".join(lines)

    def _safe_id(self, node_id: str) -> str:
        """Convert a node ID to a safe graphviz identifier."""
        return _graphviz.normalized_id(node_id)

    def _get_node_color(self, kind: str) -> str:
        """Map node kind to a color for visualization."""
        color_map = {
            "class": "lightblue",
            "function": "lightgreen",
            "method": "lightyellow",
            "module": "lightcyan",
            "variable": "lightgray",
            "endpoint": "lightcoral",
            "data_structure": "lightsalmon",
            "test": "lightsteelblue",
            "policy": "thistle",
            "action": "khaki",
            "hidden_state": "plum",
            "observation": "peachpuff",
        }
        return color_map.get(kind, "white")

    def _check_graphviz(self) -> bool:
        """Check for the dot executable or native Graphviz bindings."""
        return _graphviz.available()

    def _render_dot_to_svg(self, dot_string: str, output_path: str) -> str:
        """Render SVG via Graphviz, raising RuntimeError on failure."""
        _graphviz.render(dot_string.encode("utf-8"), Path(output_path), "svg", timeout=30)
        logger.info("Generated SVG: %s", output_path)
        return output_path
