"""Installable extras declare every import an optional module needs."""

import re
import tomllib
from pathlib import Path

PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"


def _declared(entry: str) -> str:
    return re.split(r"[<>=!~\[; ]", entry, maxsplit=1)[0].strip().lower()


def test_viz_and_all_declare_pyyaml() -> None:
    """``cogant.viz`` imports yaml at module scope, so every viz install needs it."""
    extras = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"][
        "optional-dependencies"
    ]
    for extra in ("viz", "all"):
        declared = {_declared(entry) for entry in extras[extra]}
        assert "pyyaml" in declared, f"{extra} extra does not declare pyyaml"
