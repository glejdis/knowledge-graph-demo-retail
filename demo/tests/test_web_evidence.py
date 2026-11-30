"""Evidence and answer parsing, pinned to payloads captured from a live Foundry agent (trimmed)."""

from __future__ import annotations

import json
from types import SimpleNamespace

from app.evidence import (
    cited_first,
    extract_answer,
    extract_evidence,
    extract_graph_values,
    extract_tool_calls,
    file_name,
    parse_grounding,
    unverified_citations,
)

LOGGER_URL = "https://stdemo.blob.core.windows.net/knowledge/cold-chain/logger-report-RF22-2026-11-17.md"
TOUR_URL = "https://stdemo.blob.core.windows.net/knowledge/logistics/tour-sheet-T-1117-03.md"
COMPLAINT_URL = "https://stdemo.blob.core.windows.net/knowledge/complaints/CMP-26-0486-kiel-holtenau.md"
GRAPH_URL = "mcp://graphsearch/incident-graph-graph-index/3"


def blob_document(url: str = LOGGER_URL, snippet: str = "Alarm A-17 at 07:05") -> dict:
    """A document of `knowledge_base_retrieve`: the record is a JSON string inside `content`."""
    record = {"uid": "c70312ec_pages_0", "blob_url": url, "snippet": snippet}
    return {
        "id": "7910e901",
        "content": json.dumps(record),
        "title": url,
        "url": url,
        "metadata": "application/json",
        "knowledgeSourceIndex": 0,
    }


def graph_document() -> dict:
    result = {
        "columns": ["delivery", "store", "exposure_status"],
        "rows": [
            {"delivery": "DL-26-11-4413", "store": "ST-LU-007", "exposure_status": "exposed"},
            {"delivery": "DL-26-11-4412", "store": "ST-HH-014", "exposure_status": "not exposed"},
        ],
        "attempts": [{"index": 1, "outcome": "Success", "rowCount": 2}],
        "elapsedMs": 5079,
    }
    return {"id": "cae9cc30", "content": json.dumps(result), "title": GRAPH_URL, "url": GRAPH_URL}


def grounding(*documents: dict) -> str:
    return json.dumps({"documents": list(documents)})


def mcp_call(output: str | None, **extra: object) -> SimpleNamespace:
    return SimpleNamespace(
        type="mcp_call", name="knowledge_base_retrieve", arguments='{"query": "q"}', output=output, error=None, **extra
    )


def message(text: str, *annotations: SimpleNamespace) -> SimpleNamespace:
    part = SimpleNamespace(type="output_text", text=text, annotations=list(annotations))
    return SimpleNamespace(type="message", content=[part])


def cite(text: str, marker: str, url: str) -> SimpleNamespace:
    """A `url_citation` annotation that covers `marker` in `text`."""
    start = text.index(marker)
    return SimpleNamespace(type="url_citation", start_index=start, end_index=start + len(marker), url=url, title=url)


# --- Evidence ------------------------------------------------------------------------------------------------


def test_blob_documents_become_evidence_titled_by_file_name() -> None:
    (item,) = parse_grounding(grounding(blob_document()))

    assert item.title == "logger-report-RF22-2026-11-17.md"
    assert item.snippet == "Alarm A-17 at 07:05"
    assert item.source == LOGGER_URL
    assert item.ref_id == "0"


def test_a_graph_query_becomes_a_markdown_table() -> None:
    (item,) = parse_grounding(grounding(graph_document()))

    assert item.title == "Entity graph query"
    assert item.snippet.splitlines() == [
        "| delivery | store | exposure_status |",
        "| --- | --- | --- |",
        "| DL-26-11-4413 | ST-LU-007 | exposed |",
        "| DL-26-11-4412 | ST-HH-014 | not exposed |",
    ]


def test_a_pipe_inside_a_graph_value_does_not_break_the_table() -> None:
    document = graph_document()
    document["content"] = json.dumps({"columns": ["name"], "rows": [{"name": "a|b"}]})

    (item,) = parse_grounding(grounding(document))

    assert item.snippet.splitlines()[-1] == r"| a\|b |"


def test_documents_keep_their_order_and_skip_entries_that_are_not_objects() -> None:
    items = parse_grounding(grounding(blob_document(TOUR_URL, "Tour"), "stray", blob_document()))

    assert [item.title for item in items] == ["tour-sheet-T-1117-03.md", "logger-report-RF22-2026-11-17.md"]


