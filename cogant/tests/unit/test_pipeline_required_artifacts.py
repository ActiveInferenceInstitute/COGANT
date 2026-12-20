"""Failed/missing producers cannot masquerade as publishable artifacts."""

import hashlib
from pathlib import Path

import pytest

from cogant.api.bundle import Bundle, StageOutcome
from cogant.api.pipeline import PipelineConfig, PipelineRunner


def test_missing_ingest_captures_failure_and_refuses_export(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "work.py").write_text("def work():\n    return 1\n", encoding="utf-8")
    out = tmp_path / "out"
    result = PipelineRunner().run(
        str(repo), PipelineConfig(stages=["static", "export"], output_dir=str(out))
    )
    assert result.pipeline_status is StageOutcome.FAILED
    assert result.stage_outcomes == {"static": StageOutcome.FAILED, "export": StageOutcome.FAILED}
    assert any("ingest stage must run before static" in error for error in result.errors)
    assert not out.exists()
    assert result.metadata["artifact_manifest"]["pipeline_status"] == "failed"


def test_supplied_dynamic_data_requires_a_graph(tmp_path: Path):
    (tmp_path / "trace.json").write_text('{"traceEvents": []}', encoding="utf-8")
    result = PipelineRunner().run(
        str(tmp_path),
        PipelineConfig(stages=["dynamic"], trace_path=str(tmp_path / "trace.json")),
    )
    assert result.stage_outcomes["dynamic"] is StageOutcome.FAILED
    assert any("_program_graph" in error for error in result.errors)


def test_valid_partial_plan_exports_its_actual_graph_without_other_models(tmp_path: Path):
    (tmp_path / "work.py").write_text("def work():\n    return 1\n", encoding="utf-8")
    out = tmp_path / "out"
    result = PipelineRunner().run(
        str(tmp_path),
        PipelineConfig(
            stages=["ingest", "graph", "export"],
            output_dir=str(out),
            render_visualizations=False,
        ),
    )
    assert result.errors == []
    assert result.pipeline_status is StageOutcome.SUCCESS
    assert (out / "program_graph.json").is_file()
    assert not (out / "gnn_package").exists()


def test_explicit_upstream_validation_cannot_skip_missing_package(tmp_path: Path):
    (tmp_path / "work.py").write_text("def work():\n    return 1\n", encoding="utf-8")
    result = PipelineRunner().run(
        str(tmp_path),
        PipelineConfig(stages=["ingest", "graph", "validate"], upstream_gnn_validation=True),
    )
    assert result.stage_outcomes["validate"] is StageOutcome.FAILED
    assert any("_gnn_package_dir" in error for error in result.errors)


def test_bundle_errors_dominate_even_successful_or_missing_outcomes():
    result = Bundle(target="local", errors=["producer failed"])
    assert result.pipeline_status is StageOutcome.FAILED
    result.stage_outcomes["ingest"] = StageOutcome.SUCCESS
    assert result.pipeline_status is StageOutcome.FAILED


def test_validation_refuses_partial_parse_even_with_a_graph(tmp_path: Path):
    (tmp_path / "broken.py").write_text("def broken(:\n", encoding="utf-8")
    result = PipelineRunner().run(
        str(tmp_path), PipelineConfig(stages=["ingest", "static", "graph", "validate"])
    )
    assert result.stage_outcomes["static"] is StageOutcome.PARTIAL
    assert result.stage_outcomes["graph"] is StageOutcome.SUCCESS
    assert result.stage_outcomes["validate"] is StageOutcome.FAILED
    assert result.validation_report()["passed"] is False
    assert result.validation_report()["checks"] == {"pipeline": "partial"}


@pytest.mark.parametrize(
    ("verdict", "expected"),
    [
        ({"passed": False}, StageOutcome.FAILED),
        ({"passed": "yes"}, StageOutcome.FAILED),
        ({}, StageOutcome.FAILED),
        ({"passed": True, "available": False}, StageOutcome.UNAVAILABLE),
        ({"passed": True, "errors": ["parser error"]}, StageOutcome.PARTIAL),
        ({"passed": True, "skipped": True}, StageOutcome.SKIPPED),
    ],
)
def test_success_label_cannot_replace_validation_evidence(tmp_path: Path, verdict, expected):
    runner = PipelineRunner()
    runner.stage_handlers["validate"] = lambda bundle, config: {"status": "success", **verdict}
    result = runner.run(str(tmp_path), PipelineConfig(stages=["validate"]))
    assert result.stage_outcomes["validate"] is expected
    assert result.metadata["artifact_manifest"]["pipeline_status"] == expected.value


