import itertools
import math
from pathlib import Path

import pytest

from cogant.statespace import (
    FiniteModel,
    FiniteModelSpec,
    compile_finite_model,
    verify_finite_model,
)

pytestmark = pytest.mark.unit
SPEC = Path(__file__).parents[2] / "examples" / "finite_models" / "toggle.json"


@pytest.fixture
def toggle() -> FiniteModelSpec:
    return FiniteModelSpec.model_validate_json(SPEC.read_text())


def _noisy_sensor_spec(
    states: dict[str, str], actions: dict[str, str], observations: dict[str, str]
) -> FiniteModelSpec:
    return FiniteModelSpec.model_validate(
        {
            "name": "noisy thermostat",
            "states": list(states.values()),
            "actions": list(actions.values()),
            "observations": list(observations.values()),
            "transitions": [
                {
                    "state": states[state],
                    "action": actions[action],
                    "next_state": states[target],
                    "probability": probability,
                }
                for state, action, outcomes in (
                    ("cold", "heat", {"cold": 0.25, "warm": 0.25, "hot": 0.5}),
                    ("warm", "heat", {"warm": 0.25, "hot": 0.75}),
                    ("hot", "heat", {"cold": 1.0}),
                    ("cold", "cool", {"cold": 0.875, "warm": 0.125}),
                    ("warm", "cool", {"cold": 0.625, "warm": 0.25, "hot": 0.125}),
                    ("hot", "cool", {"warm": 1.0}),
                )
                for target, probability in outcomes.items()
            ],
            "likelihoods": [
                {
                    "state": states[state],
                    "observation": observations[signal],
                    "probability": probability,
                }
                for state, outcomes in (
                    ("cold", {"dark": 0.75, "dim": 0.25}),
                    ("warm", {"dark": 0.25, "dim": 0.75}),
                    ("hot", {"dim": 0.125, "bright": 0.25, "alarm": 0.625}),
                )
                for signal, probability in outcomes.items()
            ],
            "prior": [
                {"state": states[state], "probability": probability}
                for state, probability in (("cold", 0.5), ("warm", 0.375), ("hot", 0.125))
            ],
            "preferences": [
                {"observation": observations[signal], "log_preference": value}
                for signal, value in (("bright", -1.0), ("alarm", 3.0))
            ],
        }
    )


@pytest.fixture
def noisy_sensor() -> FiniteModelSpec:
    return _noisy_sensor_spec(
        {"cold": "cold", "warm": "warm", "hot": "hot"},
        {"heat": "heat", "cool": "cool"},
        {"dark": "dark", "dim": "dim", "bright": "bright", "alarm": "alarm"},
    )


def test_declared_axes_can_be_independently_reordered_and_relabelled(
    noisy_sensor: FiniteModelSpec,
) -> None:
    renamed_states = {"hot": "high", "cold": "low", "warm": "middle"}
    renamed_actions = {"cool": "lower", "heat": "raise"}
    renamed_observations = {"bright": "white", "alarm": "red", "dim": "grey", "dark": "black"}
    original = compile_finite_model(noisy_sensor)
    relabelled = compile_finite_model(
        _noisy_sensor_spec(renamed_states, renamed_actions, renamed_observations)
    )
    assert original.source_sha256 != relabelled.source_sha256

    likelihood = {(row.state, row.observation): row.probability for row in noisy_sensor.likelihoods}
    transition = {
        (row.next_state, row.state, row.action): row.probability for row in noisy_sensor.transitions
    }
    prior = {row.state: row.probability for row in noisy_sensor.prior}
    preference = {row.observation: row.log_preference for row in noisy_sensor.preferences}
    signal = "dim"
    joint_with_signal = {state: mass * likelihood[state, signal] for state, mass in prior.items()}
    evidence = sum(joint_with_signal.values())
    posterior = {state: mass / evidence for state, mass in joint_with_signal.items()}
    predictions = {}
    scores = {}
    log_partition = math.log(
        sum(math.exp(preference.get(o, 0.0)) for o in noisy_sensor.observations)
    )
    for action in noisy_sensor.actions:
        next_belief = {
            target: sum(
                mass * transition.get((target, source, action), 0.0)
                for source, mass in posterior.items()
            )
            for target in noisy_sensor.states
        }
        predictions[action] = next_belief
        joint = {
            (state, o): next_belief[state] * probability
            for (state, o), probability in likelihood.items()
        }
        outcomes = {
            o: sum(joint.get((state, o), 0.0) for state in noisy_sensor.states)
            for o in noisy_sensor.observations
        }
        # One-step EFE is the log partition minus expected log preference and mutual information.
        scores[action] = log_partition - sum(
            mass * (preference.get(o, 0.0) + math.log(likelihood[state, o] / outcomes[o]))
            for (state, o), mass in joint.items()
            if mass > 0
        )
    best = min(scores, key=scores.__getitem__)
    assert scores["heat"] < scores["cool"]  # The relabelled case must not depend on tie-breaking.

    for model, state_names, action_names, observation_names in (
        (
            original,
            {s: s for s in noisy_sensor.states},
            {a: a for a in noisy_sensor.actions},
            {o: o for o in noisy_sensor.observations},
        ),
        (relabelled, renamed_states, renamed_actions, renamed_observations),
    ):
        assert model.states == tuple(state_names.values())
        assert model.actions == tuple(action_names.values())
        assert model.observations == tuple(observation_names.values())
        states = {s: model.states.index(state_names[s]) for s in noisy_sensor.states}
        actions = {a: model.actions.index(action_names[a]) for a in noisy_sensor.actions}
        observations = {
            o: model.observations.index(observation_names[o]) for o in noisy_sensor.observations
        }

        for o, oi in observations.items():
            assert model.C[oi] == preference.get(o, 0.0)
            for s, si in states.items():
                assert model.A[oi][si] == likelihood.get((s, o), 0.0)
        for s, si in states.items():
            assert model.D[si] == prior[s]
            for target, ti in states.items():
                for a, ai in actions.items():
                    assert model.B[ti][si][ai] == transition.get((target, s, a), 0.0)

        runtime = model.to_runtime()
        step = runtime.step(runtime.D, obs_idx=observations[signal])
        assert step.action == actions[best]
        assert step.free_energy == pytest.approx(-math.log(evidence))
        assert {a: step.policy_scores[i] for a, i in actions.items()} == pytest.approx(scores)
        assert {s: step.posterior[i] for s, i in states.items()} == pytest.approx(posterior)
        assert {s: step.state_dist[i] for s, i in states.items()} == pytest.approx(
            predictions[best]
        )


