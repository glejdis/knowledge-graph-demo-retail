"""Turn the agent's response items into the answer, evidence and activity that the UI shows.

The shapes below come from a live Foundry agent and are pinned in tests/test_web_evidence.py:

* The knowledge base tool returns text: `{"documents": [...]}`. Each document has a `url` (the blob URL, or
  `mcp://graphsearch/...` for an entity-graph query) and a `content` string. For a blob document the content is a
  JSON record with `blob_url` and `snippet`. For a graph query it is the query result (`columns` and `rows`).
* The answer cites sources with markers such as 【5:1†source】. A `url_citation` annotation points at each marker and
  names its source, so the markers become the [file-name.md] citations that the UI renders as chips.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from typing import Any
from urllib.parse import unquote, urlparse

from .schemas import EvidenceItem, ToolCall

MAX_SNIPPET_CHARS = 700
MAX_ARGUMENT_CHARS = 240

GRAPH_URL_PREFIX = "mcp://graphsearch/"
GRAPH_TITLE = "Entity graph query"
SNIPPET_FIELDS = ("snippet", "content", "chunk", "text")
SOURCE_FIELDS = ("blob_url", "url", "docUrl", "citationUrl")

MARKER = re.compile(r"【[^】]*】")
REPEATED_CITATION = re.compile(r"(\[[^\]\n]+\.md\])(?:\s*\1)+")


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


# --- Answer --------------------------------------------------------------------------------------------------


def resolve_citations(text: str, annotations: Iterable[Any]) -> str:
    """Replace each marker that a `url_citation` annotation points at with the cited file name in brackets."""
    citations = [annotation for annotation in annotations if read(annotation, "type") == "url_citation"]
    for annotation in sorted(citations, key=lambda a: read(a, "start_index") or 0, reverse=True):
        start, end, url = read(annotation, "start_index"), read(annotation, "end_index"), read(annotation, "url")
        if start is None or end is None:
            continue
        # A graph query has no file to cite; its result shows up in the evidence panel instead.
        label = f"[{file_name(url)}]" if url and not url.startswith(GRAPH_URL_PREFIX) else ""
        text = text[:start] + label + text[end:]
    return text


def extract_answer(output: Iterable[Any]) -> str:
    """The answer text with citation markers resolved. Markers that no annotation explains are removed."""
    parts = []
    for item in output or []:
        if read(item, "type") != "message":
            continue
        for part in read(item, "content") or []:
            text = read(part, "text")
            if read(part, "type") == "output_text" and isinstance(text, str):
                parts.append(resolve_citations(text, read(part, "annotations") or []))
    answer = MARKER.sub("", "".join(parts))
    # The agent also writes [file.md] itself, so a resolved marker usually repeats the citation before it.
    return REPEATED_CITATION.sub(r"\1", answer).strip()


# --- Evidence ------------------------------------------------------------------------------------------------


def parse_record(content: Any) -> dict[str, Any] | None:
    """The JSON object inside a document's `content`, if it holds one."""
    if isinstance(content, dict):
        return content
    if isinstance(content, str):
        try:
            parsed = json.loads(content)
        except ValueError:
            return None
        return parsed if isinstance(parsed, dict) else None
    return None


def graph_table(result: dict[str, Any] | None, fallback: str) -> str:
    """An entity-graph query result as a small text table."""
    if not result or "rows" not in result:
        return fallback
    columns = [str(column) for column in result.get("columns") or []]
    rows = [" | ".join(str(row.get(column, "")) for column in columns) for row in result["rows"]]
    return "\n".join([" | ".join(columns), *rows]) if rows else "The query returned no rows."


def to_evidence(index: int, document: Any) -> EvidenceItem | None:
    if not isinstance(document, dict):
        return None
    content = document.get("content")
    text = content if isinstance(content, str) else ""
    record = parse_record(content)
    url = first_text(document, ("url", "title"))

    if url and url.startswith(GRAPH_URL_PREFIX):
        title, source, snippet = GRAPH_TITLE, url, graph_table(record, fallback=text)
    else:
        source = (first_text(record, SOURCE_FIELDS) if record else None) or url
        title = file_name(source) if source else f"Result {index + 1}"
        snippet = (first_text(record, SNIPPET_FIELDS) if record else None) or text
    snippet = truncate(snippet.replace("\r\n", "\n").strip(), MAX_SNIPPET_CHARS)
    return EvidenceItem(ref_id=str(index), title=title, snippet=snippet, source=source)


def parse_grounding(text: str) -> list[EvidenceItem]:
    """Parse the text returned by `knowledge_base_retrieve` into evidence items."""
    try:
        parsed = json.loads(text)
    except ValueError:
        parsed = None
    documents = parsed.get("documents") if isinstance(parsed, dict) else parsed
    if not isinstance(documents, list):
        return [EvidenceItem(ref_id="0", title="Retrieved content", snippet=truncate(text.strip(), MAX_SNIPPET_CHARS))]
    return [item for index, document in enumerate(documents) if (item := to_evidence(index, document))]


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
    """Collect the evidence of all tool calls, without repeating the same record. Entity-graph results come first:
    they are short and show how the stores were found."""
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
    return sorted(evidence, key=lambda item: item.title != GRAPH_TITLE)
