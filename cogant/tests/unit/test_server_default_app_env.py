"""The uvicorn app honours the container bind host and token."""

import pytest

pytestmark = pytest.mark.unit


def test_public_bind_requires_a_token(monkeypatch: pytest.MonkeyPatch) -> None:
    from cogant.server.app import _build_default_app

    monkeypatch.setenv("COGANT_BIND_HOST", "0.0.0.0")
    monkeypatch.delenv("COGANT_AUTH_TOKEN", raising=False)
    with pytest.raises(ValueError, match="auth_token is required"):
        _build_default_app()


def test_public_bind_builds_with_a_token(monkeypatch: pytest.MonkeyPatch) -> None:
    from cogant.server.app import _build_default_app

    monkeypatch.setenv("COGANT_BIND_HOST", "0.0.0.0")
    monkeypatch.setenv("COGANT_AUTH_TOKEN", "unit-test-token")
    app = _build_default_app()
    assert app.state.auth_token == "unit-test-token"


def test_loopback_default_needs_no_token(monkeypatch: pytest.MonkeyPatch) -> None:
    from cogant.server.app import _build_default_app

    monkeypatch.delenv("COGANT_BIND_HOST", raising=False)
    monkeypatch.delenv("COGANT_AUTH_TOKEN", raising=False)
    app = _build_default_app()
    assert app.state.auth_token is None
