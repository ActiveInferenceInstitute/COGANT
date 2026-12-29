"""Local-safe FastAPI server for COGANT.

This module hardens the package-level :mod:`cogant.server` contract into
a production-grade HTTP surface backed by FastAPI + uvicorn. The design
goals are:

1. **Strict request/response contracts** — every endpoint uses Pydantic
   v2 models from :mod:`cogant.server.models` so the OpenAPI schema is
   generated automatically and invalid request bodies return a uniform
   422 with validation errors.
2. **Observability by default** — every request is logged through
   :func:`cogant.observability.logging.get_logger` with ``method``,
   ``path``, ``status_code``, and ``duration_ms``. Prometheus-compatible
   counters and histograms are exposed at ``GET /metrics``.
3. **Safe-by-default rate limiting** — ``POST /analyze`` is throttled to
   10 req/min per IP via an in-memory token bucket. Liveness
   (``/health``) and metrics are unrestricted so probes never trip the
   limiter.
4. **Explicit capability boundaries** — the core package exposes a FastAPI
   service when the declared server dependency is installed; unavailable
   capabilities are reported as typed errors.

The module is intentionally self-contained: it does not mutate global
state when imported, and every rate-limit / metrics cache lives on the
FastAPI ``app.state`` object so parallel test clients are isolated.
"""

from __future__ import annotations

import asyncio
import base64
import io
import os
import shutil
import tempfile
import time
import uuid
import zipfile
from collections import Counter, OrderedDict, defaultdict, deque
from collections.abc import Callable, Iterable
from contextvars import copy_context
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any

try:
    # Module-level import so OpenAPI schema generation resolves ``Request``
    # (nested imports inside ``create_app`` leave a ForwardRef and break Pydantic v2).
    from starlette.requests import Request
except ImportError:  # pragma: no cover - FastAPI extra not installed
    Request = Any  # type: ignore[misc, assignment]

import cogant
from cogant.api.bundle import ArtifactKey, Bundle
from cogant.api.pipeline import PipelineConfig, PipelineRunner
from cogant.config.schema import DEFAULT_RATE_LIMITED_PATHS, ProjectConfig
from cogant.observability.logging import get_logger
from cogant.reverse import (
    parse_gnn,
    plan_package,
    synthesize_package,
    verify_repo_roundtrip,
)
from cogant.server.models import (
    AnalysisRequest,
    AnalysisResponse,
    AnalyzeRequest,
    AnalyzeResponse,
    ErrorResponse,
    HealthResponse,
    MetricsResponse,
    ReverseRequest,
    RoundtripRequest,
    RoundtripRequestV1,
    RoundtripResponse,
    RoundtripResponseV1,
    RuleMetadata,
    RulesResponse,
    VisualizeRequest,
    VisualizeResponse,
)

logger = get_logger("cogant.server")


class PathBoundaryError(ValueError):
    """Raised when a requested repository escapes the configured workspace."""


class _RequestBodyTooLarge(Exception):
    """Internal control flow for chunked request-body limit enforcement."""


def _resolve_workspace_path(
    raw_path: str,
    workspace_root: Path,
    *,
    allow_absolute: bool = False,
) -> Path:
    """Resolve a repository path without permitting traversal or symlink escape."""

    candidate = Path(raw_path).expanduser()
    if candidate.is_absolute() and not allow_absolute:
        raise PathBoundaryError("absolute repository paths are disabled")
    if not candidate.is_absolute():
        candidate = workspace_root / candidate
    resolved = candidate.resolve()
    root = workspace_root.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise PathBoundaryError("repository path is outside the configured workspace") from exc
    if not resolved.is_dir():
        raise FileNotFoundError(f"repository directory does not exist: {raw_path}")
    return resolved


# ---------------------------------------------------------------------------
# Metrics store (Prometheus text format).
# ---------------------------------------------------------------------------

#: HTTP verbs that keep their own ``method`` label; anything else is "OTHER".
_METRIC_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})

#: ``path`` label for requests that do not target a registered route.
_UNMATCHED_PATH_LABEL = "<unmatched>"


def _metric_labels(request: Any) -> tuple[str, str]:
    """Return bounded ``(method, path)`` metric labels for ``request``.

    The raw URL path and method are client-controlled, and the middleware
    meters requests before authentication. Using them verbatim as label
    values would let any caller mint an unbounded number of series. Paths
    of registered routes keep their own label; every other path collapses
    to ``<unmatched>`` and non-standard verbs to ``OTHER``.
    """
    method = request.method if request.method in _METRIC_METHODS else "OTHER"
    path = request.url.path
    route_paths = {getattr(route, "path", None) for route in request.app.routes}
    return method, path if path in route_paths else _UNMATCHED_PATH_LABEL


def _escape_label_value(value: object) -> str:
    """Escape a Prometheus text-format label value (``\\``, ``"``, newline)."""
    return str(value).replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


