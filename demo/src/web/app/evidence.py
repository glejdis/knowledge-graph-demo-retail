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
# Now and then the model writes a marker itself, with ASCII brackets: [5:17†source]. The number pair names the source.
WRITTEN_MARKER = re.compile(r"(\s?)\[(\d+:\d+)†[^\]]*\]")
MARKER_KEY = re.compile(r"(\d+:\d+)†")
REPEATED_CITATION = re.compile(r"(\[[^\]\n]+\.md\])(?:\s*\1)+")
CITATION = re.compile(r"\[([^\]\n]+\.md)\]")
# The model also puts markers in brackets of its own, which leaves [[file.md]] once they are resolved, or [] if not.
WRAPPED_CITATIONS = re.compile(r"\[\s*((?:\[[^\[\]\n]+\.md\]\s*)+)\]")
EMPTY_BRACKETS = re.compile(r"\s?\[\s*\]")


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


MARKDOWN_BLOCK_LINE = re.compile(r"\s*(?:[|#]|[-*]\s|\d+[.)]\s)")  # a row, a heading or a list item: "…" would join it
# A table that is nothing but its header, after a line that is not a table row: with or without the separator row.
HEADER_ONLY_TABLE = re.compile(r"(?<!\|)\n\|[^\n]*(?:\n\|[\s:|-]*)?\Z")
BARE_LIST_MARKER = re.compile(r"\n\s*(?:[-*]|\d+[.)])\Z")


def truncate(text: str, limit: int) -> str:
    """Shorten `text` to at most `limit` characters. The evidence is shown as Markdown, so the cut falls between
    words, never inside a table row, and not right after a table's header (a lone row of column names) or a list
    marker (an empty bullet). The ellipsis goes on a line of its own after a table, a heading or a list."""
    if len(text) <= limit:
        return text
    kept = text[: limit - 1]
    last_line = kept[kept.rfind("\n") + 1 :]
    if "\n" in kept and last_line.lstrip().startswith("|"):
        kept = kept[: kept.rfind("\n")]
    else:
        boundary = max(kept.rfind(" "), kept.rfind("\n"))
        if boundary > limit // 2:
            kept = kept[:boundary]
    kept = HEADER_ONLY_TABLE.sub("", kept.rstrip()).rstrip()
    kept = BARE_LIST_MARKER.sub("", kept).rstrip()
    return kept + ("\n…" if MARKDOWN_BLOCK_LINE.match(kept[kept.rfind("\n") + 1 :]) else "…")


# --- Answer --------------------------------------------------------------------------------------------------


def resolve_citations(text: str, annotations: Iterable[Any]) -> str:
    """Replace each marker that a `url_citation` annotation points at with the cited file name in brackets.

    A marker that the model wrote itself with ASCII brackets gets the same file name when its number pair matches an
    annotated marker, and is removed (with the space before it) when nothing explains it.
    """
    citations = [annotation for annotation in annotations if read(annotation, "type") == "url_citation"]
    labels: dict[str, str] = {}
    for annotation in sorted(citations, key=lambda a: read(a, "start_index") or 0, reverse=True):
        start, end, url = read(annotation, "start_index"), read(annotation, "end_index"), read(annotation, "url")
        if start is None or end is None:
            continue
        # A graph query has no file to cite; its result shows up in the evidence panel instead.
        label = f"[{file_name(url)}]" if url and not url.startswith(GRAPH_URL_PREFIX) else ""
        if key := MARKER_KEY.search(text[start:end]):
            labels[key.group(1)] = label
        text = text[:start] + label + text[end:]

    def written(match: re.Match[str]) -> str:
        label = labels.get(match.group(2), "")
        return f"{match.group(1)}{label}" if label else ""

    return WRITTEN_MARKER.sub(written, text)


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
    answer = EMPTY_BRACKETS.sub("", WRAPPED_CITATIONS.sub(lambda match: match.group(1).strip(), answer))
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


def table_row(cells: Iterable[Any]) -> str:
    """One Markdown table row. A pipe or a line break inside a value would end the cell or the row."""
    escaped = (" ".join(str(cell).split()).replace("|", "\\|") for cell in cells)
    return "| " + " | ".join(escaped) + " |"


def graph_table(result: dict[str, Any] | None, fallback: str) -> str:
    """An entity-graph query result as a Markdown table."""
    if not result or "rows" not in result:
        return fallback
    columns = [str(column) for column in result.get("columns") or []]
    if not result["rows"] or not columns:
        return "The query returned no rows."
    rows = [table_row(row.get(column, "") for column in columns) for row in result["rows"]]
    return "\n".join([table_row(columns), table_row("-" * 3 for _ in columns), *rows])


