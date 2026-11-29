"""The entity graph of the web app: building it, reading it from the search service, and serving it."""

from __future__ import annotations

import json
import re
from types import SimpleNamespace
from typing import Any

import pytest
import requests
from fastapi.testclient import TestClient

from app.agent_client import AgentReply
from app.graph import build_graph, file_name, mentioned_names
from app.graph_source import GRAPH_FIELDS, GraphUnavailable, SearchGraphReader
from app.main import create_app
from app.offline import GRAPH_FIXTURE, OFFLINE_GRAPH_ROWS, OfflineGraphReader
from app.schemas import GraphResponse
from app.settings import AppSettings
from bootstrap.settings import Settings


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


# --- building the graph -------------------------------------------------------------------------------------------


def test_a_relationship_stated_in_several_passages_is_one_edge_with_all_its_passages() -> None:
    rows = [
        triple("DL-1", "deliveredTo", "ST-1", "chunk-b"),
        triple("DL-1", "deliveredTo", "ST-1", "chunk-a"),
        triple("DL-1", "deliveredTo", "ST-1", "chunk-a"),
    ]

    graph = build_graph(rows, [chunk("chunk-a", "a.md"), chunk("chunk-b", "b.md")])

    assert [node["name"] for node in graph["nodes"]] == ["DL-1", "ST-1"]
    assert len(graph["edges"]) == 1
    assert len(graph["edges"][0]["passages"]) == 2
    assert {passage["file"] for passage in graph["passages"].values()} == {"a.md", "b.md"}


def test_ids_are_short_and_do_not_depend_on_the_order_of_the_rows() -> None:
    rows = [
        triple("DL-2", "partOfTour", "T-1", "c1", object_type="Tour"),
        triple("DL-1", "deliveredTo", "ST-1", "c1"),
    ]
    chunks = [chunk("c1", "tour-sheet.md")]

    forward, backward = build_graph(rows, chunks), build_graph(list(reversed(rows)), chunks)

    assert forward == backward
    assert [(node["id"], node["type"], node["name"]) for node in forward["nodes"]] == [
        ("n1", "Delivery", "DL-1"),
        ("n2", "Delivery", "DL-2"),
        ("n3", "Store", "ST-1"),
        ("n4", "Tour", "T-1"),
    ]
    assert [edge["id"] for edge in forward["edges"]] == ["e1", "e2"]


def test_attribute_values_are_not_relationships() -> None:
    attribute = {**triple("DL-1", "prop:weight", "12", "c1"), "object_id": None, "object_double": 12.0}

    graph = build_graph([attribute, triple("DL-1", "deliveredTo", "ST-1", "c1")], [chunk("c1", "a.md")])

    assert [edge["predicate"] for edge in graph["edges"]] == ["deliveredTo"]


def test_the_output_carries_no_service_identifiers_or_resource_names() -> None:
    rows = [triple("DL-1", "deliveredTo", "ST-1", "b05e25e3c7da_aHR0cHM6Ly9zdGtn")]
    chunks = [chunk("b05e25e3c7da_aHR0cHM6Ly9zdGtn", "tour-sheet.md")]

    serialized = json.dumps(build_graph(rows, chunks))

    for private in ("ungrounded", "b05e25e3c7da", "stdemo", "blob.core.windows.net"):
        assert private not in serialized


def test_passages_that_are_missing_from_the_chunk_index_are_left_out() -> None:
    graph = build_graph([triple("DL-1", "deliveredTo", "ST-1", "gone")], [chunk("other", "a.md")])

    assert graph["edges"][0]["passages"] == []
    assert graph["passages"] == {}


def test_file_names_are_decoded_from_the_blob_url() -> None:
    assert file_name("https://x.blob.core.windows.net/knowledge/cold-chain/logger%20report.md") == "logger report.md"


# --- which entities an answer mentions ----------------------------------------------------------------------------


def test_an_entity_counts_as_mentioned_only_as_a_whole_identifier() -> None:
    names = ["T-1117-03", "ST-KI-003", "DL-26-11-4413"]

    assert mentioned_names("Tour T-1117-03, store ST-KI-003.", names) == ["T-1117-03", "ST-KI-003"]
    assert mentioned_names("Tour T-1117-030 and DL-26-11-44130.", names) == []
    assert mentioned_names("(DL-26-11-4413)", names) == ["DL-26-11-4413"]


def test_mentions_ignore_case_and_special_characters_in_names() -> None:
    assert mentioned_names("the kiel-holtenau store", ["Kiel-Holtenau", ""]) == ["Kiel-Holtenau"]
    assert mentioned_names("Article X (500 ml)", ["X (500 ml)"]) == ["X (500 ml)"]


# --- reading the search service -----------------------------------------------------------------------------------


