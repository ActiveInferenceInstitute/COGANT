#!/usr/bin/env python3
"""Summarize publication readiness from generated COGANT evidence surfaces."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

if __package__:
    from .claim_ledger import build_claim_ledger
    from .figures.png import _png_dimensions, _sha256_file
    from .manuscript_evidence_audit import build_manuscript_evidence_audit
    from .manuscript_figure_registry import MANUSCRIPT_FIGURES
    from .manuscript_review_dashboard import build_review_dashboard
    from .visualization_quality_audit import build_visualization_quality_audit
else:
    from claim_ledger import build_claim_ledger
    from figures.png import _png_dimensions, _sha256_file
    from manuscript_evidence_audit import build_manuscript_evidence_audit
    from manuscript_figure_registry import MANUSCRIPT_FIGURES
    from manuscript_review_dashboard import build_review_dashboard
    from visualization_quality_audit import build_visualization_quality_audit

PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_ROOT = PROJECT_ROOT / "output"
ANALYSIS_ROOT = OUTPUT_ROOT / "analysis"

DEFAULT_CLAIM_LEDGER = OUTPUT_ROOT / "claim_ledger.json"
DEFAULT_EVIDENCE_AUDIT = ANALYSIS_ROOT / "manuscript_evidence_audit.json"
DEFAULT_VISUAL_QA = OUTPUT_ROOT / "figures" / "visual_quality_audit.json"
DEFAULT_FIGURE_MANIFEST = OUTPUT_ROOT / "figures" / "manifest.json"
DEFAULT_REVIEW_DASHBOARD = ANALYSIS_ROOT / "manuscript_review_dashboard.json"
DEFAULT_JSON_OUTPUT = ANALYSIS_ROOT / "publication_readiness.json"
DEFAULT_MARKDOWN_OUTPUT = ANALYSIS_ROOT / "publication_readiness.md"

FIXED_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
HISTORICAL_FIXED_DATE_RE = re.compile(r"\b(?:2026-05-22|May\s+22(?:nd)?)\b", re.IGNORECASE)
ACTIVE_MANUSCRIPT_PATHS = (
    Path("docs/manuscript"),
    Path("output/manuscript"),
)

SUPPORTED_CLASSES = {
    "metric-backed",
    "artifact-backed",
    "citation-backed",
    "validator-backed",
    "boundary/limitation",
    "unsupported",
}
CLAIM_LEDGER_METRIC_TOKEN_KIND = "place" "holder"

LIMITATION_WORDS = (
    "limitation",
    "bounded",
    "caveat",
    "does not",
    "not evidence",
    "not a benchmark",
    "not semantic equivalence",
    "not arbitrary-program",
    "strict structural isomorphism",
    "role preservation",
)

VALIDATOR_LITERAL_CLASSES = {
    "allowlisted_literal_number",
    "artifact_coordinate",
    "bibliography_entry",
    "code_block",
    "crossref_or_anchor",
    "date_or_version",
    "figure_caption_or_attribute",
    "generated_table_row",
    "inline_code_or_artifact_path",
    "math_notation",
    "metric_placeholder_line",
    "metric_or_protocol_context",
    "ordered_list_marker",
    "ratio_or_path_fragment",
    "section_heading",
    "threshold_phrase",
}


def _utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _read_json(path: Path, issues: list[str], *, required: bool = True) -> dict[str, Any]:
    if not path.exists():
        if required:
            issues.append(f"missing required evidence surface: {path}")
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        issues.append(f"invalid JSON in {path}: {exc}")
        return {}
    if not isinstance(data, dict):
        issues.append(f"expected object JSON in {path}")
        return {}
    return data


def _read_yaml(path: Path, issues: list[str]) -> dict[str, Any]:
    if not path.exists():
        issues.append(f"missing manuscript config: {path}")
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        issues.append(f"invalid YAML in {path}: {exc}")
        return {}
    if data is None:
        return {}
    if not isinstance(data, dict):
        issues.append(f"expected mapping in {path}")
        return {}
    return data


def _relative_to_root(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def _scan_active_date_text(root: Path) -> list[str]:
    issues: list[str] = []
    for rel_dir in ACTIVE_MANUSCRIPT_PATHS:
        scan_dir = root / rel_dir
        if not scan_dir.exists():
            continue
        for path in sorted(scan_dir.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in {".md", ".yaml", ".yml"}:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            for line_no, line in enumerate(text.splitlines(), start=1):
                if HISTORICAL_FIXED_DATE_RE.search(line):
                    rel = _relative_to_root(path, root)
                    issues.append(f"historical fixed publication date text in {rel}:{line_no}")
    return issues


def _date_config_check(root: Path) -> dict[str, Any]:
    issues: list[str] = []
    configs: list[dict[str, Any]] = []
    for rel_path in (Path("docs/manuscript/config.yaml"), Path("output/manuscript/config.yaml")):
        path = root / rel_path
        if not path.exists() and rel_path.parts[0] == "output":
            configs.append(
                {
                    "path": str(rel_path),
                    "status": "not_generated",
                    "paper_date": None,
                    "autofill_enabled": False,
                }
            )
            issues.append(f"generated manuscript config has not been refreshed: {rel_path}")
            continue
        data = _read_yaml(path, issues)
        paper = data.get("paper")
        if not isinstance(paper, dict) or not paper:
            issues.append(f"missing manuscript paper configuration in {rel_path}")
            paper = {}
        date_value = paper.get("date")
        autofill_enabled = date_value in (None, "")
        status = "autofill" if autofill_enabled else "fixed"
        configs.append(
            {
                "path": str(rel_path),
                "status": status,
                "paper_date": None if date_value is None else str(date_value),
                "autofill_enabled": autofill_enabled,
            }
        )
        if not autofill_enabled:
            text = str(date_value)
            if FIXED_DATE_RE.search(text) or text.strip():
                issues.append(
                    f"fixed publication date in {rel_path}: {text!r}; leave paper.date empty for render-time autofill"
                )
    issues.extend(_scan_active_date_text(root))
    return {
        "name": "publication_date_autofill",
        "passed": not issues,
        "configs": configs,
        "issues": issues,
    }


def _citation_class(text: str) -> str:
    citation = text.strip()
    if citation.startswith("@fig:"):
        return "artifact-backed"
    if citation.startswith(
        (
            "@sec:",
            "@tbl:",
            "@eq:",
            "@lst:",
            "@def:",
            "@prop:",
            "@inv:",
            "@conj:",
            "@alg:",
            "@thm:",
        )
    ):
        return "validator-backed"
    return "citation-backed"


def classify_claim_record(record: dict[str, Any]) -> str:
    """Map a claim ledger row to the readiness evidence primitive it requires."""

    kind = str(record.get("kind") or "")
    classification = str(record.get("classification") or "")
    text = str(record.get("text") or "")
    lowered = text.lower()
    if any(word in lowered for word in LIMITATION_WORDS):
        return "boundary/limitation"
    if kind == CLAIM_LEDGER_METRIC_TOKEN_KIND:
        return "metric-backed"
    if kind in {"figure", "path"}:
        return "artifact-backed"
    if kind == "citation":
        return _citation_class(text)
    if kind == "literal_number":
        if classification == "actionable_literal_number":
            return "unsupported"
        if classification in VALIDATOR_LITERAL_CLASSES:
            return "validator-backed"
        return "unsupported"
    if kind == "markdown_link":
        return "artifact-backed"
    return "unsupported"


def _rows(report: dict[str, Any], name: str, issues: list[str]) -> list[dict[str, Any]]:
    rows = report.get(name)
    if not isinstance(rows, list) or not rows or not all(isinstance(row, dict) for row in rows):
        issues.append(f"{name} must be a non-empty list of objects")
        return []
    return rows


def _same_fields(report: dict[str, Any], current: dict[str, Any], *fields: str) -> bool:
    """Compare generated content without timestamps, retaining JSON boolean/number distinctions."""
    return all(
        json.dumps(report.get(name), sort_keys=True) == json.dumps(current[name], sort_keys=True)
        for name in fields
    )


def _claim_readiness(claim_ledger: dict[str, Any], manuscript: Path) -> dict[str, Any]:
    issues: list[str] = []
    records = _rows(claim_ledger, "records", issues)
    try:
        expected = [asdict(record) for record in build_claim_ledger(manuscript)]
        current = {"record_count": len(expected), "records": expected}
        if not _same_fields(claim_ledger, current, "record_count", "records"):
            issues.append("claim records or record_count differ from the current manuscript")
    except (OSError, UnicodeError) as exc:
        issues.append(f"cannot verify manuscript claims: {exc}")
    class_counts: Counter[str] = Counter()
    kind_counts: Counter[str] = Counter()
    unsupported: list[dict[str, Any]] = []
    actionable_literals: list[dict[str, Any]] = []
    for record in records:
        support_class = classify_claim_record(record)
        if support_class not in SUPPORTED_CLASSES:
            support_class = "unsupported"
        class_counts[support_class] += 1
        kind_counts[str(record.get("kind") or "unknown")] += 1
        if support_class == "unsupported":
            unsupported.append(record)
        if record.get("classification") == "actionable_literal_number":
            actionable_literals.append(record)
    return {
        "name": "claim_readiness",
        "passed": not issues and not unsupported and not actionable_literals,
        "issues": issues,
        "record_count": len(records),
        "class_counts": dict(sorted(class_counts.items())),
        "kind_counts": dict(sorted(kind_counts.items())),
        "unsupported_count": len(unsupported),
        "actionable_literal_count": len(actionable_literals),
        "unsupported_examples": unsupported[:10],
        "actionable_literal_examples": actionable_literals[:10],
    }


def _evidence_check(evidence_audit: dict[str, Any], manuscript: Path) -> dict[str, Any]:
    issues: list[str] = []
    sections = _rows(evidence_audit, "sections", issues)
    try:
        current = build_manuscript_evidence_audit(manuscript)
        if not _same_fields(evidence_audit, current, "sections", "summary"):
            issues.append("sections or summary differ from the current manuscript evidence audit")
    except (OSError, UnicodeError) as exc:
        issues.append(f"cannot verify manuscript evidence: {exc}")
    failed = sum(section.get("status") != "pass" for section in sections)
    summary = evidence_audit.get("summary")
    queue = summary.get("review_queue") if isinstance(summary, dict) else None
    review_queue = queue if isinstance(queue, list) else []
    thin_sections = [
        {
            "file": section.get("file"),
            "section": section.get("section"),
            "support_lane_count": section.get("support_lane_count"),
        }
        for section in sections
        if isinstance(section.get("support_lane_count"), int) and section["support_lane_count"] < 3
    ]
    return {
        "name": "manuscript_evidence_audit",
        "passed": not issues and failed == 0,
        "issues": issues,
        "failed": failed,
        "review_queue_count": len(review_queue),
        "review_queue": review_queue[:10],
        "thin_sections": thin_sections[:10],
    }


def _figure_manifest_check(figure_manifest: dict[str, Any], root: Path) -> dict[str, Any]:
    issues: list[str] = []
    figures = _rows(figure_manifest, "figures", issues)
    by_key = {row["key"]: row for row in figures if isinstance(row.get("key"), str)}
    if len(by_key) != len(figures) or by_key.keys() != {spec.key for spec in MANUSCRIPT_FIGURES}:
        issues.append("expected exactly one copy of every registered manuscript figure")
    expected = {
        "copied_count": len(figures),
        "missing_count": 0,
        "missing": [],
        "strict_metadata_failure_count": 0,
        "strict_metadata_failures": [],
    }
    if not _same_fields(figure_manifest, expected, *expected):
        issues.append("inconsistent copy counts, missing figures or strict metadata failures")

    missing_sources: list[str] = []
    missing_metadata: list[str] = []
    # Read only registered paths. A manifest must never choose which bytes prove its own claims.
    for spec in MANUSCRIPT_FIGURES:
        row = by_key.get(spec.key)
        if row is None:
            continue
        destination = Path("output/figures") / spec.destination
        sidecar = destination.with_suffix(".figure.json")
        image = root / destination
        digest = _sha256_file(image)
        dimensions = _png_dimensions(image)
        try:
            byte_count = image.stat().st_size
        except OSError:
            byte_count = 0
        if (
            row.get("copied") is not True
            or row.get("destination") != str(destination)
            or not digest
            or byte_count != row.get("bytes")
            or digest != row.get("sha256")
            or not dimensions
            or dimensions != row.get("dimensions_px")
            or dimensions["width"] < spec.min_width_px
            or dimensions["height"] < spec.min_height_px
        ):
            issues.append(f"{spec.key}: missing or inconsistent publication PNG, dimensions or sha256")
        artifact_digest = _sha256_file(root / spec.source_artifact)
        source = spec.source_for(root)
        if (
            row.get("source") != source
            or _sha256_file(root / source) != digest
            or row.get("source_artifact") != spec.source_artifact
            or row.get("source_artifact_exists") is not True
            or not artifact_digest
            or artifact_digest != row.get("source_artifact_sha256")
            or artifact_digest != row.get("source_artifact_digest")
            or artifact_digest != row.get("data_digest_sha256")
        ):
            missing_sources.append(spec.key)
            issues.append(f"{spec.key}: missing or inconsistent registered source PNG or source artifact")
        metadata = _read_json(root / sidecar, issues)
        if (
            row.get("metadata_complete") is not True
            or row.get("metadata_missing") != []
            or row.get("source_artifact_recency_issues")
            or row.get("destination_figure_sidecar_exists") is not True
            or row.get("destination_figure_sidecar") != str(sidecar)
            or metadata != row.get("figure_metadata")
            or any(
                metadata.get(field) != row.get(field)
                for field in (
                    "key", "source", "destination", "bytes", "sha256", "dimensions_px", "visual_qa",
                    "source_artifact", "source_artifact_sha256", "source_artifact_digest", "data_digest_sha256",
                )
            )
        ):
            missing_metadata.append(spec.key)
            issues.append(f"{spec.key}: missing or inconsistent figure metadata or sidecar")
    return {
        "name": "figure_manifest",
        "passed": not issues,
        "issues": issues,
        "figure_count": len(figures),
        "missing_metadata": missing_metadata[:10],
        "missing_sources": missing_sources[:10],
    }


def _visual_check(visual_qa: dict[str, Any], root: Path, manifest: Path | None) -> dict[str, Any]:
    issues: list[str] = []
    figures = _rows(visual_qa, "figures", issues)
    if manifest is None:
        issues.append("cannot verify visual QA against an invalid figure manifest")
    else:
        try:
            current = build_visualization_quality_audit(manifest, root=root)
            if not _same_fields(visual_qa, current, "figures", "summary"):
                issues.append("figure checks or summary differ from the registered manifest")
        except (OSError, ValueError) as exc:
            issues.append(f"cannot verify visual QA: {exc}")
    failed_figures = [str(row.get("key")) for row in figures if row.get("status") != "pass"]
    missing_metadata = [
        str(row.get("key"))
        for row in figures
        if not isinstance(row.get("checks"), dict) or row["checks"].get("sidecar") is not True
    ]
    return {
        "name": "visual_quality_audit",
        "passed": not issues and not missing_metadata and not failed_figures,
        "issues": issues,
        "failed": len(failed_figures),
        "figure_count": len(figures),
        "failed_figures": failed_figures[:10],
        "missing_metadata": missing_metadata[:10],
    }


def _review_dashboard_check(review_dashboard: dict[str, Any], **inputs: Path) -> dict[str, Any]:
    status = str(review_dashboard.get("status") or "unknown")
    reported = review_dashboard.get("issues")
    issues = list(reported) if isinstance(reported, list) else ["invalid dashboard issues"]
    checks = review_dashboard.get("checks")
    if not isinstance(checks, dict) or not checks or not all(value is True for value in checks.values()):
        issues.append("expected a non-empty set of passing review checks")
    if inputs:
        try:
            current = build_review_dashboard(**inputs)
            if not _same_fields(review_dashboard, current, "checks", "summary"):
                issues.append("dashboard checks or summary differ from the current evidence")
        except (OSError, ValueError) as exc:
            issues.append(f"cannot verify review dashboard: {exc}")
    else:
        issues.append("cannot verify dashboard until underlying evidence passes")
    return {
        "name": "manuscript_review_dashboard",
        "passed": status == "pass" and not issues,
        "status": status,
        "issue_count": len(issues),
        "issues": issues[:10],
        "check_count": len(checks) if isinstance(checks, dict) else 0,
    }


def _tail(text: str, *, max_lines: int = 20) -> str:
    lines = text.splitlines()
    return "\n".join(lines[-max_lines:])


def _run_external_audit(label: str, command: list[str]) -> dict[str, Any]:
    try:
        result = subprocess.run(
            command,
            cwd=PROJECT_ROOT,
            capture_output=True,
            check=False,
            text=True,
        )
    except OSError as exc:
        return {
            "name": label,
            "passed": False,
            "command": command,
            "returncode": None,
            "stdout_tail": "",
            "stderr_tail": str(exc),
        }
    return {
        "name": label,
        "passed": result.returncode == 0,
        "command": command,
        "returncode": result.returncode,
        "stdout_tail": _tail(result.stdout),
        "stderr_tail": _tail(result.stderr),
    }


def _external_checks(*, enabled: bool) -> list[dict[str, Any]]:
    if not enabled:
        return []
    python = sys.executable
    return [
        _run_external_audit(
            "manuscript_claim_scope",
            [python, str(PROJECT_ROOT / "tools" / "audit_manuscript_claim_scope.py")],
        ),
        _run_external_audit(
            "docs_constants",
            [python, str(PROJECT_ROOT / "tools" / "audit_docs_constants.py")],
        ),
    ]


def _collect_blockers(checks: list[dict[str, Any]]) -> list[str]:
    blockers: list[str] = []
    for check in checks:
        if check.get("passed"):
            continue
        name = str(check.get("name") or "unknown_check")
        issues = check.get("issues")
        if isinstance(issues, list) and issues:
            blockers.extend(f"{name}: {issue}" for issue in issues[:10])
        elif name == "claim_readiness":
            blockers.append(
                "claim_readiness failed: "
                f"{check.get('unsupported_count', 0)} unsupported claim(s), "
                f"{check.get('actionable_literal_count', 0)} actionable literal number(s)"
            )
        elif name == "visual_quality_audit":
            blockers.append(
                "visual_quality_audit failed: "
                f"{check.get('failed', 0)} failed figure(s), "
                f"{len(check.get('missing_metadata') or [])} missing metadata item(s)"
            )
        else:
            blockers.append(f"{name} failed")
    return blockers


def _collect_caveats(checks: list[dict[str, Any]]) -> list[str]:
    caveats: list[str] = []
    for check in checks:
        if check.get("name") == "manuscript_evidence_audit":
            review_queue_count = int(check.get("review_queue_count") or 0)
            if review_queue_count:
                caveats.append(
                    f"{review_queue_count} manuscript section(s) remain in the evidence review queue"
                )
            thin_count = len(check.get("thin_sections") or [])
            if thin_count:
                caveats.append(
                    f"{thin_count} section(s) have fewer than three evidence lanes in the audit sample"
                )
    return caveats


def build_publication_readiness(
    *,
    root: Path = PROJECT_ROOT,
    claim_ledger_path: Path | None = None,
    evidence_audit_path: Path | None = None,
    visual_qa_path: Path | None = None,
    figure_manifest_path: Path | None = None,
    review_dashboard_path: Path | None = None,
    run_external_audits: bool = True,
) -> dict[str, Any]:
    """Build the publication readiness report without writing files."""

    root = root.resolve()
    issues: list[str] = []
    claim_ledger_path = claim_ledger_path or root / "output" / "claim_ledger.json"
    evidence_audit_path = evidence_audit_path or root / "output" / "analysis" / "manuscript_evidence_audit.json"
    visual_qa_path = visual_qa_path or root / "output" / "figures" / "visual_quality_audit.json"
    figure_manifest_path = figure_manifest_path or root / "output" / "figures" / "manifest.json"
    review_dashboard_path = review_dashboard_path or root / "output" / "analysis" / "manuscript_review_dashboard.json"

    claim_ledger = _read_json(claim_ledger_path, issues)
    evidence_audit = _read_json(evidence_audit_path, issues)
    visual_qa = _read_json(visual_qa_path, issues)
    figure_manifest = _read_json(figure_manifest_path, issues)
    review_dashboard = _read_json(review_dashboard_path, issues)

    manuscript = root / "docs" / "manuscript"
    manifest_check = _figure_manifest_check(figure_manifest, root)
    evidence_checks = [
        _claim_readiness(claim_ledger, manuscript),
        _evidence_check(evidence_audit, manuscript),
        _visual_check(visual_qa, root, figure_manifest_path if manifest_check["passed"] else None),
        manifest_check,
    ]
    dashboard_inputs = {
        "evidence_path": evidence_audit_path,
        "visual_path": visual_qa_path,
        "claim_path": claim_ledger_path,
        "figure_manifest_path": figure_manifest_path,
    } if all(check["passed"] for check in evidence_checks) else {}
    # Both external scripts bind their own checkout at import time. An audit
    # of another directory must never inherit the local checkout's success.
    external = run_external_audits and root == PROJECT_ROOT.resolve()
    checks = [
        _date_config_check(root),
        *evidence_checks,
        _review_dashboard_check(review_dashboard, **dashboard_inputs),
        *_external_checks(enabled=external),
    ]
    if issues:
        checks.append({"name": "readiness_inputs", "passed": False, "issues": issues})

    blockers = _collect_blockers(checks)
    caveats = _collect_caveats(checks)
    if blockers:
        verdict = "blocked"
    elif not external:
        verdict = "incomplete"
    elif caveats:
        verdict = "ready_with_caveats"
    else:
        verdict = "ready"

    claim_check = next(check for check in checks if check.get("name") == "claim_readiness")
    return {
        "schema_version": 1,
        "generated_at": _utc_now(),
        "verdict": verdict,
        "external_audits_enabled": external,
        "claim_primitives": {
            "metric-backed": "Resolved manuscript metric token or generated metric value.",
            "artifact-backed": "Generated file, figure, manifest entry, or artifact path.",
            "citation-backed": "Bibliographic citation checked by manuscript citation gates.",
            "validator-backed": "Cross-reference, literal-number, or prose pattern covered by validators.",
            "boundary/limitation": "Explicit scope boundary or limitation statement.",
            "unsupported": "No acceptable evidence primitive was found.",
        },
        "inputs": {
            "claim_ledger": str(claim_ledger_path),
            "evidence_audit": str(evidence_audit_path),
            "visual_qa": str(visual_qa_path),
            "figure_manifest": str(figure_manifest_path),
            "review_dashboard": str(review_dashboard_path),
        },
        "checks": checks,
        "claim_summary": {
            "record_count": claim_check.get("record_count", 0),
            "class_counts": claim_check.get("class_counts", {}),
            "kind_counts": claim_check.get("kind_counts", {}),
            "unsupported_count": claim_check.get("unsupported_count", 0),
            "actionable_literal_count": claim_check.get("actionable_literal_count", 0),
        },
        "blockers": blockers,
        "caveats": caveats,
        "recommendation": _recommendation(verdict),
    }


def _recommendation(verdict: str) -> str:
    if verdict == "incomplete":
        return "Run the claim-scope and documentation checks from the target checkout before publication."
    if verdict == "ready":
        return "Publication surfaces are internally consistent under the current generated evidence gates."
    if verdict == "ready_with_caveats":
        return (
            "Publication can proceed only with the listed caveats preserved; do not promote the caveated claims "
            "to benchmark, semantic-equivalence, or arbitrary-program claims."
        )
    return "Do not publish until all blockers are cleared and the report is regenerated."


def write_publication_readiness(report: dict[str, Any], json_path: Path, markdown_path: Path) -> None:
    json_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    markdown_path.write_text(render_markdown(report), encoding="utf-8")


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Publication Readiness",
        "",
        f"- Verdict: `{report.get('verdict')}`",
        f"- Generated: `{report.get('generated_at')}`",
        f"- Claim records: `{report.get('claim_summary', {}).get('record_count', 0)}`",
        "",
        "## Claim Evidence Primitives",
        "",
    ]
    class_counts = report.get("claim_summary", {}).get("class_counts", {})
    for class_name in sorted(SUPPORTED_CLASSES):
        description = report.get("claim_primitives", {}).get(class_name, "")
        count = class_counts.get(class_name, 0)
        lines.append(f"- `{class_name}`: {count} records. {description}")

    blockers = report.get("blockers") or []
    lines.extend(["", "## Blockers", ""])
    if blockers:
        for blocker in blockers:
            lines.append(f"- {blocker}")
    else:
        lines.append("- None.")

    caveats = report.get("caveats") or []
    lines.extend(["", "## Caveats", ""])
    if caveats:
        for caveat in caveats:
            lines.append(f"- {caveat}")
    else:
        lines.append("- None.")

    lines.extend(["", "## Checks", ""])
    for check in report.get("checks", []):
        name = check.get("name", "unknown")
        status = "pass" if check.get("passed") else "fail"
        lines.append(f"- `{name}`: {status}")

    lines.extend(["", "## Recommendation", "", str(report.get("recommendation") or ""), ""])
    return "\n".join(lines)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strict", action="store_true", help="Exit nonzero if readiness is blocked or incomplete.")
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT, help="COGANT project root. External checks require this script’s own checkout.")
    parser.add_argument("--json", type=Path, help="JSON report path.")
    parser.add_argument("--markdown", type=Path, help="Markdown report path.")
    parser.add_argument(
        "--skip-external-audits",
        action="store_true",
        help="Do not invoke claim-scope and docs-constant audit scripts.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    report = build_publication_readiness(
        root=args.root,
        run_external_audits=not args.skip_external_audits,
    )
    analysis = args.root / "output/analysis"
    json_path = args.json or analysis / DEFAULT_JSON_OUTPUT.name
    markdown_path = args.markdown or analysis / DEFAULT_MARKDOWN_OUTPUT.name
    write_publication_readiness(report, json_path, markdown_path)
    print(
        "publication_readiness: "
        f"verdict={report['verdict']} "
        f"blockers={len(report['blockers'])} "
        f"caveats={len(report['caveats'])} "
        f"json={json_path}"
    )
    if args.strict and report["verdict"] not in {"ready", "ready_with_caveats"}:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
