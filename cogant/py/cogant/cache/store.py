"""Content-addressed result cache backed by JSON files.

Storage layout::

    <cache_dir>/<key_digest[:2]>/<key_digest>.json

Thread safety for concurrent reads is achieved via atomic writes
(write-to-temp then rename) and tolerant reads.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_DEFAULT_TTL_SECONDS: int = 7 * 24 * 60 * 60  # 7 days


def get_cache_dir() -> Path:
    root = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    if not root.is_absolute():
        root = Path.home() / ".cache"
    return root / "cogant"


@dataclass(frozen=True)
class CacheKey:
    """Uniquely identifies a cached analysis result."""

    repo_path: str
    content_hash: str  # SHA-256 of relevant source contents
    cogant_version: str
    config_digest: str = ""
    parser_digest: str = ""
    rule_digest: str = ""


@dataclass
class CacheEntry:
    """A single cached result."""

    key: CacheKey
    created_at: str  # ISO 8601
    stage_results: dict[str, Any]
    hit: bool = False


class CacheStore:
    """Filesystem-backed content-addressed cache.

    Parameters
    ----------
    cache_dir:
        Root directory for cache files. Defaults to ``~/.cache/cogant``.
    ttl_seconds:
        Time-to-live for cache entries in seconds. Defaults to 7 days.
    """

    def __init__(
        self,
        cache_dir: Path | None = None,
        ttl_seconds: int = _DEFAULT_TTL_SECONDS,
    ) -> None:
        self._dir = cache_dir or get_cache_dir()
        self._ttl = ttl_seconds
        self._hits = 0
        self._misses = 0

    # -- public API ----------------------------------------------------------

    def get(self, key: CacheKey) -> CacheEntry | None:
        """Retrieve a cached entry, or ``None`` on miss / expiry."""
        entry = self._read(self._path_for(key))
        if entry is None or entry.key != key:
            self._misses += 1
            return None
        entry.hit = True
        self._hits += 1
        return entry

    def _read(self, path: Path) -> CacheEntry | None:
        """Apply the same admission checks to exact and prior-snapshot lookups."""
        try:
            if not path.is_file() or path.is_symlink() or path.parent.is_symlink():
                return None
            entry = self._deserialize(json.loads(path.read_text(encoding="utf-8")))
            if path != self._path_for(entry.key) or self._is_expired(entry):
                return None
            return entry
        except (OSError, KeyError, TypeError, ValueError, OverflowError, RecursionError):
            # Invalid UTF-8, malformed records and older cache formats must
            # cause a recomputation, never fail the analysis itself.
            return None

    def get_latest(
        self,
        *,
        repo_path: str,
        cogant_version: str,
        config_digest: str = "",
        parser_digest: str = "",
        rule_digest: str = "",
    ) -> CacheEntry | None:
        """Return the newest valid entry for a contract, regardless of content.

        Incremental analysis needs the prior source snapshot when the current
        content digest has changed.  The exact ``get`` path remains
        content-addressed; this lookup is deliberately constrained by every
        non-content contract component so a result from a different config,
        parser, rule set, package version, or repository cannot be reused.
        """
        # A cache can hold many complete graph snapshots. Keep only the
        # newest match and ignore JSON outside the sharded store.
        latest: CacheEntry | None = None
        for path in self._entry_paths():
            entry = self._read(path)
            if entry is None:
                continue
            key = entry.key
            if (
                key.repo_path == repo_path
                and key.cogant_version == cogant_version
                and key.config_digest == config_digest
                and key.parser_digest == parser_digest
                and key.rule_digest == rule_digest
            ):
                if latest is None or entry.created_at > latest.created_at:
                    latest = entry
        if latest is None:
            self._misses += 1
            return None
        latest.hit = True
        self._hits += 1
        return latest

    def put(self, key: CacheKey, stage_results: dict[str, Any]) -> CacheEntry:
        """Store *stage_results* under *key* and return the new entry."""
        entry = CacheEntry(
            key=key,
            created_at=datetime.now(UTC).isoformat(),
            stage_results=stage_results,
        )
        path = self._path_for(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.parent.is_symlink():
            raise OSError("cache shard must be a directory, not a symlink")

        # Atomic write: temp file in same dir, then rename. fsync before
        # rename so a crash cannot leave a zero-length/incomplete entry that
        # later fools a ``get_latest`` scan (reads already treat corrupt
        # entries as misses, but fsync keeps the on-disk TTL/contract honest).
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self._serialize(entry), f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, str(path))
        except BaseException:
            # Clean up temp on failure.
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

        return entry

    def invalidate(self, key: CacheKey) -> bool:
        """Remove the entry for *key*. Returns ``True`` if it existed."""
        path = self._path_for(key)
        if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
            return False
        try:
            path.unlink()
        except FileNotFoundError:
            return False
        return True

    def _entry_paths(self) -> Iterator[Path]:
        """Only visit files in the store's namespace, even in a shared directory."""
        for shard in self._dir.glob("[0-9a-f][0-9a-f]"):
            if shard.is_symlink() or not shard.is_dir():
                continue
            for path in shard.glob(f"{shard.name}*.json"):
                if (
                    re.fullmatch(r"[0-9a-f]{64}", path.stem)
                    and not path.is_symlink()
                    and path.is_file()
                ):
                    yield path

    def clear(self) -> int:
        """Remove cached entries and their empty shards. Return the count removed."""
        count = 0
        shards: set[Path] = set()
        for path in self._entry_paths():
            try:
                path.unlink()
            except FileNotFoundError:
                continue
            shards.add(path.parent)
            count += 1
        for shard in shards:
            try:
                shard.rmdir()
            except OSError:
                # Concurrent writers or unrelated files may still need this shard.
                continue
        return count

    def stats(self) -> dict[str, Any]:
        """Return cache statistics."""
        entries = 0
        total_bytes = 0
        for path in self._entry_paths():
            try:
                total_bytes += path.stat().st_size
            except FileNotFoundError:
                continue
            entries += 1

        total_requests = self._hits + self._misses
        return {
            "entries": entries,
            "total_size_bytes": total_bytes,
            "hits": self._hits,
            "misses": self._misses,
            "hit_rate": self._hits / total_requests if total_requests else 0.0,
        }

    # -- internal helpers ----------------------------------------------------

    def _path_for(self, key: CacheKey) -> Path:
        identity = "\0".join(
            (
                key.repo_path,
                key.content_hash,
                key.cogant_version,
                key.config_digest,
                key.parser_digest,
                key.rule_digest,
            )
        ).encode()
        h = hashlib.sha256(identity).hexdigest()
        return self._dir / h[:2] / f"{h}.json"

    def _is_expired(self, entry: CacheEntry) -> bool:
        created = datetime.fromisoformat(entry.created_at)
        age = (datetime.now(UTC) - created).total_seconds()
        return age < 0 or age > self._ttl

    @staticmethod
    def _checksum(payload: dict[str, Any]) -> str:
        """Detect accidental damage even when the JSON still parses."""
        body = json.dumps(payload, separators=(",", ":")).encode()
        return hashlib.sha256(body).hexdigest()

    @classmethod
    def _serialize(cls, entry: CacheEntry) -> dict[str, Any]:
        payload = {
            "key": asdict(entry.key),
            "created_at": entry.created_at,
            "stage_results": entry.stage_results,
        }
        return {**payload, "checksum": cls._checksum(payload)}

    @classmethod
    def _deserialize(cls, data: dict[str, Any]) -> CacheEntry:
        payload = {k: data[k] for k in ("key", "created_at", "stage_results")}
        if not isinstance(data["stage_results"], dict):
            raise ValueError("invalid cache payload")
        if data["checksum"] != cls._checksum(payload):
            raise ValueError("invalid cache checksum")
        return CacheEntry(
            key=CacheKey(**data["key"]),
            created_at=data["created_at"],
            stage_results=data["stage_results"],
        )
