#!/usr/bin/env python3
"""Run COGANT's aggregate engineering, evidence, and publication gate.

The gate is intentionally fail-closed.  It does not regenerate source-of-truth
artifacts implicitly: freshness checks prove that metrics and generated
manuscript outputs were regenerated deliberately before release.

Run from the COGANT project root::

    uv run python tools/release_gate.py

Use ``--dry-run`` to inspect the exact commands, or ``--skip-tests`` for a
fast local audit while iterating on generated artifacts.  A skipped check is
recorded as skipped and is never reported as a pass.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INNER = ROOT / "cogant"
REPORT_PATH = ROOT / "output" / "reports" / "release_gate.json"


# Direct script execution must import the same anchored command owner, not the
# compatibility shell's environment or a caller's unrelated run_gate module.
sys.path.insert(0, str(ROOT))
from run_gate import PACKAGE_COVERAGE_MIN, Step, build_release_steps


@dataclass
class GateResult:
    name: str
    status: str
    returncode: int | None
    duration_seconds: float
    command: list[str]
    output_tail: str
    evidence: dict | None = None


def _run_step(name: str, step: Step) -> GateResult:
    started = time.perf_counter()
    environment = os.environ.copy()
    environment.update(step.env)
    try:
        completed = subprocess.run(
            list(step.argv),
            cwd=step.cwd,
            env=environment,
            capture_output=True,
            text=True,
            timeout=step.timeout,
            check=False,
        )
        output = (completed.stdout + completed.stderr).strip()
        return GateResult(
            name=name,
            status="passed" if completed.returncode == 0 else "failed",
            returncode=completed.returncode,
            duration_seconds=round(time.perf_counter() - started, 3),
            command=list(step.argv),
            output_tail=output[-4_000:],
        )
    except subprocess.TimeoutExpired as exc:
        output = str(exc.output or "")
        return GateResult(
            name=name,
            status="timed_out",
            returncode=None,
            duration_seconds=round(time.perf_counter() - started, 3),
            command=list(step.argv),
            output_tail=output[-4_000:],
        )
    except OSError as exc:
        return GateResult(
            name=name,
            status="unavailable",
            returncode=None,
            duration_seconds=round(time.perf_counter() - started, 3),
            command=list(step.argv),
            output_tail=f"{type(exc).__name__}: {exc}",
        )


def _package_evidence(coverage: Path, junit: Path) -> dict:
    """Read only files produced by this invocation, even after an earlier pass."""
    data = coverage.read_bytes()
    report = json.loads(data)
    totals = report["totals"]
    percent = totals["percent_covered"]
    if (
        type(percent) not in (int, float)
        or not PACKAGE_COVERAGE_MIN <= percent <= 100
        or type(totals["num_statements"]) is not int
        or totals["num_statements"] <= 0
        or not isinstance(report["files"], dict)
        or not report["files"]
    ):
        raise ValueError("missing or insufficient package coverage")
    receipt = junit.read_bytes()
    cases = ET.fromstring(receipt).findall(".//testcase")
    skipped = sum(case.find("skipped") is not None for case in cases)
    if len(cases) <= skipped or any(
        case.find("failure") is not None or case.find("error") is not None
        for case in cases
    ):
        raise ValueError("package test receipt contains failures or no passing tests")
    return {
        "coverage_sha256": hashlib.sha256(data).hexdigest(),
        "junit_sha256": hashlib.sha256(receipt).hexdigest(),
        "percent_covered": percent,
        "passed": len(cases) - skipped,
        "skipped": skipped,
    }


def _run_package_tests(step: Step) -> GateResult:
    # A prior coverage report must never stand in for a missing new one.
    prefix = "--cov-report=json:"
    (option,) = (arg for arg in step.argv if arg.startswith(prefix))
    destination = Path(option.removeprefix(prefix))
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as workspace:
        coverage = Path(workspace) / "coverage.json"
        junit = Path(workspace) / "tests.xml"
        argv = tuple(
            f"{prefix}{coverage}" if arg == option else arg for arg in step.argv
        ) + (f"--junitxml={junit}",)
        result = _run_step("package-tests", replace(step, argv=argv))
        if result.status != "passed":
            return result
        try:
            result.evidence = _package_evidence(coverage, junit)
            junit.replace(destination.with_name("package_tests.xml"))
            coverage.replace(destination)
        except (OSError, ValueError, TypeError, KeyError, ET.ParseError) as exc:
            result.status = "failed"
            result.output_tail += f"\nInvalid package test evidence: {exc}"
        return result


def run_gate(
    *, include_tests: bool = True, dry_run: bool = False
) -> tuple[list[GateResult], bool]:
    results: list[GateResult] = []
    if not include_tests:
        results.append(
            GateResult("package-tests", "skipped", None, 0.0, [], "--skip-tests")
        )
    for name, step in build_release_steps(include_tests=include_tests):
        printable = shlex.join(step.argv)
        print(f"[gate] {name}: {printable}")
        if dry_run:
            results.append(
                GateResult(name, "skipped", None, 0.0, list(step.argv), "dry-run")
            )
            continue
        result = (
            _run_package_tests(step)
            if name == "package-tests"
            else _run_step(name, step)
        )
        results.append(result)
        print(f"[gate] {name}: {result.status} ({result.duration_seconds:.1f}s)")
        if result.status != "passed":
            print(result.output_tail, file=sys.stderr)
            # Stop at the first failed required gate. Later checks would be
            # misleading because their inputs may already be invalid.
            break
    if dry_run:
        return results, False
    return results, bool(results) and all(
        result.status == "passed" for result in results
    )


def _source_state() -> dict:
    """Observe the owning checkout without changing its index."""

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "--no-optional-locks", "-C", str(ROOT), *args],
            check=True,
            text=True,
            capture_output=True,
            timeout=60,
        ).stdout.strip()

    try:
        if Path(git("rev-parse", "--show-toplevel")).resolve() != ROOT.resolve():
            raise ValueError("release root is not the repository root")
        head, tree = (
            git("rev-parse", "--verify", "HEAD^{commit}"),
            git("rev-parse", "HEAD^{tree}"),
        )
        dirty = git(
            "status",
            "--porcelain=v1",
            "--untracked-files=normal",
            "--ignore-submodules=none",
        )
        if git("rev-parse", "HEAD") != head:
            raise ValueError("HEAD changed during source inspection")
        return {"head": head, "tree": tree, "clean": not dirty}
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return {"clean": False, "error": str(exc)}


def _write_report(
    results: list[GateResult],
    overall_pass: bool,
    *,
    before: dict | None = None,
    after: dict | None = None,
    running: bool = False,
) -> None:
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    stable = bool(before and before.get("clean") and before == after)
    if running:
        status = "running"
    elif results and all(result.status == "skipped" for result in results):
        status = "dry_run"
    elif not results or any(
        result.status not in {"passed", "skipped"} for result in results
    ):
        status = "failed"
    elif any(result.status == "skipped" for result in results):
        status = "incomplete"
    else:
        status = "passed" if overall_pass and stable else "failed"
    payload = {
        "schema_version": "2.0",
        "generated_at": datetime.now(UTC).isoformat(),
        "root": str(ROOT),
        "source": {"before": before, "after": after, "clean_and_unchanged": stable},
        "overall": status,
        "results": [asdict(result) for result in results],
    }
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=REPORT_PATH.parent, delete=False
        ) as stream:
            temporary = Path(stream.name)
            json.dump(payload, stream, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, REPORT_PATH)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--skip-tests", action="store_true", help="Skip the full package test stage"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Print commands without executing them"
    )
    args = parser.parse_args(argv)

    # Supersede an older pass even when a long-running check is interrupted.
    _write_report([], False, running=True)
    before = _source_state()
    results, overall_pass = run_gate(
        include_tests=not args.skip_tests, dry_run=args.dry_run
    )
    after = _source_state()
    if (
        not args.dry_run
        and not args.skip_tests
        and (not before["clean"] or before != after)
    ):
        print(
            "release_gate: require a clean, unchanged Git checkout before and after testing",
            file=sys.stderr,
        )
        overall_pass = False
    _write_report(results, overall_pass, before=before, after=after)
    verdict = "DRY RUN" if args.dry_run else "PASS" if overall_pass else "FAIL"
    print(f"release_gate: {verdict} ({REPORT_PATH})")
    return 0 if args.dry_run or overall_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