def test_content_that_is_plain_text_is_kept() -> None:
    document = {"id": "1", "url": LOGGER_URL, "content": "plain text, not a record"}

    (item,) = parse_grounding(grounding(document))

    assert (item.title, item.snippet) == ("logger-report-RF22-2026-11-17.md", "plain text, not a record")


def test_unstructured_text_is_kept_as_one_item() -> None:
    (item,) = parse_grounding("graph rows: Lübeck-Altstadt, Kiel-Holtenau")

    assert item.title == "Retrieved content"
    assert "Kiel-Holtenau" in item.snippet


def test_long_snippets_are_shortened_and_line_endings_normalized() -> None:
    (item,) = parse_grounding(grounding(blob_document(snippet="line one\r\nline two" + "x" * 5000)))

    assert len(item.snippet) <= 700
    assert item.snippet.startswith("line one\nline two")


def test_a_long_snippet_ends_at_a_whole_word() -> None:
    (item,) = parse_grounding(grounding(blob_document(snippet="delivery " * 200)))

    assert len(item.snippet) <= 700
    assert item.snippet.endswith("delivery…")


def test_a_long_snippet_never_ends_inside_a_table_row() -> None:
    table = [
        "| Time | Event |",
        "| --- | --- |",
        *(f"| 06:{minute:02d} | Door open, unloading |" for minute in range(60)),
    ]

    (item,) = parse_grounding(grounding(blob_document(snippet="\n".join(table))))

    *rows, last = item.snippet.splitlines()
    assert len(item.snippet) <= 700
    assert last == "…"
    assert all(row.startswith("| ") and row.endswith(" |") for row in rows)


def test_a_cut_right_after_a_table_keeps_the_ellipsis_off_the_last_row() -> None:
    table = "\n".join(["| Time | Event |", "| --- | --- |", *(f"| 06:{m:02d} | Door open |" for m in range(10))])
    padding = "x" * (696 - len(table))  # the text up to the blank line after the table is exactly 699 characters

    (item,) = parse_grounding(grounding(blob_document(snippet=f"{padding}\n{table}\n\n" + "closing words " * 40)))

    assert item.snippet.endswith("| 06:09 | Door open |\n…")


def test_a_table_that_would_be_cut_right_after_its_header_is_left_out() -> None:
    intro = ("word " * 128).strip()
    table = ["| Time | Event |", "| --- | --- |", *(f"| 06:{m:02d} | Door open, unloading |" for m in range(30))]

    (item,) = parse_grounding(grounding(blob_document(snippet="\n".join([intro, *table]))))

    assert item.snippet == intro + "…"


def test_a_table_whose_separator_is_cut_is_left_out_too() -> None:
    intro = ("word " * 134).strip()  # the separator row starts at 687, so the limit cuts it
    table = ["| Time | Event |", "| --- | --- |", *(f"| 06:{m:02d} | Door open, unloading |" for m in range(30))]

    (item,) = parse_grounding(grounding(blob_document(snippet="\n".join([intro, *table]))))

    assert item.snippet == intro + "…"


def test_a_table_with_a_whole_row_is_kept() -> None:
    intro = ("word " * 120).strip()  # the third row starts at 697, so the limit cuts it
    table = ["| Time | Event |", "| --- | --- |", *(f"| 06:{m:02d} | Door open, unloading |" for m in range(30))]

    (item,) = parse_grounding(grounding(blob_document(snippet="\n".join([intro, *table]))))

    assert item.snippet.splitlines()[-4:] == [
        "| --- | --- |",
        "| 06:00 | Door open, unloading |",
        "| 06:01 | Door open, unloading |",
        "…",
    ]


def test_a_heading_keeps_the_ellipsis_on_a_line_of_its_own() -> None:
    table = ["| Time | Event |", "| --- | --- |", *(f"| 06:{m:02d} | Door open, unloading |" for m in range(30))]
    text = "x" * 624 + "\n\n## Readings\n\n" + "\n".join(table)  # the first row starts at 670, so the limit cuts it

    (item,) = parse_grounding(grounding(blob_document(snippet=text)))

    assert item.snippet.splitlines()[-2:] == ["## Readings", "…"]


def test_a_bullet_that_is_cut_right_after_its_marker_is_left_out() -> None:
    text = "x" * 600 + "\n- " + "y" * 200  # the only space after the marker is the one that the cut would fall back to

    (item,) = parse_grounding(grounding(blob_document(snippet=text)))

    assert item.snippet == "x" * 600 + "…"


