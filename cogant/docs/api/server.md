# FastAPI Server Reference

The packaged server analyzes repositories in a configured workspace, synthesizes
Python packages from GNN Markdown, and reports roundtrip checks. Start it from
the inner `cogant/` directory so the bundled examples are in the workspace.
See [Installation](installation.md) for the package setup. The `server` extra
includes uvicorn.

## Starting the server

### Python

With the server extra installed, run the following in Python. The public
`run_server` entry point passes the same host to the application's authentication
check and to uvicorn.

```python
from cogant.server import run_server

run_server(host="127.0.0.1", port=8080)
```

For a non-loopback host, supply a nonempty `auth_token` argument from your
secret store. If you use `create_app` directly, pass the actual uvicorn host
as `bind_host`. The factory cannot infer a later change to the listening
address. Keep this service on a trusted network and restrict the workspace to
repositories you trust.

### Docker

The image listens on `0.0.0.0` inside the container and requires a token at
startup, even when only the host loopback port is published. Export a secret
as `COGANT_AUTH_TOKEN` in your shell before running either example. Pass it by
name to keep the value out of the command history.

```bash
docker build -t cogant:latest .
docker run --rm -p 127.0.0.1:8080:8080 -e COGANT_AUTH_TOKEN cogant:latest
```

### Docker Compose

```bash
docker compose up --build
```

Compose requires the same environment variable and publishes
`127.0.0.1:8080`. Repository paths are relative to the container's `/app`
workspace. Mount any additional trusted sources beneath that directory.

## Routes

The table lists top-level JSON keys. A question mark marks an optional
request field. Unknown request keys receive HTTP 422. Open `/docs` for the
interactive schema or fetch `/openapi.json`.

| Method | Path | Request fields | Success response fields |
| --- | --- | --- | --- |
| GET | `/health` | — | `status`, `version`, `docs` |
| GET | `/ready` | — | `status`, `version`, `checks` |
| GET | `/metrics` | — | Prometheus text |
| POST | `/analyze` | `repo_path`, `stages`?, `skip_dynamic`? | `nodes`, `edges`, `mappings`, `roles`, `errors`, `pipeline_status` |
| POST | `/reverse` | `gnn_text` | `package_zip_b64`, `file_count`, `cogant_version` |
| POST | `/roundtrip` | `repo_path`, `threshold`? | `roundtrip_status`, `role_preservation_score`, `role_preserved`, `structurally_isomorphic`, `matrix_preserved`, `gnn_sections_preserved`, `generated_code_ok`, `invariants`, `original_roles`, `synthesized_roles`, `threshold`, `errors` |
| GET | `/api/v1/rules` | — | `rules`, `count` |
| POST | `/api/v1/analyze` | `repo_path`, `stages`?, `skip_dynamic`? | `request_id`, `nodes`, `edges`, `mappings`, `roles`, `errors`, `pipeline_status`, `timing` |
| POST | `/api/v1/roundtrip` | `repo_path`, `threshold`? | `request_id`, `roundtrip_status`, `role_preservation_score`, `role_preserved`, `structurally_isomorphic`, `matrix_preserved`, `gnn_sections_preserved`, `generated_code_ok`, `invariants`, `original_roles`, `synthesized_roles`, `threshold`, `errors`, `timing` |
| POST | `/api/v1/visualize` | `source_code`, `language`, `format`? | `request_id`, `diagram`, `format` |
| GET | `/api/v1/metrics` | — | `requests_total`, `active_sessions`, `avg_latency_ms` |

## Examples

These commands target a token-protected server. For the unauthenticated
loopback Python example, omit the `Authorization` header.

### Analysis and roundtrip

```bash
curl -sS http://127.0.0.1:8080/analyze \
  -H "Authorization: Bearer $COGANT_AUTH_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"repo_path":"examples/control_positive/calculator","skip_dynamic":true}'

curl -sS http://127.0.0.1:8080/api/v1/roundtrip \
  -H "Authorization: Bearer $COGANT_AUTH_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"repo_path":"examples/control_positive/calculator","threshold":0.7}'
```

`repo_path` must name an existing directory on the server. Relative paths
resolve beneath `workspace_root`, which defaults to the working directory.
Absolute paths require `allow_absolute_paths=True` and must still resolve
inside the workspace.

Analysis returns a summary with node, edge and mapping counts, a role
histogram, errors and an aggregate pipeline status. Check `pipeline_status`
even on HTTP 200. By default `skip_dynamic` is true. To select stages, pass
`stages` as an array of supported stage names in pipeline order.

