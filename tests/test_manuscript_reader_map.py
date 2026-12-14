"""The opening diagrams and chapter tables must use the same measured inputs."""

import re
from pathlib import Path

from tools.manuscript_vars import MANUSCRIPT_VARS

SOURCE = Path(__file__).parents[1] / "docs/manuscript"


def test_measured_reader_map_precedes_abstract() -> None:
    names = sorted(SOURCE.glob("00_*.md"))
    assert [p.name for p in names[:2]] == ["00_01_reader_map.md", "00_abstract.md"]
    text = names[0].read_text()
    assert text.count(r"\clearpage") == 3
    tokens = set(re.findall(r"\{\{[A-Z_0-9]+\}\}", text))
    assert tokens <= MANUSCRIPT_VARS.keys()
    assert {
        "{{TOTAL_TARGETS}}",
        "{{STRICT_ISOMORPHISM_COUNT}}",
        "{{ROLE_PRESERVED_COUNT}}",
    } <= tokens
    for fixture in (
        "CALCULATOR",
        "EVENT_PIPELINE",
        "FLASK_MINI",
        "FLASK_APP",
        "REQUESTS_LIB",
        "JSON_STDLIB",
    ):
        for metric in (
            "A_COLS_UNIFORM",
            "A_COLS_TOTAL",
            "B_ACTIONS_IDENTITY",
            "B_ACTIONS_TOTAL",
        ):
            assert "{{ABLATION_" + fixture + "_" + metric + "}}" in tokens


def test_no_stale_figure_citations_in_opening_chapters() -> None:
    for name in ("01_introduction.md", "04_examples_and_failure_modes.md"):
        assert "@fig:cogant-graphical-abstract" not in (SOURCE / name).read_text()
