# COGANT TODO

- Status: Active (P0–P5 roadmap below).
- Owner: DAF.
- Reviewed in December 2026. The earlier review log is available with
  `git show f8d78cd1:TODO.md`.

This backlog lists active and upcoming work. Each heading names the taskboard
ID and any execution alias. Keep completed work in Git history, generated
evidence, audit reports and the taskboard.

Status markers:

- `[~]` active work or an unresolved current baseline issue.
- `[ ]` planned work that is not yet started.
- `[!]` blocked work; the blocker is recorded in the item.

Source-of-truth rules:

- Numeric manuscript claims come from
  [`cogant/evaluation/METRICS.yaml`](cogant/evaluation/METRICS.yaml).
- Robustness, held-out, roundtrip, and batch claims come from generated
  artifacts with source/configuration provenance.
- Rendered manuscript outputs and visual QA are release artifacts, not manual
  substitutes for source validation.
- [`tasks.yaml`](tasks.yaml) mirrors the active workstreams and aliases below;
  Git history and task records retain completed work outside this file.

## P0 — Stabilize the current refactor

- [~] **cog-p0 / cog-p0-02 — Make developer and CI environments hermetic.**
  - Priority: P0.
  - Depends on: none.
  - Deliverable: tests use repository-local imports, routine installation is
    independent of the optional upstream GNN checkout, and the upstream smoke
    job is separate and resource-bounded.
  - Acceptance: a clean offline environment collects and runs the documented
    core suite without an unrelated installed `tests` package or upstream
    network access.

## P1 — Canonical public contracts and reliability

- [~] **cog-p1-03 — Fail-closed pipeline contracts.**
  - Priority: P1.
  - Depends on: cog-p1-01, cog-p1-02.
  - Deliverable: stage outcomes (`success`, `partial`, `skipped`, `failed`,
    `unavailable`), required-artifact contracts, and a manifest containing
    source identity, config/parser/rule versions, stage outcomes, artifact
    digests, and reproducibility metadata.
  - Acceptance: validation/publication refuse incomplete bundles and partial
    results cannot be mistaken for valid evidence.

- [~] **cog-p1-04 — Correct incremental execution.**
  - Priority: P1.
  - Depends on: cog-p1-02, cog-p1-03.
  - Deliverable: cache keys based on repository content, config, parser, and
    rule digests, with deletion/rename/corruption handling and atomic writes.
  - Acceptance: fixture tests prove deterministic invalidation and equivalence
    of full and incremental outputs across all supported languages.

- [~] **cog-p1-05 — Versioned server boundary.**
  - Priority: P1.
  - Depends on: cog-p1-03.
  - Deliverable: API v1 request/response/error envelope with bounded bodies and
    archives, safe workspace paths, non-loopback authentication, timeouts,
    cancellation, concurrency/rate limits, and source-safe structured logs.
  - Acceptance: abuse/security tests pass and the default server remains
    local-only until an actual isolation boundary exists.

## P2 — Language and graph semantics

- [~] **cog-p2-01 — Complete graph normalization increments.**
  - Priority: P2.
  - Depends on: cog-p1-02, cog-p1-03.
  - Deliverable: method-receiver-to-class resolution, async-call edge kinds,
    decorator/annotation edges, generated-file detection, and test-only
    `NodeKind.TEST` classification.
  - Acceptance: positive/negative fixtures and graph invariants cover every
    increment without changing unrelated edge semantics.

- [~] **cog-p2-02 — Cross-language fixture matrix.**
  - Priority: P2.
  - Depends on: cog-p2-01.
  - Deliverable: Python, JavaScript, TypeScript, Rust, and Go fixture matrices
    covering positive, negative, fallback, source-span, import/package,
    generated-file, async, decorator, and test-symbol cases.
  - Acceptance: Rust and Go remain marked experimental until evidenced; Java is
    not advertised without a real implementation; every fixture exports mode
    and confidence metadata.

- [~] **cog-p2-03 — Capability-aware evidence.**
  - Priority: P2.
  - Depends on: cog-p1-02, cog-p2-01, cog-p2-02.
  - Deliverable: analysis reports and dashboards containing parser mode,
    confidence, unsupported constructs, skipped files, and degradation reasons.
  - Acceptance: invariants prevent unsupported syntax from silently becoming
    high-confidence graph evidence.

## P3 — Robustness, held-out evidence, and claim governance

- [~] **cog-6 / cog-p3-01 — Extend semantic-preservation robustness.**
  - Priority: P3.
  - Depends on: cog-4, cog-p0, cog-p2-02.
  - Deliverable: equivalent loop/branch rewrites, inlining/outlining variants,
    parser/frontend variation, and canonical JSON/Markdown regeneration.
  - Acceptance: CI regenerates or rejects out-of-date robustness artifacts; negative
    controls fail as expected and robustness audits remain clean.

- [~] **cog-7 / cog-p3-02 — Promote the held-out pilot.**
  - Priority: P3.
  - Depends on: cog-4, cog-6.
  - Deliverable: pinned source refs/digests, licensing and fixture intent,
    split/generator metadata, one additional permissively licensed fixture, and
    metrics/claim freshness integration.
  - Acceptance: held-out output regenerates deterministically, leakage rules are
    recorded, and claim-scope gates reject unsupported score relabelling.

- [ ] **cog-p3-03 — Strengthen semantic oracles.**
  - Priority: P3.
  - Depends on: cog-p2-03, cog-6.
  - Deliverable: edge-kind, matrix-dimension, structural-invariant, behavior-
    oracle where justified, and human-labeled precision/recall checks.
  - Acceptance: role preservation is reported separately from accuracy,
    external validity, and generalization; oracle failures identify their layer.

