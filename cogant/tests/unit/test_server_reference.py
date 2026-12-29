"""Keep the published API table, examples and startup guidance executable."""

import ast
import json
import re
import shlex
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from cogant.config.schema import ServerConfig
from cogant.server import models
from cogant.server.app import create_app

pytestmark = pytest.mark.unit
PACKAGE = Path(__file__).resolve().parents[2]
REFERENCE = (PACKAGE / "docs/api/server.md").read_text(encoding="utf-8")


def _fields(cell: str) -> set[str]:
    return set(re.findall(r"`(\w+)`", cell))


def test_published_model_stubs_match_required_and_optional_fields() -> None:
    source = (PACKAGE / "py/cogant/server/models.pyi").read_text(encoding="utf-8")
    classes = {node.name: node for node in ast.parse(source).body if isinstance(node, ast.ClassDef)}
    for name in create_app().openapi()["components"]["schemas"]:
        if name in {"HTTPValidationError", "ValidationError"}:
            continue  # Framework-provided models.
        fields = getattr(models, name).model_fields
        declared = {
            item.target.id: item.value is None
            for item in classes[name].body
            if isinstance(item, ast.AnnAssign)
            and isinstance(item.target, ast.Name)
            and item.target.id != "model_config"
        }
        assert declared == {key: field.is_required() for key, field in fields.items()}, name


def test_route_table_matches_openapi_and_untyped_responses() -> None:
    app = create_app()
    schema = app.openapi()
    paths = schema["paths"]
    components = schema["components"]["schemas"]
    rows = re.findall(r"^\| (GET|POST) \| `([^`]+)` \| (.*?) \| (.*?) \|$", REFERENCE, re.M)
    assert {(verb.lower(), path) for verb, path, _, _ in rows} == {
        (verb, path) for path, operations in paths.items() for verb in operations
    }

    # These endpoints build dictionaries directly. Exercise the documented
    # success responses with the shipped minimal model.
    model = (PACKAGE / "examples/zoo/04_pomdp_minimal/model.gnn.md").read_text(encoding="utf-8")
    with TestClient(app) as client:
        ready = client.get("/ready")
        reverse = client.post("/reverse", json={"gnn_text": model})
        assert ready.status_code == 200, ready.text
        assert reverse.status_code == 200, reverse.text
        untyped = {"/ready": ready.json(), "/reverse": reverse.json()}
        assert _fields(REFERENCE.split("Each rule has ", 1)[1].split(".", 1)[0]) == set(
            models.RuleMetadata.model_fields
        )
        for line in client.get("/metrics").text.splitlines():
            if line.startswith("# TYPE "):
                assert f"`{line.split()[2]}`" in REFERENCE

    for verb, path, request, response in rows:
        operation = paths[path][verb.lower()]
        if verb == "POST":
            ref = operation["requestBody"]["content"]["application/json"]["schema"]["$ref"]
            body = components[ref.split("/")[-1]]
            assert _fields(request) == set(body["properties"]), path
            optional = set(re.findall(r"`(\w+)`\?", request))
            assert _fields(request) - optional == set(body["required"]), path
        else:
            assert request == "—", path

        if path in untyped:
            assert _fields(response) == set(untyped[path]), path
        elif path == "/metrics":
            assert response == "Prometheus text"
        else:
            content = operation["responses"]["200"]["content"]
            ref = content["application/json"]["schema"]["$ref"]
            assert _fields(response) == set(components[ref.split("/")[-1]]["properties"]), path


def test_curl_bodies_validate_against_their_request_models() -> None:
    paths = create_app().openapi()["paths"]
    checked = set()
    for line in REFERENCE.replace("\\\n", " ").splitlines():
        if not line.startswith("curl ") or " -d " not in line:
            continue
        args = shlex.split(line)
        path = urlsplit(next(arg for arg in args if arg.startswith("http://"))).path
        payload = args[args.index("-d") + 1]
        body = paths[path]["post"]["requestBody"]["content"]["application/json"]
        model = getattr(models, body["schema"]["$ref"].split("/")[-1])
        model.model_validate(json.loads(payload))
        checked.add(path)
    assert checked == {"/analyze", "/api/v1/roundtrip", "/api/v1/visualize"}


