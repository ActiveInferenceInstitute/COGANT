"""transition_count must be an integer, not a bool that subclasses int."""

from __future__ import annotations

from cogant.gnn.validator import GNNValidator


def _space(count):
    return {
        "variables": [],
        "observations": [],
        "actions": [],
        "transitions": {"transition_count": count, "time_regime": "synchronous"},
    }


def test_bool_transition_count_is_not_an_integer_count():
    validator = GNNValidator()
    assert validator.validate_state_space(_space(0)) == []
    for count in (True, False):
        errors = validator.validate_state_space(_space(count))
        assert "Transitions must declare an integer transition_count" in errors