class FakeCredential:
    def __init__(self) -> None:
        self.scopes: list[str] = []

    def get_token(self, scope: str) -> SimpleNamespace:
        self.scopes.append(scope)
        return SimpleNamespace(token="token-123")


class FakeResponse:
    def __init__(self, rows: list[dict[str, Any]] | None = None, status: int = 200, count: int | None = None) -> None:
        self.status_code = status
        self.ok = status < 400
        self._body = {"value": rows or [], "@odata.count": len(rows or []) if count is None else count}

    def json(self) -> dict[str, Any]:
        return self._body


class FakeSession:
    """Answers each search request from the index named in its URL."""

    def __init__(self, indexes: dict[str, FakeResponse | Exception]) -> None:
        self.indexes = indexes
        self.requests: list[dict[str, Any]] = []

    def post(self, url: str, **kwargs: Any) -> FakeResponse:
        self.requests.append({"url": url, **kwargs})
        index = re.search(r"/indexes\('([^']+)'\)", url).group(1)  # type: ignore[union-attr]
        answer = self.indexes[index]
        if isinstance(answer, Exception):
            raise answer
        return answer


SETTINGS = AppSettings(search_endpoint="https://srch.search.windows.net/", graph_cache_seconds=30)


def working_session() -> FakeSession:
    return FakeSession(
        {
            "incident-graph-graph-index": FakeResponse([triple("DL-1", "deliveredTo", "ST-1", "c1")]),
            "incident-graph-index": FakeResponse([chunk("c1", "tour-sheet.md", "DL-1 went to ST-1")]),
        }
    )


def test_the_reader_asks_both_indexes_with_its_own_identity() -> None:
    session, credential = working_session(), FakeCredential()

    graph = SearchGraphReader(SETTINGS, credential, session).read()  # type: ignore[arg-type]

    assert [request["url"] for request in session.requests] == [
        "https://srch.search.windows.net/indexes('incident-graph-graph-index')/docs/search.post.search",
        "https://srch.search.windows.net/indexes('incident-graph-index')/docs/search.post.search",
    ]
    assert session.requests[0]["json"]["select"] == GRAPH_FIELDS
    assert session.requests[0]["headers"] == {"Authorization": "Bearer token-123"}
    assert credential.scopes == ["https://search.azure.com/.default"] * 2
    assert [node.name for node in graph.nodes] == ["DL-1", "ST-1"]
    assert graph.passages["p1"].text == "DL-1 went to ST-1"
    assert graph.index == "incident-graph-graph-index"


def test_a_read_is_reused_until_it_expires_and_a_failure_is_not_kept() -> None:
    now = [0.0]
    session = working_session()
    reader = SearchGraphReader(SETTINGS, FakeCredential(), session, clock=lambda: now[0])  # type: ignore[arg-type]

    first = reader.read()
    now[0] = 29.0
    assert reader.read() is first
    assert len(session.requests) == 2

    now[0] = 31.0
    assert reader.read() is not first
    assert len(session.requests) == 4

    session.indexes["incident-graph-graph-index"] = FakeResponse(status=403)
    now[0] = 100.0
    with pytest.raises(GraphUnavailable):
        reader.read()
    session.indexes["incident-graph-graph-index"] = FakeResponse([triple("DL-1", "deliveredTo", "ST-1", "c1")])
    assert reader.read().nodes  # the next call tries again instead of repeating the failure


@pytest.mark.parametrize(
    ("answer", "status", "message"),
    [
        (FakeResponse(status=403), 403, "Role assignments"),
        (FakeResponse(status=404), 404, "not there yet"),
        (FakeResponse(status=500), 500, "HTTP 500"),
        (requests.ConnectionError("boom"), None, "could not be reached"),
        (FakeResponse([], count=5000), None, "larger than"),
    ],
)
def test_failures_are_explained_without_internal_details(answer: Any, status: int | None, message: str) -> None:
    session = FakeSession({"incident-graph-graph-index": answer, "incident-graph-index": FakeResponse()})

    with pytest.raises(GraphUnavailable, match=message) as error:
        SearchGraphReader(SETTINGS, FakeCredential(), session).read()  # type: ignore[arg-type]

    assert error.value.status_code == status
    assert "boom" not in str(error.value)


def test_index_names_follow_the_knowledge_source_and_match_the_bootstrap_job(azd_env: dict[str, str]) -> None:
    settings = AppSettings.from_env({"AZURE_SEARCH_ENDPOINT": "https://s", "GRAPH_SOURCE_NAME": "demo"})

    assert (settings.graph_index_name, settings.graph_chunks_index_name) == ("demo-graph-index", "demo-index")
    assert AppSettings().graph_source_name == Settings.from_env(azd_env).graph_source_name


