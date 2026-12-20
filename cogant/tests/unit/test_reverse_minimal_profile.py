"""Behavior and rejection boundaries for the minimal reverse profile."""

from pathlib import Path
from runpy import run_path

import pytest

from cogant.reverse.parser import ReverseGNNModel, ReverseModelError
from cogant.reverse.planner import plan_package
from cogant.reverse.synthesizer import (
    SEMANTIC_TARGETS_MANIFEST,
    supports_stable_minimal_profile,
    synthesize_stable_minimal_package,
)


@pytest.fixture
def model() -> ReverseGNNModel:
    return ReverseGNNModel(
        model_name="meter",
        hidden_states=["counter"],
        observations=["reading"],
        actions=["increment", "initialize"],
        cardinalities={"counter": 1},
        A=[[1.0]],
        B=[[[1.0, 1.0]]],
        C=[0.0],
        D=[1.0],
    )


def test_minimal_profile_executes_planned_observation_and_action(
    model: ReverseGNNModel, tmp_path: Path
) -> None:
    plan = plan_package(model)
    package = synthesize_stable_minimal_package(plan, model, tmp_path)
    assert not (package / SEMANTIC_TARGETS_MANIFEST).exists()
    namespace = run_path(str(package / "model.py"))
    state = namespace["Factor0"]()
    assert namespace["get_reading"](state) == 0
    assert namespace["update_increment"](state, 5) is state
    assert namespace["get_reading"](state) == 5


def test_minimal_profile_rejects_non_neutral_preference(
    model: ReverseGNNModel, tmp_path: Path
) -> None:
    model.C = [2.0]
    plan = plan_package(model)
    assert not supports_stable_minimal_profile(plan, model)
    with pytest.raises(ValueError, match="non-minimal plan"):
        synthesize_stable_minimal_package(plan, model, tmp_path)


def test_minimal_profile_validates_transition_probabilities(
    model: ReverseGNNModel, tmp_path: Path
) -> None:
    model.B = [[[0.25, 1.0]]]
    with pytest.raises(ReverseModelError, match="B action column"):
        synthesize_stable_minimal_package(plan_package(model), model, tmp_path)
    assert not (tmp_path / model.model_name).exists()


def test_minimal_profile_rejects_stale_role_filter(model: ReverseGNNModel, tmp_path: Path) -> None:
    package = tmp_path / model.model_name
    package.mkdir()
    manifest = package / SEMANTIC_TARGETS_MANIFEST
    manifest.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="semantic manifest"):
        synthesize_stable_minimal_package(plan_package(model), model, tmp_path)
    assert manifest.read_text(encoding="utf-8") == "{}"
    assert not (package / "model.py").exists()


@pytest.mark.parametrize("name", ["", "..", "../other", "sub/path", "class"])
def test_minimal_profile_requires_package_identifier(
    model: ReverseGNNModel, tmp_path: Path, name: str
) -> None:
    plan = plan_package(model)
    plan.package_name = name
    with pytest.raises(ValueError, match="package name"):
        synthesize_stable_minimal_package(plan, model, tmp_path / "output")
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("entry", ["package", "model.py", "__pycache__"])
def test_minimal_profile_rejects_links(model: ReverseGNNModel, tmp_path: Path, entry: str) -> None:
    package = tmp_path / model.model_name
    target = tmp_path / "outside"
    if entry == "package":
        target.mkdir()
        package.symlink_to(target, target_is_directory=True)
    else:
        package.mkdir()
        (package / entry).symlink_to(target, target_is_directory=entry == "__pycache__")
    with pytest.raises(ValueError, match="link"):
        synthesize_stable_minimal_package(plan_package(model), model, tmp_path)
    if entry == "package":
        assert not list(target.iterdir())
    else:
        assert not target.exists()


@pytest.mark.parametrize("filename", ["model.py", "extra.py"])
def test_minimal_profile_preserves_foreign_source(
    model: ReverseGNNModel, tmp_path: Path, filename: str
) -> None:
    package = tmp_path / model.model_name
    package.mkdir()
    other = package / filename
    other.write_bytes(b"# preserved")
    with pytest.raises(ValueError, match="existing"):
        synthesize_stable_minimal_package(plan_package(model), model, tmp_path)
    assert list(package.iterdir()) == [other]
    assert other.read_bytes() == b"# preserved"


def test_minimal_profile_reuses_unchanged_generated_source(
    model: ReverseGNNModel, tmp_path: Path
) -> None:
    plan = plan_package(model)
    package = synthesize_stable_minimal_package(plan, model, tmp_path)
    (package / "__pycache__").mkdir()
    source = package / "model.py"
    original = source.stat().st_mtime_ns
    assert synthesize_stable_minimal_package(plan, model, tmp_path) == package
    assert source.stat().st_mtime_ns == original
