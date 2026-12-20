"""Audit roadmap docs for current-version and benchmark-truth claims."""

from __future__ import annotations

import re
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
ROADMAP_DIR = REPO_ROOT / "cogant" / "docs" / "roadmap"
TODO_PATH = REPO_ROOT / "TODO.md"
TASKS_PATH = REPO_ROOT / "tasks.yaml"
REMOVED_BASELINE_RE = r"v" + r"0\.1\.0"
REMOVED_BASELINE_LABEL_RE = r"Version\s+0\.1\.0"


@dataclass(frozen=True)
class DriftPattern:
    path: Path
    pattern: re.Pattern[str]
    message: str


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def _pattern_findings() -> list[str]:
    checks = (
        DriftPattern(
            ROADMAP_DIR / "overview.md",
            re.compile(
                r"current release[^\n]*\bv?0\.6\b|v0\.6 hardening snapshot",
                re.IGNORECASE,
            ),
            "the earlier 0.6 plan is not the current release",
        ),
        DriftPattern(
            ROADMAP_DIR / "overview.md",
            re.compile(
                r"100/100\s*\(all fixtures\)|static analysis only|Rust, C/C\+\+ parsers missing",
                re.IGNORECASE,
            ),
            "overview must reflect measured validation and implemented parser and trace support",
        ),
        DriftPattern(
            ROADMAP_DIR / "version_010_current.md",
            re.compile(REMOVED_BASELINE_LABEL_RE + r"\s*\(current\)", re.IGNORECASE),
            "removed baseline label must not be described as the current version",
        ),
        DriftPattern(
            ROADMAP_DIR / "cogant_benchmarks.md",
            re.compile(r"\bnine pipeline stages\b", re.IGNORECASE),
            "benchmark docs must not use removed nine-stage pipeline wording",
        ),
        DriftPattern(
            ROADMAP_DIR / "cogant_benchmarks.md",
            re.compile(r"\bthree control-positive fixture repos\b", re.IGNORECASE),
            "benchmark docs must not imply the batch evidence surface is only three fixtures",
        ),
        DriftPattern(
            ROADMAP_DIR / "cogant_benchmarks.md",
            re.compile(
                r"All three achieve\s+\*\*100%\s+GNN validation score\*\*",
                re.IGNORECASE,
            ),
            "hard-coded perfect validation claims must come from metrics artifacts instead",
        ),
        DriftPattern(
            ROADMAP_DIR / "cogant_benchmarks.md",
            re.compile(r"emit\s+\*\*111 files\*\*", re.IGNORECASE),
            "hard-coded output artifact counts must come from generated manifests instead",
        ),
        DriftPattern(
            ROADMAP_DIR / "cogant_benchmarks.md",
            re.compile(r"Observed\s+\(" + REMOVED_BASELINE_RE + r"\)", re.IGNORECASE),
            "current benchmark tables must not publish removed observed values",
        ),
        DriftPattern(
            ROADMAP_DIR / "feature_backlog.md",
            re.compile(
                r"Roadmap docs still describe "
                + REMOVED_BASELINE_RE
                + r" as [\"']current[\"']",
                re.IGNORECASE,
            ),
            "feature backlog must not retain a resolved roadmap finding as open work",
        ),
    )
    findings: list[str] = []
    documents = {path: _read(path) for path in sorted({check.path for check in checks})}
    for path, text in documents.items():
        if not text.strip():
            findings.append(
                f"{path.relative_to(REPO_ROOT)}: missing or empty roadmap page"
            )
    for check in checks:
        if check.pattern.search(documents[check.path]):
            findings.append(f"{check.path.relative_to(REPO_ROOT)}: {check.message}")
    return findings


# Execution aliases are stable references in the roadmap and taskboard notes.
ALIASES = {
    "cog-p0": "cog-p0-02",
    "cog-6": "cog-p3-01",
    "cog-7": "cog-p3-02",
    "cog-m1": "cog-p5-01",
}
MARKERS = {"in_progress": "~", "todo": " ", "blocked": "!"}
RELEASE_DEPS = {
    "cog-5",
    "cog-6",
    "cog-7",
    "cog-8",
    "cog-9",
    "cog-p0",
    "cog-p1-03",
    "cog-p2-03",
    "cog-p3-04",
    "cog-p4-01",
}