def test_the_graph_needs_the_search_endpoint_or_the_offline_preview() -> None:
    assert AppSettings().graph_enabled is False
    assert AppSettings(search_endpoint="https://s").graph_enabled is True
    assert AppSettings(offline=True).graph_enabled is True


# --- the API ------------------------------------------------------------------------------------------------------


def small_graph() -> GraphResponse:
    return GraphResponse(
        **build_graph(
            [
                triple("DL-26-11-4413", "deliveredTo", "ST-LU-007", "c1"),
                triple("DL-26-11-4413", "partOfTour", "T-1117-03", "c1", object_type="Tour"),
            ],
            [chunk("c1", "tour-sheet.md")],
        ),
        index="incident-graph-graph-index",
        loaded_at="2026-11-29T14:00:00+00:00",
    )


class FakeGraph:
    def __init__(self, error: GraphUnavailable | None = None) -> None:
        self.error = error

    def read(self) -> GraphResponse:
        if self.error:
            raise self.error
        return small_graph()


class FakeAgent:
    def __init__(self, answer: str, graph_values: list[str]) -> None:
        self.answer, self.graph_values = answer, graph_values

    def ask(self, question: str, conversation_id: str | None) -> AgentReply:
        return AgentReply(conversation_id="c", answer=self.answer, graph_values=self.graph_values)


CONFIGURED = AppSettings(project_endpoint="https://aif/api/projects/p", agent_name="incident-investigator")


def chat(graph: FakeGraph | None, answer: str, graph_values: list[str]) -> dict[str, Any]:
    client = TestClient(create_app(CONFIGURED, FakeAgent(answer, graph_values), graph))  # type: ignore[arg-type]
    return client.post("/api/chat", json={"message": "q"}).json()


def test_the_graph_is_served_and_the_config_says_so() -> None:
    client = TestClient(create_app(CONFIGURED, graph_reader=FakeGraph()))  # type: ignore[arg-type]

    body = client.get("/api/graph").json()

    assert [node["name"] for node in body["nodes"]] == ["DL-26-11-4413", "ST-LU-007", "T-1117-03"]
    assert body["passages"]["p1"]["file"] == "tour-sheet.md"
    assert client.get("/api/config").json()["graph"] is True


def test_without_a_search_endpoint_the_graph_is_not_offered() -> None:
    client = TestClient(create_app(CONFIGURED))

    assert client.get("/api/config").json()["graph"] is False
    assert client.get("/api/graph").status_code == 503


def test_an_unreadable_graph_is_a_502_with_a_safe_message() -> None:
    reader = FakeGraph(GraphUnavailable("The app is not allowed to read the graph yet.", 403))

    response = TestClient(create_app(CONFIGURED, graph_reader=reader)).get("/api/graph")  # type: ignore[arg-type]

    assert response.status_code == 502
    assert "not allowed" in response.json()["detail"]


def test_the_entities_behind_an_answer_are_those_the_graph_returned_and_those_it_mentions() -> None:
    body = chat(
        FakeGraph(),
        answer="Delivery DL-26-11-4413 was on tour T-1117-03 [tour-sheet.md].",
        graph_values=["ST-LU-007", "exposed", "DL-26-11-4413", "ST-GONE-999"],
    )

    # The query's own cells that are entities come first, then the entities that the text mentions; other cells drop.
    assert body["graph_entities"] == ["ST-LU-007", "DL-26-11-4413", "T-1117-03"]


def test_the_chat_still_answers_when_the_graph_cannot_be_read() -> None:
    body = chat(FakeGraph(GraphUnavailable("down")), "DL-26-11-4413 was exposed.", ["DL-26-11-4413"])

    assert body["answer"].startswith("DL-26-11-4413")
    assert body["graph_entities"] == []


# --- the offline preview ------------------------------------------------------------------------------------------


def test_the_offline_graph_is_consistent_and_free_of_azure_names() -> None:
    text = GRAPH_FIXTURE.read_text(encoding="utf-8")
    graph = OfflineGraphReader().read()

    ids = {node.id for node in graph.nodes}
    assert all(edge.source in ids and edge.target in ids for edge in graph.edges)
    assert all(passage in graph.passages for edge in graph.edges for passage in edge.passages)
    for private in ("ungrounded", "blob.core.windows.net", "search.windows.net"):
        assert private not in text


def test_the_offline_preview_lights_up_the_entities_of_its_example_answer() -> None:
    client = TestClient(create_app(AppSettings(offline=True)))

    body = client.post("/api/chat", json={"message": "hi"}).json()

    names = {node["name"] for node in client.get("/api/graph").json()["nodes"]}
    assert {value for row in OFFLINE_GRAPH_ROWS for value in row if value.startswith(("ST-", "DL-"))} <= names
    assert {"DL-26-11-4413", "ST-KI-003", "T-1117-03"} <= set(body["graph_entities"])
    assert set(body["graph_entities"]) <= names
