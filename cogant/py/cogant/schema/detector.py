"""Detect whether a GNN markdown text declares COGANT's current schema contract."""

import re

from cogant.schema.versions import CURRENT_GNN_VERSION, UNSUPPORTED_GNN_VERSION

_SECTION_HEADER_RE = re.compile(r"^##[ \t]+(?P<header>[^\n]+?)[ \t]*$", re.MULTILINE)
_OLD_VERSION_VALUE_RE = re.compile(r"^GNN[ \t]+v2\.0\.0(?=[ \t]|$)", re.MULTILINE)
_NEW_VERSION_VALUE_RE = re.compile(r"^GNN[ \t]+v1(?=[ \t]|$)", re.MULTILINE)
_SCHEMA_ID_RE = re.compile(r"^[ \t]*cogant_schema[ \t]*:[ \t]*2\.0\.0[ \t]*$", re.MULTILINE)


def _section_body(gnn_text: str, header: str) -> str | None:
    """Return the body of ``## header``, or ``None`` when the section is absent."""
    matches = list(_SECTION_HEADER_RE.finditer(gnn_text))
    for index, match in enumerate(matches):
        if match.group("header").strip() != header:
            continue
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(gnn_text)
        return gnn_text[start:end]
    return None


def detect_version(gnn_text: str) -> str:
    """Return COGANT's schema id for a current GNN markdown document.

    Two header forms are accepted:

    * the old ``## GNNVersionAndFlags`` value ``GNN v2.0.0``, and
    * the current upstream value ``GNN v1`` together with a
      ``cogant_schema: 2.0.0`` line under ``## ModelParameters``.

    Parameters
    ----------
    gnn_text:
        Raw GNN markdown content.

    Returns
    -------
    str
        The COGANT schema id or ``unsupported``.
    """
    try:
        version_body = _section_body(gnn_text, "GNNVersionAndFlags")
        if version_body is None:
            return UNSUPPORTED_GNN_VERSION
        if _OLD_VERSION_VALUE_RE.search(version_body):
            return CURRENT_GNN_VERSION
        if _NEW_VERSION_VALUE_RE.search(version_body):
            parameters = _section_body(gnn_text, "ModelParameters")
            if parameters is not None and _SCHEMA_ID_RE.search(parameters):
                return CURRENT_GNN_VERSION
    except Exception:  # noqa: BLE001 — never raise
        pass
    return UNSUPPORTED_GNN_VERSION
