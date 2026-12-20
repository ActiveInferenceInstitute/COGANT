"""Lower the GNN structural plan to Python for independent static re-extraction.

These declarations express the recorded effects, not the source algorithms.
The conventional runnable matrix package remains a separate output. Neither
imports nor tests from this projection are executed by the verifier.
"""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from textwrap import indent

from cogant.reverse.structure import Structure, read_structure


def _relative_import(source: str, target: str) -> str:
    """Return a package-relative module reference from two validated paths."""
    package = source.split("/")[:-1]
    path = target[:-3].split("/")
    if path[-1] == "__init__":
        path.pop()
    shared = 0
    while shared < min(len(package), len(path)) and package[shared] == path[shared]:
        shared += 1
    return "." * (1 + len(package) - shared) + ".".join(path[shared:])


class _Module:
    def __init__(self, plan: Structure, index: int) -> None:
        self.plan = plan
        self.nodes = plan.declarations
        self.index = index
        self.path = self.nodes[index].module
        self.imports: dict[str, set[str]] = {
            self.nodes[i].module: set() for i in plan.relations[index]["imports"]
        }
        self.dataclass = False

    def _reference(self, index: int) -> str:
        node = self.nodes[index]
        if node.kind == "method":
            return self._reference(self.plan.parent[index]) + "." + node.name
        if node.module == self.path:
            return node.name
        alias = f"_ref_{index}"
        self.imports.setdefault(node.module, set()).add(f"{node.name} as {alias}")
        return alias

    def _definition(self, i: int) -> str:
        node = self.nodes[i]
        rel = self.plan.relations[i]
        decorators = [self.nodes[d].name for d in rel["decorators"]]
        lines = ["@" + name for name in decorators]
        self.dataclass |= "dataclass" in decorators
        body = [
            f"_dependency_{k}: {self._reference(target)!r}"
            for k, target in enumerate(rel["depends_on"])
        ]
        if node.kind == "class":
            bases = ", ".join(self._reference(b) for b in rel["inherits"])
            suffix = f"({bases})" if bases else ""
            lines.append(f"class {node.name}{suffix}:")
            if any(
                self.plan.relations[c]["reads"] or self.plan.relations[c]["writes"]
                for c in self.plan.children[i]
            ):
                body.append("_state = None")
            body.extend(self._definition(child) for child in self.plan.children[i])
        else:
            prefix = "async " if node.asynchronous else ""
            method = node.kind == "method"
            receiver = "self, " if method else ""
            lines.append(f"{prefix}def {node.name}({receiver}value=None):")
            if rel["reads"]:
                body.append("previous = self._state")
            if rel["writes"]:
                body.append("self._state = value")
            for kind in ("calls", "async_calls"):
                for target in rel[kind]:
                    call = self._reference(target)
                    argument = "value"
                    if self.nodes[target].kind == "method":
                        owner = self.plan.parent[target]
                        if owner == self.plan.parent[i] and rel["reads"]:
                            call = "self." + self.nodes[target].name
                        else:
                            argument = self._reference(owner) + "(), value"
                    await_ = "await " if kind == "async_calls" else ""
                    body.append(f"{await_}{call}({argument})")
            if node.name != "__init__":
                body.append("return previous" if rel["reads"] else "return value")
        lines.append(indent("\n".join(body or ["pass"]), "    "))
        return "\n".join(lines)

    def render(self) -> str:
        definitions = [self._definition(i) for i in self.plan.children[self.index]]
        lines = ['"""Structural projection for static analysis only."""']
        if self.dataclass:
            lines.append("from dataclasses import dataclass")
        for k, (path, names) in enumerate(self.imports.items()):
            targets = ", ".join(sorted(names)) or f"__name__ as _module_{k}"
            lines.append(f"from {_relative_import(self.path, path)} import {targets}")
        return "\n".join(lines) + "\n\n" + "\n\n".join(definitions) + "\n"


def synthesize_projection(markdown: str, destination: Path) -> Path | None:
    """Materialize a complete, compile-checked projection from the saved GNN alone.

    Refuse links, mixed old files and conflicting reruns. Never overwrite or
    delete files in a caller's existing destination.
    """
    plan = read_structure(markdown)
    if plan is None:
        return None
    sources: dict[Path, bytes] = {}
    for i, node in enumerate(plan.declarations):
        if node.kind == "module":
            source = _Module(plan, i).render()
            try:
                compile(source, node.module, "exec", dont_inherit=True)
            except SyntaxError as exc:
                raise ValueError(f"Invalid projected module: {node.module}") from exc
            sources[Path(node.module)] = source.encode("utf-8")
    if destination.is_symlink():
        raise ValueError("Unsafe projection directory")
    if destination.exists():
        if not destination.is_dir():
            raise ValueError("Conflicting projection directory")
        entries: dict[Path, bytes] = {}
        for p in destination.rglob("*"):
            if p.is_symlink() or not (p.is_dir() or p.is_file()):
                raise ValueError("Unsafe projection entry")
            if p.is_file():
                entries[p.relative_to(destination)] = p.read_bytes()
        if entries != sources:
            raise ValueError("Existing projection has different contents")
        return destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        staging = Path(tmp) / "projection"
        for relative, data in sources.items():
            path = staging / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(data)
        staging.rename(destination)
    return destination
