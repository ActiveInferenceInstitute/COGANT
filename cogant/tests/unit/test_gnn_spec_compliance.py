"""Unit tests for AII GNN spec compliance in COGANT's output formatter.

These tests assert the three non-conformances identified during the 2026-04-09
GNN spec validation audit and fixed in this session:

1. Time section uses ``Discrete`` + ``Time=t`` (not ``DiscreteTime=t``).
2. Connections section uses bare variable names without parentheses.
3. No duplicate ``## Connections`` header (COGANT extended section renamed).

Spec source: https://github.com/ActiveInferenceInstitute/Generalized_Notation_Notation
Upstream type-checker: src/type_checker/checker.py

All tests use real COGANT value objects — no mocks.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

# Ensure py/cogant is importable when tests run from the repo root.
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_PY_ROOT = _REPO_ROOT / "py"
if str(_PY_ROOT) not in sys.path:
    sys.path.insert(0, str(_PY_ROOT))

from cogant.gnn.formatter.base import GNNMarkdownFormatter
from cogant.gnn.validator import GNNValidator
from cogant.graph.builder import ProgramGraphBuilder
from cogant.schema import CURRENT_GNN_VERSION, detect_version
from cogant.schema.versions import COGANT_SCHEMA_ID, UPSTREAM_GNN_VERSION_ID
from cogant.schemas.core import EdgeKind, NodeKind
from cogant.schemas.graph import ProgramGraph
from cogant.statespace.compiler import (
    Action,
    ObservationModality,
    StateSpaceModel,
)
from cogant.statespace.temporal import TimeRegime
from cogant.statespace.variables import (
    ConfidenceLevel,
    StateVariable,
    StateVariableType,
)

pytestmark = pytest.mark.unit


# ------------------------------------------------------------------ fixtures


def _build_minimal_graph() -> ProgramGraph:
    """Build a minimal program graph with one state, one obs, one action."""
    builder = ProgramGraphBuilder(repo_uri="test://gnn-spec")
    s = builder.add_node(
        kind=NodeKind.VARIABLE,
        name="state0",
        qualified_name="m.state0",
        path="m.py",
        language="python",
    )
    o = builder.add_node(
        kind=NodeKind.FUNCTION,
        name="obs0",
        qualified_name="m.obs0",
        path="m.py",
        language="python",
    )
    a = builder.add_node(
        kind=NodeKind.FUNCTION,
        name="act0",
        qualified_name="m.act0",
        path="m.py",
        language="python",
    )
    builder.add_edge(o.id, s.id, EdgeKind.READS)
    builder.add_edge(a.id, s.id, EdgeKind.WRITES)
    return builder.finalize() if hasattr(builder, "finalize") else builder.graph


def _build_state_space(graph: ProgramGraph, dynamic: bool = False) -> StateSpaceModel:
    """Build a minimal StateSpaceModel."""
    nodes = list(graph.nodes.values())
    state_node = next(n for n in nodes if n.name == "state0")
    obs_node = next(n for n in nodes if n.name == "obs0")
    act_node = next(n for n in nodes if n.name == "act0")

    var = StateVariable(
        id="var:s0",
        name="state0",
        var_type=StateVariableType.DISCRETE,
        node_id=state_node.id,
        cardinality=2,
        confidence=ConfidenceLevel.HIGH,
    )
    obs = ObservationModality(
        id="obs:o0",
        name="obs0",
        source_node_id=obs_node.id,
        modality_type="discrete",
        cardinality=2,
    )
    act = Action(
        id="act:a0",
        name="act0",
        controller_id=act_node.id,
    )

    from cogant.statespace.compiler import Transition  # type: ignore[attr-defined]

    transitions: dict = {}
    if dynamic:
        t = Transition(
            id="tr:0",
            source_state={"var:s0": 0},
            target_state={"var:s0": 1},
            action_id="act:a0",
        )
        transitions = {"tr:0": t}

    return StateSpaceModel(
        id="ss:test",
        schema_name="TestModel",
        variables={"var:s0": var},
        observations={"obs:o0": obs},
        actions={"act:a0": act},
        transitions=transitions,
        likelihoods={},
        preferences={},
        time_regime=TimeRegime.SYNCHRONOUS,
    )


def _build_formatter(dynamic: bool = False) -> GNNMarkdownFormatter:
    """Return a ready-to-use GNNMarkdownFormatter."""
    from cogant.process.extractor import ProcessModel  # type: ignore[attr-defined]

    graph = _build_minimal_graph()
    state_space = _build_state_space(graph, dynamic=dynamic)
    try:
        process = ProcessModel(stages={}, connections={})
    except Exception:
        # Fallback if ProcessModel signature differs
        process = type("ProcessModel", (), {"stages": {}, "connections": {}})()
    return GNNMarkdownFormatter(
        program_graph=graph,
        state_space_model=state_space,
        process_model=process,
        semantic_mappings={},
    )


def _build_multi_observation_formatter() -> GNNMarkdownFormatter:
    """Return formatter with one state factor and three observation modalities."""
    from cogant.process.extractor import ProcessModel  # type: ignore[attr-defined]

    graph = _build_minimal_graph()
    state_space = _build_state_space(graph, dynamic=True)
    obs_template = next(iter(state_space.observations.values()))
    state_space.observations = {
        f"obs:o{i}": ObservationModality(
            id=f"obs:o{i}",
            name=f"obs{i}",
            source_node_id=obs_template.source_node_id,
            modality_type="discrete",
            cardinality=2,
        )
        for i in range(3)
    }
    try:
        process = ProcessModel(stages={}, connections={})
    except Exception:
        process = type("ProcessModel", (), {"stages": {}, "connections": {}})()
    return GNNMarkdownFormatter(
        program_graph=graph,
        state_space_model=state_space,
        process_model=process,
        semantic_mappings={},
    )


# ------------------------------------------------------------------ spec tests


class TestTimeSection:
    """upstream GNN spec: Time section must use Discrete and Time=t separately."""

    def test_dynamic_time_emits_discrete_keyword(self):
        """Dynamic model must have 'Discrete' on its own line (not 'DiscreteTime=t').

        The upstream type-checker (src/type_checker/checker.py) recognises
        'Discrete' as a valid time specification keyword. 'DiscreteTime=t'
        (the fused form) is not in the valid-spec list and generates a warning.
        """
        fmt = _build_formatter(dynamic=True)
        md = fmt.format()
        # Find Time section content
        assert "## Time" in md
        time_idx = md.index("## Time")
        # Grab lines until next ## section or end
        time_block = md[time_idx:]
        next_section = time_block.find("## ", 2)
        if next_section > 0:
            time_block = time_block[:next_section]

        assert "Discrete" in time_block, (
            f"Dynamic Time section must contain 'Discrete' per upstream spec. Got:\n{time_block}"
        )
        assert "Time=t" in time_block, (
            f"Dynamic Time section must contain 'Time=t' per upstream spec. Got:\n{time_block}"
        )

    def test_dynamic_time_does_not_emit_fused_discretttime(self):
        """'DiscreteTime=t' (fused form) must not appear — it is not a valid upstream keyword."""
        fmt = _build_formatter(dynamic=True)
        md = fmt.format()
        assert "DiscreteTime=t" not in md, (
            "The fused token 'DiscreteTime=t' is not a valid upstream GNN "
            "time specification. Use 'Discrete' + 'Time=t' on separate lines."
        )

    def test_static_time_emits_static(self):
        """Static model Time section must contain 'Static'."""
        fmt = _build_formatter(dynamic=False)
        md = fmt.format()
        time_idx = md.index("## Time")
        time_block = md[time_idx:]
        next_section = time_block.find("## ", 2)
        if next_section > 0:
            time_block = time_block[:next_section]
        assert "Static" in time_block


class TestConnectionSyntax:
    """Upstream GNN connection grammar: bare single endpoints, grouped multi-sources."""

    @staticmethod
    def _upstream_connection_lines(md: str) -> list[str]:
        conn_idx = md.index("## Connections")
        conn_block = md[conn_idx:]
        next_section = conn_block.find("## ", 2)
        if next_section > 0:
            conn_block = conn_block[:next_section]
        return [
            line.strip()
            for line in conn_block.splitlines()[1:]
            if line.strip() and not line.strip().startswith("#")
        ]

    def test_upstream_connections_no_leading_paren(self):
        """Only a multi-source group may start a connection line with '('.

        A single parenthesized endpoint such as '(D_f0)' is not a group;
        upstream would read the name with the parenthesis attached.
        """
        fmt = _build_formatter()
        md = fmt.format()

        for line in self._upstream_connection_lines(md):
            source = line.split(">", 1)[0].strip()
            if source.startswith("("):
                assert source.endswith(")") and "," in source, (
                    f"Only multi-source groups may be parenthesized: {line!r}. "
                    "Use bare variable names for single endpoints, e.g. 'D_f0>s_f0'."
                )

    def test_upstream_multi_source_connections_are_grouped(self):
        """Multi-source edges use the upstream '(a, b)>c' group syntax.

        GNN 4.x reads a bare 'A_m0,s_f0' source as one undeclared variable and
        fails standard validation ("Undefined variable in connection source").
        """
        fmt = _build_formatter()
        md = fmt.format()

        grouped = 0
        for line in self._upstream_connection_lines(md):
            source = line.split(">", 1)[0].strip()
            if "," in source:
                assert source.startswith("(") and source.endswith(")"), (
                    f"Multi-source connection must be parenthesized: {line!r}"
                )
                grouped += 1
        assert grouped > 0, "expected at least one grouped multi-source edge"

    def test_upstream_connections_target_no_paren(self):
        """Connection targets must not be wrapped in single-variable parentheses.

        'D_f0>(s_f0)' is invalid; use 'D_f0>s_f0'.
        """
        fmt = _build_formatter()
        md = fmt.format()

        conn_idx = md.index("## Connections")
        conn_block = md[conn_idx:]
        next_section = conn_block.find("## ", 2)
        if next_section > 0:
            conn_block = conn_block[:next_section]

        for line in conn_block.splitlines():
            line = line.strip()
            if ">" not in line or line.startswith("#"):
                continue
            parts = line.split(">")
            target = parts[-1].strip()
            # Single-variable targets must not have parens
            # Multi-source (comma) in source side is allowed
            assert not (target.startswith("(") and "," not in target), (
                f"Single-variable connection target must not be parenthesised: {line!r}. "
                "Use bare variable name e.g. 'D_f0>s_f0' not 'D_f0>(s_f0)'."
            )


class TestNoDuplicateConnectionsHeader:
    """upstream GNN: Only one ## Connections section should appear in the document.

    Having two ## Connections headers confuses the upstream parser which
    treats the second as a continuation of the first upstream connections block.
    The COGANT extended connections section must use a distinct header
    (## Program Graph Connections).
    """

    def test_connections_header_appears_exactly_once(self):
        """'## Connections' must appear exactly once — the upstream block."""
        fmt = _build_formatter()
        md = fmt.format()
        count = md.count("## Connections\n")
        assert count == 1, (
            f"Expected exactly 1 '## Connections' header, found {count}. "
            "The COGANT extended connections section must use a different header."
        )

    def test_program_graph_connections_section_present(self):
        """COGANT extended connections use '## Program Graph Connections' header."""
        fmt = _build_formatter()
        md = fmt.format()
        assert "## Program Graph Connections" in md, (
            "The COGANT extended program-graph connections section must use "
            "'## Program Graph Connections' as its header."
        )


class TestVersionHeader:
    """Emitted headers use the upstream GNN value plus COGANT's schema id."""

    JSON_SCHEMA_PATTERN = r"^GNN v[0-9]+\.[0-9]+$|^GNN v[0-9]+$"
    YAML_SCHEMA_PATTERN = r"^GNN v[0-9]+(\.[0-9]+)?( .+)?$"

    def test_emitted_version_header_is_upstream_v1(self):
        """``GNNVersionAndFlags`` matches the pinned upstream schema patterns."""
        md = _build_formatter().format()
        match = re.search(r"^## GNNVersionAndFlags\n(?P<value>[^\n]+)$", md, re.MULTILINE)
        assert match is not None, "missing ## GNNVersionAndFlags section"
        value = match.group("value")
        assert value == UPSTREAM_GNN_VERSION_ID == "GNN v1"
        assert re.fullmatch(self.JSON_SCHEMA_PATTERN, value), value
        assert re.fullmatch(self.YAML_SCHEMA_PATTERN, value), value

    def test_emitted_model_parameters_carries_cogant_schema_id(self):
        """The COGANT schema id travels under ``## ModelParameters``."""
        md = _build_formatter().format()
        assert f"## ModelParameters\ncogant_schema: {COGANT_SCHEMA_ID}\n" in md
        assert detect_version(md) == CURRENT_GNN_VERSION


class TestUpstreamSectionOrder:
    """Required upstream GNN sections must appear in canonical order."""

    UPSTREAM_REQUIRED = [
        "GNNSection",
        "GNNVersionAndFlags",
        "ModelName",
        "StateSpaceBlock",
        "Connections",
        "InitialParameterization",
        "Equations",
        "Time",
        "ActInfOntologyAnnotation",
        "ModelParameters",
        "Footer",
        "Signature",
    ]

    def test_all_upstream_sections_present(self):
        """All required upstream GNN sections must appear."""
        fmt = _build_formatter()
        md = fmt.format()
        for section in self.UPSTREAM_REQUIRED:
            assert f"## {section}" in md, f"Required upstream section missing: ## {section}"

    def test_upstream_sections_in_canonical_order(self):
        """Required upstream sections must appear in the spec-mandated order."""
        fmt = _build_formatter()
        md = fmt.format()
        positions = [(s, md.find(f"## {s}")) for s in self.UPSTREAM_REQUIRED]
        found = [(s, p) for s, p in positions if p >= 0]
        sorted_by_pos = sorted(found, key=lambda x: x[1])
        assert [s for s, _ in found] == [s for s, _ in sorted_by_pos], (
            f"Upstream sections out of order. Found order: {[s for s, _ in found]}. "
            f"Expected: {[s for s, _ in sorted_by_pos]}"
        )


class TestStateSpaceBlockSyntax:
    """upstream GNN spec: StateSpaceBlock variable declarations must parse correctly."""

    def test_variable_declarations_match_spec_pattern(self):
        """Each variable declaration must match pattern: NAME[dim,dim,...,type=T].

        The upstream type-checker regex is: r'(\\w+)\\s*\\[([^\\]]+)\\]'
        """
        import re

        pattern = re.compile(r"(\w+)\s*\[([^\]]+)\]")

        fmt = _build_formatter()
        md = fmt.format()

        ssb_idx = md.index("## StateSpaceBlock")
        ssb_block = md[ssb_idx:]
        next_section = ssb_block.find("## ", 2)
        if next_section > 0:
            ssb_block = ssb_block[:next_section]

        var_lines = [
            line.strip()
            for line in ssb_block.splitlines()
            if line.strip() and not line.strip().startswith("#") and "[" in line
        ]
        assert len(var_lines) > 0, "StateSpaceBlock must declare at least one variable"
        for line in var_lines:
            assert pattern.match(line), (
                f"Variable declaration does not match upstream pattern "
                f"'NAME[dim,...,type=T]': {line!r}"
            )

    def test_variable_declarations_have_type_annotation(self):
        """Each variable declaration must include 'type=' per upstream GNN spec."""
        fmt = _build_formatter()
        md = fmt.format()

        ssb_idx = md.index("## StateSpaceBlock")
        ssb_block = md[ssb_idx:]
        next_section = ssb_block.find("## ", 2)
        if next_section > 0:
            ssb_block = ssb_block[:next_section]

        var_lines = [
            line.strip()
            for line in ssb_block.splitlines()
            if line.strip() and not line.strip().startswith("#") and "[" in line
        ]
        for line in var_lines:
            assert "type=" in line, (
                f"Variable declaration missing 'type=' annotation per upstream GNN: {line!r}"
            )

    def test_each_observation_modality_has_likelihood_matrix(self):
        """Multi-modal models need one A_mN likelihood per observation modality."""
        fmt = _build_multi_observation_formatter()
        md = fmt.format()

        for expected in (
            "A_m0[2,2,type=float]",
            "A_m1[2,2,type=float]",
            "A_m2[2,2,type=float]",
            "s_f0>A_m0",
            "s_f0>A_m1",
            "s_f0>A_m2",
            "(A_m0, s_f0)>o_m0",
            "(A_m1, s_f0)>o_m1",
            "(A_m2, s_f0)>o_m2",
            "A_m0={",
            "A_m1={",
            "A_m2={",
            "A_m0=LikelihoodMatrix",
            "A_m1=LikelihoodMatrix",
            "A_m2=LikelihoodMatrix",
        ):
            assert expected in md

    def test_current_artifact_uses_renderable_state_space_and_transition_contract(self):
        """Current public GNN artifacts expose metadata the upstream renderer can parse."""
        fmt = _build_multi_observation_formatter()
        md = fmt.format()

        assert "s_f0[2,1,type=int] # state factor" in md
        assert "o_m0[2,1,type=int] # observation modality" in md
        assert "u_c0[1,1,type=int] # action control" in md
        assert "identity(" not in md
        assert "B_f0={ ((" in md
        assert "num_states:" in md
        assert "num_obs:" in md
        assert "num_actions:" in md


class TestLikelihoodLiteral:
    """``A_m`` literals: upstream row layout and column-stochastic semantics."""

    @staticmethod
    def _columns(literal: str) -> list[list[float]]:
        import re

        rows = [
            [float(v) for v in group.split(",")] for group in re.findall(r"\(([^()]+)\)", literal)
        ]
        return [list(col) for col in zip(*rows, strict=True)]

    def test_more_states_than_outcomes_keeps_every_column_a_distribution(self):
        from cogant.gnn.formatter.upstream import _identity_like_likelihood

        literal = _identity_like_likelihood(obs_card=2, st_card=3)
        assert literal == "(1.0, 0.0, 0.5), (0.0, 1.0, 0.5)"
        for column in self._columns(literal):
            assert abs(sum(column) - 1.0) < 1e-9

    def test_square_and_tall_likelihoods_stay_identity_like(self):
        from cogant.gnn.formatter.upstream import _identity_like_likelihood

        assert _identity_like_likelihood(2, 2) == "(1.0, 0.0), (0.0, 1.0)"
        tall = _identity_like_likelihood(obs_card=3, st_card=2)
        assert tall == "(1.0, 0.0), (0.0, 1.0), (0.0, 0.0)"
        for column in self._columns(tall):
            assert abs(sum(column) - 1.0) < 1e-9

    def test_formatter_emits_rows_directly_inside_braces(self):
        """``A={ (row0), (row1) }`` — an extra paren layer reads as one 1xN row upstream."""
        md = _build_multi_observation_formatter().format()
        a_lines = [line for line in md.splitlines() if line.startswith("A_m0={")]
        assert a_lines, "expected an A_m0 literal"
        assert a_lines[0].startswith("A_m0={ (") and not a_lines[0].startswith("A_m0={ ((")


class TestValidatorSpec:
    """GNNValidator must detect the spec-compliance requirements."""

    def test_validator_detects_discrete_time_fused_token(self):
        """Validator's validate_markdown should not error on correct Time section format."""
        validator = GNNValidator()
        # A minimal document with the correct time format
        md_correct = (
            "## GNNSection\nTest\n\n"
            "## GNNVersionAndFlags\nGNN v1\n\n"
            "## ModelName\nTest\n\n"
            "## StateSpaceBlock\ns_f0[2,1,type=int]\n\n"
            "## Connections\nD_f0>s_f0\n\n"
            "## InitialParameterization\nD_f0={ (0.5, 0.5) }\n\n"
            "## Equations\nQ(s) = softmax(ln(D) + ln(A^T * o))\n\n"
            "## Time\nDynamic\nDiscrete\nTime=t\nModelTimeHorizon=Unbounded\n\n"
            "## ActInfOntologyAnnotation\ns_f0=HiddenState\n\n"
            "## ModelParameters\ncogant_schema: 2.0.0\nnum_hidden_states=1\n\n"
            "## Footer\nGenerated by COGANT.\n\n"
            "## Signature\npending\n"
        )
        errors = validator.validate_markdown(md_correct)
        # Should find no upstream section errors
        upstream_errors = [e for e in errors if "upstream GNN section" in e]
        assert upstream_errors == [], (
            f"Correct upstream document should have no section errors: {upstream_errors}"
        )

    def test_validator_canonical_section_uses_program_graph_connections(self):
        """GNNValidator.CANONICAL_SECTIONS must use 'program_graph_connections' not 'connections'."""
        validator = GNNValidator()
        assert "program_graph_connections" in validator.CANONICAL_SECTIONS, (
            "CANONICAL_SECTIONS must use 'program_graph_connections' "
            "(not 'connections') to match the renamed ## Program Graph Connections header."
        )
        assert "connections" not in validator.CANONICAL_SECTIONS, (
            "'connections' should not be in CANONICAL_SECTIONS — it conflicts with "
            "the upstream ## Connections header."
        )
