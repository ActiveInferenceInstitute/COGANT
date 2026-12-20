"""Relocating a graph must not change which sibling receives a role."""

from __future__ import annotations

import pytest

from cogant.schemas.core import Edge, EdgeKind, Node, NodeKind
from cogant.schemas.graph import GraphMetadata, ProgramGraph
from cogant.translate.engine import TranslationEngine
from cogant.translate.rules import InheritanceRule


@pytest.mark.parametrize(
    "siblings",
    [
        ("errors.ConnectionError", "errors.Timeout"),
        ("network.Failure", "storage.Failure"),
    ],
)
@pytest.mark.parametrize("reverse_insertion", [False, True])
def test_inheritance_tie_uses_qualified_subject_across_relocations(
    siblings: tuple[str, str], reverse_insertion: bool
) -> None:
    # The same two qualified subjects exchange opaque IDs after relocation.
    # The second pair also shares an unqualified name and semantic label.
    for root, ids in (("original", ("a", "b")), ("relocated", ("b", "a"))):
        graph = ProgramGraph(GraphMetadata(repo_uri=root))
        graph.add_node(Node("parent", NodeKind.CLASS, "Error", "common.Error"))
        children = list(zip(ids, siblings, strict=True))
        if reverse_insertion:
            children.reverse()
        for identifier, subject in children:
            module, name = subject.split(".")
            graph.add_node(
                Node(identifier, NodeKind.CLASS, name, subject, path=f"{root}/{module}.py")
            )
            graph.add_edge(Edge(f"edge_{identifier}", identifier, "parent", EdgeKind.INHERITS))
        engine = TranslationEngine()
        engine.register_rule(InheritanceRule())
        (winner,) = engine.translate(graph)
        assert graph.nodes[winner.graph_fragment_node_ids[0]].qualified_name == siblings[0]
        (resolution,) = winner.metadata["conflict_resolution"]
        assert resolution["kept"] == winner.id
        assert resolution["overlap_node_ids"] == ["parent"]
        assert resolution["winner_priority"] == resolution["loser_priority"]
        assert resolution["winner_confidence"] == resolution["loser_confidence"]
