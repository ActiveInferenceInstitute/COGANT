"""Read local Markdown destinations without treating code examples as links."""

from __future__ import annotations

import re
from collections.abc import Iterator
from functools import lru_cache
from typing import NamedTuple
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt

_MARKDOWN = MarkdownIt("commonmark").enable(["table", "strikethrough"])


class Link(NamedTuple):
    url: str
    path: str
    fragment: str
    image: bool
    line: int


@lru_cache(maxsize=32)
def anchors(text: str) -> frozenset[str]:
    """Collect explicit IDs and heading slugs, excluding literal examples."""
    result = set()
    tokens = _MARKDOWN.parse(text)
    for i, block in enumerate(tokens):
        if block.type == "heading_open":
            title = "".join(
                child.content
                for child in tokens[i + 1].children or ()
                if child.type in {"text", "code_inline"}
            )
            title = re.sub(r"\s*\{#[^}]+\}$", "", title)
            slug = re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")
            result.add(slug)
        for token in block.children or (block,):
            if token.type in {"html_inline", "html_block"}:
                result.update(
                    re.findall(r"""\b(?:id|name)=["']([^"']+)["']""", token.content)
                )
            if token.type == "text":
                result.update(re.findall(r"\{#([\w.:-]+)(?:\s[^}]*)?\}", token.content))
    return frozenset(result)


def local_links(text: str, *, same_page: bool = False) -> Iterator[Link]:
    """Resolve inline and reference syntax first, then decode each URL component once."""
    for block in _MARKDOWN.parse(text):
        if block.type != "inline":
            continue
        line = block.map[0] + 1 if block.map else 1
        for token in block.children or ():
            if token.type in {"softbreak", "hardbreak"}:
                line += 1
            if token.type not in {"image", "link_open"}:
                continue
            image = token.type == "image"
            url = str(token.attrGet("src" if image else "href"))
            parts = urlsplit(url)
            if (
                parts.scheme
                or parts.netloc
                or not (parts.path or (same_page and parts.fragment))
            ):
                continue
            path = unquote(parts.path, errors="strict")
            yield Link(url, path, unquote(parts.fragment, errors="strict"), image, line)
