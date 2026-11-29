from __future__ import annotations

import json
import re
from typing import Any

from bootstrap.settings import ONTOLOGY_FILE
from graph_explorer.graph import build_graph, file_name
from graph_explorer.ontology import read_ontology
from graph_explorer.page import ASSETS_DIR, render_page


def triple(subject: str, predicate: str, obj: str, chunk: str, **kinds: str) -> dict[str, Any]:
    """A row of the managed graph index, shaped like the rows that the service returns."""
    return {
        "edge_hash": f"hash-{subject}-{predicate}-{obj}",
        "subject": subject,
        "subject_type": kinds.get("subject_type", "Delivery"),
        "subject_id": f"ungrounded:v2:{subject}",
        "subject_id_display_name": subject,
        "predicate": predicate,
        "object": obj,
        "object_type": kinds.get("object_type", "Store"),
        "object_id": f"ungrounded:v2:{obj}",
        "object_id_display_name": obj,
        "chunk_id": chunk,
    }


def chunk(uid: str, name: str, text: str = "text") -> dict[str, str]:
    return {"uid": uid, "blob_url": f"https://stdemo.blob.core.windows.net/knowledge/logistics/{name}", "snippet": text}


def test_a_relationship_stated_in_several_passages_is_one_edge_with_all_its_passages() -> None:
    rows = [
        triple("DL-1", "deliveredTo", "Kiel", "chunk-b"),
        triple("DL-1", "deliveredTo", "Kiel", "chunk-a"),
        triple("DL-1", "deliveredTo", "Kiel", "chunk-a"),
    ]

    graph = build_graph(rows, [chunk("chunk-a", "a.md"), chunk("chunk-b", "b.md")])

    assert [node["name"] for node in graph["nodes"]] == ["DL-1", "Kiel"]
    assert len(graph["edges"]) == 1
    assert len(graph["edges"][0]["passages"]) == 2
    assert {passage["file"] for passage in graph["passages"].values()} == {"a.md", "b.md"}


def test_ids_are_short_and_do_not_depend_on_the_order_of_the_rows() -> None:
    rows = [
        triple("DL-2", "partOfTour", "T-1", "c1", object_type="Tour"),
        triple("DL-1", "deliveredTo", "Kiel", "c1"),
    ]
    chunks = [chunk("c1", "tour-sheet.md")]

    forward, backward = build_graph(rows, chunks), build_graph(list(reversed(rows)), chunks)

    assert forward == backward
    assert [node["id"] for node in forward["nodes"]] == ["n1", "n2", "n3", "n4"]
    assert [(node["type"], node["name"]) for node in forward["nodes"]] == [
        ("Delivery", "DL-1"),
        ("Delivery", "DL-2"),
        ("Store", "Kiel"),
        ("Tour", "T-1"),
    ]
    assert [edge["id"] for edge in forward["edges"]] == ["e1", "e2"]


def test_attribute_values_are_not_relationships() -> None:
    attribute = {**triple("DL-1", "prop:weight", "12", "c1"), "object_id": None, "object_double": 12.0}

    graph = build_graph([attribute, triple("DL-1", "deliveredTo", "Kiel", "c1")], [chunk("c1", "a.md")])

    assert [edge["predicate"] for edge in graph["edges"]] == ["deliveredTo"]


def test_the_output_carries_no_service_identifiers_or_resource_names() -> None:
    rows = [{**triple("DL-1", "deliveredTo", "Kiel", "b05e25e3c7da_aHR0cHM6Ly9zdGtn")}]
    chunks = [chunk("b05e25e3c7da_aHR0cHM6Ly9zdGtn", "tour-sheet.md")]

    serialized = json.dumps(build_graph(rows, chunks))

    for private in ("ungrounded", "b05e25e3c7da", "stdemo", "blob.core.windows.net"):
        assert private not in serialized


def test_passages_that_are_missing_from_the_chunk_index_are_left_out() -> None:
    graph = build_graph([triple("DL-1", "deliveredTo", "Kiel", "gone")], [chunk("other", "a.md")])

    assert graph["edges"][0]["passages"] == []
    assert graph["passages"] == {}


def test_file_names_are_decoded_from_the_blob_url() -> None:
    assert file_name("https://x.blob.core.windows.net/knowledge/cold-chain/logger%20report.md") == "logger report.md"


def test_the_ontology_lists_every_class_and_relationship_without_the_namespace() -> None:
    ontology = read_ontology(ONTOLOGY_FILE.read_text(encoding="utf-8"))

    assert {c["name"] for c in ontology["classes"]} >= {"Store", "Delivery", "TemperatureEvent"}
    exposed = next(r for r in ontology["relations"] if r["name"] == "exposedTo")
    assert (exposed["domain"], exposed["range"]) == ("Delivery", "TemperatureEvent")
    assert exposed["comment"]


def test_the_page_embeds_the_data_without_letting_it_close_the_script_tag() -> None:
    hostile = "</script><script>alert(1)</script> {{style}} {{script}}"
    payload = {"graph": {"nodes": [], "edges": [], "passages": {"p1": {"file": "a.md", "text": hostile}}}}

    page = render_page(payload)

    assert "</script><script>alert(1)" not in page
    assert "{{style}} {{script}}" in page  # data is inserted as it is, never mistaken for a placeholder
    data = re.search(r'<script id="graph-data" type="application/json">(.*?)</script>', page, re.DOTALL)
    assert data
    assert json.loads(data.group(1)) == payload


def test_the_page_inlines_its_styles_and_script_and_loads_only_pinned_libraries() -> None:
    page = render_page({"graph": {}})

    assert (ASSETS_DIR / "viewer.css").read_text(encoding="utf-8").strip() in page
    assert (ASSETS_DIR / "viewer.js").read_text(encoding="utf-8").strip() in page
    external = re.findall(r"<script\b[^>]*\bsrc=[^>]*>", page)
    assert len(external) == 2
    for tag in external:
        assert 'integrity="sha384-' in tag
        assert re.search(r"@\d+\.\d+\.\d+/", tag), "libraries are pinned to an exact version"
