"""Read only caller-authorized export roots, keeping filesystem work separate."""

from __future__ import annotations

import hashlib
import json
import os
import stat
from pathlib import Path, PurePosixPath
from typing import Any, Literal

type _Record = dict[str, Any]
type _Status = Literal["pass", "fail", "missing"]


def _disk_record(parent: int, parts: tuple[str, ...]) -> _Record:
    """Reproduce Bundle._path_record framing using descriptor-relative reads.

    Opening each component with O_NOFOLLOW avoids check-then-open symlink
    races, including inside directory exports. Reject special entries.
    """
    name = parts[0]
    before = os.stat(name, dir_fd=parent, follow_symlinks=False)
    mode = before.st_mode
    if not stat.S_ISDIR(mode) and (len(parts) > 1 or not stat.S_ISREG(mode)):
        raise ValueError("unsupported export entry")
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    if stat.S_ISDIR(mode):
        flags |= os.O_DIRECTORY
    fd = os.open(name, flags, dir_fd=parent)
    try:
        opened = os.fstat(fd)
        if not os.path.samestat(before, opened) or stat.S_IFMT(mode) != stat.S_IFMT(opened.st_mode):
            raise ValueError("export changed during inspection")
        if len(parts) > 1:
            return _disk_record(fd, parts[1:])
        if stat.S_ISREG(mode):
            with os.fdopen(fd, "rb", closefd=False) as stream:
                digest = hashlib.file_digest(stream, "sha256")
            return {
                "kind": "file",
                "sha256": digest.hexdigest(),
                "size_bytes": os.fstat(fd).st_size,
            }
        digest = hashlib.sha256()
        size = 0
        for child in sorted(os.listdir(fd)):
            member = _disk_record(fd, (child,))
            digest.update(json.dumps([child, member], sort_keys=True).encode() + b"\n")
            size += member["size_bytes"]
        return {"kind": "directory", "sha256": digest.hexdigest(), "size_bytes": size}
    finally:
        os.close(fd)


_STANDARD_EXPORTS = frozenset(
    {
        "program_graph.json",
        "state_space.json",
        "process_model.json",
        "gnn_model.json",
        "gnn_package",
        "rule_evidence_trace.json",
    }
)


def _open_root(root: Path) -> int:
    """Pin one component at a time so even ancestor symlinks are refused."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    anchor, *parts = root.absolute().parts
    parent = os.open(anchor, flags)
    try:
        for part in parts:
            fd = os.open(part, flags, dir_fd=parent)
            os.close(parent)
            parent = fd
        return parent
    except BaseException:
        os.close(parent)
        raise


def check_disk(
    root: Path, exports: dict[PurePosixPath, _Record]
) -> tuple[_Status, int, list[_Record]]:
    """Name known core exports, using inventory positions for private filenames."""
    if (
        os.open not in os.supports_dir_fd
        or os.stat not in os.supports_dir_fd
        or os.listdir not in os.supports_fd
        or not hasattr(os, "O_NOFOLLOW")
    ):
        return "missing", 0, []
    checked = 0
    rows: list[_Record] = []
    try:
        fd = _open_root(root)
        try:
            for position, (path, expected) in enumerate(exports.items(), 1):
                label = path.name if path.name in _STANDARD_EXPORTS else f"Export {position}"
                row: _Record = {
                    "name": label,
                    "status": "missing",
                    "position": position,
                    "expected_sha256": expected["sha256"],
                    "observed_sha256": None,
                }
                rows.append(row)
                try:
                    current = _disk_record(fd, path.parts)
                except (FileNotFoundError, PermissionError):
                    continue
                except (OSError, ValueError, RecursionError):
                    row["status"] = "fail"
                    continue
                checked += 1
                row["observed_sha256"] = current["sha256"]
                row["status"] = (
                    "pass" if all(expected[key] == v for key, v in current.items()) else "fail"
                )
        finally:
            os.close(fd)
    except (FileNotFoundError, PermissionError):
        return "missing", checked, rows
    except (OSError, ValueError, RecursionError):
        return "fail", checked, rows
    if any(r["status"] == "fail" for r in rows):
        return "fail", checked, rows
    return ("pass" if checked == len(exports) else "missing"), checked, rows