@dataclass
class _MetricsStore:
    """In-memory metrics collector for the Prometheus ``/metrics`` endpoint.

    The store is intentionally tiny — three counters (``requests``,
    ``errors``, ``rate_limited``) and one histogram bucket set for
    request duration in seconds. A full Prometheus client is overkill
    for a single-process COGANT server and would add a transitive
    dependency we do not want in the default install.

    All counters are keyed by ``(method, path)`` so the output aligns
    with Prometheus labelling conventions. Duration is accumulated as
    ``_sum`` plus ``_count`` rather than as a true histogram — this is
    the minimum shape Prometheus needs to compute ``avg_over_time``.
    """

    requests: dict[tuple[str, str, int], int] = field(default_factory=lambda: defaultdict(int))
    errors: dict[tuple[str, str], int] = field(default_factory=lambda: defaultdict(int))
    rate_limited: dict[tuple[str, str], int] = field(default_factory=lambda: defaultdict(int))
    duration_sum: dict[tuple[str, str], float] = field(default_factory=lambda: defaultdict(float))
    duration_count: dict[tuple[str, str], int] = field(default_factory=lambda: defaultdict(int))

    def record(self, method: str, path: str, status: int, duration_s: float) -> None:
        """Increment counters for a finished request.

        Args:
            method: HTTP verb label (``GET``, ``POST``, ..., or ``OTHER``).
            path: Route path label; the middleware passes the registered
                route path or ``<unmatched>`` (see :func:`_metric_labels`).
            status: HTTP status code returned to the client.
            duration_s: Server-side processing duration in seconds.
        """
        self.requests[(method, path, status)] += 1
        self.duration_sum[(method, path)] += duration_s
        self.duration_count[(method, path)] += 1
        if status >= 500:
            self.errors[(method, path)] += 1

    def record_rate_limited(self, method: str, path: str) -> None:
        """Increment the ``rate_limited`` counter for a given route."""
        self.rate_limited[(method, path)] += 1

    def render_prometheus(self) -> str:
        """Render the metrics as a Prometheus text exposition payload.

        The shape follows the Prometheus v0.0.4 content type
        (``text/plain; version=0.0.4``): ``# HELP``, ``# TYPE``, then
        one line per label combination. Empty stores are still emitted
        with a zero-valued ``# HELP`` stub so downstream scrapers have
        a stable schema.
        """
        lines: list[str] = []

        def labels(method: str, path: str) -> str:
            return f'method="{_escape_label_value(method)}",path="{_escape_label_value(path)}"'

        lines.append("# HELP cogant_http_requests_total Total HTTP requests by method/path/status.")
        lines.append("# TYPE cogant_http_requests_total counter")
        for (method, path, status), count in sorted(self.requests.items()):
            lines.append(
                f'cogant_http_requests_total{{{labels(method, path)},status="{status}"}} {count}'
            )

        lines.append("# HELP cogant_http_errors_total Total 5xx responses by method/path.")
        lines.append("# TYPE cogant_http_errors_total counter")
        for (method, path), count in sorted(self.errors.items()):
            lines.append(f"cogant_http_errors_total{{{labels(method, path)}}} {count}")

        lines.append("# HELP cogant_http_rate_limited_total Rate-limited requests by method/path.")
        lines.append("# TYPE cogant_http_rate_limited_total counter")
        for (method, path), count in sorted(self.rate_limited.items()):
            lines.append(f"cogant_http_rate_limited_total{{{labels(method, path)}}} {count}")

        lines.append("# HELP cogant_http_request_duration_seconds Cumulative request duration.")
        lines.append("# TYPE cogant_http_request_duration_seconds summary")
        for (method, path), total in sorted(self.duration_sum.items()):
            count = self.duration_count.get((method, path), 0)
            lines.append(
                f"cogant_http_request_duration_seconds_sum{{{labels(method, path)}}} {total:.6f}"
            )
            lines.append(
                f"cogant_http_request_duration_seconds_count{{{labels(method, path)}}} {count}"
            )

        lines.append("# HELP cogant_build_info COGANT build / version info.")
        lines.append("# TYPE cogant_build_info gauge")
        lines.append(f'cogant_build_info{{version="{_escape_label_value(cogant.__version__)}"}} 1')

        # Prometheus wants a trailing newline.
        return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Sliding-window rate limiter.
# ---------------------------------------------------------------------------


@dataclass
class _RateLimiter:
    """In-memory per-IP sliding-window limiter.

    A simple 60-second sliding window is enough for the COGANT server:
    analyse is CPU-bound and bursty, and we want a predictable "10
    requests per minute" guarantee without pulling in redis. Each
    client's ``deque`` holds the monotonic timestamps of recent hits;
    anything older than ``window_s`` is dropped on every call.

    The limiter is deliberately **not** async-safe beyond the GIL — it
    stores the deques on a plain dict. FastAPI's default worker model
    runs each request on the same event loop, so serial access is
    guaranteed; a multi-worker deployment would need to replace this
    with redis or a sticky session hash.
    """

    max_requests: int = 10
    window_s: float = 60.0
    _history: OrderedDict[str, deque[float]] = field(default_factory=OrderedDict)

    def check(self, key: str) -> bool:
        """Return ``True`` if ``key`` may proceed, ``False`` if throttled.

        The call has the side effect of recording the current timestamp
        when the request is allowed, and of pruning expired entries
        from ``_history[key]`` regardless.
        """
        now = time.monotonic()
        window_start = now - self.window_s
        # Order by most recent accepted hit. Expired clients form a prefix,
        # including clients that never return. Rejected hits don't refresh it.
        while self._history:
            oldest = next(iter(self._history.values()))
            if oldest[-1] >= window_start:
                break
            self._history.popitem(last=False)
        bucket = self._history.setdefault(key, deque())
        while bucket and bucket[0] < window_start:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            return False
        bucket.append(now)
        self._history.move_to_end(key)
        return True


@dataclass
class _RequestWork:
    """Keep admission until both dispatch and its blocking job have finished."""

    state: Any
    gated: bool
    worker: asyncio.Future[Any] | None = None
    waiter: asyncio.Future[Any] | None = None
    closed: bool = False

    async def run[T](self, func: Callable[..., T], /, *args: Any, **kwargs: Any) -> T:
        # Starlette may dispatch the endpoint in a separate task that outlives
        # call_next. Never start a job after its admission has expired.
        if self.closed:
            raise asyncio.CancelledError
        job = partial(func, *args, **kwargs)
        worker: asyncio.Future[T] = asyncio.get_running_loop().run_in_executor(
            None, copy_context().run, job
        )
        self.worker = worker
        # Only cancel the handler's wait. The executor future must reflect the
        # actual lifetime of the thread, even after a 504 or client disconnect.
        waiter = asyncio.shield(worker)
        self.waiter = waiter
        return await waiter

    def finish(self) -> None:
        self.closed = True
        if self.waiter is not None:
            self.waiter.cancel()
        if self.worker is not None and not self.worker.done():
            self.worker.add_done_callback(self._release)
        else:
            self._release(self.worker)

    def _release(self, worker: asyncio.Future[Any] | None) -> None:
        if worker is not None and not worker.cancelled():
            worker.exception()  # Retrieve late failures after the waiter has gone.
        if self.gated:
            self.state.active_sessions -= 1
            self.state.request_semaphore.release()


# ---------------------------------------------------------------------------
# Core pipeline helpers (kept here so /analyze and /roundtrip share them).
# ---------------------------------------------------------------------------


def _run_forward_pipeline(
    repo_path: str,
    *,
    stages: list[str] | None,
    skip_dynamic: bool,
    workspace_root: Path | None = None,
    allow_absolute_paths: bool = False,
) -> Bundle:
    """Resolve ``repo_path`` and run the forward COGANT pipeline.

    Args:
        repo_path: User-supplied path (absolute or relative).
        stages: Optional explicit stage list. ``None`` uses the default
            hermetic analyse stages (``ingest`` → ``statespace``).
        skip_dynamic: Skip the dynamic-enrichment stage.

    Returns:
        A populated :class:`Bundle`.

    Raises:
        FileNotFoundError: If ``repo_path`` does not exist on disk. The
            caller is expected to translate this into an HTTP 404 /
            422 depending on the endpoint contract.
    """
    path = (
        _resolve_workspace_path(
            repo_path,
            workspace_root,
            allow_absolute=allow_absolute_paths,
        )
        if workspace_root is not None
        else Path(repo_path).expanduser().resolve()
    )
    if not path.is_dir():
        raise FileNotFoundError(f"repository directory does not exist: {repo_path}")

    runner = PipelineRunner()
    config = PipelineConfig(
        stages=stages
        or [
            "ingest",
            "static",
            "normalize",
            "graph",
            "translate",
            "statespace",
        ],
        skip_dynamic=skip_dynamic,
    )
    return runner.run(str(path), config)


