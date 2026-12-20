from __future__ import annotations

import importlib.util
import json
import shlex
import sys
from pathlib import Path

import pytest


def _module():
    path = Path(__file__).resolve().parents[1] / "tools" / "regenerate_metrics.py"
    spec = importlib.util.spec_from_file_location("metrics_probe_tests", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    "probe",
    [
        "get_test_count_total",
        "get_test_results_and_coverage",
        "get_mypy_errors",
        "get_ruff_violations",
    ],
)
def test_missing_tool_aborts_probe(
    probe: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    module = _module()
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(module.MetricsProbeError, match="Probe exited 127"):
        getattr(module, probe)()


def test_nonzero_command_keeps_stderr() -> None:
    module = _module()
    with pytest.raises(module.MetricsProbeError, match="measurement failed"):
        module._run(
            f"'{sys.executable}' -c \"import sys; sys.stderr.write('measurement failed'); sys.exit(3)\""
        )


def test_timeout_aborts_probe() -> None:
    module = _module()
    with pytest.raises(module.MetricsProbeError, match="timed out"):
        module._run(f"exec '{sys.executable}' -c 'import time; time.sleep(10)'", timeout=0.05)


@pytest.mark.parametrize(
    "probe",
    [
        "get_test_count_total",
        "get_test_results_and_coverage",
        "get_mypy_errors",
        "get_ruff_violations",
    ],
)
def test_success_without_a_measurement_is_rejected(
    probe: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    module = _module()
    executable = tmp_path / "uv"
    executable.write_text("#!/bin/sh\nprintf 'not a measurement\\n'\n")
    executable.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(module.MetricsProbeError, match="Could not parse"):
        getattr(module, probe)()


def test_failed_regeneration_preserves_metrics(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _module()
    path = module.EVAL_DIR / "METRICS.yaml"
    before = path.read_bytes()
    monkeypatch.setenv("PATH", "")
    with pytest.raises(module.MetricsProbeError):
        module.main()
    assert path.read_bytes() == before


def test_receipt_count_must_match_the_same_run_summary(tmp_path: Path) -> None:
    module = _module()
    receipt = tmp_path / "tests.xml"
    receipt.write_text(
        '<testsuites><testsuite><testcase name="a"/><testcase name="b"><skipped/></testcase></testsuite></testsuites>'
    )
    assert module._test_total_from_report(receipt, {"passing": 1, "skipped": 1}) == 2
    with pytest.raises(module.MetricsProbeError, match="disagrees"):
        module._test_total_from_report(receipt, {"passing": 1})


@pytest.mark.parametrize("contents", ["broken XML", "<testsuites/>"])
def test_invalid_receipt_is_rejected(tmp_path: Path, contents: str) -> None:
    module = _module()
    receipt = tmp_path / "tests.xml"
    receipt.write_text(contents)
    with pytest.raises(module.MetricsProbeError):
        module._test_total_from_report(receipt, {"passing": 1})


@pytest.mark.parametrize(
    ("coverage", "junit", "message"),
    [
        (None, "<testcase/>", "Invalid coverage report"),
        ("broken JSON", "<testcase/>", "Invalid coverage report"),
        ('{"totals":{"percent_covered":true},"files":{"a":{}}}', "<testcase/>", "Invalid coverage"),
        ('{"totals":{"percent_covered":95},"files":{}}', "<testcase/>", "Invalid coverage"),
        ("valid", "<broken", "Invalid pytest receipt"),
        ("valid", "<testcase><failure/></testcase>", "failed tests"),
        ("valid", "<testcase><skipped/></testcase>", "skipped count"),
        ("valid", "<testcase/><testcase/>", "JUnit total"),
    ],
)
def test_invalid_fresh_reports_leave_tracked_coverage_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, coverage: str | None, junit: str, message: str
) -> None:
    module = _module()
    module.COGANT_DIR = tmp_path
    monkeypatch.setattr(module.tempfile, "tempdir", str(tmp_path))
    tracked = tmp_path / "coverage.json"
    prior = b'{"totals":{"percent_covered":95},"files":{"py/cogant/a.py":{}}}'
    tracked.write_bytes(prior)

    def successful_process(cmd: str, **kwargs) -> tuple[int, str]:
        args = shlex.split(cmd)
        xml = Path(next(arg.split("=", 1)[1] for arg in args if arg.startswith("--junitxml=")))
        report = Path(next(arg.split("json:", 1)[1] for arg in args if arg.startswith("--cov-report=")))
        assert report.parent == xml.parent != tracked.parent
        assert not report.exists()
        xml.write_text(f"<testsuites><testsuite>{junit}</testsuite></testsuites>")
        if coverage is not None:
            report.write_text(prior.decode() if coverage == "valid" else coverage)
        return 0, "1 passed in 0.42s"

    monkeypatch.setattr(module, "_run", successful_process)
    with pytest.raises(module.MetricsProbeError, match=message):
        module.get_test_results_and_coverage()
    assert tracked.read_bytes() == prior


def test_fresh_pytest_reports_publish_complete_coverage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exercise real pytest and pytest-cov without resolving another environment."""
    module = _module()
    package = tmp_path / "sample package"
    module.COGANT_DIR = package
    source = package / "py/cogant"
    source.mkdir(parents=True)
    (source / "sample.py").write_text("answer = 42\n")
    tests = package / "tests"
    tests.mkdir()
    (tests / "test_sample.py").write_text(
        "import runpy\n"
        "def test_answer():\n"
        "    assert runpy.run_path('py/cogant/sample.py')['answer'] == 42\n"
        "def test_second():\n"
        "    assert True\n"
    )
    (package / "pytest.ini").write_text("[pytest]\naddopts = -k never_selected -m absent\n")
    receipts = tmp_path / "suite's reports & receipts"
    receipts.mkdir()
    monkeypatch.setattr(module.tempfile, "tempdir", str(receipts))
    uv = tmp_path / "uv"
    uv.write_text(
        "#!/bin/sh\n"
        'test "$1" = run && test "$2" = pytest || exit 2\n'
        "shift 2\n"
        f'exec {shlex.quote(sys.executable)} -m pytest -p pytest_cov.plugin "$@"\n'
    )
    uv.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.setenv("PYTEST_ADDOPTS", "--no-cov -k test_second --ignore=tests/test_sample.py")
    monkeypatch.setenv("COVERAGE_FILE", str(package / ".coverage"))
    tracked = package / "coverage.json"
    tracked.write_bytes(b"stale report")
    counts, percentage, _, total = module.get_test_results_and_coverage()
    assert counts["passing"] == total == 2
    assert percentage == 100
    [receipt] = receipts.glob("cogant-metrics-*")
    assert (receipt / "tests.xml").is_file()
    raw = (receipt / "coverage.json").read_bytes()
    assert "py/cogant/sample.py" in json.loads(raw)["files"]
    assert tracked.read_bytes() == raw.rstrip(b"\r\n") + b"\n"


def test_failed_coverage_replace_preserves_previous_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = _module()
    tracked = tmp_path / "coverage.json"
    tracked.write_bytes(b"prior")

    def refuse(source: Path, destination: Path) -> None:
        assert source.parent == destination.parent == tmp_path
        assert source.read_bytes() == b"fresh\n"
        assert destination.read_bytes() == b"prior"
        raise OSError("replace failed")

    monkeypatch.setattr(module.os, "replace", refuse)
    with pytest.raises(module.MetricsProbeError, match="replace failed"):
        module._publish_coverage(tracked, b"fresh\n\n")
    assert list(tmp_path.iterdir()) == [tracked]
    assert tracked.read_bytes() == b"prior"


def _ledger_path(tmp_path: Path, module) -> Path:
    module.EVAL_DIR = tmp_path / "evaluation"
    path = module.EVAL_DIR / "dataset" / "roundtrip_results.jsonl"
    path.parent.mkdir(parents=True)
    return path


@pytest.mark.parametrize("contents", [None, "", " \n\n", "[1]\n", "{broken\n"])
def test_invalid_ledger_aborts_before_metrics_probes(
    tmp_path: Path, contents: str | None
) -> None:
    module = _module()
    path = _ledger_path(tmp_path, module)
    if contents is not None:
        path.write_text(contents)
    metrics = module.EVAL_DIR / "METRICS.yaml"
    metrics.write_text("retained: true\n")
    module.get_cogant_version = lambda: pytest.fail("unexpected probe")
    with pytest.raises(module.MetricsProbeError, match="roundtrip_results.jsonl"):
        module.main()
    assert metrics.read_text() == "retained: true\n"


@pytest.mark.parametrize(
    "change",
    [
        {},
        {"roundtrip_status": "NON_NATIVE", "group": False},
        {"roundtrip_status": "NON_NATIVE", "repo": 42},
        {"roundtrip_status": "NON_NATIVE", "group": " "},
        {"roundtrip_status": "NON_NATIVE", "repo": " padded "},
        {"roundtrip_status": "UNKNOWN"},
        {"roundtrip_status": None},
        {"roundtrip_status": []},
        {"roundtrip_status": "ROLE_PRESERVED"},
        {"role_preservation_score": True},
        {"role_preservation_score": "0.5"},
        {"role_preservation_score": float("nan")},
        {"role_preservation_score": 1.01},
        {"roundtrip_status": "NON_NATIVE", "orig_n_hidden": 1.2},
        {"roundtrip_status": "NON_NATIVE", "synth_n_obs": -1},
        {
            "roundtrip_status": "STRUCTURALLY_ISOMORPHIC",
            "role_preservation_score": 1,
            "structurally_isomorphic": False,
        },
        {"group": "control_positive", "roundtrip_status": "DRIFT", "role_preservation_score": 0},
    ],
)
def test_invalid_ledger_row_is_reported_with_line_number(tmp_path: Path, change: dict) -> None:
    module = _module()
    path = _ledger_path(tmp_path, module)
    path.write_text("\n" + json.dumps({"group": "zoo", "repo": "example", **change}))
    with pytest.raises(module.MetricsProbeError, match="line 2"):
        module.parse_roundtrip_results()


def test_roundtrip_identity_is_the_group_and_repo(tmp_path: Path) -> None:
    module = _module()
    path = _ledger_path(tmp_path, module)
    rows = [
        {"group": "zoo", "repo": "demo", "tier": "ISOMORPHIC", "epsilon": 1},
        {"group": "rw", "repo": "demo", "roundtrip_status": "FAILED"},
        {"group": "zoo", "repo": "legacy", "tier": "ISOMORPHIC", "role_preservation_score": 1},
        {"group": "zoo", "repo": "drift", "roundtrip_status": "DRIFT", "role_preservation_score": 0},
        {
            "group": "zoo", "repo": "strict", "roundtrip_status": "STRUCTURALLY_ISOMORPHIC",
            "role_preservation_score": 1, "orig_n_hidden": 1, "synth_n_hidden": 2,
        },
    ]
    path.write_text("\n".join(map(json.dumps, rows)))
    summary = module.parse_roundtrip_results()
    assert summary["total_targets"] == 5
    assert summary["role_preserved_count"] == 2
    assert summary["strict_isomorphism_count"] == 1
    assert summary["drift_count"] == summary["failed_count"] == summary["non_native_count"] == 1
    assert summary["mean_role_preservation_score"] == 0.6667
    assert summary["per_target"][0]["role_preservation_score"] is None
    assert summary["per_target"][-1]["scaffolding_fraction"] == 0.5
    rows[1]["group"] = "zoo"
    path.write_text("\n".join(map(json.dumps, rows)))
    with pytest.raises(module.MetricsProbeError, match="duplicate target zoo/demo"):
        module.parse_roundtrip_results()


def test_stage_probe_uses_live_checkout_or_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module = _module()
    stages = module.get_default_runner_stages()
    from cogant.api.pipeline import PipelineConfig

    assert stages == list(PipelineConfig().stages)
    monkeypatch.setattr(module, "COGANT_DIR", tmp_path)
    with pytest.raises(module.MetricsProbeError, match="Missing pipeline module"):
        module.get_default_runner_stages()
    other = tmp_path / "py/cogant/api/pipeline.py"
    other.parent.mkdir(parents=True)
    other.touch()
    monkeypatch.setattr(sys, "path", sys.path.copy())
    with pytest.raises(module.MetricsProbeError, match="outside the checkout"):
        module.get_default_runner_stages()
