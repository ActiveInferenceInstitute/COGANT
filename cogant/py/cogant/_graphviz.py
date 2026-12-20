"""One DOT rendering policy for SVG and PNG, with optional native bindings."""

from __future__ import annotations

import importlib.metadata
import importlib.util
import json
import shutil
import subprocess
import sys
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from xml.etree import ElementTree


def quote(value: str) -> str:
    """Escape a DOT string, including delimiters, backslashes and line breaks."""
    return json.dumps(value, ensure_ascii=False)


def normalized_id(value: str) -> str:
    return value.replace("-", "_").replace(".", "_").replace("/", "_")


def identifiers(values: Iterable[str]) -> dict[str, str]:
    """Quote even digit-prefixed IDs. Retain original spelling on normalization collisions."""
    normalized = {value: normalized_id(value) for value in values}
    counts = Counter(normalized.values())
    return {
        value: quote(name if counts[name] == 1 else value) for value, name in normalized.items()
    }


def _pygraphviz_package() -> Path | None:
    """Find a distribution with native dot support without importing it in the caller."""
    cwd = Path.cwd().resolve()
    roots = [p for p in sys.path if p and Path(p).is_absolute() and Path(p).resolve() != cwd]
    for dist in importlib.metadata.distributions(name="pygraphviz", path=roots):
        major = (dist.version or "").partition(".")[0]
        if not major.isdecimal() or int(major) < 2:
            continue
        package = Path(str(dist.locate_file("pygraphviz"))).resolve()
        if package.parent != cwd and (package / "__init__.py").is_file():
            return package
    return None


def available() -> bool:
    """A present but broken renderer must fail the render rather than skip it."""
    return shutil.which("dot") is not None or _pygraphviz_package() is not None


def _native_render(package: Path, fmt: str, output: Path) -> None:
    """Load only the selected package in the isolated worker, without altering sys.path."""
    spec = importlib.util.spec_from_file_location("pygraphviz", package / "__init__.py")
    if spec is None or spec.loader is None:
        raise ImportError("Cannot load PyGraphviz")
    module = importlib.util.module_from_spec(spec)
    sys.modules["pygraphviz"] = module
    spec.loader.exec_module(module)
    graph = module.AGraph(string=sys.stdin.buffer.read().decode("utf-8"))
    output.write_bytes(graph.draw(prog="dot", format=fmt))


def _valid_output(path: Path, fmt: str) -> bool:
    if not path.is_file() or path.is_symlink():
        return False
    if fmt == "svg":
        try:
            return ElementTree.parse(path).getroot().tag in {
                "svg",
                "{http://www.w3.org/2000/svg}svg",
            }
        except ElementTree.ParseError:
            return False
    with path.open("rb") as stream:
        header = stream.read(24)
        if not header.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR"):
            return False
        stream.seek(-12, 2)
        return (
            int.from_bytes(header[16:20], "big") > 0
            and int.from_bytes(header[20:24], "big") > 0
            and stream.read() == b"\x00\x00\x00\x00IEND\xae\x42\x60\x82"
        )


def render(source: bytes, output: Path, fmt: Literal["png", "svg"], *, timeout: int) -> None:
    """Publish only fresh Graphviz output, preserving previous files on failure."""
    dot = shutil.which("dot")
    package = None if dot else _pygraphviz_package()
    if not dot and package is None:
        raise RuntimeError("graphviz requires dot or PyGraphviz 2+")
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=output.parent, prefix=".graphviz-") as directory:
            staged = Path(directory) / f"render.{fmt}"
            if dot:
                cmd = [dot, f"-T{fmt}", "-o", str(staged)]
            else:
                cmd = [
                    sys.executable,
                    "-I",
                    "-B",
                    str(Path(__file__).resolve()),
                    str(package),
                    fmt,
                    str(staged),
                ]
            subprocess.run(cmd, input=source, capture_output=True, timeout=timeout, check=True)
            if not _valid_output(staged, fmt):
                raise RuntimeError(f"graphviz did not produce a valid {fmt} file")
            staged.replace(output)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("graphviz rendering timed out") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or b"").decode("utf-8", errors="replace").strip()[-500:]
        raise RuntimeError(f"graphviz rendering failed ({exc.returncode}): {detail}") from exc
    except OSError as exc:
        raise RuntimeError(f"graphviz rendering failed: {exc}") from exc


if __name__ == "__main__":
    _native_render(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]))