def _todo_findings(statuses: dict[str, str], graph: dict[str, set[str]]) -> list[str]:
    """Only checklist headings count. Mentions in prose or dependencies do not."""
    findings: list[str] = []
    seen: set[str] = set()
    todo = _read(TODO_PATH)
    if not todo.strip():
        return ["TODO.md: missing or empty execution backlog"]
    blocks = re.split(r"(?m)(?=^- \[.\] )", todo)
    for block in blocks[1:]:
        heading = re.match(r"^- \[(.)\] \*\*(cog-[\w-]+)(?: / (cog-[\w-]+))? — ", block)
        if not heading:
            findings.append(f"TODO.md: invalid task heading {block.splitlines()[0]!r}")
            continue
        marker, task_id, alias = heading.groups()
        if task_id in seen:
            findings.append(f"TODO.md: duplicate task {task_id}")
        seen.add(task_id)
        if task_id not in statuses:
            findings.append(f"TODO.md: unknown task {task_id}")
            continue
        if alias != ALIASES.get(task_id):
            findings.append(
                f"TODO.md: {task_id} expected alias {ALIASES.get(task_id)!r}"
            )
        status = statuses[task_id]
        if status == "done":
            findings.append(
                f"TODO.md: remove completed task {task_id} from the active backlog"
            )
        elif marker != MARKERS.get(status):
            findings.append(
                f"TODO.md: {task_id} marker [{marker}] disagrees with {status}"
            )
        deps = re.findall(r"(?m)^  - Depends on: (.+?)\.$", block)
        if len(deps) != 1:
            findings.append(f"TODO.md: {task_id} needs one dependency declaration")
            continue
        listed = (
            [] if deps[0] == "none" else [dep.strip() for dep in deps[0].split(",")]
        )
        if sorted(listed) != sorted(graph[task_id]):
            findings.append(
                f"TODO.md: {task_id} dependencies disagree with tasks.yaml, expected {sorted(graph[task_id])}"
            )
    for task_id, status in statuses.items():
        if status != "done" and task_id not in seen:
            findings.append(f"TODO.md: missing active task {task_id}")
    return findings


def _coordination_findings() -> list[str]:
    try:
        board = yaml.safe_load(_read(TASKS_PATH))
    except yaml.YAMLError as exc:
        return [f"tasks.yaml: invalid YAML: {exc}"]
    if not isinstance(board, dict) or not isinstance(board.get("tasks"), list):
        return ["tasks.yaml: expected a tasks list"]

    findings: list[str] = []
    statuses: dict[str, str] = {}
    graph: dict[str, set[str]] = {}
    for task in board["tasks"]:
        task_id = task.get("id") if isinstance(task, dict) else None
        if not isinstance(task_id, str) or not task_id:
            findings.append("tasks.yaml: missing task id")
            continue
        if task_id in graph:
            findings.append(f"tasks.yaml: duplicate task {task_id}")
            continue
        status, progress, deps = (
            task.get("status"),
            task.get("progress"),
            task.get("deps"),
        )
        if not isinstance(status, str) or status not in (*MARKERS, "done"):
            findings.append(f"tasks.yaml: {task_id} invalid status {status!r}")
            status = "invalid"
        if (
            type(progress) is not int
            or not 0 <= progress <= 100
            or (progress == 100) != (status == "done")
        ):
            findings.append(
                f"tasks.yaml: {task_id} invalid progress {progress!r} for {status}"
            )
        if (
            not isinstance(deps, list)
            or not all(isinstance(dep, str) for dep in deps)
            or len(set(deps)) != len(deps)
        ):
            findings.append(
                f"tasks.yaml: {task_id} needs a list of unique dependency ids"
            )
            deps = []
        statuses[task_id] = status
        graph[task_id] = set(deps)
        if task_id == "cog-m1" and task.get("milestone") is not True:
            findings.append("tasks.yaml: cog-m1 must be a release milestone")

    for task_id, deps in graph.items():
        for missing in sorted(deps - graph.keys()):
            findings.append(f"tasks.yaml: {task_id} unknown dependency {missing}")
    try:
        TopologicalSorter(graph).prepare()
    except CycleError as exc:
        findings.append("tasks.yaml: dependency cycle " + " -> ".join(exc.args[1]))

    if "cog-m1" not in graph:
        findings.append("tasks.yaml: missing release milestone cog-m1")
    else:
        for missing in sorted(RELEASE_DEPS - graph["cog-m1"]):
            findings.append(
                f"tasks.yaml: release milestone dependency missing {missing}"
            )
        if statuses["cog-m1"] == "done":
            for dep in sorted(graph["cog-m1"]):
                if statuses.get(dep) != "done":
                    findings.append(
                        f"tasks.yaml: completed release has unresolved dependency {dep}"
                    )
    return [*findings, *_todo_findings(statuses, graph)]


def audit() -> list[str]:
    """Return roadmap-truth findings; an empty list means the audit is clean."""

    return [*_pattern_findings(), *_coordination_findings()]


def main() -> int:
    findings = audit()
    print(f"audit_roadmap_truth: {len(findings)} finding(s)")
    for finding in findings:
        print(f"  FAIL {finding}")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