def _bundle_to_analyze_response(bundle: Bundle) -> AnalyzeResponse:
    """Fold a forward pipeline :class:`Bundle` into the ``/analyze`` shape.

    We compute node/edge counts from the program graph, total semantic
    mappings, and a role histogram keyed by the mapping's ``kind`` enum
    value so the caller can see how many hidden states / observations /
    actions were identified.
    """
    program_graph = bundle.get_artifact(ArtifactKey.PROGRAM_GRAPH)
    semantic_mappings = bundle.get_artifact(ArtifactKey.SEMANTIC_MAPPINGS) or {}

    role_counts: Counter[str] = Counter()
    for mapping in semantic_mappings.values():
        kind = getattr(mapping.kind, "value", None) or str(mapping.kind)
        role_counts[str(kind)] += 1

    return AnalyzeResponse(
        nodes=len(program_graph.nodes) if program_graph else 0,
        edges=len(program_graph.edges) if program_graph else 0,
        mappings=len(semantic_mappings),
        roles=dict(role_counts),
        errors=list(bundle.errors),
        pipeline_status=bundle.pipeline_status.value,
    )


def _synthesize_zip_from_gnn_text(
    gnn_text: str,
    *,
    max_text_bytes: int = 1_000_000,
    max_archive_bytes: int = 25_000_000,
    max_archive_files: int = 1_000,
) -> tuple[str, int]:
    """Parse ``gnn_text``, synthesize a package, and return it as base64 zip.

    The function writes the synthesized package to a temporary
    directory, zips it in memory, and returns ``(base64_payload,
    file_count)``. The temp directory is always cleaned up, even on
    failure, so repeated ``/reverse`` calls do not leak disk.

    Args:
        gnn_text: Raw GNN markdown text.

    Returns:
        A tuple ``(zip_b64, num_files)`` where ``zip_b64`` is the
        UTF-8 base64 encoding of a zipfile containing every synthesized
        file relative to the package root.

    Raises:
        ValueError: If the text cannot be parsed as a valid GNN model.
    """
    encoded_text = gnn_text.encode("utf-8")
    if len(encoded_text) > max_text_bytes:
        raise ValueError(f"GNN text exceeds the {max_text_bytes}-byte limit")
    required_headers = ("## ModelName", "## StateSpaceBlock", "## InitialParameterization")
    missing_headers = [header for header in required_headers if header not in gnn_text]
    if missing_headers:
        raise ValueError("missing required GNN sections: " + ", ".join(missing_headers))

    tmp_root = Path(tempfile.mkdtemp(prefix="cogant-reverse-"))
    try:
        gnn_path = tmp_root / "model.gnn.md"
        gnn_path.write_bytes(encoded_text)

        model = parse_gnn(gnn_path)
        plan = plan_package(model)

        out_dir = tmp_root / "out"
        out_dir.mkdir()
        package_path = synthesize_package(plan, model, out_dir)

        buf = io.BytesIO()
        file_count = 0
        with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for file_path in sorted(package_path.rglob("*")):
                if not file_path.is_file():
                    continue
                arcname = file_path.relative_to(package_path).as_posix()
                if file_count >= max_archive_files:
                    raise ValueError(
                        f"generated package exceeds the {max_archive_files}-file limit"
                    )
                zf.write(file_path, arcname=arcname)
                file_count += 1

        archive = buf.getvalue()
        if len(archive) > max_archive_bytes:
            raise ValueError(f"generated package exceeds the {max_archive_bytes}-byte limit")
        return base64.b64encode(archive).decode("ascii"), file_count
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


# ---------------------------------------------------------------------------
# Dependency probes (for /ready).
# ---------------------------------------------------------------------------


def _probe_dependencies() -> dict[str, str]:
    """Import every top-level dependency COGANT needs for the core pipeline.

    Returns a dict mapping dependency name → ``"ok"`` or an error
    string. The function never raises: a failed probe is reported via
    the returned dict so the ``/ready`` endpoint can serialise it as
    part of a 503 body.
    """
    checks: dict[str, Callable[[], None]] = {
        "cogant.api.pipeline": lambda: __import__("cogant.api.pipeline"),
        "cogant.reverse": lambda: __import__("cogant.reverse"),
        "networkx": lambda: __import__("networkx"),
        "pydantic": lambda: __import__("pydantic"),
    }
    status: dict[str, str] = {}
    for name, probe in checks.items():
        try:
            probe()
            status[name] = "ok"
        except Exception as exc:  # noqa: BLE001 - any import failure means not ready
            status[name] = f"error: {type(exc).__name__}: {exc}"
    return status


# ---------------------------------------------------------------------------
# FastAPI app factory.
# ---------------------------------------------------------------------------