@pytest.mark.parametrize(
    "signal,selected,forecasts",
    [
        # Alarm reveals "hot": equal EFE keeps the first label, but its forecast changes.
        pytest.param("alarm", ("heat", "heat"), ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0)), id="tie"),
        # Dim weights the prior in the ratio 8:18:1. The winning slice follows its new label.
        pytest.param(
            "dim",
            ("heat", "cool"),
            ((6 / 54, 13 / 54, 35 / 54),) * 2,
            id="strict-ranking",
        ),
    ],
)
def test_swapping_action_data_routes_scores_and_forecasts(
    noisy_sensor: FiniteModelSpec,
    signal: str,
    selected: tuple[str, str],
    forecasts: tuple[tuple[float, ...], tuple[float, ...]],
) -> None:
    model = compile_finite_model(noisy_sensor)
    data = model.model_dump(mode="json")
    for row in data["B"]:
        for cell in row:
            cell[0], cell[1] = cell[1], cell[0]
    swapped = FiniteModel.model_validate(data)

    scores = []
    for artifact, action, forecast in zip((model, swapped), selected, forecasts, strict=True):
        runtime = artifact.to_runtime()
        step = runtime.step(runtime.D, obs_idx=artifact.observations.index(signal))
        assert artifact.actions[step.action] == action
        assert step.state_dist == pytest.approx(forecast)
        scores.append(step.policy_scores)
    assert scores[1] == pytest.approx(scores[0][::-1])


def test_transition_columns_match_an_independent_toggle_program(toggle: FiniteModelSpec) -> None:
    model = compile_finite_model(toggle)

    for state, action in itertools.product(range(2), range(2)):
        expected = state ^ action
        actual = [model.B[target][state][action] for target in range(2)]
        assert actual == [float(target == expected) for target in range(2)]


def test_compiled_trace_matches_a_plain_python_state_machine(toggle: FiniteModelSpec) -> None:
    model = compile_finite_model(toggle)
    belief = list(model.D)
    reference_state = 0

    for action in (1, 0, 1, 1, 0, 1):
        reference_state ^= action
        belief = [
            sum(model.B[target][state][action] * belief[state] for state in range(2))
            for target in range(2)
        ]
        assert belief == [float(state == reference_state) for state in range(2)]


def test_runtime_uses_declared_preferences_to_select_the_on_action(toggle: FiniteModelSpec) -> None:
    runtime = compile_finite_model(toggle).to_runtime()

    step = runtime.step([1.0, 0.0], obs_idx=0)

    assert step.action == 1
    assert step.state_dist == [0.0, 1.0]