def drop_cut_row(text: str) -> str:
    """A passage that starts in the middle of a table row begins with the end of that row ("... |"), which would read
    as a stray line of text. It is dropped, unless it is all that the passage holds."""
    first, _, rest = text.partition("\n")
    if rest.strip() and first.rstrip().endswith("|") and not first.lstrip().startswith("|"):
        return rest.lstrip("\n")
    return text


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
    snippet = truncate(drop_cut_row(snippet.replace("\r\n", "\n").strip()), MAX_SNIPPET_CHARS)
    return EvidenceItem(ref_id=str(index), title=title, snippet=snippet, source=source)


def grounding_documents(text: str) -> list[Any] | None:
    """The documents inside the text that `knowledge_base_retrieve` returned, or None if it is not that shape."""
    try:
        parsed = json.loads(text)
    except ValueError:
        return None
    documents = parsed.get("documents") if isinstance(parsed, dict) else parsed
    return documents if isinstance(documents, list) else None


def parse_grounding(text: str) -> list[EvidenceItem]:
    """Parse the text returned by `knowledge_base_retrieve` into evidence items."""
    documents = grounding_documents(text)
    if documents is None:
        return [EvidenceItem(ref_id="0", title="Retrieved content", snippet=truncate(text.strip(), MAX_SNIPPET_CHARS))]
    return [item for index, document in enumerate(documents) if (item := to_evidence(index, document))]


def graph_values(record: dict[str, Any] | None) -> list[str]:
    """The text cells of an entity-graph query result: entity names, and also words such as "exposed"."""
    rows = (record or {}).get("rows") or []
    return [
        value.strip()
        for row in rows
        if isinstance(row, dict)
        for value in row.values()
        if isinstance(value, str) and value.strip()
    ]


def mcp_calls(output: Iterable[Any]) -> list[Any]:
    return [item for item in output or [] if read(item, "type") == "mcp_call"]


def asked_questions(arguments: Any) -> list[str]:
    """The questions in the arguments of a knowledge base call (its `query_variants`); none if the arguments differ."""
    try:
        parsed = json.loads(arguments) if isinstance(arguments, str) else None
    except ValueError:
        return []
    variants = parsed.get("query_variants") if isinstance(parsed, dict) else None
    if not isinstance(variants, list):
        return []
    return [variant.strip() for variant in variants if isinstance(variant, str) and variant.strip()]


def extract_tool_calls(output: Iterable[Any]) -> list[ToolCall]:
    return [
        ToolCall(
            name=str(read(call, "name") or "tool"),
            arguments=truncate(str(read(call, "arguments")), MAX_ARGUMENT_CHARS) if read(call, "arguments") else None,
            queries=asked_questions(read(call, "arguments")),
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


def cited_first(evidence: list[EvidenceItem], answer: str) -> list[EvidenceItem]:
    """Mark the passages of the documents that the answer cites, and list them right after the graph results, so that
    what the answer rests on is not buried among everything that was retrieved."""
    cited = set(CITATION.findall(answer))
    marked = [item.model_copy(update={"cited": item.title in cited}) for item in evidence]
    return sorted(marked, key=lambda item: (item.title != GRAPH_TITLE, not item.cited))


def unverified_citations(evidence: list[EvidenceItem], answer: str) -> list[str]:
    """The files that the answer cites although the knowledge base returned no passage of them, each once, in the order
    of the answer. The model now and then writes a file name of its own making, such as a real name with a prefix, and
    the reader has nothing to check such a citation against."""
    retrieved = {item.title for item in evidence}
    return list(dict.fromkeys(name for name in CITATION.findall(answer) if name not in retrieved))


def extract_graph_values(output: Iterable[Any]) -> list[str]:
    """What the entity-graph queries of this answer returned, without repeats. The Graph tab lights up the entities
    among them; cells that are not entity names, such as "exposed", are ignored there."""
    values: list[str] = []
    for call in mcp_calls(output):
        text = read(call, "output")
        for document in (grounding_documents(text) if isinstance(text, str) else None) or []:
            is_graph = isinstance(document, dict) and (first_text(document, ("url", "title")) or "").startswith(
                GRAPH_URL_PREFIX
            )
            if is_graph:
                values.extend(graph_values(parse_record(document.get("content"))))
    return list(dict.fromkeys(values))
