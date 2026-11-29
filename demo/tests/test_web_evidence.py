from __future__ import annotations

import json
from types import SimpleNamespace

from app.evidence import extract_evidence, extract_tool_calls, file_name, parse_grounding


def mcp_call(output: str | None, **extra: object) -> SimpleNamespace:
    return SimpleNamespace(
        type="mcp_call", name="knowledge_base_retrieve", arguments='{"query": "q"}', output=output, error=None, **extra
    )


def test_blob_records_become_evidence_titled_by_file_name() -> None:
    text = json.dumps(
        [
            {
                "ref_id": "0",
                "snippet": "Alarm A-17 at 07:05",
                "blob_url": "https://st.blob.core.windows.net/knowledge/cold-chain/logger-report-RF22-2026-11-17.md",
            }
        ]
    )

    (item,) = parse_grounding(text)

    assert item.title == "logger-report-RF22-2026-11-17.md"
    assert item.snippet == "Alarm A-17 at 07:05"
    assert item.ref_id == "0"
    assert item.source and item.source.endswith(".md")


def test_records_without_urls_use_their_title_or_a_position() -> None:
    items = parse_grounding(json.dumps([{"title": "Tour T-1117-03", "content": "x"}, {"content": "y"}]))

    assert [item.title for item in items] == ["Tour T-1117-03", "Result 2"]


def test_unstructured_text_is_kept_as_one_item() -> None:
    (item,) = parse_grounding("graph rows: Lübeck-Altstadt, Kiel-Holtenau")

    assert item.title == "Retrieved content"
    assert "Kiel-Holtenau" in item.snippet


def test_long_snippets_are_shortened() -> None:
    (item,) = parse_grounding(json.dumps([{"snippet": "x" * 5000}]))

    assert len(item.snippet) <= 700


def test_evidence_is_collected_from_all_calls_without_duplicates() -> None:
    record = json.dumps([{"ref_id": "0", "snippet": "same", "title": "a.md"}])
    output = [mcp_call(record), mcp_call(record), SimpleNamespace(type="message"), mcp_call(None)]

    assert len(extract_evidence(output)) == 1
    assert len(extract_tool_calls(output)) == 3


def test_plain_dict_items_are_supported() -> None:
    output = [
        {"type": "mcp_call", "name": "knowledge_base_retrieve", "arguments": None, "output": '[{"snippet": "s"}]'}
    ]

    assert extract_evidence(output)[0].snippet == "s"
    assert extract_tool_calls(output)[0].status == "completed"


def test_failed_tool_calls_are_flagged() -> None:
    call = SimpleNamespace(type="mcp_call", name="knowledge_base_retrieve", arguments=None, output=None, error="boom")

    assert extract_tool_calls([call])[0].status == "failed"


def test_file_name_decodes_url_paths() -> None:
    assert file_name("https://x/knowledge/receiving/goods%20receipt.md") == "goods receipt.md"
