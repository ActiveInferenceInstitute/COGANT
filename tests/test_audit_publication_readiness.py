from __future__ import annotations

import hashlib
import json
import struct
import zlib
from dataclasses import asdict
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from tools.audit_publication_readiness import (
    build_publication_readiness,
    classify_claim_record,
    main,
    render_markdown,
)
from tools.claim_ledger import build_claim_ledger
from tools.manuscript_evidence_audit import build_manuscript_evidence_audit
from tools.manuscript_figure_registry import MANUSCRIPT_FIGURES
from tools.manuscript_review_dashboard import build_review_dashboard
from tools.visualization_quality_audit import (
    _png_chunk,
    build_visualization_quality_audit,
)


def _write_json(path: Path, payload: dict[str, object]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _write_config(root: Path, rel_path: str, date: str = "") -> None:
    path = root / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        'paper:\n'
        '  title: "COGANT: Deterministic Codebase-to-GNN Translation"\n'
        f'  date: "{date}"\n',
        encoding="utf-8",
    )


@cache
def _image() -> bytes:
    width, height = 2240, 1300
    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    row = b"\0" + bytes(x % 256 for x in range(width))
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", header)
        + _png_chunk(b"IDAT", zlib.compress(row * height))
        + _png_chunk(b"IEND", b"")
    )


def _write_figures(root: Path) -> Path:
    images = root / "output/figures"
    images.mkdir(parents=True)
    figures = []
    data = _image()
    for spec in MANUSCRIPT_FIGURES:
        source = root / spec.source
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_bytes(data)
        destination = images / spec.destination
        destination.write_bytes(data)
        artifact = _write_json(root / spec.source_artifact, {"revision": 1})
        artifact_digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
        sidecar = destination.with_suffix(".figure.json")
        metadata = {
            "key": spec.key,
            "source": spec.source,
            "destination": str(destination.relative_to(root)),
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
            "dimensions_px": {"width": 2240, "height": 1300},
            "source_artifact": spec.source_artifact,
            "source_artifact_sha256": artifact_digest,
            "source_artifact_digest": artifact_digest,
            "data_digest_sha256": artifact_digest,
            "render_backend": "matplotlib_native",
            "visual_qa": {"nonblank": True, "color_diversity_ok": True, "min_dimension_ok": True},
        }
        _write_json(sidecar, metadata)
        figures.append({
            **metadata,
            "copied": True,
            "source_artifact_exists": True,
            "metadata_complete": True,
            "metadata_missing": [],
            "min_width_px": spec.min_width_px,
            "min_height_px": spec.min_height_px,
            "destination_figure_sidecar": str(sidecar.relative_to(root)),
            "destination_figure_sidecar_exists": True,
            "figure_metadata": metadata,
        })
    return _write_json(images / "manifest.json", {
        "figures": figures,
        "copied_count": len(figures),
        "missing_count": 0,
        "missing": [],
        "strict_metadata_failure_count": 0,
        "strict_metadata_failures": [],
    })


def _fixture_root(
    tmp_path: Path,
    *,
    source_date: str = "",
    output_date: str = "",
    body: str = "The scope covers {{TEST_COUNT}}, tests in `../cogant/tests/` and pytest.",
) -> Path:
    root = tmp_path / "project"
    _write_config(root, "docs/manuscript/config.yaml", source_date)
    _write_config(root, "output/manuscript/config.yaml", output_date)
    manuscript = root / "docs/manuscript"
    (manuscript / "01_introduction.md").write_text(body, encoding="utf-8")
    output = root / "output"
    records = [asdict(record) for record in build_claim_ledger(manuscript)]
    claims = _write_json(output / "claim_ledger.json", {"record_count": len(records), "records": records})
    evidence = _write_json(
        output / "analysis/manuscript_evidence_audit.json",
        build_manuscript_evidence_audit(manuscript),
    )
    manifest = _write_figures(root)
    visual = _write_json(
        output / "figures/visual_quality_audit.json",
        build_visualization_quality_audit(manifest, root=root),
    )
    _write_json(
        output / "analysis/manuscript_review_dashboard.json",
        build_review_dashboard(
            evidence_path=evidence,
            visual_path=visual,
            claim_path=claims,
            figure_manifest_path=manifest,
        ),
    )
    return root


