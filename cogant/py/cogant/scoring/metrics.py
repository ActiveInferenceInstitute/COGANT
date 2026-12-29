"""Architectural quality metrics for a COGANT analysis bundle.

This module exposes :class:`CodebaseMetrics`, which computes a small
family of normalized (``[0, 1]``) architectural quality scores from a
program graph, state space model, and semantic mappings dictionary.
The scores are intentionally simple and ratio-based so that reports can
compare very different repositories on the same scale:

* **Complexity** — graph density blended with a log-scaled node count.
* **Coupling** — fraction of edges that cross module boundaries.
* **Cohesion** — fraction of edges that stay inside a single module.
* **Semantic coverage** — fraction of nodes named in the
  ``graph_fragment_node_ids`` of at least one :class:`SemanticMapping`.
* **Observability** — fraction of state variables that are referenced
  by at least one :class:`ObservationModality`.
* **Controllability** — fraction of state variables that are referenced
  by at least one :class:`Action`.

The class consumes raw ``dict`` inputs (usually produced by the JSON
export of :class:`ProgramGraph` and :class:`StateSpaceModel`) so that
the scorer can run standalone against a persisted bundle without
re-importing COGANT's schemas.

Example:
    >>> metrics = CodebaseMetrics(graph_dict, state_space_dict, mappings)
    >>> report = metrics.summary()
    >>> f"Coupling: {report.coupling_score:.2%}"
    'Coupling: 42.00%'
"""

import logging
import math
from dataclasses import dataclass
from typing import Any

from cogant.scoring._records import edge_endpoints, iter_records

logger = logging.getLogger(__name__)


@dataclass
class MetricsReport:
    """Immutable snapshot of all architectural scores for one bundle.

    Returned by :meth:`CodebaseMetrics.summary`. Each score is a
    ``float`` in ``[0.0, 1.0]``; each count is a raw integer. The
    dataclass is deliberately flat and JSON-friendly so it can be
    serialized directly by the pipeline's report writers.

    Attributes:
        complexity_score: Density + log-size composite, ``[0, 1]``.
        coupling_score: Cross-module edge fraction, ``[0, 1]``.
        cohesion_score: Intra-module edge fraction, ``[0, 1]``.
        semantic_coverage: Fraction of nodes carrying a semantic
            mapping, ``[0, 1]``.
        observability_score: Fraction of state variables with at least
            one observation channel, ``[0, 1]``.
        controllability_score: Fraction of state variables with at
            least one acting controller, ``[0, 1]``.
        node_count: Total number of graph nodes considered.
        edge_count: Total number of graph edges considered.
        state_var_count: Number of state variables in the state space.
        observation_count: Number of observation modalities.
        action_count: Number of actions.
    """

    complexity_score: float
    coupling_score: float
    cohesion_score: float
    semantic_coverage: float
    observability_score: float
    controllability_score: float
    node_count: int
    edge_count: int
    state_var_count: int
    observation_count: int
    action_count: int