def test_failed_export_does_not_organize_previous_outputs(tmp_path: Path):
    out = tmp_path / "out"
    out.mkdir()
    previous = out / "program_graph.json"
    previous.write_text("previous", encoding="utf-8")
    result = PipelineRunner().run(
        str(tmp_path), PipelineConfig(stages=["export"], output_dir=str(out), layout_output=True)
    )
    assert result.stage_outcomes["export"] is StageOutcome.FAILED
    assert previous.read_text(encoding="utf-8") == "previous"
    assert not (out / "data").exists()


@pytest.mark.parametrize("layout", [True, False])
def test_manifest_binds_exported_bytes_at_final_paths(tmp_path: Path, layout: bool):
    (tmp_path / "work.py").write_text("x = 1\n", encoding="utf-8")
    out = tmp_path / "out"
    result = PipelineRunner().run(
        str(tmp_path),
        PipelineConfig(
            stages=["ingest", "graph", "export"],
            output_dir=str(out),
            render_visualizations=False,
            layout_output=layout,
        ),
    )
    exported = (out / "data" if layout else out) / "program_graph.json"
    assert result.errors == []
    assert result.stage_results["export"]["artifacts"] == [str(exported)]
    assert result.artifacts["export_paths"] == [str(exported)]
    digests = result.metadata["artifact_manifest"]["export_digests"]
    assert digests == {
        str(exported): {
            "kind": "file",
            "sha256": hashlib.sha256(exported.read_bytes()).hexdigest(),
            "size_bytes": exported.stat().st_size,
        }
    }
    exported.write_text("changed", encoding="utf-8")
    assert result.artifact_manifest()["export_digests"] != digests
    exported.unlink()
    refreshed = result.artifact_manifest()
    assert refreshed["pipeline_status"] == "failed"
    assert refreshed["stage_outcomes"]["export"] == "failed"
    assert refreshed["export_digests"][str(exported)] == {"error": "FileNotFoundError"}
    assert result.metadata["artifact_manifest"]["pipeline_status"] == "success"


def test_export_directory_hash_frames_members_and_rejects_symlinks(tmp_path: Path):
    package = tmp_path / "package"
    package.mkdir()
    member = package / "a"
    member.write_bytes(b"x\x00b\x00y")
    bundle = Bundle(
        target="local",
        artifacts={"export_paths": [str(package)], "_gnn_package_dir": str(package)},
        stage_outcomes={"export": StageOutcome.SUCCESS},
    )
    original = bundle.artifact_manifest()["export_digests"][str(package)]
    member.write_bytes(b"x\x00")
    (package / "b").write_bytes(b"y")
    changed = bundle.artifact_manifest()["export_digests"][str(package)]
    assert changed["sha256"] != original["sha256"]
    assert changed["size_bytes"] == 3
    (package / "link").symlink_to(member)
    rejected = bundle.artifact_manifest()
    assert rejected["pipeline_status"] == "failed"
    assert rejected["export_digests"][str(package)] == {"error": "ValueError"}


@pytest.mark.parametrize("paths", [[], None, "bad-path", [""], [None]])
def test_malformed_export_paths_never_count_as_evidence(paths):
    bundle = Bundle(
        target="local",
        artifacts={"export_paths": paths},
        stage_outcomes={"export": StageOutcome.SUCCESS},
    )
    manifest = bundle.artifact_manifest()
    assert manifest["pipeline_status"] == "failed"
    assert manifest["stage_outcomes"]["export"] == "failed"
    assert manifest["export_digests"] == {}


def test_manifest_propagates_missing_paths_and_preserves_plain_strings(tmp_path: Path):
    runner = PipelineRunner()

    def produce(bundle, config):
        bundle.artifacts.update(description=str(tmp_path), report=tmp_path / "missing.json")
        return {"status": "success"}

    runner.stage_handlers["dynamic"] = produce
    result = runner.run(str(tmp_path), PipelineConfig(stages=["dynamic"]))
    manifest = result.metadata["artifact_manifest"]
    assert result.pipeline_status is StageOutcome.FAILED
    assert manifest["errors"] == result.errors
    assert "report" in result.errors[0]
    assert manifest["artifact_digests"][0]["value"] == str(tmp_path)