def test_the_ellipsis_after_a_list_goes_on_a_line_of_its_own() -> None:
    text = "\n".join(f"- item number {number} of the list" for number in range(40))

    (item,) = parse_grounding(grounding(blob_document(snippet=text)))

    *_, last_item, ellipsis = item.snippet.splitlines()
    assert last_item.startswith("- item")
    assert ellipsis == "…"


def test_a_passage_that_starts_inside_a_table_row_loses_the_end_of_that_row() -> None:
    snippet = "to Contoso RDC Hamburg-Harburg |\n| 05:00 | -19.0 °C | |\n\n## Temperature event"

    (item,) = parse_grounding(grounding(blob_document(snippet=snippet)))

    assert item.snippet == "| 05:00 | -19.0 °C | |\n\n## Temperature event"


def test_a_passage_that_is_only_the_end_of_a_row_is_kept() -> None:
    (item,) = parse_grounding(grounding(blob_document(snippet="to Contoso RDC Hamburg-Harburg |")))

    assert item.snippet == "to Contoso RDC Hamburg-Harburg |"


def test_evidence_is_collected_from_all_calls_without_duplicates() -> None:
    record = grounding(blob_document())
    output = [mcp_call(record), mcp_call(record), SimpleNamespace(type="message"), mcp_call(None)]

    assert len(extract_evidence(output)) == 1
    assert len(extract_tool_calls(output)) == 3


def test_graph_results_are_listed_before_documents() -> None:
    output = [mcp_call(grounding(blob_document(TOUR_URL, "Tour"), blob_document(), graph_document()))]

    assert [item.title for item in extract_evidence(output)] == [
        "Entity graph query",
        "tour-sheet-T-1117-03.md",
        "logger-report-RF22-2026-11-17.md",
    ]


def test_passages_of_cited_documents_are_marked_and_listed_after_the_graph_results() -> None:
    items = parse_grounding(grounding(blob_document(TOUR_URL, "Tour"), graph_document(), blob_document()))
    answer = "RF-22 stopped at 07:05 [logger-report-RF22-2026-11-17.md]."

    ordered = cited_first(items, answer)

    assert [(item.title, item.cited) for item in ordered] == [
        ("Entity graph query", False),
        ("logger-report-RF22-2026-11-17.md", True),
        ("tour-sheet-T-1117-03.md", False),
    ]


def test_an_answer_without_citations_leaves_the_order_alone() -> None:
    items = parse_grounding(grounding(blob_document(TOUR_URL, "Tour"), blob_document()))

    ordered = cited_first(items, "I don't know.")

    assert [item.title for item in ordered] == [item.title for item in items]
    assert not any(item.cited for item in ordered)


def test_a_citation_without_a_retrieved_passage_is_unverified() -> None:
    items = parse_grounding(grounding(blob_document(COMPLAINT_URL, "Grainy"), blob_document()))
    answer = (
        "Kiel complained [complaint-CMP-26-0486-kiel-holtenau.md][CMP-26-0486-kiel-holtenau.md]. The alarm rang at "
        "07:05 [logger-report-RF22-2026-11-17.md]. Again: [complaint-CMP-26-0486-kiel-holtenau.md]."
    )

    assert unverified_citations(items, answer) == ["complaint-CMP-26-0486-kiel-holtenau.md"]


def test_an_answer_that_cites_only_retrieved_documents_has_no_unverified_citation() -> None:
    items = parse_grounding(grounding(blob_document(TOUR_URL, "Tour"), blob_document()))

    assert unverified_citations(items, "Stop 1 [tour-sheet-T-1117-03.md]. The policy number is unknown.") == []


def test_the_cells_of_graph_queries_are_collected_for_the_graph_tab() -> None:
    second = graph_document()
    second["content"] = json.dumps({"columns": ["a"], "rows": [{"a": "DL-26-11-4413"}, {"a": None}, {"a": "  "}]})
    output = [mcp_call(grounding(blob_document(), graph_document())), mcp_call(grounding(second))]

    assert extract_graph_values(output) == [
        "DL-26-11-4413",
        "ST-LU-007",
        "exposed",
        "DL-26-11-4412",
        "ST-HH-014",
        "not exposed",
    ]


def test_documents_and_failed_calls_contribute_no_graph_values() -> None:
    output = [
        mcp_call(grounding(blob_document())),
        mcp_call(None),
        mcp_call("not json"),
        SimpleNamespace(type="message"),
    ]

    assert extract_graph_values(output) == []


def test_plain_dict_items_are_supported() -> None:
    output = [
        {"type": "mcp_call", "name": "knowledge_base_retrieve", "arguments": None, "output": grounding(blob_document())}
    ]

    assert extract_evidence(output)[0].snippet == "Alarm A-17 at 07:05"
    assert extract_tool_calls(output)[0].status == "completed"


