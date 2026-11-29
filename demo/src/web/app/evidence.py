"""Turn the agent's response items into the evidence and activity that the UI shows.

The knowledge base tool returns its grounding data as text: a JSON array of records. The exact fields depend on
the knowledge source, so the parser looks for the usual names and degrades to the raw text.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any
from urllib.parse import unquote, urlparse

from .schemas import EvidenceItem, ToolCall

MAX_SNIPPET_CHARS = 700
MAX_ARGUMENT_CHARS = 240

TITLE_FIELDS = ("title", "name", "doc_name")
SNIPPET_FIELDS = ("snippet", "content", "chunk", "text")
SOURCE_FIELDS = ("blob_url", "docUrl", "doc_url", "url", "citationUrl")


def read(item: Any, name: str) -> Any:
    """Read a field from an SDK model or a plain dict."""
    if isinstance(item, dict):
        return item.get(name)
    return getattr(item, name, None)


def file_name(url: str) -> str:
    return unquote(urlparse(url).path.rsplit("/", 1)[-1]) or url


def first_text(record: dict[str, Any], names: tuple[str, ...]) -> str | None:
    for name in names:
        value = record.get(name)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def parse_grounding(text: str) -> list[EvidenceItem]:
    """Parse the text returned by `knowledge_base_retrieve` into evidence items."""
    try:
        parsed = json.loads(text)
    except ValueError:
        parsed = None
    if not isinstance(parsed, list):
        return [EvidenceItem(ref_id="0", title="Retrieved content", snippet=truncate(text.strip(), MAX_SNIPPET_CHARS))]

    items = []
    for index, record in enumerate(parsed):
        if not isinstance(record, dict):
            continue
        source = first_text(record, SOURCE_FIELDS)
        title = first_text(record, TITLE_FIELDS) or (file_name(source) if source else f"Result {index + 1}")
        snippet = first_text(record, SNIPPET_FIELDS) or ""
        ref_id = str(record.get("ref_id", index))
        items.append(
            EvidenceItem(
                ref_id=ref_id,
                title=file_name(source) if source else title,
                snippet=truncate(snippet, MAX_SNIPPET_CHARS),
                source=source,
            )
        )
    return items


def mcp_calls(output: Iterable[Any]) -> list[Any]:
    return [item for item in output or [] if read(item, "type") == "mcp_call"]


def extract_tool_calls(output: Iterable[Any]) -> list[ToolCall]:
    return [
        ToolCall(
            name=str(read(call, "name") or "tool"),
            arguments=truncate(str(read(call, "arguments")), MAX_ARGUMENT_CHARS) if read(call, "arguments") else None,
            status="failed" if read(call, "error") else (read(call, "status") or "completed"),
        )
        for call in mcp_calls(output)
    ]


def extract_evidence(output: Iterable[Any]) -> list[EvidenceItem]:
    """Collect the evidence of all tool calls, without repeating the same record."""
    seen: set[tuple[str, str]] = set()
    evidence: list[EvidenceItem] = []
    for call in mcp_calls(output):
        text = read(call, "output")
        if not isinstance(text, str) or not text.strip():
            continue
        for item in parse_grounding(text):
            key = (item.title, item.snippet[:120])
            if key not in seen:
                seen.add(key)
                evidence.append(item)
    return evidence
