"""Ensure all-extras metrics and the installed GNN gate share provenance."""

import ast
import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_gnn_pin_matches_estate_schema_and_declares_existing_specifications() -> None:
    pin = json.loads((ROOT / ".github/gnn-pin.json").read_text(encoding="utf-8"))
    assert pin["schema"] == "gnn-importer-pin/v1"
    assert (
        pin["repository"]
        == "ActiveInferenceInstitute/Generalized_Notation_Notation"
    )
    assert pin["tag"] == "v6.0.0"
    assert re.fullmatch(r"[0-9a-f]{40}", pin["revision"])
    assert pin["version"] == pin["tag"].removeprefix("v")
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", pin["recorded"])
    assert "commit" not in pin
    assert pin["spec_directory"] == "cogant/examples/zoo"
    declared = pin["spec_files"]
    assert declared == sorted(declared)
    for relative in declared:
        assert relative.startswith(f"{pin['spec_directory']}/")
        assert (ROOT / relative).is_file()
    expected = sorted(
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / pin["spec_directory"]).rglob("*.gnn.md")
    )
    assert declared == expected


def test_workflows_prepare_the_same_reviewed_gnn_inputs() -> None:
    prepare = "bash ../.github/prepare-gnn-inputs.sh"
    for workflow, job, command in (
        ("ci", "gnn-conformance", "run_gate.py --prepare gnn"),
        ("metrics", "metrics", "regenerate_metrics.py"),
    ):
        spec = yaml.safe_load((ROOT / f".github/workflows/{workflow}.yml").read_text())
        defaults = spec["jobs"][job].get("defaults", spec.get("defaults", {}))
        assert defaults["run"]["working-directory"] == "cogant"
        commands = [step.get("run", "") for step in spec["jobs"][job]["steps"]]
        assert commands.count(prepare) == 1
        assert commands.index(prepare) < next(
            index for index, line in enumerate(commands) if command in line
        )


def test_workflow_hashes_match_installed_origin_guard() -> None:
    helper = (ROOT / ".github/prepare-gnn-inputs.sh").read_text()
    path = ROOT / "cogant/py/cogant/gnn/upstream_bridge/qualification.py"
    constants = {
        node.targets[0].id: ast.literal_eval(node.value)
        for node in ast.parse(path.read_text()).body
        if isinstance(node, ast.Assign)
        and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id in {"BOOTSTRAP_SHA256", "MANIFEST_SHA256"}
    }
    for name, filename in (
        ("BOOTSTRAP", "gnn_bootstrap.py"),
        ("MANIFEST", "v6.0.0-source-manifest.json"),
    ):
        assert f"{constants[name + '_SHA256']}  {filename}" in helper.splitlines()
        assert f"COGANT_GNN_{name}=%s/{filename}" in helper


def test_workflows_select_the_requested_locked_python() -> None:
    directory = ROOT / ".github/workflows"
    setup = "ActiveInferenceInstitute/.github/.github/actions/setup-python-uv@"
    pins = set()
    for path in [*directory.glob("*.yml"), ROOT / "cogant/.github/workflows/docs.yml"]:
        workflow = yaml.safe_load(path.read_text())
        for name, job in workflow["jobs"].items():
            # rust-build installs Rust rather than the Python toolchain; changes
            # is the git-only pull-request path filter.
            if name in {"rust-build", "changes"}:
                continue
            actions = [s for s in job["steps"] if s.get("uses", "").startswith(setup)]
            assert len(actions) == 1, (path, name)
            action = actions[0]
            pins.add(action["uses"])
            env = workflow["env"] | job.get("env", {})
            assert env["UV_LOCKED"] == "1"
            assert action["with"]["python-version"] == env["UV_PYTHON"]
            assert action["with"]["working-directory"] == ("cogant" if path.parent == directory else ".")
            if name == "deploy":
                assert action["with"]["enable-cache"] == "false"
    assert len(pins) == 1
    assert len(pins.pop().removeprefix(setup)) == 40


def test_benchmark_upload_uses_workspace_relative_path_and_checks_pipeline_failure() -> None:
    workflow = yaml.safe_load((ROOT / ".github/workflows/perf-smoke.yml").read_text())
    job = workflow["jobs"]["perf"]
    run = next(step for step in job["steps"] if "tee " in step.get("run", ""))
    # Explicit bash enables pipefail on Actions, so tee cannot hide a failed benchmark.
    assert run["shell"] == "bash"
    output = Path(job["defaults"]["run"]["working-directory"]) / run["run"].split("tee ")[1]
    upload = next(step for step in job["steps"] if step.get("uses", "").startswith("actions/upload-artifact@"))
    assert upload["with"]["path"] == str(output)
    assert upload["with"]["if-no-files-found"] == "error"