def _readiness(root: Path) -> dict[str, Any]:
    return build_publication_readiness(root=root, run_external_audits=False)


def test_blank_publication_date_passes_but_skipped_audits_are_incomplete(tmp_path: Path) -> None:
    report = _readiness(_fixture_root(tmp_path))

    assert report["verdict"] == "incomplete"
    assert report["external_audits_enabled"] is False
    date_check = next(check for check in report["checks"] if check["name"] == "publication_date_autofill")
    assert date_check["passed"] is True


def test_fixed_publication_date_blocks_readiness(tmp_path: Path) -> None:
    report = _readiness(_fixture_root(tmp_path, source_date="2026-05-22"))

    assert report["verdict"] == "blocked"
    assert any("fixed publication date" in blocker for blocker in report["blockers"])


def test_actionable_literal_number_blocks_readiness(tmp_path: Path) -> None:
    root = _fixture_root(tmp_path, body="The answer is 42.")

    report = _readiness(root)

    assert report["verdict"] == "blocked"
    assert report["claim_summary"]["unsupported_count"] == 1
    assert report["claim_summary"]["actionable_literal_count"] == 1


def test_incomplete_report_keeps_review_queue_caveat(tmp_path: Path) -> None:
    report = _readiness(_fixture_root(tmp_path, body="The scope covers {{TEST_COUNT}} and pytest."))

    assert report["verdict"] == "incomplete"
    assert "review queue" in report["caveats"][0]
    assert "review queue" in render_markdown(report)


@pytest.mark.parametrize(
    ("path", "field", "value", "check"),
    [
        ("claim_ledger.json", "records", [], "claim_readiness"),
        ("claim_ledger.json", "record_count", 0, "claim_readiness"),
        ("claim_ledger.json", "records", [None], "claim_readiness"),
        ("analysis/manuscript_evidence_audit.json", "sections", [], "manuscript_evidence_audit"),
        ("analysis/manuscript_evidence_audit.json", "summary", {"failed": "bad"}, "manuscript_evidence_audit"),
        ("figures/visual_quality_audit.json", "figures", [], "visual_quality_audit"),
        ("figures/manifest.json", "figures", [], "figure_manifest"),
        ("figures/manifest.json", "missing_count", 1, "figure_manifest"),
        ("analysis/manuscript_review_dashboard.json", "checks", [], "manuscript_review_dashboard"),
        ("analysis/manuscript_review_dashboard.json", "checks", {}, "manuscript_review_dashboard"),
        ("analysis/manuscript_review_dashboard.json", "checks", {"other": True}, "manuscript_review_dashboard"),
        ("analysis/manuscript_review_dashboard.json", "summary", {}, "manuscript_review_dashboard"),
    ],
)
def test_empty_or_inconsistent_evidence_blocks_readiness(
    tmp_path: Path, path: str, field: str, value: object, check: str
) -> None:
    root = _fixture_root(tmp_path)
    target = root / "output" / path
    payload = json.loads(target.read_text())
    payload[field] = value
    _write_json(target, payload)
    report = _readiness(root)
    assert report["verdict"] == "blocked"
    assert any(check in blocker for blocker in report["blockers"])


@pytest.mark.parametrize("name", ["manifest", "visual_quality_audit"])
def test_duplicate_figure_cannot_replace_registered_figure(tmp_path: Path, name: str) -> None:
    root = _fixture_root(tmp_path)
    target = root / f"output/figures/{name}.json"
    payload = json.loads(target.read_text())
    payload["figures"][0] = payload["figures"][1]
    _write_json(target, payload)
    assert _readiness(root)["verdict"] == "blocked"


