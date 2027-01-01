"""Workflow triggers and lane gating for the repository's hosted CI files."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"


def _workflow(name: str) -> dict:
    spec = yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))
    assert isinstance(spec, dict)
    return spec


def _on(spec: dict) -> dict:
    value = spec.get("on", spec.get(True))
    assert isinstance(value, dict)
    return value


def test_ci_push_is_main_only_and_pull_requests_can_opt_into_the_full_lane() -> None:
    on = _on(_workflow("ci.yml"))
    assert on["push"] == {"branches": ["main"]}
    assert on["pull_request"]["branches"] == ["main"]
    assert set(on["pull_request"]["types"]) == {
        "opened",
        "synchronize",
        "reopened",
        "labeled",
    }
    assert [entry["cron"] for entry in on["schedule"]] == ["17 5 * * 1"]
    assert "workflow_dispatch" in on


def test_ordinary_pull_requests_skip_the_heavy_ci_jobs() -> None:
    jobs = _workflow("ci.yml")["jobs"]
    for name in ("test", "rust-build", "clean-wheel", "pre-commit"):
        condition = jobs[name]["if"]
        assert "github.event_name == 'push'" in condition
        assert "github.event_name == 'schedule'" in condition
        assert "github.event_name == 'workflow_dispatch'" in condition
        assert (
            "contains(github.event.pull_request.labels.*.name, 'ci:full')" in condition
        )
    for name in ("static", "typecheck"):
        assert "if" not in jobs[name]


def test_gnn_conformance_is_path_filtered_on_pull_requests() -> None:
    jobs = _workflow("ci.yml")["jobs"]
    changes = jobs["changes"]
    assert changes["outputs"]["gnn"] == "${{ steps.filter.outputs.gnn }}"
    filter_step = next(step for step in changes["steps"] if step.get("id") == "filter")
    assert filter_step["env"]["EVENT_NAME"] == "${{ github.event_name }}"
    assert filter_step["env"]["BASE_SHA"] == "${{ github.event.pull_request.base.sha }}"
    assert filter_step["env"]["HEAD_SHA"] == "${{ github.sha }}"
    assert 'git diff --name-only "$BASE_SHA...$HEAD_SHA"' in filter_step["run"]
    for pattern in (
        r"\.github/(GNN\.md|gnn-pin\.json|prepare-gnn-inputs\.sh|workflows/ci\.yml)",
        r"run_gate\.py",
        r"tests/test_gnn_upstream_audit_surface\.py",
        r"cogant/(py|tests|scripts|examples/zoo)/",
        r"cogant/(pyproject\.toml|uv\.lock)",
        r"tools/",
    ):
        assert pattern in filter_step["run"]
    conformance = jobs["gnn-conformance"]
    assert conformance["needs"] == "changes"
    assert conformance["if"] == "needs.changes.outputs.gnn == 'true'"


def test_metrics_workflow_leaves_pull_requests_to_metrics_fresh() -> None:
    on = _on(_workflow("metrics.yml"))
    assert "pull_request" not in on
    assert on["push"] == {"branches": ["main"]}
    assert [entry["cron"] for entry in on["schedule"]] == ["43 5 * * 1"]
    assert "workflow_dispatch" in on
    assert _on(_workflow("metrics-fresh.yml")) == {"pull_request": None}


def test_perf_smoke_stays_scheduled_and_manual() -> None:
    on = _on(_workflow("perf-smoke.yml"))
    assert [entry["cron"] for entry in on["schedule"]] == ["0 6 * * 1"]
    assert set(on) == {"schedule", "workflow_dispatch"}


def test_docs_deploy_keeps_its_serialized_triggers() -> None:
    on = _on(_workflow("docs.yml"))
    assert set(on) == {"push", "workflow_run", "workflow_dispatch"}