def test_json_roundtrip_preserves_the_full_compiled_model(toggle: FiniteModelSpec) -> None:
    model = compile_finite_model(toggle)

    restored = FiniteModel.model_validate_json(model.model_dump_json())

    assert restored == model
    assert verify_finite_model(toggle, restored).passed


def test_checker_rejects_a_wrong_but_column_stochastic_transition(toggle: FiniteModelSpec) -> None:
    data = compile_finite_model(toggle).model_dump(mode="json")
    data["B"][0][0][1], data["B"][1][0][1] = 1.0, 0.0
    wrong = FiniteModel.model_validate(data)

    report = verify_finite_model(toggle, wrong)

    assert not report.passed
    assert report.mismatch_count == 2
    assert report.checked_entries == 16


@pytest.mark.parametrize("field", ["A", "C", "D", "source_sha256", "states", "name"])
def test_checker_catches_likelihood_preference_prior_and_identity_drift(
    toggle: FiniteModelSpec, field: str
) -> None:
    data = compile_finite_model(toggle).model_dump(mode="json")
    changes = {
        "A": [[0.0, 0.0], [1.0, 1.0]],
        "C": [5.0, 0.0],
        "D": [0.0, 1.0],
        "source_sha256": "0" * 64,
        "states": ["on", "off"],
        "name": "different model",
    }
    data[field] = changes[field]

    report = verify_finite_model(toggle, FiniteModel.model_validate(data))

    assert not report.passed
    assert report.mismatch_count > 0


def test_sparse_stochastic_rows_keep_their_probabilities_and_declared_axes() -> None:
    spec = FiniteModelSpec.model_validate(
        {
            "name": "noisy sensor",
            "states": ["z", "a"],
            "actions": ["wait"],
            "observations": ["same"],
            "transitions": [
                {"state": "z", "action": "wait", "next_state": "z", "probability": 0.25},
                {"state": "z", "action": "wait", "next_state": "a", "probability": 0.75},
                {"state": "a", "action": "wait", "next_state": "a"},
            ],
            "likelihoods": [
                {"state": "z", "observation": "same"},
                {"state": "a", "observation": "same"},
            ],
            "prior": [{"state": "z", "probability": 0.4}, {"state": "a", "probability": 0.6}],
        }
    )

    model = compile_finite_model(spec)

    assert model.states == ("z", "a")
    assert model.A == ((1.0, 1.0),)
    assert model.B == (((0.25,), (0.0,)), ((0.75,), (1.0,)))
    assert model.C == (0.0,)
    assert model.D == (0.4, 0.6)
    assert verify_finite_model(spec, model).passed


@pytest.mark.parametrize("actions", list(itertools.product(range(2), repeat=5)))
def test_aliased_counter_trace_matches_bounded_integer_logic(actions: tuple[int, ...]) -> None:
    source = SPEC.with_name("counter.json")
    model = compile_finite_model(FiniteModelSpec.model_validate_json(source.read_text()))
    belief, reference_state = list(model.D), 0

    for action in actions:
        reference_state = min(reference_state + 1, 2) if action == 0 else 0
        belief = [
            sum(model.B[target][state][action] * belief[state] for state in range(3))
            for target in range(3)
        ]
        observed = [sum(row[state] * belief[state] for state in range(3)) for row in model.A]
        assert belief == [float(state == reference_state) for state in range(3)]
        assert observed == [float(reference_state < 2), float(reference_state == 2)]


def test_runtime_mutation_preserves_the_compiled_artifact(toggle: FiniteModelSpec) -> None:
    model = compile_finite_model(toggle)
    original = model.model_dump_json()
    runtime = model.to_runtime()

    runtime.A[0][0] = 0.5
    runtime.B[0][0][0] = 0.5
    runtime.C[0] = 5.0
    runtime.D[0] = 0.5

    assert model.model_dump_json() == original


def test_verification_counts_all_differences_when_counterexamples_are_bounded() -> None:
    labels = [str(index) for index in range(20)]
    spec = FiniteModelSpec.model_validate(
        {
            "name": "cycle",
            "states": labels,
            "actions": ["advance"],
            "observations": ["seen"],
            "transitions": [
                {"state": label, "action": "advance", "next_state": labels[(index + 1) % 20]}
                for index, label in enumerate(labels)
            ],
            "likelihoods": [{"state": label, "observation": "seen"} for label in labels],
            "prior": [{"state": "0", "probability": 1.0}],
        }
    )
    data = compile_finite_model(spec).model_dump(mode="json")
    data["B"] = [[[float(target == state)] for state in range(20)] for target in range(20)]

    report = verify_finite_model(spec, FiniteModel.model_validate(data))

    assert not report.passed
    assert report.mismatch_count == 40
    assert len(report.counterexamples) == 32
    assert report.checked_entries == 441