Roundtrip compares the original and synthesized results. The role threshold
defaults to 0.7 and ranges from 0 to 1. A `ROLE_PRESERVED` result describes
role overlap alone. Read `structurally_isomorphic` separately, along with the
matrix, section and generated-code checks. The other statuses are
`STRUCTURALLY_ISOMORPHIC`, `DRIFT` and `FAILED`. The v1 analysis and roundtrip
responses add a request ID and `timing.total_ms`.

### Reverse synthesis

Pass the complete text of an exported `model.gnn.md`. This example uses
`jq` to encode newlines and other JSON characters.

```bash
jq -Rs '{gnn_text: .}' < model.gnn.md | \
  curl -sS http://127.0.0.1:8080/reverse \
    -H "Authorization: Bearer $COGANT_AUTH_TOKEN" \
    -H 'Content-Type: application/json' --data-binary @-
```

Decode `package_zip_b64` to obtain the zip archive. The remaining fields give
the file count and producing COGANT version.

### Rules and visualization

```bash
curl -sS http://127.0.0.1:8080/api/v1/rules \
  -H "Authorization: Bearer $COGANT_AUTH_TOKEN" | jq '.rules[].name'

curl -sS http://127.0.0.1:8080/api/v1/visualize \
  -H "Authorization: Bearer $COGANT_AUTH_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"source_code":"def answer():\n    return 42\n","language":"python","format":"mermaid"}'
```

Each rule has `name`, `family`, `description`, `confidence_min` and
`confidence_max`. For visualization, `language` accepts `python`,
`javascript` or `typescript`. The `diagram` field is a string in the requested
format, either `json` (default), `mermaid` or `graphml`.

## Configuration and security

The module-level app `cogant.server.app:app` reads `COGANT_BIND_HOST`
(default `127.0.0.1`) and `COGANT_AUTH_TOKEN` (unset by default). Set the
former to match uvicorn's listening host. These variables configure the
module-level app. For explicit factories, supply parameters directly or
pass a validated `ProjectConfig` to `create_app_from_config` or
`run_server(config=...)`. The default `ServerConfig` port is 8000. The
direct `run_server` default and container port are 8080.

A configured token requires `Authorization: Bearer <token>` on every route
except `/health`, `/ready`, `/metrics`, `/openapi.json` and `/docs` by default.
The app installs no CORS middleware. Configure TLS, allowed browser origins
and any additional access controls at a trusted reverse proxy.

| `ServerConfig` field | Default | Meaning |
| --- | --- | --- |
| `rate_limit_requests`, `rate_limit_window_seconds` | 10, 60 | Accepted requests per client IP per route in a sliding window |
| `rate_limit_paths` | All six POST routes above | Routes subject to rate and concurrency limits |
| `max_concurrent_requests` | 4 | Shared capacity across gated routes |
| `request_timeout_seconds` | 300 | Dispatch timeout after request body collection |
| `max_request_bytes`, `max_gnn_text_bytes` | 2,000,000 and 1,000,000 | Body and inline GNN byte limits |
| `max_archive_bytes`, `max_archive_files` | 25,000,000 and 1,000 | Reverse archive limits |

The limiter, capacity and metrics are local to each server process. A timed-out
request can leave a worker running. Its slot remains occupied until that job
finishes.

## Errors and monitoring

Application errors include `detail`, `error_type` and `request_id`. Common HTTP
statuses are 400 for malformed content length, 401 for missing or invalid
credentials, 403 for prohibited paths, 404 for a missing repository, 413 for
oversized bodies, 422 for invalid input, 429 for rate limiting, 500 for
processing errors, 503 for exhausted capacity and 504 for dispatch timeout.

```bash
curl -sS http://127.0.0.1:8080/health
curl -sS http://127.0.0.1:8080/ready
curl -sS http://127.0.0.1:8080/metrics
curl -sS http://127.0.0.1:8080/api/v1/metrics \
  -H "Authorization: Bearer $COGANT_AUTH_TOKEN"
```

Liveness returns `status` of `ok`. Readiness probes `cogant.api.pipeline`,
`cogant.reverse`, `networkx` and `pydantic`. It returns `ready` with HTTP 200 or
`not_ready` with HTTP 503 and per-dependency results in `checks`.

Prometheus exposes `cogant_http_requests_total`, `cogant_http_errors_total`,
`cogant_http_rate_limited_total`, the `cogant_http_request_duration_seconds`
summary (sum and count), and `cogant_build_info`. The JSON metrics endpoint
reports request count, active gated sessions and mean latency in milliseconds.

## See also

- [Analysis pipeline](overview.md)
- [Complete example](complete_example.md)
- [API stability](api_stability.md)
- [Performance tips](performance_tips.md)
- [Server FAQ](../faq.md#38-how-do-i-run-the-fastapi-server)
