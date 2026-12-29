"""PipelineRunner: Orchestrates all analysis stages in sequence."""

import hashlib
import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cogant.api import orchestration
from cogant.api.bundle import Bundle, StageOutcome, _export_digests
from cogant.config.pipeline import PipelineConfig

logger = logging.getLogger(__name__)


@dataclass
class PipelineResult:
    """Result of a full pipeline run.

    Wraps the output of a complete pipeline execution with timing,
    stage outputs, warnings, and the final bundle.

    Attributes:
        bundle: The final artifact bundle.
        timing: Per-stage timing breakdown in milliseconds.
        stage_outputs: Raw outputs from each executed stage.
        warnings: Non-fatal warnings collected during execution.
        total_duration_ms: Total pipeline duration in milliseconds.
    """

    bundle: Bundle
    timing: dict[str, float] = field(default_factory=dict)
    stage_outputs: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    total_duration_ms: float = 0.0


__all__ = ["PipelineConfig", "PipelineResult", "PipelineRunner"]


class PipelineRunner:
    """
    Orchestrates the full analysis pipeline.

    Pipeline stages:
      1. ingest: Load and parse target codebase
      2. static: Extract static analysis (AST, types)
      3. normalize: Normalize representations
      4. graph: Build program dependency graph
      5. dynamic: Enrich graph with coverage/trace data
      6. translate: Translate to GNN
      7. statespace: Compile state space model
      8. process: Extract process/execution model
      9. export: Export all artifacts
     10. validate: Run validation checks

    Usage:
        runner = PipelineRunner()
        bundle = runner.run("path/to/repo", config)
    """

    def __init__(self) -> None:
        """Initialize pipeline runner."""
        self.stage_handlers: dict[str, Callable[..., Any]] = {
            "ingest": self._stage_ingest,
            "static": self._stage_static,
            "normalize": self._stage_normalize,
            "graph": self._stage_graph,
            "dynamic": self._stage_dynamic,
            "translate": self._stage_translate,
            "statespace": self._stage_statespace,
            "process": self._stage_process,
            "export": self._stage_export,
            "validate": self._stage_validate,
        }

    def run(self, target: str, config: PipelineConfig | None = None) -> Bundle:
        """
        Execute the full pipeline.

        Args:
            target: Path or URL to analyze.
            config: Pipeline configuration.

        Returns:
            Bundle with all artifacts.
        """
        if config is None:
            config = PipelineConfig()

        logger.info(
            "Starting pipeline for target: %s (%d stages, %d skipped)",
            target,
            len(config.stages),
            len(config.skip_stages),
        )

        bundle = Bundle(target=target, metadata={"config": config.model_dump(mode="json")})
        bundle.metadata["version"] = self._package_version()
        contract = self._contract_metadata()
        bundle.metadata.update(contract)
        bundle.metadata["dynamic_evidence"] = self._dynamic_evidence(target, config)
        try:
            from cogant.cache.hasher import hash_repo

            source_path = Path(target).expanduser().resolve()
            if source_path.is_dir():
                bundle.metadata["source_content_digest"] = hash_repo(source_path)
        except (OSError, ValueError):
            # Remote/non-filesystem targets retain their identity without a
            # misleading local content digest.
            pass

        # Incremental-mode pre-flight: try to short-circuit the full run
        # when the caller opted in and a cached bundle is available. On a
        # full cache hit we return the cached bundle unmodified. When
        # sources changed, every stage re-runs over the full snapshot (the
        # cache holds JSON snapshots, with no per-file merge), and
        # the change records are kept under ``bundle.metadata['_incremental']``
        # for reporting.
        if config.incremental_since:
            cache_outcome = self._incremental_preflight(target, bundle, config)
            if cache_outcome == "full_hit":
                logger.info("Incremental mode: full cache hit, returning cached bundle")
                self._record_manifest(bundle)
                return bundle

        # Build the effective skip set. ``skip_dynamic`` acts as a shorthand
        # for adding ``"dynamic"`` to ``skip_stages`` without mutating the
        # caller-provided config object.
        effective_skip: set[str] = set(config.skip_stages)
        if config.skip_dynamic:
            effective_skip.add("dynamic")

        timing: dict[str, float] = {}
        total_start = time.perf_counter()

        # Execute each stage in order
        for stage in config.stages:
            if stage in effective_skip:
                logger.info("Skipping stage: %s", stage)
                if stage == "dynamic" and config.skip_dynamic:
                    bundle.stage_results[stage] = {
                        "type": "dynamic_enrichment",
                        "skipped": True,
                        "reason": "skip_dynamic=True",
                    }
                bundle.stage_outcomes[stage] = StageOutcome.SKIPPED
                timing[stage] = 0.0
                continue

            if stage not in self.stage_handlers:
                error = f"Unknown stage: {stage}"
                logger.error(error)
                bundle.errors.append(error)
                bundle.stage_outcomes[stage] = StageOutcome.FAILED
                timing[stage] = 0.0
                continue

            try:
                logger.info("Running stage: %s", stage)
                stage_start = time.perf_counter()
                handler = self.stage_handlers[stage]
                result = handler(bundle, config)
                if not isinstance(result, dict):
                    raise RuntimeError("stage did not return a result dictionary")
                outcome = self._classify_stage_result(result, config)
                if not config.dry_run:
                    self._require_stage_artifacts(stage, bundle, result)
                    if (
                        stage == "export"
                        and config.layout_output
                        and outcome is StageOutcome.SUCCESS
                    ):
                        orchestration._organize_exports(bundle, Path(config.output_dir))
                        result["artifacts"] = bundle.artifacts["export_paths"]
                        self._require_stage_artifacts(stage, bundle, result)
                stage_duration = time.perf_counter() - stage_start
                timing[stage] = round(stage_duration * 1000, 3)
                bundle.stage_results[stage] = result
                bundle.stage_outcomes[stage] = outcome
                if outcome is StageOutcome.FAILED:
                    bundle.errors.append(f"Stage {stage} reported failure: {result}")
                logger.info(
                    "Stage %s completed in %.1fms",
                    stage,
                    timing[stage],
                )
            except Exception as e:
                error = f"Stage {stage} failed: {str(e)}"
                logger.error(error)
                bundle.errors.append(error)
                bundle.stage_outcomes[stage] = StageOutcome.FAILED
                stage_duration = time.perf_counter() - stage_start
                timing[stage] = round(stage_duration * 1000, 3)
                # Continue to next stage even if one fails
                continue

        self._record_manifest(bundle)

        # Write an incremental-mode cache snapshot at the end of every
        # run that touched real stages. This is the "save" half of the
        # incremental round trip: the very next run against the same
        # target will see this bundle via ``_incremental_preflight``.
        if (
            config.incremental_since
            and not config.dry_run
            and not config.upstream_gnn_pipeline
            and not config.upstream_gnn_validation
        ):
            try:
                self._incremental_cache_save(target, bundle, config)
            except Exception as e:  # pragma: no cover - defensive
                logger.warning("Incremental cache save failed: %s", e)

        total_duration = time.perf_counter() - total_start
        timing["total"] = round(total_duration * 1000, 3)
        bundle.metadata["timing"] = timing

        ran_stages = [s for s in config.stages if s in timing and timing[s] > 0]
        skipped_stages = [s for s in config.stages if s in effective_skip]
        logger.info(
            "Pipeline completed: %d/%d stages ran, %d skipped, %d errors, %.1fms total",
            len(ran_stages),
            len(config.stages),
            len(skipped_stages),
            len(bundle.errors),
            timing["total"],
        )
        return bundle

    @staticmethod
    def _record_manifest(bundle: Bundle) -> None:
        """Keep the returned bundle and cache eligibility in sync with export evidence."""
        manifest = bundle.artifact_manifest()
        bundle.errors[:] = manifest["errors"]
        if manifest["stage_outcomes"].get("export") == StageOutcome.FAILED:
            bundle.stage_outcomes["export"] = StageOutcome.FAILED
        bundle.metadata["stage_outcomes"] = manifest["stage_outcomes"]
        bundle.metadata["artifact_manifest"] = manifest

    @staticmethod
    def _package_version() -> str | None:
        try:
            from cogant import __version__

            return __version__
        except Exception:  # pragma: no cover - defensive import boundary
            return None

    @staticmethod
    def _classify_stage_result(result: dict[str, Any], config: PipelineConfig) -> StageOutcome:
        """Map a stage result to the explicit release-gate vocabulary."""

        if config.dry_run:
            return StageOutcome.SKIPPED
        # An optimistic label cannot erase an adverse validation verdict,
        # parser errors, unavailable dependencies or an explicit skip.
        status = str(result.get("status", "")).lower()
        if status == StageOutcome.FAILED or result.get("passed") is False:
            return StageOutcome.FAILED
        if (
            status == StageOutcome.UNAVAILABLE
            or result.get("unavailable")
            or result.get("available") is False
        ):
            return StageOutcome.UNAVAILABLE
        if (
            status == StageOutcome.PARTIAL
            or result.get("partial")
            or result.get("degraded")
            or result.get("errors")
        ):
            return StageOutcome.PARTIAL
        if status == StageOutcome.SKIPPED or result.get("skipped"):
            return StageOutcome.SKIPPED
        return StageOutcome.SUCCESS

    @staticmethod
    def _require_stage_artifacts(stage: str, bundle: Bundle, result: Any) -> None:
        """Admit actual producer outputs, without requiring unrequested stages."""
        produced = {
            "ingest": ("repo_snapshot",),
            "static": ("parsed_modules_detail",),
            "normalize": ("normalized_facts",),
            "graph": ("_program_graph",),
            "translate": ("_semantic_mappings",),
            "statespace": ("_state_space_model",),
            "process": ("_process_model",),
            "export": ("export_paths",),
        }
        for key in produced.get(stage, ()):
            bundle.get_artifact(key, required=True)
        if stage == "validate" and not isinstance(result.get("passed"), bool):
            raise RuntimeError("validation did not return a boolean verdict")
        if stage == "export":
            paths = bundle.get_artifact("export_paths", required=True)
            if (
                not isinstance(paths, list)
                or not paths
                or paths != result.get("artifacts")
                or any(not Path(path).exists() for path in paths)
            ):
                raise RuntimeError("export did not produce every required artifact")
            if all(
                bundle.get_artifact(key) is not None
                for key in ("_program_graph", "_state_space_model", "_process_model")
            ):
                package = bundle.get_artifact("_gnn_package_dir", required=True)
                if package not in paths or not Path(package).is_dir():
                    raise RuntimeError("export did not produce the required GNN package")

    @classmethod
    def _dynamic_evidence(cls, target: str, config: PipelineConfig) -> dict[str, Any]:
        """Resolve only effective inputs and bind their presence and bytes."""
        if (
            config.dry_run
            or "dynamic" not in config.stages
            or "dynamic" in config.skip_stages
            or config.skip_dynamic
        ):
            return {}
        plugin = config.plugins.get("dynamic", {})
        coverage = config.coverage_path or plugin.get("coverage_path")
        trace = config.trace_path or plugin.get("trace_path")
        if coverage is None:
            candidate = Path(target).expanduser() / ".coverage"
            if candidate.is_file():
                coverage = str(candidate)
        records: dict[str, Any] = {}
        for name, raw_path in (("coverage", coverage), ("trace", trace)):
            if raw_path is None:
                records[name] = {"path": None, "state": "absent"}
                continue
            path = Path(raw_path).expanduser().absolute()
            record = cls._file_observation(path)
            record["resolved_path"] = str(path.resolve())
            if (
                name == "coverage"
                and path.suffix.lower() != ".xml"
                and record["state"] == "present"
            ):
                # SQLite readers consume an existing WAL as well as the main
                # database. Its bytes/presence can change independently.
                record["wal"] = cls._file_observation(Path(str(path.resolve()) + "-wal"))
                if record["wal"]["state"] == "unavailable":
                    record["state"] = "unavailable"
            records[name] = record
        return records

    @staticmethod
    def _file_observation(path: Path) -> dict[str, Any]:
        record: dict[str, Any] = {"path": str(path)}
        try:
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(65_536), b""):
                    digest.update(chunk)
            record.update(state="present", sha256=digest.hexdigest())
        except FileNotFoundError:
            record["state"] = "absent"
        except OSError as exc:
            record.update(state="unavailable", error=type(exc).__name__)
        return record

    @staticmethod
    def _digest_payload(payload: Any) -> str:
        """Hash a canonical JSON representation of a pipeline contract."""
        from cogant.api.bundle import _json_default

        encoded = json.dumps(
            payload,
            default=_json_default,
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
        return hashlib.sha256(encoded).hexdigest()

    @classmethod
    def _contract_metadata(cls) -> dict[str, Any]:
        """Return serializable parser/rule contract metadata."""
        from cogant.parsers.registry import parser_capability_report

        capabilities = parser_capability_report()
        rule_root = Path(__file__).resolve().parents[1] / "translate" / "rules"
        from cogant.cache.hasher import hash_repo

        rule_digest = hash_repo(rule_root, extensions=[".py"])
        return {
            "parser_capabilities": capabilities,
            "parser_digest": cls._digest_payload(capabilities),
            "rule_digest": rule_digest,
        }

    @classmethod
    def _cache_key(
        cls, target: str, config: PipelineConfig, evidence: dict[str, Any] | None = None
    ) -> Any:
        """Build a source/effective-evidence/config/parser/rule-addressed key."""
        from cogant import __version__ as cogant_version
        from cogant.cache.hasher import hash_repo
        from cogant.cache.store import CacheKey

        repo_path = Path(target).expanduser().resolve()
        content_hash = hash_repo(repo_path)
        contract = cls._contract_metadata()
        config_payload = config.model_dump(mode="json")
        # Advance when compiler or exporter behavior changes independently
        # of the package, parser and rule versions. This also invalidates
        # prior snapshots considered for partial incremental reuse.
        config_payload["pipeline_contract_revision"] = 2
        # These values describe this invocation's transport/output context,
        # not the analysis semantics. Excluding them permits a warm cache to
        # be reused when a caller changes only the destination or ref used to
        # discover the delta.
        for ephemeral in (
            "output_dir",
            "cache_dir",
            "incremental_since",
            "verbose",
            "dry_run",
        ):
            config_payload.pop(ephemeral, None)
        # Layout changes the returned export paths. A different upstream
        # destination must also receive its own results, even if it exists.
        if not config.upstream_gnn_pipeline:
            config_payload.pop("upstream_gnn_output_dir", None)
        # Shadowed and disabled evidence is not consumed and cannot invalidate
        # an otherwise identical analysis. Effective paths and presence live
        # with the content digests, not in a second config-path convention.
        config_payload.pop("coverage_path", None)
        config_payload.pop("trace_path", None)
        plugins = config_payload.get("plugins", {})
        dynamic_plugin = plugins.get("dynamic", {})
        dynamic_plugin.pop("coverage_path", None)
        dynamic_plugin.pop("trace_path", None)
        if not dynamic_plugin:
            plugins.pop("dynamic", None)
        config_payload["dynamic_evidence"] = (
            evidence if evidence is not None else cls._dynamic_evidence(target, config)
        )
        return CacheKey(
            repo_path=str(repo_path),
            content_hash=content_hash,
            cogant_version=cogant_version,
            config_digest=cls._digest_payload(config_payload),
            parser_digest=str(contract["parser_digest"]),
            rule_digest=str(contract["rule_digest"]),
        )

    # ------------------------------------------------------------------
    # Incremental-mode helpers
    # ------------------------------------------------------------------

    def _incremental_preflight(self, target: str, bundle: Bundle, config: PipelineConfig) -> str:
        """Inspect the cache and prepare a restricted run.

        Returns one of:

        * ``"full_hit"`` — nothing changed since ``config.incremental_since``
          and a cached bundle was successfully restored onto ``bundle``.
          The caller should return the bundle directly. A cached bundle
          that recorded stage errors, or whose exported artifacts are not
          present in this run's ``output_dir``, is treated as a miss
          instead (see :meth:`_cached_bundle_stale_reason`).
        * ``"partial"`` — a previous snapshot for the same config/contract
          exists but sources changed. The cache stores JSON stage results
          only and there is no per-file merge of graphs or mappings, so the
          caller re-runs every stage over the full snapshot; nothing from
          the cached bundle is restored. The change records are kept on
          ``bundle.metadata['_incremental']`` for reporting.
        * ``"miss"`` — no usable cache entry or no git repo; the caller
          falls back to a full run (incremental stats still recorded).

        ``incremental_stats['files_reparsed']`` counts the files the run
        actually re-analyses: ``0`` on a full hit and ``files_total``
        otherwise. ``files_changed`` counts the source change records
        since ``config.incremental_since``.
        """
        from cogant.cache.store import CacheStore
        from cogant.ingest.files import FileEnumerator
        from cogant.ingest.incremental import IncrementalIngester

        repo_path = Path(target).expanduser().resolve()
        stats: dict[str, Any] = {
            "enabled": True,
            "since": config.incremental_since,
            "files_total": 0,
            "files_reparsed": 0,
            "cache_hit": False,
            "reason": None,
        }
        bundle.metadata["incremental_stats"] = stats

        if not repo_path.is_dir():
            stats["reason"] = "target is not a directory"
            return "miss"

        ingester = IncrementalIngester(repo_path)
        if not ingester.is_git_repo():
            stats["reason"] = "target is not a git repository"
            return "miss"

        if config.dry_run:
            stats["reason"] = "dry run skips cache reuse"
            return "miss"

        # Match the ingest inventory, including mixed languages and ignore rules.
        stats["files_total"] = len(FileEnumerator(repo_path).enumerate())
        stats["files_reparsed"] = stats["files_total"]
        changes = ingester.source_changes_since(config.incremental_since or "HEAD")
        if not ingester.diff_succeeded:
            stats["reason"] = "git diff unavailable; re-analysing the full snapshot"
            return "miss"
        stats["files_changed"] = len(changes)

        # Installed source and the external worker receipts must be qualified
        # on each requested upstream run, even when local inputs are unchanged.
        if config.upstream_gnn_pipeline or config.upstream_gnn_validation:
            stats["reason"] = "requested upstream checks require fresh execution"
            return "miss"

        evidence = bundle.metadata["dynamic_evidence"]
        if any(record["state"] == "unavailable" for record in evidence.values()):
            stats["reason"] = "dynamic evidence is unavailable"
            return "miss"
        try:
            key = self._cache_key(target, config, evidence)
        except (OSError, ValueError):
            stats["reason"] = "source digest unavailable"
            return "miss"
        if key.content_hash != bundle.metadata.get("source_content_digest"):
            stats["reason"] = "source changed during cache lookup"
            return "miss"

        cache_dir = Path(config.cache_dir) if config.cache_dir else None
        store = CacheStore(cache_dir=cache_dir)
        entry = store.get(key)
        if entry is None:
            # A changed content digest should still be able to find the
            # previous snapshot, but only when all other contracts match.
            entry = store.get_latest(
                repo_path=key.repo_path,
                cogant_version=key.cogant_version,
                config_digest=key.config_digest,
                parser_digest=key.parser_digest,
                rule_digest=key.rule_digest,
            )

        if entry is None:
            stats["reason"] = "no cached bundle"
            return "miss"

        if not changes and entry.key.content_hash == key.content_hash:
            # A full hit can reproduce a saved bundle without deserializing
            # arbitrary Python types into the live artifact API.
            cached = entry.stage_results
            stale_reason = self._cached_bundle_stale_reason(cached, config)
            if stale_reason is not None:
                # No stage runs on a full hit, so a cached bundle is only
                # reusable when its outputs are where this run wants them
                # and it did not record stage exceptions.
                stats["reason"] = stale_reason
                return "miss"
            bundle._cached_artifacts = cached["artifacts"]
            bundle._cached_records = cached["artifact_digests"]
            bundle.stage_results.update(cached["stage_results"])
            if "ingest" in bundle.stage_results:
                # A prior run may have reported a delta against a different ref.
                bundle.stage_results["ingest"].pop("incremental", None)
                bundle.stage_results["ingest"]["target"] = target
            bundle.stage_outcomes.update(
                {name: StageOutcome(value) for name, value in cached["stage_outcomes"].items()}
            )
            stats["files_reparsed"] = 0
            stats["cache_hit"] = True
            return "full_hit"

        # Sources changed since the cached snapshot. The cache holds JSON
        # stage results only, so there is nothing to merge the changed
        # files into: every stage re-runs over the full snapshot, and the
        # cached stage results, errors, and outcomes are deliberately not
        # restored (they describe the old sources). The change records are
        # kept for reporting only.
        changed = [
            change.path for change in changes if change.change_type != "D" and change.path.exists()
        ]
        bundle.metadata["_incremental"] = {
            "changed_files": [str(p) for p in changed],
            # Only existing paths can be opened, but removals count too.
            "changed_count": len(changes),
            "change_records": [
                {"path": str(change.path), "change_type": change.change_type} for change in changes
            ],
        }
        stats["reason"] = (
            f"{len(changes)} source change(s) detected; re-analysing the full snapshot"
            if changes
            else "sources differ from the cached snapshot; re-analysing the full snapshot"
        )
        return "partial"

    @staticmethod
    def _cached_bundle_stale_reason(cached: dict[str, Any], config: PipelineConfig) -> str | None:
        """Return why a no-change cached bundle cannot be returned as-is.

        ``output_dir`` is excluded
        from the cache key, and a full hit runs no stage, so the cached
        bundle is only valid when its export already wrote every artifact
        into this run's output directory. A cached run that recorded stage
        exceptions is recomputed rather than replayed, since those failures
        may be environmental (for example an unwritable output path).
        Returns ``None`` when the cached bundle can be reused.
        """
        if cached.get("errors") != []:
            return "cached bundle recorded stage errors; recomputing"
        artifacts = cached.get("artifacts")
        digests = cached.get("artifact_digests")
        if (
            not isinstance(artifacts, dict)
            or not isinstance(digests, list)
            or any(not isinstance(r, dict) or not isinstance(r.get("key"), str) for r in digests)
            or {r["key"] for r in digests} != set(artifacts)
        ):
            return "cached bundle lacks serialized artifact evidence; recomputing"
        outcomes = cached.get("stage_outcomes")
        stage_results = cached.get("stage_results")
        runs = set(config.stages) - set(config.skip_stages)
        if config.skip_dynamic:
            runs.discard("dynamic")
        if (
            not isinstance(outcomes, dict)
            or set(outcomes) != set(config.stages)
            or not isinstance(stage_results, dict)
            or not runs <= stage_results.keys() <= outcomes.keys()
            or any(not isinstance(result, dict) for result in stage_results.values())
            or any(
                value not in (StageOutcome.SUCCESS.value, StageOutcome.SKIPPED.value)
                for value in outcomes.values()
            )
        ):
            return "cached bundle recorded incomplete stages; recomputing"
        if "export" in runs:
            out = Path(config.output_dir).expanduser().resolve()
            export = stage_results.get("export")
            if not isinstance(export, dict) or not export.get("output_dir"):
                return "cached bundle has no export result; recomputing"
            if Path(str(export["output_dir"])).expanduser().resolve() != out:
                return (
                    f"cached export was written to {export['output_dir']}, not {out}; recomputing"
                )
            if not out.is_dir():
                return f"cached export artifacts are missing from {out}; recomputing"
            current = PipelineRunner._export_snapshot(stage_results, config)
            if current is None or current != cached.get("export_snapshot"):
                return "cached export artifacts changed or are missing; recomputing"
        return None

    @staticmethod
    def _export_snapshot(
        stage_results: dict[str, Any], config: PipelineConfig
    ) -> dict[str, Any] | None:
        """Recheck the same final files and directory trees bound by the manifest."""
        paths = (stage_results.get("export") or {}).get("artifacts")
        if not isinstance(paths, list) or not paths:
            return None
        out = Path(config.output_dir).expanduser().resolve()
        try:
            if any(
                not isinstance(raw, str) or out not in Path(raw).resolve().parents for raw in paths
            ):
                return None
        except (OSError, RuntimeError, ValueError):
            return None
        records = _export_digests(paths)
        if any("error" in record for record in records.values()):
            return None
        return records

    def _incremental_cache_save(self, target: str, bundle: Bundle, config: PipelineConfig) -> None:
        """Persist the bundle's stage_results into the incremental cache.

        A bundle that recorded stage errors is not saved, so the last good
        entry for the same key survives and a transient failure is retried
        on the next run instead of being replayed from the cache.

        Preserve the serialized artifacts and their manifest records for
        CLI consumers. Only normal pipeline execution builds live objects.

        ``stage_results`` can contain datetimes and other rich types
        that plain ``json.dump`` rejects. We round-trip through the
        Bundle's own ``_json_default`` to coerce them to JSON-native
        values before handing the dict to the cache store, which
        itself uses plain ``json.dump``.
        """
        import json as _json

        from cogant.api.bundle import _json_default
        from cogant.cache.store import CacheStore

        if bundle.errors:
            logger.info(
                "Incremental cache: not saving a bundle with %d stage error(s)", len(bundle.errors)
            )
            return
        if any(
            outcome not in {StageOutcome.SUCCESS, StageOutcome.SKIPPED}
            for outcome in bundle.stage_outcomes.values()
        ):
            return
        evidence = bundle.metadata["dynamic_evidence"]
        if any(
            record["state"] == "unavailable" for record in evidence.values()
        ) or evidence != self._dynamic_evidence(target, config):
            logger.warning("Incremental cache: dynamic evidence changed; not saving")
            return

        key = self._cache_key(target, config, evidence)
        cache_dir = Path(config.cache_dir) if config.cache_dir else None
        if bundle.metadata.get("source_content_digest") != key.content_hash:
            logger.warning("Incremental cache: source changed during analysis; not saving")
            return
        store = CacheStore(cache_dir=cache_dir)

        safe_results = _json.loads(_json.dumps(bundle.stage_results, default=_json_default))
        safe_errors = list(bundle.errors)
        store.put(
            key,
            {
                "stage_results": safe_results,
                "artifacts": _json.loads(_json.dumps(bundle.artifacts, default=_json_default)),
                "artifact_digests": bundle.metadata["artifact_manifest"]["artifact_digests"],
                "errors": safe_errors,
                "export_snapshot": bundle.metadata["artifact_manifest"]["export_digests"],
                "stage_outcomes": {
                    name: outcome.value for name, outcome in bundle.stage_outcomes.items()
                },
            },
        )

    def _stage_ingest(self, bundle: Bundle, config: PipelineConfig) -> dict[str, Any]:
        """Ingest: Load and parse target codebase."""
        if config.dry_run:
            return {"type": "ingest", "dry_run": True, "target": bundle.target}
        return orchestration.run_ingest(bundle.target, bundle)

    def _stage_static(self, bundle: Bundle, config: PipelineConfig) -> dict[str, Any]:
        """Static analysis: Extract AST, types, symbols."""
        if config.dry_run:
            return {"type": "static_analysis", "dry_run": True}
        return orchestration.run_static(bundle)

    def _stage_normalize(self, bundle: Bundle, config: PipelineConfig) -> dict[str, Any]:
        """Normalize: Unify representations."""
        if config.dry_run:
            return {"type": "normalized", "dry_run": True}
        return orchestration.run_normalize(bundle)

    def _stage_graph(self, bundle: Bundle, config: PipelineConfig) -> dict[str, Any]:
        """Graph: Build program dependency graph."""
        if config.dry_run:
            return {"type": "program_graph", "dry_run": True}
        return orchestration.run_graph(bundle, bundle.target)

    def _stage_dynamic(self, bundle: Bundle, config: PipelineConfig) -> dict[str, Any]:
        """Run dynamic analysis enrichment.

        Resolution order for coverage / trace paths:

        1. Explicit ``config.coverage_path`` / ``config.trace_path`` fields.
        2. ``config.plugins['dynamic']['coverage_path']`` / ``['trace_path']``.
        3. Auto-detection of ``.coverage`` at the target root for coverage.

        When neither path can be resolved, the stage is a no-op and reports
        ``skipped=True`` with ``reason='no dynamic data available'`` so that
        downstream tooling and tests can tell the difference between "ran
        and had nothing to enrich" and "explicitly disabled".
        """
        if config.dry_run:
            return {"type": "dynamic_enrichment", "dry_run": True}

        evidence = bundle.metadata.get("dynamic_evidence")
        if evidence is None:
            evidence = self._dynamic_evidence(bundle.target, config)
            bundle.metadata["dynamic_evidence"] = evidence
        if any(record["state"] == "unavailable" for record in evidence.values()):
            raise OSError("dynamic evidence is unavailable")
        coverage_path = evidence["coverage"]["path"]
        trace_path = evidence["trace"]["path"]

        if coverage_path is None and trace_path is None:
            logger.info("Dynamic stage: no coverage or trace data found; skipping enrichment")
            return {
                "type": "dynamic_enrichment",
                "skipped": True,
                "reason": "no dynamic data available",
                "coverage_nodes_enriched": 0,
                "trace_nodes_enriched": 0,
            }

        bundle.get_artifact("_program_graph", required=True)
        if evidence != self._dynamic_evidence(bundle.target, config):
            raise RuntimeError("dynamic evidence changed before consumption")
        result = orchestration.run_dynamic(
            bundle,
            coverage_path=coverage_path,
            trace_path=trace_path,
        )
        if evidence != self._dynamic_evidence(bundle.target, config):
            raise RuntimeError("dynamic evidence changed during consumption")
        if coverage_path is not None:
            result["coverage_path"] = coverage_path
        if trace_path is not None:
            result["trace_path"] = trace_path
        return result

    def _stage_translate(self, bundle: Bundle, config: PipelineConfig) -> dict[str, Any]:
        """Translate: Convert to GNN representation."""
        if config.dry_run:
            return {"type": "gnn_model", "dry_run": True}
        return orchestration.run_translate(bundle, min_confidence=config.min_confidence)

    def _stage_statespace(self, bundle: Bundle, config: PipelineConfig) -> dict[str, Any]:
        """Statespace: Compile semantic state space."""
        if config.dry_run:
            return {"type": "state_space_model", "dry_run": True}
        return orchestration.run_statespace(bundle, bundle.target)

    def _stage_process(self, bundle: Bundle, config: PipelineConfig) -> dict[str, Any]:
        """Process: Extract execution model."""
        if config.dry_run:
            return {"type": "process_model", "dry_run": True}
        return orchestration.run_process(bundle, bundle.target)

    def _stage_export(self, bundle: Bundle, config: PipelineConfig) -> dict[str, Any]:
        """Export: Write all artifacts to disk."""
        if config.dry_run:
            return {"type": "export", "dry_run": True, "output_dir": config.output_dir}
        if bundle.errors or bundle.pipeline_status in {
            StageOutcome.FAILED,
            StageOutcome.PARTIAL,
            StageOutcome.UNAVAILABLE,
        }:
            raise RuntimeError("cannot export a failed or incomplete pipeline")
        return orchestration.run_export(
            bundle,
            config.output_dir,
            render_visualizations=config.render_visualizations,
        )

    def _stage_validate(self, bundle: Bundle, config: PipelineConfig) -> dict[str, Any]:
        """Validate: Run validation checks."""
        if config.dry_run:
            return {"type": "validation", "dry_run": True, "passed": True}
        if config.upstream_gnn_validation or config.upstream_gnn_pipeline:
            bundle.get_artifact("_gnn_package_dir", required=True)
        upstream_pipeline_dir: Path | None = None
        if config.upstream_gnn_pipeline:
            upstream_pipeline_dir = (
                Path(config.upstream_gnn_output_dir).resolve()
                if config.upstream_gnn_output_dir
                else Path(config.output_dir).resolve() / "upstream_pipeline"
            )
        return orchestration.run_validate(
            bundle,
            upstream_gnn=config.upstream_gnn_validation,
            upstream_pipeline=config.upstream_gnn_pipeline,
            upstream_pipeline_output_dir=upstream_pipeline_dir,
            upstream_pipeline_only_steps=config.upstream_gnn_only_steps,
            upstream_pipeline_skip_steps=list(config.upstream_gnn_skip_steps),
            upstream_pipeline_frameworks=config.upstream_gnn_frameworks,
            upstream_pipeline_llm_model=config.upstream_gnn_llm_model,
        )
