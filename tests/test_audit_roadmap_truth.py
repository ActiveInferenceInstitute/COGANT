from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import audit_roadmap_truth as audit


@pytest.fixture
def tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Use a small, consistent board so closing a live task doesn't break these tests."""
    roadmap = tmp_path / "cogant" / "docs" / "roadmap"
    roadmap.mkdir(parents=True)
    for page in (
        "version_010_current.md",
        "cogant_benchmarks.md",
        "feature_backlog.md",
        "overview.md",
    ):
        shutil.copyfile(audit.ROADMAP_DIR / page, roadmap / page)
    todo = tmp_path / "TODO.md"
    board = tmp_path / "tasks.yaml"
    monkeypatch.setattr(audit, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(audit, "ROADMAP_DIR", roadmap)
    monkeypatch.setattr(audit, "TODO_PATH", todo)
    monkeypatch.setattr(audit, "TASKS_PATH", board)
    deps = sorted(audit.RELEASE_DEPS)
    tasks = [
        {"id": name, "status": "done", "progress": 100, "deps": []}
        for name in deps
        if name != "cog-p4-01"
    ]
    tasks.extend(
        [
            {
                "id": "cog-p4-01",
                "status": "in_progress",
                "progress": 25,
                "deps": ["cog-p5-03"],
            },
            {"id": "cog-p5-03", "status": "todo", "progress": 0, "deps": []},
            {
                "id": "cog-m1",
                "status": "in_progress",
                "progress": 20,
                "deps": deps,
                "milestone": True,
            },
        ]
    )
    board.write_text(yaml.safe_dump({"tasks": tasks}), encoding="utf-8")
    todo.write_text(
        "- [~] **cog-p4-01 — Upstream.**\n  - Depends on: cog-p5-03.\n"
        "- [ ] **cog-p5-03 — Supply chain.**\n  - Depends on: none.\n"
        "- [~] **cog-m1 / cog-p5-01 — Release.**\n"
        f"  - Depends on: {', '.join(deps)}.\n",
        encoding="utf-8",
    )
    return tmp_path


def test_live_coordination_passes() -> None:
    assert audit.audit() == []


def test_completed_tasks_can_leave_the_backlog(tree: Path) -> None:
    assert audit.audit() == []
    _update_task("cog-p4-01", status="done", progress=100)
    assert any("remove completed task cog-p4-01" in item for item in audit.audit())
    _replace(
        "TODO.md", "- [~] **cog-p4-01 — Upstream.**\n  - Depends on: cog-p5-03.\n", ""
    )
    assert audit.audit() == []


def _update_task(name: str, **changes: object) -> None:
    board = yaml.safe_load(audit.TASKS_PATH.read_text(encoding="utf-8"))
    task = next(task for task in board["tasks"] if task["id"] == name)
    task.update(changes)
    audit.TASKS_PATH.write_text(yaml.safe_dump(board), encoding="utf-8")


def _replace(filename: str, old: str, new: str) -> None:
    path = audit.REPO_ROOT / filename
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


@pytest.mark.parametrize(
    ("before", "after", "failure"),
    [
        ("- [~] **cog-p4-01", "See cog-p4-01", "missing active task cog-p4-01"),
        ("[ ] **cog-p5-03", "[~] **cog-p5-03", "marker [~] disagrees with todo"),
        (" / cog-p5-01", "", "expected alias 'cog-p5-01'"),
        ("Depends on: none.", "Depends on: cog-p4-01.", "dependencies disagree"),
        ("Depends on: none.", "No prerequisites.", "needs one dependency declaration"),
        ("cog-p5-03 —", "cog-p8-99 —", "unknown task cog-p8-99"),
        ("cog-p5-03 —", "cog-p4-01 —", "duplicate task cog-p4-01"),
        ("[ ] **cog-p5-03", "[x] **cog-p5-03", "marker [x] disagrees with todo"),
    ],
)
def test_backlog_drift(tree: Path, before: str, after: str, failure: str) -> None:
    _replace("TODO.md", before, after)
    assert any(failure in item for item in audit.audit())


@pytest.mark.parametrize(
    ("changes", "failure"),
    [
        ({"id": "cog-p4-01"}, "duplicate task cog-p4-01"),
        ({"deps": ["cog-p4-01"]}, "dependency cycle"),
        ({"deps": ["unknown"]}, "unknown dependency unknown"),
        ({"deps": "cog-p4-01"}, "unique dependency ids"),
        ({"status": "complete"}, "invalid status"),
        ({"status": "done"}, "invalid progress"),
        ({"progress": 100}, "invalid progress"),
        ({"progress": False}, "invalid progress"),
    ],
)
def test_board_drift(tree: Path, changes: dict[str, object], failure: str) -> None:
    _update_task("cog-p5-03", **changes)
    assert any(failure in item for item in audit.audit())


@pytest.mark.parametrize("text", ["", "tasks: [", "- id: cog-m1", "tasks: [null]"])
def test_invalid_board_fails_closed(tree: Path, text: str) -> None:
    audit.TASKS_PATH.write_text(text, encoding="utf-8")
    assert any(item.startswith("tasks.yaml:") for item in audit.audit())


@pytest.mark.parametrize(
    "blocker", ["cog-p0", "cog-p1-03", "cog-p2-03", "cog-p3-04", "cog-p4-01"]
)
def test_release_dependencies_required_even_if_completed(
    tree: Path, blocker: str
) -> None:
    _update_task("cog-m1", deps=sorted(audit.RELEASE_DEPS - {blocker}))
    assert (
        f"tasks.yaml: release milestone dependency missing {blocker}" in audit.audit()
    )


def test_release_cannot_close_with_open_dependencies(tree: Path) -> None:
    _update_task("cog-m1", status="done", progress=100)
    assert (
        "tasks.yaml: completed release has unresolved dependency cog-p4-01"
        in audit.audit()
    )


def test_empty_backlog_fails_closed(tree: Path) -> None:
    audit.TODO_PATH.write_text("", encoding="utf-8")
    assert "TODO.md: missing or empty execution backlog" in audit.audit()


def test_missing_overview_fails_closed(tree: Path) -> None:
    (audit.ROADMAP_DIR / "overview.md").unlink()
    assert any("overview.md: missing" in item for item in audit.audit())


def test_unsupported_claims(tree: Path) -> None:
    (audit.ROADMAP_DIR / "version_010_current.md").write_text(
        "## Version 0" + ".1.0 (current)\n",
        encoding="utf-8",
    )
    (audit.ROADMAP_DIR / "cogant_benchmarks.md").write_text(
        "Stage latency for the nine pipeline stages. All three achieve "
        "**100% GNN validation score** and emit **111 files**.\n",
        encoding="utf-8",
    )
    (audit.ROADMAP_DIR / "overview.md").write_text(
        "**Current release:** v0.6 hardening snapshot. 100/100 (all fixtures).\n",
        encoding="utf-8",
    )
    findings = audit.audit()
    for phrase in (
        "current version",
        "nine-stage",
        "perfect validation",
        "artifact counts",
        "earlier 0.6",
        "measured validation",
    ):
        assert any(phrase in item for item in findings)