def create_app(
    *,
    rate_limit_requests: int = 10,
    rate_limit_window_s: float = 60.0,
    rate_limited_paths: Iterable[str] | None = None,
    unlimited_paths: Iterable[str] = ("/health", "/ready", "/metrics", "/openapi.json", "/docs"),
    workspace_root: str | Path = ".",
    allow_absolute_paths: bool = False,
    auth_token: str | None = None,
    max_request_bytes: int = 2_000_000,
    max_gnn_text_bytes: int = 1_000_000,
    max_archive_bytes: int = 25_000_000,
    max_archive_files: int = 1_000,
    max_concurrent_requests: int = 4,
    request_timeout_s: float = 300.0,
    bind_host: str = "127.0.0.1",
) -> Any:
    """Build and return a configured FastAPI application.

    The factory wires the COGANT routes together with structured-JSON
    logging, request-id middleware, in-memory sliding-window rate
    limiting, and Prometheus metrics. The constructor arguments expose
    the rate-limit configuration so tests can tighten or relax it
    without touching module state.

    Args:
        rate_limit_requests: Max requests allowed inside the sliding
            window for any throttled route.
        rate_limit_window_s: Sliding-window duration in seconds.
        rate_limited_paths: Routes subject to the limiter. If omitted, every
            expensive analysis route is limited.
        unlimited_paths: Routes that bypass the limiter entirely
            (liveness and observability probes).

    Returns:
        The configured FastAPI ``app`` instance.

    Raises:
        RuntimeError: If FastAPI is not importable.
    """
    try:
        from fastapi import FastAPI, HTTPException
        from fastapi.exceptions import RequestValidationError
        from fastapi.responses import JSONResponse, PlainTextResponse
    except ImportError as exc:  # pragma: no cover - exercised in fallback path
        raise RuntimeError(
            "FastAPI is required for cogant.server.app.create_app(); install fastapi"
        ) from exc

    root = Path(workspace_root).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"workspace_root is not a directory: {root}")
    if auth_token is not None and not auth_token.strip():
        raise ValueError("auth_token must not be blank")
    if bind_host not in {"127.0.0.1", "localhost", "::1"} and not auth_token:
        raise ValueError("auth_token is required when bind_host is not loopback")
    if rate_limit_requests < 1 or rate_limit_window_s <= 0:
        raise ValueError("rate limits must be positive")
    if any(
        limit < 1
        for limit in (
            max_request_bytes,
            max_gnn_text_bytes,
            max_archive_bytes,
            max_archive_files,
            max_concurrent_requests,
        )
    ):
        raise ValueError("request and archive limits must be positive")
    if request_timeout_s <= 0:
        raise ValueError("request_timeout_s must be positive")

    app = FastAPI(
        title="COGANT Local Analysis Service",
        version=cogant.__version__,
        description=(
            "Local REST surface for COGANT: codebase → GNN translation, "
            "GNN → Python reverse synthesis, and round-trip idempotency "
            "verification. See /docs for the interactive OpenAPI UI."
        ),
    )

    # Stash shared state on the app object so tests can reach in and
    # inspect counters without monkey-patching module globals.
    app.state.metrics = _MetricsStore()
    app.state.rate_limiter = _RateLimiter(
        max_requests=rate_limit_requests,
        window_s=rate_limit_window_s,
    )
    app.state.rate_limited_paths = frozenset(
        rate_limited_paths if rate_limited_paths is not None else DEFAULT_RATE_LIMITED_PATHS
    )
    app.state.unlimited_paths = frozenset(unlimited_paths)
    app.state.workspace_root = root
    app.state.allow_absolute_paths = allow_absolute_paths
    app.state.auth_token = auth_token
    app.state.max_request_bytes = max_request_bytes
    app.state.max_gnn_text_bytes = max_gnn_text_bytes
    app.state.max_archive_bytes = max_archive_bytes
    app.state.max_archive_files = max_archive_files
    app.state.max_concurrent_requests = max_concurrent_requests
    app.state.request_timeout_s = request_timeout_s
    app.state.request_semaphore = asyncio.Semaphore(max_concurrent_requests)
    app.state.active_sessions = 0

    # -----------------------------------------------------------------
    # Middleware: structured logging + metrics + rate limiting.
    # -----------------------------------------------------------------

    @app.middleware("http")
    async def _observability_middleware(request: Request, call_next: Callable[..., Any]) -> Any:
        """Log, meter, rate-limit, and inject request ID into every request.

        The middleware performs four things in order:

        1. Generate and inject a UUID4 request ID into the request state
           so downstream handlers can access it.
        2. If the path is rate-limited, consult the limiter and return
           429 when the caller has blown the budget. The limiter is
           keyed by client IP so two tenants sharing a process do not
           starve each other.
        3. Dispatch the request and capture the response status.
        4. Emit a structured log line with the request ID and increment
           metrics. Any exception that escapes the handler is converted
           into a 500 response with a sanitised body and counted as an error.
        """
        method = request.method
        path = request.url.path
        # Metric labels are bounded (registered routes / standard verbs only)
        # because this middleware also meters unauthenticated requests.
        metric_method, metric_path = _metric_labels(request)
        client_host = request.client.host if request.client else "unknown"
        start = time.perf_counter()
        request_id = str(uuid.uuid4())

        # Inject request ID into request state for handlers to retrieve
        request.state.request_id = request_id

        limiter: _RateLimiter = request.app.state.rate_limiter
        metrics: _MetricsStore = request.app.state.metrics

        content_length = request.headers.get("content-length")
        try:
            declared_length = int(content_length) if content_length is not None else 0
        except ValueError:
            metrics.record(metric_method, metric_path, 400, time.perf_counter() - start)
            return JSONResponse(
                status_code=400,
                content={
                    "detail": "content-length must be an integer",
                    "error_type": "InvalidContentLength",
                    "request_id": request_id,
                },
            )
        if declared_length < 0:
            metrics.record(metric_method, metric_path, 400, time.perf_counter() - start)
            return JSONResponse(
                status_code=400,
                content={
                    "detail": "content-length must not be negative",
                    "error_type": "InvalidContentLength",
                    "request_id": request_id,
                },
            )
        if declared_length > request.app.state.max_request_bytes:
            metrics.record(metric_method, metric_path, 413, time.perf_counter() - start)
            return JSONResponse(
                status_code=413,
                content={
                    "detail": "request body exceeds configured limit",
                    "error_type": "RequestTooLarge",
                    "request_id": request_id,
                },
            )

        # Content-Length is optional for chunked transfer encoding. Consume
        # the ASGI body once with a bounded accumulator so the limit applies
        # to actual bytes, not only the declared header. The cached body is
        # then reused by FastAPI without a second receive pass.
        original_receive = request.receive
        body_parts: list[bytes] = []
        received_bytes = 0
        try:
            while True:
                message = await original_receive()
                if message.get("type") == "http.disconnect":
                    break
                if message.get("type") != "http.request":
                    continue
                chunk = message.get("body", b"")
                received_bytes += len(chunk)
                if received_bytes > request.app.state.max_request_bytes:
                    raise _RequestBodyTooLarge
                body_parts.append(chunk)
                if not message.get("more_body", False):
                    break
            request._body = b"".join(body_parts)
        except _RequestBodyTooLarge:
            metrics.record(metric_method, metric_path, 413, time.perf_counter() - start)
            return JSONResponse(
                status_code=413,
                content={
                    "detail": "request body exceeds configured limit",
                    "error_type": "RequestTooLarge",
                    "request_id": request_id,
                },
            )

        if path not in request.app.state.unlimited_paths and request.app.state.auth_token:
            # Authenticate any non-public route when a token is configured.
            # Enforcement is deliberately decoupled from ``rate_limited_paths``:
            # gating auth on the limiter's path set means a customized or
            # extended route list silently drops the token from new endpoints.
            expected = f"Bearer {request.app.state.auth_token}"
            if request.headers.get("authorization") != expected:
                metrics.record(metric_method, metric_path, 401, time.perf_counter() - start)
                return JSONResponse(
                    status_code=401,
                    content={
                        "detail": "authentication required",
                        "error_type": "AuthenticationRequired",
                        "request_id": request_id,
                    },
                )

        if path in request.app.state.rate_limited_paths:
            if not limiter.check(f"{client_host}:{path}"):
                metrics.record_rate_limited(metric_method, metric_path)
                duration = time.perf_counter() - start
                # Structured kwargs only work when a structlog-bound logger is
                # active; fall back to stdlib %-formatting otherwise (mirrors
                # the "request handled" call below). Without this, a stdlib
                # logger raises TypeError here and the 429 response never
                # returns — a real robustness bug, not just a test artifact.
                try:
                    logger.info(
                        "request rate-limited",
                        method=method,
                        path=path,
                        status_code=429,
                        duration_ms=round(duration * 1000, 3),
                        client=client_host,
                        request_id=request_id,
                    )
                except TypeError:
                    logger.info(
                        "request rate-limited method=%s path=%s status=429 "
                        "duration_ms=%.3f request_id=%s",
                        method,
                        path,
                        duration * 1000,
                        request_id,
                    )
                metrics.record(metric_method, metric_path, 429, duration)
                return JSONResponse(
                    status_code=429,
                    content={
                        "detail": (
                            f"rate limit exceeded for {path} "
                            f"({request.app.state.rate_limiter.max_requests}/"
                            f"{request.app.state.rate_limiter.window_s:g}s per IP)"
                        ),
                        "error_type": "RateLimitExceeded",
                        "request_id": request_id,
                    },
                )

        work: _RequestWork | None = None
        gated = (
            path in request.app.state.rate_limited_paths
            and path not in request.app.state.unlimited_paths
        )
        try:
            if gated:
                semaphore: asyncio.Semaphore = request.app.state.request_semaphore
                if semaphore.locked():
                    duration = time.perf_counter() - start
                    metrics.record(metric_method, metric_path, 503, duration)
                    return JSONResponse(
                        status_code=503,
                        content={
                            "detail": "server concurrency limit reached",
                            "error_type": "ConcurrencyLimitExceeded",
                            "request_id": request_id,
                        },
                    )
                await semaphore.acquire()
                request.app.state.active_sessions += 1
            work = _RequestWork(request.app.state, gated)
            request.state.work = work
            response = await asyncio.wait_for(
                call_next(request), timeout=request.app.state.request_timeout_s
            )
            status_code = response.status_code
        except _RequestBodyTooLarge:
            duration = time.perf_counter() - start
            metrics.record(metric_method, metric_path, 413, duration)
            return JSONResponse(
                status_code=413,
                content={
                    "detail": "request body exceeds configured limit",
                    "error_type": "RequestTooLarge",
                    "request_id": request_id,
                },
            )
        except TimeoutError:
            duration = time.perf_counter() - start
            metrics.record(metric_method, metric_path, 504, duration)
            return JSONResponse(
                status_code=504,
                content={
                    "detail": "request exceeded configured timeout",
                    "error_type": "RequestTimeout",
                    "request_id": request_id,
                },
            )
        except Exception as exc:  # noqa: BLE001 - final safety net
            duration = time.perf_counter() - start
            metrics.record(metric_method, metric_path, 500, duration)
            logger.exception("unhandled server error: %s", exc)
            return JSONResponse(
                status_code=500,
                content={
                    "detail": "internal server error",
                    "error_type": "InternalServerError",
                    "request_id": request_id,
                },
            )
        finally:
            if work is not None:
                work.finish()

        duration = time.perf_counter() - start
        metrics.record(metric_method, metric_path, status_code, duration)
        # Structured logger may or may not accept keyword metadata
        # depending on whether structlog is installed. The
        # ``hasattr`` guard keeps the middleware robust either way.
        try:
            logger.info(
                "request handled",
                method=method,
                path=path,
                status_code=status_code,
                duration_ms=round(duration * 1000, 3),
                client=client_host,
                request_id=request_id,
            )
        except TypeError:
            logger.info(
                "request handled method=%s path=%s status=%d duration_ms=%.3f request_id=%s",
                method,
                path,
                status_code,
                duration * 1000,
                request_id,
            )
        return response

    # -----------------------------------------------------------------
    # Error handlers: uniform {"detail": ..., "error_type": ...} body.
    # -----------------------------------------------------------------

    @app.exception_handler(RequestValidationError)
    async def _validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        """Return a 422 with the uniform error payload shape.

        FastAPI's default body is a list of validation errors under
        ``{"detail": [...]}`` which is fine for humans but drifts from
        our documented error schema. This handler joins the validation
        messages into a single string so both endpoints and tests see
        the same contract.
        """
        messages = "; ".join(
            f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors()
        )
        payload = ErrorResponse(
            detail=messages or "request validation failed",
            error_type="RequestValidationError",
            request_id=getattr(request.state, "request_id", None),
        ).model_dump(exclude_none=True)
        return JSONResponse(status_code=422, content=payload)

    @app.exception_handler(HTTPException)
    async def _http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
        """Normalise FastAPI ``HTTPException`` into the uniform shape."""
        payload = ErrorResponse(
            detail=str(exc.detail),
            error_type=exc.__class__.__name__,
            request_id=getattr(request.state, "request_id", None),
        ).model_dump(exclude_none=True)
        return JSONResponse(status_code=exc.status_code, content=payload)

    # -----------------------------------------------------------------
    # Endpoints.
    # -----------------------------------------------------------------

    @app.get(
        "/health",
        response_model=HealthResponse,
        summary="Liveness probe",
        tags=["meta"],
    )
    async def health() -> HealthResponse:
        """Return a static liveness payload including the COGANT version."""
        return HealthResponse(
            status="ok",
            version=cogant.__version__,
            docs="/docs",
        )

    @app.get(
        "/ready",
        summary="Readiness probe",
        tags=["meta"],
        response_model=None,
        responses={
            200: {"description": "All dependencies importable."},
            503: {"description": "One or more dependencies failed to import."},
        },
    )
    async def ready() -> JSONResponse:
        """Probe every hard dependency and report readiness.

        Returns 200 with ``{"status": "ready", "checks": {...}}`` when
        every probe succeeds; otherwise 503 with the same payload so
        callers can see which component broke.
        """
        checks = _probe_dependencies()
        all_ok = all(v == "ok" for v in checks.values())
        body = {
            "status": "ready" if all_ok else "not_ready",
            "version": cogant.__version__,
            "checks": checks,
        }
        return JSONResponse(status_code=200 if all_ok else 503, content=body)

    @app.post(
        "/analyze",
        response_model=AnalyzeResponse,
        summary="Analyze a repository via the forward COGANT pipeline",
        tags=["pipeline"],
        responses={
            404: {"model": ErrorResponse, "description": "Repo path does not exist."},
            422: {"model": ErrorResponse, "description": "Invalid request body."},
            429: {"model": ErrorResponse, "description": "Rate limit exceeded."},
            500: {"model": ErrorResponse, "description": "Pipeline execution failed."},
        },
    )
    async def analyze(request: Request, body: AnalyzeRequest) -> AnalyzeResponse:
        """Run the forward pipeline on ``body.repo_path`` and return a summary.

        The endpoint resolves relative paths beneath the configured
        workspace. Absolute paths are accepted only when the app was
        explicitly created with ``allow_absolute_paths=True``. A path
        outside the boundary yields 403, a missing in-bound path yields
        404, and pipeline failures use a redacted 500 envelope.
        """
        try:
            resolved_path = str(
                _resolve_workspace_path(
                    body.repo_path,
                    app.state.workspace_root,
                    allow_absolute=app.state.allow_absolute_paths,
                )
            )
            bundle = await request.state.work.run(
                _run_forward_pipeline,
                resolved_path,
                stages=body.stages,
                skip_dynamic=body.skip_dynamic,
            )
        except PathBoundaryError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (ValueError, RuntimeError, KeyError) as exc:
            # Log the full exception server-side; return a redacted envelope so
            # internal paths/stack details do not reach remote clients.
            logger.exception("pipeline execution failed")
            raise HTTPException(status_code=500, detail="pipeline execution failed") from exc
        return _bundle_to_analyze_response(bundle)

    @app.post(
        "/reverse",
        summary="Synthesize a Python package from GNN markdown",
        tags=["pipeline"],
        responses={
            200: {"description": "Package synthesized; returned as base64-encoded zip."},
            422: {"model": ErrorResponse, "description": "GNN text could not be parsed."},
            500: {"model": ErrorResponse, "description": "Synthesis failed."},
        },
    )
    async def reverse(request: Request, body: ReverseRequest) -> dict[str, Any]:
        """Accept ``{"gnn_text": str}`` and return a base64 zip of the package."""
        gnn_text = body.gnn_text
        try:
            zip_b64, file_count = await request.state.work.run(
                _synthesize_zip_from_gnn_text,
                gnn_text,
                max_text_bytes=app.state.max_gnn_text_bytes,
                max_archive_bytes=app.state.max_archive_bytes,
                max_archive_files=app.state.max_archive_files,
            )
        except (ValueError, KeyError) as exc:
            raise HTTPException(status_code=422, detail=f"invalid GNN text: {exc}") from exc
        except Exception as exc:  # noqa: BLE001 - log details, return redacted response
            logger.exception("reverse synthesis failed")
            raise HTTPException(status_code=500, detail="reverse synthesis failed") from exc

        return {
            "package_zip_b64": zip_b64,
            "file_count": file_count,
            "cogant_version": cogant.__version__,
        }

    @app.post(
        "/roundtrip",
        response_model=RoundtripResponse,
        summary="Round-trip a repository forward → reverse → forward",
        tags=["pipeline"],
        responses={
            404: {"model": ErrorResponse, "description": "Repo path does not exist."},
            422: {"model": ErrorResponse, "description": "Invalid request body."},
            500: {"model": ErrorResponse, "description": "Round-trip execution failed."},
        },
    )
    async def roundtrip(request: Request, body: RoundtripRequest) -> RoundtripResponse:
        """Run :func:`cogant.reverse.verify_repo_roundtrip` and shape the result.

        The underlying helper already tolerates missing artifacts by
        surfacing a zero ``role_preservation_score`` plus an invariant
        ledger and list of errors; we pass those through so callers can
        decide whether the round-trip is good enough for their use case.
        """
        try:
            path = _resolve_workspace_path(
                body.repo_path,
                app.state.workspace_root,
                allow_absolute=app.state.allow_absolute_paths,
            )
        except PathBoundaryError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        try:
            result = await request.state.work.run(
                verify_repo_roundtrip, path, role_threshold=body.threshold
            )
        except (ValueError, RuntimeError, KeyError) as exc:
            logger.exception("roundtrip execution failed")
            raise HTTPException(status_code=500, detail="roundtrip execution failed") from exc
        return RoundtripResponse(
            roundtrip_status=result.roundtrip_status,
            role_preservation_score=float(result.role_preservation_score),
            role_preserved=bool(result.role_preserved),
            structurally_isomorphic=bool(result.structurally_isomorphic),
            matrix_preserved=bool(result.matrix_preserved),
            gnn_sections_preserved=bool(result.gnn_sections_preserved),
            generated_code_ok=bool(result.generated_code_ok),
            invariants=dict(result.invariants),
            original_roles=dict(result.original_roles),
            synthesized_roles=dict(result.synthesized_roles),
            threshold=float(body.threshold),
            errors=list(result.errors),
        )

    @app.get(
        "/metrics",
        summary="Prometheus metrics",
        tags=["meta"],
        response_class=PlainTextResponse,
        response_model=None,
    )
    async def metrics() -> PlainTextResponse:
        """Expose request counters and latencies in Prometheus text format."""
        store: _MetricsStore = app.state.metrics
        return PlainTextResponse(
            content=store.render_prometheus(),
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )

    # -----------------------------------------------------------------
    # V1 API endpoints
    # -----------------------------------------------------------------

    @app.get(
        "/api/v1/rules",
        response_model=RulesResponse,
        summary="List all translation rules",
        tags=["api_v1"],
        responses={
            200: {"description": "All registered translation rules."},
        },
    )
    async def get_rules() -> RulesResponse:
        """Return metadata for all 22 registered translation rules.

        Each rule entry includes the rule name, family, description, and
        confidence range. Rules are grouped into families: structural,
        semantic, control, behavioral, and resilience.
        """
        rules = [
            RuleMetadata(
                name="ActionRule",
                family="semantic",
                description="Identifies action nodes in control flow graphs",
                confidence_min=0.7,
                confidence_max=0.95,
            ),
            RuleMetadata(
                name="CircuitBreakerRule",
                family="resilience",
                description="Detects circuit-breaker fault-tolerance patterns",
                confidence_min=0.6,
                confidence_max=0.9,
            ),
            RuleMetadata(
                name="ConfigRule",
                family="structural",
                description="Identifies configuration state nodes",
                confidence_min=0.75,
                confidence_max=0.95,
            ),
            RuleMetadata(
                name="ContainmentRule",
                family="structural",
                description="Detects module/class scope containment",
                confidence_min=0.8,
                confidence_max=0.99,
            ),
            RuleMetadata(
                name="ContextRule",
                family="semantic",
                description="Identifies context-aware state management",
                confidence_min=0.65,
                confidence_max=0.88,
            ),
            RuleMetadata(
                name="DataPipelineRule",
                family="behavioral",
                description="Detects ETL and data transformation pipelines",
                confidence_min=0.6,
                confidence_max=0.85,
            ),
            RuleMetadata(
                name="ErrorBoundaryRule",
                family="resilience",
                description="Identifies error handling boundaries",
                confidence_min=0.7,
                confidence_max=0.92,
            ),
            RuleMetadata(
                name="EventBusRule",
                family="behavioral",
                description="Detects publish-subscribe event patterns",
                confidence_min=0.65,
                confidence_max=0.9,
            ),
            RuleMetadata(
                name="FeatureFlagRule",
                family="control",
                description="Identifies feature flag conditional logic",
                confidence_min=0.6,
                confidence_max=0.85,
            ),
            RuleMetadata(
                name="InheritanceRule",
                family="structural",
                description="Detects class inheritance and mixins",
                confidence_min=0.85,
                confidence_max=0.99,
            ),
            RuleMetadata(
                name="MutatingSubsystemRule",
                family="semantic",
                description="Identifies state mutation and side effects",
                confidence_min=0.7,
                confidence_max=0.9,
            ),
            RuleMetadata(
                name="ObservationRule",
                family="semantic",
                description="Identifies observable state and sensors",
                confidence_min=0.65,
                confidence_max=0.88,
            ),
            RuleMetadata(
                name="OrchestratorRule",
                family="behavioral",
                description="Detects orchestration and task scheduling",
                confidence_min=0.6,
                confidence_max=0.85,
            ),
            RuleMetadata(
                name="PolicyRule",
                family="control",
                description="Identifies policy enforcement mechanisms",
                confidence_min=0.65,
                confidence_max=0.9,
            ),
            RuleMetadata(
                name="PreferenceRule",
                family="semantic",
                description="Identifies user preferences and settings",
                confidence_min=0.65,
                confidence_max=0.88,
            ),
            RuleMetadata(
                name="ReadOnlyInputRule",
                family="structural",
                description="Detects immutable input parameters",
                confidence_min=0.75,
                confidence_max=0.95,
            ),
            RuleMetadata(
                name="RetryPatternRule",
                family="resilience",
                description="Detects retry and backoff mechanisms",
                confidence_min=0.7,
                confidence_max=0.92,
            ),
            RuleMetadata(
                name="SingletonAccessRule",
                family="structural",
                description="Identifies singleton and shared resource access",
                confidence_min=0.75,
                confidence_max=0.95,
            ),
            RuleMetadata(
                name="TestAssertionRule",
                family="control",
                description="Identifies test assertions and invariants",
                confidence_min=0.8,
                confidence_max=0.98,
            ),
            RuleMetadata(
                name="ParameterRule",
                family="structural",
                description="Identifies tunable parameter and hyperparameter state",
                confidence_min=0.7,
                confidence_max=0.95,
            ),
            RuleMetadata(
                name="RateLimiterRule",
                family="resilience",
                description="Detects rate-limiting and throttling controls",
                confidence_min=0.6,
                confidence_max=0.9,
            ),
            RuleMetadata(
                name="StateMachineRule",
                family="behavioral",
                description="Detects finite-state-machine control patterns",
                confidence_min=0.7,
                confidence_max=0.92,
            ),
        ]
        return RulesResponse(rules=rules, count=len(rules))

    @app.post(
        "/api/v1/analyze",
        response_model=AnalysisResponse,
        summary="Analyze repository (v1 API)",
        tags=["api_v1"],
        responses={
            404: {"model": ErrorResponse, "description": "Repo path does not exist."},
            422: {"model": ErrorResponse, "description": "Invalid request body."},
            500: {"model": ErrorResponse, "description": "Analysis failed."},
        },
    )
    async def analyze_v1(request: Request, body: AnalysisRequest) -> AnalysisResponse:
        """Run forward pipeline and return structured analysis result.

        Similar to ``/analyze`` but returns additional timing breakdown
        and structured request ID for v1 API contract.
        """
        request_id: str = getattr(request.state, "request_id", str(uuid.uuid4()))
        start_total = time.perf_counter()

        try:
            path = _resolve_workspace_path(
                body.repo_path,
                app.state.workspace_root,
                allow_absolute=app.state.allow_absolute_paths,
            )
            bundle = await request.state.work.run(
                _run_forward_pipeline,
                str(path),
                stages=body.stages,
                skip_dynamic=body.skip_dynamic,
            )
        except PathBoundaryError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (ValueError, RuntimeError, KeyError) as exc:
            logger.exception("pipeline execution failed")
            raise HTTPException(status_code=500, detail="pipeline execution failed") from exc

        duration_total = time.perf_counter() - start_total

        response = _bundle_to_analyze_response(bundle)
        return AnalysisResponse(
            request_id=request_id,
            nodes=response.nodes,
            edges=response.edges,
            mappings=response.mappings,
            roles=response.roles,
            errors=response.errors,
            pipeline_status=response.pipeline_status,
            timing={"total_ms": round(duration_total * 1000, 3)},
        )

    @app.post(
        "/api/v1/roundtrip",
        response_model=RoundtripResponseV1,
        summary="Round-trip analysis (v1 API)",
        tags=["api_v1"],
        responses={
            404: {"model": ErrorResponse, "description": "Repo path does not exist."},
            422: {"model": ErrorResponse, "description": "Invalid request body."},
            500: {"model": ErrorResponse, "description": "Round-trip failed."},
        },
    )
    async def roundtrip_v1(request: Request, body: RoundtripRequestV1) -> RoundtripResponseV1:
        """Forward → reverse → forward round-trip (v1 API).

        Returns structured result with request ID and timing breakdown.
        """
        request_id: str = getattr(request.state, "request_id", str(uuid.uuid4()))
        start_total = time.perf_counter()

        try:
            path = _resolve_workspace_path(
                body.repo_path,
                app.state.workspace_root,
                allow_absolute=app.state.allow_absolute_paths,
            )
        except PathBoundaryError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        try:
            result = await request.state.work.run(
                verify_repo_roundtrip, path, role_threshold=body.threshold
            )
        except (ValueError, RuntimeError, KeyError) as exc:
            logger.exception("roundtrip execution failed")
            raise HTTPException(status_code=500, detail="roundtrip execution failed") from exc

        duration_total = time.perf_counter() - start_total
        return RoundtripResponseV1(
            request_id=request_id,
            roundtrip_status=result.roundtrip_status,
            role_preservation_score=float(result.role_preservation_score),
            role_preserved=bool(result.role_preserved),
            structurally_isomorphic=bool(result.structurally_isomorphic),
            matrix_preserved=bool(result.matrix_preserved),
            gnn_sections_preserved=bool(result.gnn_sections_preserved),
            generated_code_ok=bool(result.generated_code_ok),
            invariants=dict(result.invariants),
            original_roles=dict(result.original_roles),
            synthesized_roles=dict(result.synthesized_roles),
            threshold=float(body.threshold),
            errors=list(result.errors),
            timing={"total_ms": round(duration_total * 1000, 3)},
        )

    @app.post(
        "/api/v1/visualize",
        response_model=VisualizeResponse,
        summary="Generate visualization for source code",
        tags=["api_v1"],
        responses={
            422: {"model": ErrorResponse, "description": "Invalid request or language."},
            500: {"model": ErrorResponse, "description": "Visualization failed."},
        },
    )
    async def visualize(request: Request, body: VisualizeRequest) -> VisualizeResponse:
        """Generate a diagram for source code in the requested format.

        Translates ``body.source_code`` through the ingest → graph
        stages of the COGANT pipeline, then renders the resulting
        program graph in one of:

        * ``"mermaid"`` — Mermaid ``classDiagram`` syntax via
          :class:`cogant.viz.mermaid.MermaidGenerator`.
        * ``"json"`` — Node/edge list via
          :func:`cogant.api.orchestration.program_graph_to_dict`.
        * ``"graphml"`` — GraphML XML via
          :class:`cogant.export.graphml.GraphMLExporter`.
        """
        import json as _json

        from cogant.api.bundle import ArtifactKey, _json_default
        from cogant.api.orchestration import (
            program_graph_to_dict,
            translate_source,
        )

        request_id: str = getattr(request.state, "request_id", str(uuid.uuid4()))

        try:
            bundle = await request.state.work.run(
                translate_source,
                body.language,
                body.source_code,
                stages=["ingest", "static", "normalize", "graph"],
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            logger.exception("visualization pipeline failed")
            raise HTTPException(status_code=500, detail="visualization pipeline failed") from exc

        program_graph = bundle.get_artifact(ArtifactKey.PROGRAM_GRAPH)
        if program_graph is None:
            raise HTTPException(
                status_code=500,
                detail="pipeline produced no program graph",
            )

        try:
            if body.format == "mermaid":
                from cogant.viz.mermaid import MermaidGenerator

                diagram = MermaidGenerator().generate_class_diagram(program_graph)
            elif body.format == "json":
                diagram = _json.dumps(
                    program_graph_to_dict(program_graph),
                    sort_keys=True,
                    default=_json_default,
                )
            elif body.format == "graphml":
                from cogant.export.graphml import GraphMLExporter

                diagram = GraphMLExporter(program_graph).export()
            else:  # pragma: no cover - VisualizeRequest constrains the literal
                raise HTTPException(
                    status_code=422,
                    detail=f"unsupported format: {body.format}",
                )
        except HTTPException:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.exception("visualization rendering failed")
            raise HTTPException(status_code=500, detail="visualization rendering failed") from exc

        return VisualizeResponse(
            request_id=request_id,
            diagram=diagram,
            format=body.format,
        )

    @app.get(
        "/api/v1/metrics",
        response_model=MetricsResponse,
        summary="System metrics",
        tags=["api_v1"],
        responses={
            200: {"description": "Current system metrics."},
        },
    )
    async def get_metrics_v1() -> MetricsResponse:
        """Return system metrics: request counts, active sessions, latency.

        Simple metrics suitable for monitoring. For detailed Prometheus
        metrics, use ``GET /metrics``.
        """
        store: _MetricsStore = app.state.metrics
        total_requests = sum(store.requests.values())
        active_sessions: int = getattr(app.state, "active_sessions", 0)

        avg_latency_ms = 0.0
        if store.duration_count:
            total_duration = sum(store.duration_sum.values())
            total_count = sum(store.duration_count.values())
            if total_count > 0:
                avg_latency_ms = (total_duration / total_count) * 1000

        return MetricsResponse(
            requests_total=total_requests,
            active_sessions=active_sessions,
            avg_latency_ms=avg_latency_ms,
        )

    return app


def create_app_from_config(config: ProjectConfig) -> Any:
    """Build the server from the canonical validated project configuration."""
    settings = config.server
    return create_app(
        rate_limit_requests=settings.rate_limit_requests,
        rate_limit_window_s=float(settings.rate_limit_window_seconds),
        rate_limited_paths=settings.rate_limit_paths,
        workspace_root=settings.workspace_root,
        allow_absolute_paths=settings.allow_absolute_paths,
        auth_token=settings.auth_token,
        max_request_bytes=settings.max_request_bytes,
        max_gnn_text_bytes=settings.max_gnn_text_bytes,
        max_archive_bytes=settings.max_archive_bytes,
        max_archive_files=settings.max_archive_files,
        max_concurrent_requests=settings.max_concurrent_requests,
        request_timeout_s=float(settings.request_timeout_seconds),
        bind_host=settings.host,
    )


# ---------------------------------------------------------------------------
# Module-level app instance for uvicorn / docker.
# ---------------------------------------------------------------------------


def _build_default_app() -> Any:
    """Return the app uvicorn serves, honouring the container host and token."""

    return create_app(
        bind_host=os.environ.get("COGANT_BIND_HOST", "127.0.0.1"),
        auth_token=os.environ.get("COGANT_AUTH_TOKEN") or None,
    )


app = _build_default_app()


# ---------------------------------------------------------------------------
# run_server(): convenience entry point matching the package contract.
# ---------------------------------------------------------------------------


def run_server(
    host: str = "127.0.0.1",
    port: int = 8080,
    *,
    workspace_root: str | Path = ".",
    auth_token: str | None = None,
    config: ProjectConfig | None = None,
) -> int:
    """Serve the FastAPI app via uvicorn. Returns a process exit code.

    This is the entry point re-exported by :mod:`cogant.server.__init__`
    so callers can do::

        from cogant.server import run_server
        run_server(host="127.0.0.1", port=8080)

    If FastAPI or uvicorn are not installed the function raises a
    clear :class:`RuntimeError` describing the missing dependency.
    """
    if config is not None:
        built = create_app_from_config(config)
        host = config.server.host
        port = config.server.port
    else:
        built = create_app(
            bind_host=host,
            workspace_root=workspace_root,
            auth_token=auth_token,
        )
    try:
        import uvicorn  # type: ignore[import-not-found]
    except ImportError as exc:  # pragma: no cover - exercised only at runtime
        raise RuntimeError(
            "uvicorn is required to run the COGANT FastAPI server. "
            "Install with `pip install uvicorn`."
        ) from exc

    logger.info("Starting cogant.server on http://%s:%s", host, port)
    uvicorn.run(built, host=host, port=port, log_level="info")
    return 0


__all__ = ["app", "create_app", "create_app_from_config", "run_server"]
