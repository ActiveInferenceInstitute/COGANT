"""Regression test for the top-level Typer command surface.

The CLI exposes a fixed surface of subcommands documented in
``cogant/docs/cli/commands.md`` and ``docs/manuscript/03_api_and_workflows.md``.
This test guards against accidental drift in either direction (a command
silently dropped, or a new one added without updating the docs) by
asserting the exact count and comparing the command index to the live registry.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import typer
from typer.main import get_command
from typer.testing import CliRunner

from cogant.cli.main import app

pytestmark = pytest.mark.unit

EXPECTED_COMMAND_COUNT = 31
REQUIRED_COMMANDS = {
    "finite",
    "infer",
    "inspect-run",
    "reverse",
    "roundtrip",
    "upstream-gnn",
    "translate",
    "validate",
}


def _registered_command_names() -> set[str]:
    """Enumerate top-level command names as Click sees them after Typer wires
    the Typer app into a Click MultiCommand."""
    click_cmd = get_command(app)
    if not hasattr(click_cmd, "commands"):
        raise AssertionError("Typer app did not produce a Click group")
    return set(click_cmd.commands.keys())  # type: ignore[attr-defined]


def test_top_level_command_count() -> None:
    names = _registered_command_names()
    assert len(names) == EXPECTED_COMMAND_COUNT, (
        f"expected exactly {EXPECTED_COMMAND_COUNT} top-level commands, "
        f"found {len(names)}: {sorted(names)}"
    )


def test_required_commands_present() -> None:
    names = _registered_command_names()
    missing = REQUIRED_COMMANDS - names
    assert not missing, f"missing required commands: {sorted(missing)}"


def test_typer_app_imports_cleanly() -> None:
    assert isinstance(app, typer.Typer)


def _option_names(name: str) -> set[str]:
    """Return the set of long option flags (e.g. ``--output``) registered on
    the named subcommand. Introspecting Click's parameter list avoids the
    line-wrapping fragility of parsing ``--help`` output (which depends on
    ``$COLUMNS`` and Rich's terminal-width detection)."""
    click_cmd = get_command(app)
    sub = click_cmd.commands[name]  # type: ignore[attr-defined]
    flags: set[str] = set()
    for param in sub.params:
        for opt in getattr(param, "opts", []) or []:
            if opt.startswith("--"):
                flags.add(opt)
    return flags


def test_reverse_subcommand_signature_preserved() -> None:
    """The ``reverse`` command must expose its real options after the
    decorator-form rewrite (regression test for typer + functools.wraps)."""
    runner = CliRunner()
    result = runner.invoke(app, ["reverse", "--help"])
    assert result.exit_code == 0
    flags = _option_names("reverse")
    assert "--output" in flags, f"reverse missing --output; got {sorted(flags)}"
    assert "--json" in flags, f"reverse missing --json; got {sorted(flags)}"


def test_roundtrip_subcommand_signature_preserved() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["roundtrip", "--help"])
    assert result.exit_code == 0
    flags = _option_names("roundtrip")
    assert "--threshold" in flags, f"roundtrip missing --threshold; got {sorted(flags)}"


def test_inspect_run_flags() -> None:
    assert {
        "--format",
        "--output",
        "--strict",
        "--against",
        "--check-exports",
        "--baseline-exports",
        "--fail-on-change",
    } <= _option_names("inspect-run")


def test_command_index_documents_each_registered_name_once() -> None:
    index = Path(__file__).resolve().parents[2] / "docs/cli/command_index.md"
    rows = re.findall(r"^\| `([a-z-]+)` \|", index.read_text(encoding="utf-8"), re.MULTILINE)
    assert sorted(rows) == sorted(_registered_command_names())