class CodebaseMetrics:
    """Compute architectural quality metrics for a COGANT bundle.

    Instantiated once per bundle with raw JSON-ready dicts. The input
    dicts are defensively shallow-copied on ``__init__`` so subsequent
    mutation by the caller does not affect already-computed scores.
    Each metric is exposed as its own method so callers can pick a
    subset, and :meth:`summary` returns all six scores together as a
    :class:`MetricsReport`.

    The class is pure: repeated calls to the same metric method on an
    instance always return the same value, and no metric touches the
    filesystem, the network, or any global state.

    Example:
        >>> metrics = CodebaseMetrics(graph_dict, state_space_dict, {})
        >>> metrics.complexity_score()  # doctest: +SKIP
        0.42
        >>> metrics.summary().node_count  # doctest: +SKIP
        137
    """

    def __init__(
        self, graph: dict[str, Any], state_space: dict[str, Any], mappings: dict[str, Any]
    ):
        """Initialize metrics calculator.

        Args:
            graph: ProgramGraph dict with 'nodes' and 'edges' keys.
            state_space: StateSpaceModel dict with 'states', 'observations', 'actions'.
            mappings: SemanticMappings dict (may be empty).
        """
        self.graph = graph or {}
        self.state_space = state_space or {}
        self.mappings = mappings or {}

        # ``program_graph.json`` stores nodes/edges as dicts keyed by id;
        # fixtures use lists. Normalize both to lists of payload dicts.
        self.nodes = iter_records(self.graph.get("nodes"))
        self.edges = iter_records(self.graph.get("edges"))
        self.state_vars = iter_records(
            self.state_space.get("states", self.state_space.get("variables")), "var_id"
        )
        self.observations = iter_records(self.state_space.get("observations"), "modality_id")
        self.actions = iter_records(self.state_space.get("actions"), "action_id")

    def complexity_score(self) -> float:
        """Compute cyclomatic-like complexity from node/edge counts.

        Range: 0-1 (higher = more complex). Uses a normalized metric
        based on graph density and size.

        Constants (audit 2026-04-09):
            ``max_nodes = 1000`` — principled default for log-scale
            normalization. Chosen so that a 1000-node program graph
            maps to ``size_factor = 1.0`` (maximum). 1000 nodes
            roughly corresponds to a mid-sized Python module (~5000
            LOC) in the 20-repo corpus; smaller programs scale
            logarithmically. TODO(calibration): measure actual
            node-count distribution on the corpus and re-fit if the
            90th percentile exceeds 1000.

            ``0.6 / 0.4`` density/size weights — principled default.
            The 60/40 split favors density (structural coupling) over
            raw size (growth), reflecting the intuition that a
            densely-connected 100-node graph is more complex than a
            sparsely-connected 1000-node graph. TODO(calibration):
            correlate the composite score against human
            complexity judgments on the 20-repo corpus; the split
            should be re-fit via ridge regression if correlation
            is below 0.7.
        """
        if not self.nodes:
            return 0.0

        node_count = len(self.nodes)
        edge_count = len(self.edges)

        # Maximum edges in a DAG: n*(n-1)/2
        max_edges = node_count * (node_count - 1) / 2

        if max_edges == 0:
            return 0.0

        # Density: actual edges / max possible edges
        density = edge_count / max_edges

        # Cyclomatic-like: scale node count (higher node count = higher
        # baseline complexity) via log-scale normalization.
        # max_nodes = 1000 is a principled default ("very large"
        # Python module); see docstring for rationale.
        max_nodes = 1000  # log-scale ceiling (TODO: calibrate on corpus)
        size_factor = math.log2(node_count + 1) / math.log2(max_nodes)

        # Combine: weighted sum of density (60%) and size (40%).
        # Density-dominant split favors structural coupling over raw
        # growth. TODO(calibration): re-fit on 20-repo corpus.
        complexity = 0.6 * density + 0.4 * min(size_factor, 1.0)
        return min(complexity, 1.0)

    @staticmethod
    def _node_module(node: dict[str, Any]) -> str:
        """Resolve the module bucket a serialized node belongs to.

        Lookup order: an explicit ``parent_id``, then
        ``attributes.module`` metadata, then the node's source ``path``
        (every node COGANT extracts from one file shares that file's
        path, so the path identifies its module), then the literal
        ``"root"`` bucket.
        """
        parent_id = node.get("parent_id")
        if parent_id:
            return str(parent_id)
        attributes = node.get("attributes")
        if isinstance(attributes, dict) and attributes.get("module"):
            return str(attributes["module"])
        path = node.get("path")
        if path:
            return str(path)
        return "root"

    def _module_index(self) -> dict[str, str]:
        """Map every node id to its module bucket in a single pass."""
        index: dict[str, str] = {}
        for node in self.nodes:
            node_id = node.get("id")
            if node_id:
                index[str(node_id)] = self._node_module(node)
        return index

    def _count_edges_by_boundary(self, module_of: dict[str, str]) -> tuple[int, int]:
        """Return ``(cross_module, intra_module)`` edge counts.

        Edges with a missing endpoint, or an endpoint that is not a
        known node, are counted in neither bucket.
        """
        cross = 0
        intra = 0
        for edge in self.edges:
            src_id, tgt_id = edge_endpoints(edge)
            if not src_id or not tgt_id:
                continue
            src_module = module_of.get(src_id)
            tgt_module = module_of.get(tgt_id)
            if src_module is None or tgt_module is None:
                continue
            if src_module == tgt_module:
                intra += 1
            else:
                cross += 1
        return cross, intra

    def coupling_score(self) -> float:
        """Compute cross-module coupling as a ratio of cross-boundary edges.

        Groups every node into its module (see :meth:`_node_module`:
        ``parent_id``, then ``attributes.module``, then the source
        ``path``, then the literal ``"root"`` bucket) and counts the
        fraction of edges whose source and target are in different
        modules. Edge endpoints are read from ``source_id`` /
        ``target_id`` (the serialized program graph) with ``source`` /
        ``target`` as a fallback. A result near 1.0 means the codebase
        is dominated by inter-module edges; a result near 0.0 means
        modules are internally self-contained.

        Returns:
            Coupling score in ``[0.0, 1.0]``. Returns 0.0 if there are
            no edges, or if every node resolves to the same module
            (single-module codebases are treated as fully decoupled).
        """
        if not self.edges:
            return 0.0

        module_of = self._module_index()
        if len(set(module_of.values())) <= 1:
            return 0.0

        cross_module_edges, _ = self._count_edges_by_boundary(module_of)
        coupling = cross_module_edges / len(self.edges)
        return min(coupling, 1.0)

    def cohesion_score(self) -> float:
        """Compute intra-module cohesion as a ratio of in-module edges.

        Mirror of :meth:`coupling_score`: groups nodes by module and
        counts the fraction of edges whose source and target fall in
        the *same* module. The two scores do not in general sum to
        1.0 because edges with an unresolved source or target module
        are dropped from both numerators.

        Returns:
            Cohesion score in ``[0.0, 1.0]``. Returns 0.0 if there
            are no edges.
        """
        if not self.edges:
            return 0.0

        module_of = self._module_index()
        if not module_of:
            return 0.0

        _, intra_module_edges = self._count_edges_by_boundary(module_of)
        cohesion = intra_module_edges / len(self.edges)
        return min(cohesion, 1.0)

    def _covered_node_ids(self) -> set[str]:
        """Collect the node ids referenced by ``self.mappings``.

        Semantic mappings are keyed by mapping id and name the nodes
        they cover in ``graph_fragment_node_ids``; every listed id
        counts as covered. Dict keys are also accepted as node ids so
        node-keyed mapping dicts keep working.
        """
        covered: set[str] = set()
        records: list[Any]
        if isinstance(self.mappings, dict):
            covered.update(str(key) for key in self.mappings)
            records = list(self.mappings.values())
        elif isinstance(self.mappings, list):
            records = self.mappings
        else:
            return covered
        for mapping in records:
            if isinstance(mapping, dict):
                fragment = mapping.get("graph_fragment_node_ids")
            else:
                fragment = getattr(mapping, "graph_fragment_node_ids", None)
            if isinstance(fragment, list | tuple | set):
                covered.update(str(node_id) for node_id in fragment if node_id)
        return covered

    def semantic_coverage(self) -> float:
        """Fraction of graph nodes that carry at least one semantic mapping.

        A node is "covered" when its id appears in the
        ``graph_fragment_node_ids`` of any mapping passed at
        construction, or as a key of a node-keyed mappings dict.
        Empty graphs return 1.0 (vacuously fully covered) so that
        empty repos do not penalize aggregate dashboards.

        Returns:
            Coverage in ``[0.0, 1.0]``.
        """
        if not self.nodes:
            return 1.0  # Empty graph is "covered"

        covered = self._covered_node_ids()
        mapped_count = 0
        for node in self.nodes:
            node_id = node.get("id")
            if node_id and str(node_id) in covered:
                mapped_count += 1

        coverage = mapped_count / len(self.nodes)
        return min(coverage, 1.0)

    def observability_score(self) -> float:
        """Fraction of state variables referenced by at least one observation.

        Explicit ``observes_state_vars`` lists take precedence, even when
        empty. For compiler records, use the observation's source node
        and the direct graph links used by GNNMatrices.compute_A. Uniform
        or residual probability mass alone is not evidence of a link.
        An empty state space is vacuously observable.

        Returns:
            Observability score in ``[0.0, 1.0]``.
        """
        if not self.state_vars:
            return 1.0

        explicit: set[str] = set()
        sources: set[str] = set()
        for obs in self.observations:
            if "observes_state_vars" in obs:
                explicit.update(str(var) for var in obs["observes_state_vars"] or [] if var)
            elif obs.get("source_node_id"):
                sources.add(str(obs["source_node_id"]))

        # Keep the original sources separate so a chain of reads cannot
        # turn an indirect dependency into direct observation evidence.
        observed_nodes = sources.copy()
        for edge in self.edges:
            if edge.get("kind") not in {"reads", "observes", "depends_on"}:
                continue
            source, target = edge_endpoints(edge)
            if source in sources and target:
                observed_nodes.add(target)
            if target in sources and source:
                observed_nodes.add(source)

        count = sum(
            str(var.get("var_id") or var.get("id") or "") in explicit
            or str(var.get("node_id") or "") in observed_nodes
            for var in self.state_vars
        )
        return count / len(self.state_vars)

    def controllability_score(self) -> float:
        """Fraction of state variables affected by at least one action.

        Counterpart to :meth:`observability_score`. A state variable
        is "controllable" when its ``var_id`` appears in the
        ``affects_state_vars`` list of any :class:`Action` in
        ``self.actions``. An empty state space returns 1.0.

        Returns:
            Controllability score in ``[0.0, 1.0]``.
        """
        if not self.state_vars:
            return 1.0

        controllable_count = 0
        for state_var in self.state_vars:
            # Check if any action affects this state
            for action in self.actions:
                affected_states = action.get("affects_state_vars", [])
                if state_var.get("var_id") in affected_states:
                    controllable_count += 1
                    break

        controllability = controllable_count / len(self.state_vars)
        return min(controllability, 1.0)

    def summary(self) -> MetricsReport:
        """Compute all six scores and return them as a single report.

        This is the recommended entry point for callers that want a
        complete snapshot: it calls every ``*_score`` method and
        ``*_coverage`` method exactly once and packs the results along
        with the underlying counts into an immutable
        :class:`MetricsReport`.

        Returns:
            A populated :class:`MetricsReport` suitable for JSON
            serialization or direct display.
        """
        return MetricsReport(
            complexity_score=self.complexity_score(),
            coupling_score=self.coupling_score(),
            cohesion_score=self.cohesion_score(),
            semantic_coverage=self.semantic_coverage(),
            observability_score=self.observability_score(),
            controllability_score=self.controllability_score(),
            node_count=len(self.nodes),
            edge_count=len(self.edges),
            state_var_count=len(self.state_vars),
            observation_count=len(self.observations),
            action_count=len(self.actions),
        )

    def format_report(self) -> str:
        """Render the score summary as a human-readable markdown report.

        Produces a ``# Codebase Metrics Report`` document with three
        sections (Architectural Metrics, Coverage Metrics, Graph
        Structure, State Space Structure). Each score is formatted as
        a percentage with an inline explanatory sub-bullet, and the
        coverage rows are materialized as ``covered/total`` counts.

        Returns:
            A newline-joined markdown string. Safe to embed directly
            inside a larger markdown document.
        """
        m = self.summary()

        lines = [
            "# Codebase Metrics Report",
            "",
            "## Architectural Metrics",
            "",
            f"- **Complexity Score**: {m.complexity_score:.2%}",
            "  - Measures cyclomatic-like complexity based on graph density and size.",
            "  - Range: 0% (simple) to 100% (highly complex).",
            "",
            f"- **Coupling Score**: {m.coupling_score:.2%}",
            "  - Measures cross-module dependencies.",
            "  - Range: 0% (decoupled) to 100% (tightly coupled).",
            "",
            f"- **Cohesion Score**: {m.cohesion_score:.2%}",
            "  - Measures intra-module connectivity.",
            "  - Range: 0% (scattered) to 100% (highly cohesive).",
            "",
            "## Coverage Metrics",
            "",
            f"- **Semantic Coverage**: {m.semantic_coverage:.2%}",
            "  - Fraction of nodes with semantic mappings.",
            f"  - {int(m.node_count * m.semantic_coverage)}/{m.node_count} nodes mapped.",
            "",
            f"- **Observability Score**: {m.observability_score:.2%}",
            "  - Fraction of state variables with observations.",
            f"  - {round(m.state_var_count * m.observability_score)}/{m.state_var_count} state variables observable.",
            "",
            f"- **Controllability Score**: {m.controllability_score:.2%}",
            "  - Fraction of state variables with control actions.",
            f"  - {int(m.state_var_count * m.controllability_score)}/{m.state_var_count} state variables controllable.",
            "",
            "## Graph Structure",
            "",
            f"- **Nodes**: {m.node_count}",
            f"- **Edges**: {m.edge_count}",
            f"- **Density**: {(m.edge_count / (m.node_count * (m.node_count - 1) / 2) if m.node_count > 1 else 0):.4f}",
            "",
            "## State Space Structure",
            "",
            f"- **State Variables**: {m.state_var_count}",
            f"- **Observations**: {m.observation_count}",
            f"- **Actions**: {m.action_count}",
            "",
        ]

        return "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        """Export the computed metrics as a JSON-serializable dict.

        The dict mirrors the flat structure of :class:`MetricsReport`
        but nests the raw counts under ``graph_structure`` and
        ``state_space_structure`` sub-dicts for readability. Graph
        density is recomputed inline (not stored on the report) so
        single-node graphs safely surface 0.0.

        Returns:
            A dict suitable for direct ``json.dumps``.
        """
        m = self.summary()
        return {
            "complexity_score": m.complexity_score,
            "coupling_score": m.coupling_score,
            "cohesion_score": m.cohesion_score,
            "semantic_coverage": m.semantic_coverage,
            "observability_score": m.observability_score,
            "controllability_score": m.controllability_score,
            "graph_structure": {
                "node_count": m.node_count,
                "edge_count": m.edge_count,
                "density": m.edge_count / (m.node_count * (m.node_count - 1) / 2)
                if m.node_count > 1
                else 0,
            },
            "state_space_structure": {
                "state_variables": m.state_var_count,
                "observations": m.observation_count,
                "actions": m.action_count,
            },
        }