@pytest.mark.parametrize("file", ["source", "source_artifact", "destination", "destination_figure_sidecar"])
def test_missing_registered_figure_evidence_blocks_readiness(tmp_path: Path, file: str) -> None:
    root = _fixture_root(tmp_path)
    manifest = json.loads((root / "output/figures/manifest.json").read_text())
    (root / manifest["figures"][0][file]).unlink()
    report = _readiness(root)
    assert report["verdict"] == "blocked"
    assert any(MANUSCRIPT_FIGURES[0].key in blocker for blocker in report["blockers"])


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("sha256", "invalid"),
        ("bytes", 0),
        ("source_artifact_digest", "0" * 64),
        ("destination", "output/figures/unregistered.png"),
        ("metadata_complete", False),
    ],
)
def test_invalid_manifest_claims_block_readiness(tmp_path: Path, field: str, value: object) -> None:
    root = _fixture_root(tmp_path)
    path = root / "output/figures/manifest.json"
    manifest = json.loads(path.read_text())
    manifest["figures"][0][field] = value
    _write_json(path, manifest)
    assert _readiness(root)["verdict"] == "blocked"


def test_strict_cli_detects_replaced_png_bytes(tmp_path: Path) -> None:
    root = _fixture_root(tmp_path)
    png = root / "output/figures" / MANUSCRIPT_FIGURES[0].destination
    png.write_bytes(_image()[:-1] + b"x")
    report = tmp_path / "report.json"
    result = main([
        "--root", str(root), "--skip-external-audits", "--strict",
        "--json", str(report), "--markdown", str(tmp_path / "report.md"),
    ])
    assert result == 1
    assert any("sha256" in blocker for blocker in json.loads(report.read_text())["blockers"])


def test_new_manuscript_claim_invalidates_existing_evidence(tmp_path: Path) -> None:
    root = _fixture_root(tmp_path)
    (root / "docs/manuscript/02_new.md").write_text("See [@newCitation].")
    report = _readiness(root)
    assert report["verdict"] == "blocked"
    assert any("claim_readiness" in blocker for blocker in report["blockers"])
    assert any("manuscript_evidence_audit" in blocker for blocker in report["blockers"])


def test_green_totals_cannot_override_failed_individual_checks(tmp_path: Path) -> None:
    root = _fixture_root(tmp_path)
    target = root / "output/figures/visual_quality_audit.json"
    visual = json.loads(target.read_text())
    visual["figures"][0]["checks"]["color"] = False
    _write_json(target, visual)
    report = _readiness(root)
    assert report["verdict"] == "blocked"
    assert any("visual_quality_audit" in blocker for blocker in report["blockers"])


def test_claim_classification_primitives() -> None:
    assert classify_claim_record({"kind": "placeholder", "text": "{{ROUNDTRIP_TARGETS}}"}) == "metric-backed"
    assert classify_claim_record({"kind": "citation", "text": "@fig:graphical-abstract"}) == "artifact-backed"
    assert classify_claim_record({"kind": "citation", "text": "@sec:evaluation"}) == "validator-backed"
    assert classify_claim_record({"kind": "citation", "text": "@def:program-graph"}) == "validator-backed"
    assert (
        classify_claim_record(
            {"kind": "citation", "text": "@prop:fixpoint-termination"}
        )
        == "validator-backed"
    )
    assert classify_claim_record({"kind": "citation", "text": "@friston2010freeEnergy"}) == "citation-backed"
    assert classify_claim_record({"kind": "path", "text": "`../cogant/output/run_manifest.json`"}) == "artifact-backed"
    assert (
        classify_claim_record(
            {
                "kind": "literal_number",
                "text": "0 of 24 is a limitation, not arbitrary-program semantic equivalence.",
                "classification": "metric_or_protocol_context",
            }
        )
        == "boundary/limitation"
    )

@pytest.mark.parametrize("switches", [[], ["--skip-external-audits"]])
def test_strict_cannot_inherit_another_checkout_or_skip_audits(tmp_path: Path, switches: list[str]) -> None:
    root = _fixture_root(tmp_path)
    assert main(["--root", str(root), "--strict", *switches]) == 1
    report = json.loads((root / "output/analysis/publication_readiness.json").read_text())
    assert report["verdict"] == "incomplete"
    assert not report["external_audits_enabled"]
    assert not report["blockers"]
    assert (root / "output/analysis/publication_readiness.md").is_file()