- [ ] **cog-p3-04 — Stratify evidence and failure modes.**
  - Priority: P3.
  - Depends on: cog-7, cog-p3-03.
  - Deliverable: claim-ledger lanes for in-sample, held-out, synthetic,
    negative-control, and externally validated evidence plus calibration and
    language/transformation failure taxonomy.
  - Acceptance: aggregate scores cannot conceal stratified regressions and no
    manuscript claim exceeds its evidence class.

## P4 — Scale and interoperability

- [~] **cog-p4-01 — Isolated upstream GNN integration.**
  - Priority: P4.
  - Depends on: cog-p1-02, cog-p5-03.
  - Deliverable: pinned optional dependency, bounded checkout/cache, license and
    provenance record, distinct unavailable versus validation-failed results,
    and a PR/push-triggered CI lane that never enters core installation.
  - Acceptance: core install/tests remain independent; upstream failures are
    fail-closed, bounded, and diagnosable.
  - The [conformance job](.github/GNN.md) uses the [reviewed upstream
    pin](.github/gnn-pin.json) on pull requests, pushes and manual dispatch.
    Local conformance passed with `v6.0.0` during the PR 55 review.
    Independent hosted execution and final license review remain open.

- [ ] **cog-p4-02 — Streaming and resource bounds.**
  - Priority: P4.
  - Depends on: cog-p1-03.
  - Deliverable: streaming export, bounded-memory processing, backpressure,
    cancellation, and large-graph benchmark fixtures with machine provenance.
  - Acceptance: documented resource limits hold and outputs match full runs under
    incremental, cancellation, and rerun scenarios.

- [ ] **cog-p4-03 — Monorepo and cross-repository analysis.**
  - Priority: P4.
  - Depends on: cog-p1-03, cog-p4-02.
  - Deliverable: source identity, package boundaries, collision handling,
    repository pinning, and reproducible remote-source manifests.
  - Acceptance: multi-package fixtures preserve identity and cannot merge
    unrelated symbols or silently lose repository provenance.

- [ ] **cog-p4-04 — Python/Rust parity and downstream utility.**
  - Priority: P4.
  - Depends on: cog-p2-03, cog-p4-02.
  - Deliverable: shared semantic parity tests and a separately labeled
    downstream inference/runtime utility evidence track.
  - Acceptance: Rust acceleration remains opt-in until parity passes, and
    downstream utility claims never certify structural translation quality.

- [ ] **cog-p4-05 — Isolation claims.**
  - Priority: P4.
  - Depends on: cog-p1-05, cog-p4-02.
  - Deliverable: threat model, subprocess/filesystem boundary, resource limits,
    and adversarial tests before any sandbox or arbitrary-code claim.
  - Acceptance: no production isolation wording appears until the tested
    boundary is real and the adversarial suite is green.

## P5 — Release, security, documentation, and maintenance

- [~] **cog-m1 / cog-p5-01 — Qualify the release.**
  - Priority: P5.
  - Depends on: cog-5, cog-6, cog-7, cog-8, cog-9, cog-p0, cog-p1-03, cog-p2-03, cog-p3-04, cog-p4-01.
  - Deliverable: a release candidate with regenerated evidence, reviewed
    licensing, source provenance and a complete release report.
  - Acceptance: qualify the candidate with the aggregate gate, including
    required installation, code quality, Rust, reproducibility, manuscript,
    visual QA and publication checks. Resolve the evidence and upstream
    dependencies before release.
  - [`tools/release_gate.py`](tools/release_gate.py) shares its checks with
    [`run_gate.py`](run_gate.py). The local PR 55 run passed all 30 steps.
    That result applies to the reviewed revision only.

- [~] **cog-p5-02 — Documentation truth pass.**
  - Priority: P5.
  - Depends on: cog-p0, cog-p1-01, cog-p2-03.
  - Deliverable: implementation-aligned README, FAQ, configuration, parser,
    evaluation, and security documentation; aspirational claims are labeled.
  - Acceptance: folder-doc, link, docs-constant, and claim-scope audits pass
    against the current code and generated artifacts.

- [~] **cog-p5-03 — Supply-chain and release integrity.**
  - Priority: P5.
  - Depends on: cog-p1-05.
  - Deliverable: OpenAPI checks, dependency/license/SBOM report, reproducible
    wheel checks, package/API version consistency, pinned remote provenance,
    and CI wiring for clean-wheel attribution.
  - Acceptance: release artifacts can be rebuilt and independently attributed
    without network-dependent hidden inputs.
  - [`audit_release_integrity.py`](tools/audit_release_integrity.py) emits
    the report and SBOM, verifies wheel contents and reproducibility, checks
    OpenAPI coverage and compares the optional upstream source with the lock.
    Obtain independent CI evidence and human review of
    [`cogant/LICENSES.md`](cogant/LICENSES.md).

- [~] **cog-p5-04 — Deprecation and maintenance policy.**
  - Priority: P5.
  - Depends on: cog-p1-01, cog-p1-02.
  - Deliverable: one supported interface for configuration and parser selection;
    generated output remains disposable and reproducible.
  - Acceptance: canonical input, rejection controls, and regeneration docs
    remain green after interface retirement.

## Execution order

1. Verify offline core execution.
2. Complete pipeline, cache and server contracts.
3. Complete language and graph fixtures and capability-aware reporting.
4. Finish robustness and held-out evidence gates without widening claims.
5. Qualify scale and upstream integration independently.
6. Regenerate publication artifacts and run the aggregate gate for the release candidate.
