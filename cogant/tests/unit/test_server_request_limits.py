"""The two server factories must enforce the same request budgets."""

import asyncio
import threading
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

import cogant.server.app as server
from cogant.config.schema import ProjectConfig

pytestmark = pytest.mark.unit


def test_config_protects_all_expensive_routes_including_v1(tmp_path: Path) -> None:
    config = ProjectConfig()
    config.server.workspace_root = str(tmp_path)
    config.server.rate_limit_requests = 1
    app = server.create_app_from_config(config)
    expected = {route.path for route in app.routes if "POST" in getattr(route, "methods", ())}
    assert app.state.rate_limited_paths == server.create_app().state.rate_limited_paths == expected
    with TestClient(app) as client:
        for path in sorted(expected):
            # Invalid requests exercise admission without starting any pipelines.
            assert client.post(path, json={}).status_code == 422
            assert client.post(path, json={}).status_code == 429
        assert client.get("/health").status_code == 200
        assert app.state.active_sessions == 0

    config.server.rate_limit_paths.clear()
    assert not server.create_app_from_config(config).state.rate_limited_paths
    assert set(ProjectConfig().server.rate_limit_paths) == expected


def test_rate_limiter_expires_absent_clients_without_refreshing_rejections(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = 0.0
    monkeypatch.setattr(server.time, "monotonic", lambda: now)
    limiter = server._RateLimiter(max_requests=2, window_s=10)
    assert limiter.check("returning")
    for i in range(25):
        assert limiter.check(f"absent-{i}")
    assert limiter.check("absent-0")
    now = 5.0
    assert limiter.check("returning")
    assert not limiter.check("absent-0")
    now = 11.0
    assert limiter.check("new")
    assert set(limiter._history) == {"returning", "new"}
    assert limiter.check("returning")
    assert not limiter.check("returning")


@pytest.mark.parametrize("cancel", [False, True], ids=["timeout", "client-cancellation"])
def test_interrupted_request_retains_capacity_until_worker_exits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cancel: bool
) -> None:
    config = ProjectConfig()
    config.server.workspace_root = str(tmp_path)
    config.server.max_concurrent_requests = 1
    config.server.request_timeout_seconds = 10 if cancel else 0.25
    app = server.create_app_from_config(config)
    started = threading.Event()
    release = threading.Event()

    def blocked_pipeline(*args: object, **kwargs: object) -> None:
        started.set()
        if not release.wait(timeout=5):
            raise AssertionError("interrupted request did not return promptly")
        raise RuntimeError("late worker error")

    monkeypatch.setattr(server, "_run_forward_pipeline", blocked_pipeline)

    async def exercise() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            try:
                request = client.post("/api/v1/analyze", json={"repo_path": "."})
                if cancel:
                    task = asyncio.create_task(request)
                    async with asyncio.timeout(2):
                        while not started.is_set():
                            await asyncio.sleep(0.005)
                    task.cancel()
                    with pytest.raises(asyncio.CancelledError):
                        await task
                else:
                    response = await request
                    assert response.status_code == 504
                    assert response.json()["error_type"] == "RequestTimeout"
                assert started.is_set()
                assert (await client.get("/api/v1/metrics")).json()["active_sessions"] == 1
                for path in ("/analyze", "/api/v1/roundtrip", "/api/v1/visualize"):
                    busy = await client.post(path, json={})
                    assert busy.status_code == 503
                    assert busy.json()["error_type"] == "ConcurrencyLimitExceeded"
            finally:
                release.set()
            async with asyncio.timeout(2):
                while app.state.active_sessions:
                    await asyncio.sleep(0.005)
            assert (await client.post("/analyze", json={})).status_code == 422
            assert app.state.active_sessions == 0
            assert not app.state.request_semaphore.locked()

    asyncio.run(exercise())