def test_documented_request_budgets_match_server_defaults() -> None:
    defaults = ServerConfig()
    state = create_app().state
    assert state.rate_limiter.max_requests == defaults.rate_limit_requests
    assert state.rate_limiter.window_s == defaults.rate_limit_window_seconds
    rows = re.findall(r"^\| (`[a-z_]+`(?:, `[a-z_]+`)*) \| ([^|]+) \|", REFERENCE, re.M)
    documented = {}
    for fields, values in rows:
        if fields == "`rate_limit_paths`":
            assert set(defaults.rate_limit_paths) == state.rate_limited_paths
            continue
        keys = re.findall(r"`(\w+)`", fields)
        numbers = [int(n.replace(",", "")) for n in re.split(r", | and ", values)]
        documented.update(zip(keys, numbers, strict=True))
    assert documented == {
        key: value
        for key, value in defaults.model_dump().items()
        if key.startswith(("rate_limit_", "max_", "request_timeout_")) and key != "rate_limit_paths"
    }


def test_startup_examples_keep_the_bind_guard_and_container_token() -> None:
    for page in (REFERENCE, (PACKAGE / "docs/faq.md").read_text().split("### 38.", 1)[1]):
        snippets = re.findall(r"```python\n(.*?)```", page, re.S)
        calls = [
            node
            for code in snippets
            for node in ast.walk(ast.parse(code))
            if isinstance(node, ast.Call)
        ]
        assert any(ast.unparse(call.func) == "run_server" for call in calls)
        for call in calls:
            if ast.unparse(call.func) in {"run_server", "uvicorn.run"}:
                args = {kw.arg: ast.literal_eval(kw.value) for kw in call.keywords}
                assert args.get("host", "127.0.0.1") in {"127.0.0.1", "::1", "localhost"}
    docker_runs = [line for line in REFERENCE.splitlines() if line.startswith("docker run ")]
    assert docker_runs
    for line in docker_runs:
        args = shlex.split(line)
        assert args[args.index("-e") + 1] == "COGANT_AUTH_TOKEN"
        assert args[args.index("-p") + 1] == "127.0.0.1:8080:8080"
    assert set(re.findall(r"\bCOGANT_[A-Z_]+\b", REFERENCE)) == {
        "COGANT_BIND_HOST",
        "COGANT_AUTH_TOKEN",
    }


def test_compose_requires_a_nonempty_token_and_publishes_only_on_loopback() -> None:
    compose = (PACKAGE / "docker-compose.yml").read_text(encoding="utf-8")
    # The content gate has the dev extra only. Check the shipped short-form
    # Compose syntax without requiring Docker or a YAML parser.
    tokens = re.findall(r"^ +COGANT_AUTH_TOKEN: *(.*)$", compose, re.M)
    assert len(tokens) == 1
    assert re.fullmatch(r'"\$\{COGANT_AUTH_TOKEN:\?[^}]+\}"', tokens[0])
    ports = re.findall(r"^    ports:\n((?:      [^\n]*\n)+)", compose, re.M)
    assert ports == ['      - "127.0.0.1:8080:8080"\n']


def test_docker_build_excludes_local_environment_files() -> None:
    patterns = (PACKAGE / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert {"**/.env", "**/.env.*", "**/*.env"} <= set(patterns)


def test_server_indexes_link_to_the_http_reference_and_list_real_routes() -> None:
    index = (PACKAGE / "docs/api/README.md").read_text(encoding="utf-8")
    row = next(line for line in index.splitlines() if "](server.md)" in line)
    assert "HTTP" in row and "websocket" not in row.lower()
    readme = (PACKAGE / "README.md").read_text(encoding="utf-8")
    entry = next(item for item in readme.split("\n- ") if "](docs/api/server.md)" in item)
    routes = set(re.findall(r"`(/[^\s`]+)`", entry))
    assert {"/health", "/analyze"} <= routes
    assert routes <= set(re.findall(r"^\| (?:GET|POST) \| `([^`]+)`", REFERENCE, re.M))
