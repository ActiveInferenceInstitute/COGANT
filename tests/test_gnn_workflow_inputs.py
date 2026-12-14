"""Ensure all-extras metrics and the installed GNN gate share provenance."""

import ast
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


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
