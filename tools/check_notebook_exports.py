#!/usr/bin/env python3
"""Check tutorial pairs, saved execution and visible text without executing notebooks."""

from __future__ import annotations

import json
import re
from pathlib import Path

NOTEBOOKS = Path(__file__).resolve().parents[1] / "cogant/docs/notebooks"
PYTHON_BLOCK = re.compile(r"^```python\n(.*?)^```$", re.MULTILINE | re.DOTALL)


def _check_pair(notebook: Path, page: Path) -> None:
    cells = json.loads(notebook.read_text(encoding="utf-8"))["cells"]
    markdown = page.read_text(encoding="utf-8")
    text: list[str] = []
    code: list[str] = []
    for cell in cells:
        source = "".join(cell["source"]).strip("\n")
        if cell["cell_type"] == "markdown":
            text.append(source)
            continue
        if cell["cell_type"] != "code" or not source.strip():
            raise ValueError("expected Markdown or a nonempty code cell")
        count = cell.get("execution_count")
        if type(count) is not int or count < 1:
            raise ValueError("unexecuted code cell")
        code.append(source)
        text.append(f"```python\n{source}\n```")
        for output in cell["outputs"]:
            if output["output_type"] == "error":
                raise ValueError("saved execution error")
            lines = output.get("text", output.get("data", {}).get("text/plain"))
            if lines is None:
                raise ValueError("expected a text result for the documentation page")
            text.append("".join(lines))

    # nbconvert indents results and adds blank lines. Preserve indentation in
    # Python code, where a whitespace change can change program behavior.
    blocks = [block.strip("\n") for block in PYTHON_BLOCK.findall(markdown)]
    if not code or blocks != code:
        raise ValueError("Python blocks differ from the notebook")
    if " ".join(text).split() != markdown.split():
        raise ValueError("narrative or saved text results differ from the notebook")


def audit(folder: Path) -> list[str]:
    stems = sorted(
        {
            p.stem
            for suffix in (".md", ".ipynb")
            for p in folder.glob("[0-9][0-9]_*" + suffix)
        }
    )
    if not stems:
        return ["no numbered notebook pairs found"]
    issues = []
    for stem in stems:
        try:
            _check_pair(folder / f"{stem}.ipynb", folder / f"{stem}.md")
        except (KeyError, OSError, TypeError, ValueError) as exc:
            issues.append(f"{stem}: {exc}")
    return issues


if __name__ == "__main__":
    findings = audit(NOTEBOOKS)
    for finding in findings:
        print(finding)
    print(f"Notebook exports: {len(findings)} finding(s)")
    raise SystemExit(int(bool(findings)))
