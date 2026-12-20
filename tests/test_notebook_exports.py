"""Notebook tutorials must retain the executed code and visible results."""

import json
from pathlib import Path

import pytest

from tools.check_notebook_exports import NOTEBOOKS, audit


def test_tutorial_exports_match_the_checked_in_notebooks():
    assert audit(NOTEBOOKS) == []


def test_empty_tutorial_folder_is_incomplete(tmp_path: Path):
    assert audit(tmp_path)


@pytest.mark.parametrize(
    "change", ["missing", "orphan", "unrun", "error", "code", "text", "result"]
)
def test_export_drift_is_detected(tmp_path: Path, change: str):
    notebook = tmp_path / "01_example.ipynb"
    page = notebook.with_suffix(".md")
    cell = {
        "cell_type": "code",
        "execution_count": 1,
        "source": ["if True:\n", "    print(42)"],
        "outputs": [{"output_type": "stream", "text": "42\n"}],
    }
    data = {"cells": [{"cell_type": "markdown", "source": "# Demo"}, cell]}
    notebook.write_text(json.dumps(data))
    page.write_text("# Demo\n\n```python\nif True:\n    print(42)\n```\n\n    42\n")
    assert audit(tmp_path) == []
    if change == "missing":
        page.unlink()
    elif change == "orphan":
        notebook.unlink()
    elif change in ("unrun", "error"):
        if change == "unrun":
            cell["execution_count"] = None
        else:
            cell["outputs"] = [{"output_type": "error"}]
        notebook.write_text(json.dumps(data))
    else:
        before, after = {
            "code": ("    print", "print"),
            "result": ("    42", "    43"),
            "text": ("Demo", "Example"),
        }[change]
        page.write_text(page.read_text().replace(before, after))
    assert audit(tmp_path)