def test_failed_tool_calls_are_flagged() -> None:
    call = SimpleNamespace(type="mcp_call", name="knowledge_base_retrieve", arguments=None, output=None, error="boom")

    assert extract_tool_calls([call])[0].status == "failed"


def test_tool_calls_carry_the_questions_that_were_asked() -> None:
    arguments = json.dumps({"query_variants": ["Which stores were exposed?", "  ", "Trade names of ST-LU-007?"]})
    call = SimpleNamespace(
        type="mcp_call", name="knowledge_base_retrieve", arguments=arguments, output=None, error=None
    )

    (tool_call,) = extract_tool_calls([call])

    assert tool_call.queries == ["Which stores were exposed?", "Trade names of ST-LU-007?"]


def test_arguments_without_questions_leave_the_queries_empty() -> None:
    for arguments in (None, "not json", "[1]", '{"other": 1}', '{"query_variants": "a question"}'):
        call = SimpleNamespace(type="mcp_call", name="knowledge_base_retrieve", arguments=arguments, error=None)

        assert extract_tool_calls([call])[0].queries == []


def test_file_name_decodes_url_paths() -> None:
    assert file_name("https://x/knowledge/receiving/goods%20receipt.md") == "goods receipt.md"


# --- Answer --------------------------------------------------------------------------------------------------


def test_markers_become_citations_and_repeats_collapse() -> None:
    text = (
        "RF-22 stopped at 07:05 [logger-report-RF22-2026-11-17.md]【5:0†source】. "
        "Tour [tour-sheet-T-1117-03.md]【5:13†source】."
    )
    output = [
        message(
            text,
            cite(text, "【5:0†source】", LOGGER_URL),
            cite(text, "【5:13†source】", TOUR_URL),
        )
    ]

    assert extract_answer(output) == (
        "RF-22 stopped at 07:05 [logger-report-RF22-2026-11-17.md]. Tour [tour-sheet-T-1117-03.md]."
    )


def test_a_marker_without_a_written_citation_still_names_its_source() -> None:
    text = "The peak was -5.8 °C【5:0†source】."

    assert extract_answer([message(text, cite(text, "【5:0†source】", LOGGER_URL))]) == (
        "The peak was -5.8 °C[logger-report-RF22-2026-11-17.md]."
    )


def test_markers_for_graph_queries_and_unexplained_markers_are_removed() -> None:
    text = "Three deliveries【5:2†source】 were on the tour【9:9†source】."

    assert extract_answer([message(text, cite(text, "【5:2†source】", GRAPH_URL))]) == (
        "Three deliveries were on the tour."
    )


def test_a_marker_that_the_model_wrote_with_ascii_brackets_is_resolved_or_removed() -> None:
    text = "Peak -5.8 °C【5:0†source】 for 4 h 48 min [5:0†source] and no more [9:9†source]."

    answer = extract_answer([message(text, cite(text, "【5:0†source】", LOGGER_URL))])

    assert answer == (
        "Peak -5.8 °C[logger-report-RF22-2026-11-17.md] for 4 h 48 min [logger-report-RF22-2026-11-17.md] and no more."
    )
    assert "†" not in answer


def test_ascii_markers_without_any_annotation_are_removed_with_the_space_before_them() -> None:
    assert extract_answer([message("A fact [5:17†source] and another [5:19†source].")]) == "A fact and another."


def test_markers_that_the_model_put_in_square_brackets_do_not_leave_nested_brackets() -> None:
    text = "Peak -5.8 °C [【5:0†source】【5:13†source】] and nothing else [【9:9†source】]."
    output = [message(text, cite(text, "【5:0†source】", LOGGER_URL), cite(text, "【5:13†source】", TOUR_URL))]

    assert extract_answer(output) == (
        "Peak -5.8 °C [logger-report-RF22-2026-11-17.md][tour-sheet-T-1117-03.md] and nothing else."
    )


def test_a_citation_that_is_already_in_plain_brackets_is_left_alone() -> None:
    text = "Alarm A-17 [logger-report-RF22-2026-11-17.md] and a note [see above]."

    assert extract_answer([message(text)]) == text


def test_all_text_parts_of_all_messages_are_joined() -> None:
    first, second = "First. ", "Second."
    output = [SimpleNamespace(type="reasoning"), message(first), mcp_call(None), message(second)]

    assert extract_answer(output) == "First. Second."
