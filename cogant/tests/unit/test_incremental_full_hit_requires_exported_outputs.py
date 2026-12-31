"""A no-change incremental run may only short-circuit when its outputs exist.

``output_dir`` is deliberately excluded from the incremental cache key, and
a full cache hit returns the cached bundle without running any stage. That
is only sound when the cached export already wrote its artifacts into the
requested output directory and the cached run did not record stage
exceptions. Otherwise ``--incremental HEAD -o newdir`` produced no
artifacts, deleted outputs were never regenerated, and a transient failure
(for example an unwritable output path) was replayed from the cache on
every later run instead of being retried.

Every test drives the real ``PipelineRunner`` against a real on-disk git
repository; cache state is isolated under ``tmp_path``.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from cogant.api.bundle import StageOutcome
from cogant.api.pipeline import PipelineConfig, PipelineRunner

pytestmark = pytest.mark.unit


def _git(repo: Path, *args: str) -> None:
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(
        {
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_AUTHOR_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "Test",
            "GIT_COMMITTER_EMAIL": "test@example.com",
        }
    )
    subprocess.run(
        ["git", "-c", f"core.hooksPath={os.devnull}", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        env=env,
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "agent.py").write_text(
        "class Agent:\n"
        "    def __init__(self):\n"
        "        self.belief = 0\n"
        "\n"
        "    def step(self, observation):\n"
        "        self.belief = observation\n"
        "        return self.belief\n"
    )
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    return root


def _config(tmp_path: Path, output_dir: Path) -> PipelineConfig:
    return PipelineConfig(
        incremental_since="HEAD",
        cache_dir=str(tmp_path / "cache"),
        output_dir=str(output_dir),
        skip_stages=["dynamic", "validate"],
        render_visualizations=False,
    )


def test_old_pipeline_contract_misses_then_current_contract_hits(
    repo: Path, tmp_path: Path
) -> None:
    class PreviousPipeline(PipelineRunner):
        @staticmethod
        def _digest_payload(payload: Any) -> str:
            # Reproduce the legacy key with the same files and export paths.
            if isinstance(payload, dict) and "pipeline_contract_revision" in payload:
                payload = payload.copy()
                del payload["pipeline_contract_revision"]
            return PipelineRunner._digest_payload(payload)

    config = _config(tmp_path, tmp_path / "out")
    legacy = PreviousPipeline().run(str(repo), config)
    assert legacy.stage_outcomes["export"] is StageOutcome.SUCCESS
    refreshed = PipelineRunner().run(str(repo), config)
    assert refreshed.metadata["incremental_stats"]["cache_hit"] is False
    assert refreshed.stage_outcomes["export"] is StageOutcome.SUCCESS
    warm = PipelineRunner().run(str(repo), config)
    assert warm.metadata["incremental_stats"]["cache_hit"] is True


def test_no_change_run_into_new_output_dir_exports_artifacts(repo: Path, tmp_path: Path) -> None:
    runner = PipelineRunner()
    runner.run(str(repo), _config(tmp_path, tmp_path / "out1"))

    second = runner.run(str(repo), _config(tmp_path, tmp_path / "out2"))

    assert (tmp_path / "out2" / "program_graph.json").is_file()
    assert (tmp_path / "out2" / "gnn_package").is_dir()
    assert second.stage_outcomes["export"] is StageOutcome.SUCCESS
    assert second.stage_results["export"]["output_dir"] == str(tmp_path / "out2")


def test_no_change_run_regenerates_deleted_outputs(repo: Path, tmp_path: Path) -> None:
    runner = PipelineRunner()
    out = tmp_path / "out"
    runner.run(str(repo), _config(tmp_path, out))
    shutil.rmtree(out)

    runner.run(str(repo), _config(tmp_path, out))

    assert (out / "program_graph.json").is_file()


def test_no_change_run_retries_a_cached_stage_failure(repo: Path, tmp_path: Path) -> None:
    runner = PipelineRunner()
    blocker = tmp_path / "blocker"
    blocker.write_text("a file where the output directory should be\n")
    first = runner.run(str(repo), _config(tmp_path, blocker))
    assert first.stage_outcomes["export"] is StageOutcome.FAILED

    out = tmp_path / "out"
    second = runner.run(str(repo), _config(tmp_path, out))

    assert second.errors == []
    assert second.stage_outcomes["export"] is StageOutcome.SUCCESS
    assert (out / "program_graph.json").is_file()


def test_no_change_run_with_existing_outputs_is_still_a_full_hit(
    repo: Path, tmp_path: Path
) -> None:
    runner = PipelineRunner()
    out = tmp_path / "out"
    runner.run(str(repo), _config(tmp_path, out))

    second = runner.run(str(repo), _config(tmp_path, out))

    stats = second.metadata["incremental_stats"]
    assert stats["cache_hit"] is True
    assert stats["files_reparsed"] == 0
    assert second.stage_outcomes["export"] is StageOutcome.SUCCESS


def test_no_change_run_accepts_outputs_relocated_by_layout_output(
    repo: Path, tmp_path: Path
) -> None:
    runner = PipelineRunner()
    out = tmp_path / "out"
    config = _config(tmp_path, out).model_copy(update={"layout_output": True})
    first = runner.run(str(repo), config)
    graph = out / "data" / "program_graph.json"
    assert graph.is_file()

    second = runner.run(str(repo), config)

    assert second.metadata["incremental_stats"]["cache_hit"] is True
    digests = second.metadata["artifact_manifest"]["export_digests"]
    assert digests == first.metadata["artifact_manifest"]["export_digests"]
    assert str(graph) in digests
    assert str(out / "gnn_package") in digests

    # A same-named file in the run root cannot substitute for the organized file.
    graph.replace(out / graph.name)
    third = runner.run(str(repo), config)
    assert third.metadata["incremental_stats"]["cache_hit"] is False
    assert graph.is_file()


def test_layout_change_in_same_directory_requires_new_export(repo: Path, tmp_path: Path) -> None:
    runner = PipelineRunner()
    out = tmp_path / "out"
    config = _config(tmp_path, out)
    runner.run(str(repo), config)
    assert (out / "program_graph.json").is_file()

    organized = runner.run(str(repo), config.model_copy(update={"layout_output": True}))
    assert organized.metadata["incremental_stats"]["cache_hit"] is False
    assert str(out / "data/program_graph.json") in organized.stage_results["export"]["artifacts"]
    assert (out / "data/program_graph.json").is_file()

    flat = runner.run(str(repo), config)
    assert flat.metadata["incremental_stats"]["cache_hit"] is False
    assert (out / "program_graph.json").is_file()


def test_translate_cache_hit_preserves_reviewable_bundle_and_verified_files(
    repo: Path, tmp_path: Path
) -> None:
    import json

    from typer.testing import CliRunner

    from cogant.cli.main import app

    out = tmp_path / "out"
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"pipeline": {"render_visualizations": False}}))
    args = [
        "translate",
        str(repo),
        "--layout-output",
        "--no-dynamic",
        "--incremental",
        "HEAD",
        "--cache-dir",
        str(tmp_path / "cache"),
        "-o",
        str(out),
        "-c",
        str(config),
    ]
    cli = CliRunner()
    first = cli.invoke(app, args)
    assert first.exit_code == 0, first.output
    saved = out / "data/bundle.json"
    graph = out / "data/program_graph.json"
    original = json.loads(saved.read_text())
    expected = graph.read_bytes()
    unrelated = out / "program_graph.json"
    unrelated.write_text("unrelated")
    second = cli.invoke(app, args)
    assert second.exit_code == 0, second.output
    restored = json.loads(saved.read_text())
    assert restored["metadata"]["incremental_stats"]["cache_hit"]
    assert restored["artifacts"] == original["artifacts"]
    assert restored["artifacts"]["_program_graph"]
    assert graph.read_bytes() == expected
    assert unrelated.read_text() == "unrelated"
    assert cli.invoke(app, ["validate", str(saved)]).exit_code == 0


@pytest.mark.parametrize("flag", ["upstream_gnn_pipeline", "upstream_gnn_validation"])
def test_requested_upstream_checks_are_never_short_circuited(
    repo: Path, tmp_path: Path, flag: str
) -> None:
    from cogant.api.bundle import Bundle

    # Exercise preflight without launching the external pipeline.
    config = _config(tmp_path, tmp_path / "out").model_copy(update={flag: True})
    bundle = Bundle(target=str(repo))
    assert PipelineRunner()._incremental_preflight(str(repo), bundle, config) == "miss"
    assert "fresh execution" in bundle.metadata["incremental_stats"]["reason"]
