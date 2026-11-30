from __future__ import annotations

from typing import Any

import pytest
from azure.search.documents import SearchClient
from azure.search.documents.indexes import SearchIndexClient
from support import FakeCredential, FakeSession, offline_options

from bootstrap.__main__ import parse_args
from bootstrap.settings import SEARCH_API_VERSION, Settings
from foundry_iq import clients, graph_query

ENDPOINT = "https://srch-demo.search.windows.net"
GRAPH_INDEX = "incident-graph-graph-index"


def index_client(session: FakeSession) -> SearchIndexClient:
    return clients.index_client(ENDPOINT, FakeCredential(), **offline_options(session))


def graph_client(session: FakeSession) -> SearchClient:
    return clients.search_client(ENDPOINT, FakeCredential(), GRAPH_INDEX, **offline_options(session))


def knowledge_source(**azure_blob_parameters: Any) -> dict[str, Any]:
    """The graph source as the service returns it."""
    return {"name": "incident-graph", "kind": "azureBlob", "azureBlobParameters": azure_blob_parameters}


def test_the_graph_index_is_the_one_that_the_source_created(settings: Settings) -> None:
    resources = {"index": "incident-graph-index", "graphIndex": GRAPH_INDEX}
    session = FakeSession(knowledge_source(createdResources=resources))

    assert graph_query.graph_index_name(index_client(session), settings) == GRAPH_INDEX
    assert session.sent[0]["url"] == f"{ENDPOINT}/knowledgesources('incident-graph')?api-version={SEARCH_API_VERSION}"


def test_a_missing_graph_source_says_how_to_create_it(settings: Settings) -> None:
    session = FakeSession({"error": {"message": "The knowledge source was not found."}}, status=404)

    with pytest.raises(graph_query.GraphNotReady, match="ENABLE_ENTITY_GRAPH"):
        graph_query.graph_index_name(index_client(session), settings)


def test_a_source_without_a_graph_index_says_that_ingestion_may_still_run(settings: Settings) -> None:
    with pytest.raises(graph_query.GraphNotReady, match="no graph index yet"):
        graph_query.graph_index_name(index_client(FakeSession(knowledge_source())), settings)


def test_gql_goes_to_the_graph_index_and_the_rows_are_printed(capsys: pytest.CaptureFixture[str]) -> None:
    rows = [{"delivery": "DL-26-11-4413", "event": "INC-26-1117-RF22"}]
    session = FakeSession({"value": rows, "@search.graphStats": {"totalMs": 39}})
    query = "MATCH (d:Delivery)-[x]->(e:TemperatureEvent) RETURN d.name AS delivery, e.name AS event"

    graph_query.run_gql(graph_client(session), query)

    (request,) = session.sent
    assert request["method"] == "POST"
    assert request["url"] == f"{ENDPOINT}/indexes('{GRAPH_INDEX}')/docs/search.graph?api-version={SEARCH_API_VERSION}"
    assert FakeSession.json_body(request) == {"gql": query}
    printed = capsys.readouterr().out
    assert "DL-26-11-4413  INC-26-1117-RF22" in printed
    assert "1 row in 39 ms" in printed


def test_a_table_aligns_the_columns_and_writes_other_values_as_json() -> None:
    table = graph_query.format_table([{"store": "ST-KI-003", "count": 2}, {"store": "ST-LU-007", "count": None}])

    assert table.splitlines() == [
        "store      count",
        "---------  -----",
        "ST-KI-003  2",
        "ST-LU-007  null",
    ]
    assert graph_query.format_table([]) == "No rows."
    assert graph_query.format_cell({"a": 1}) == '{"a": 1}'


def test_gql_is_a_command_of_the_bootstrap_job() -> None:
    assert parse_args(["gql", "MATCH (n) RETURN n"]).query == "MATCH (n) RETURN n"
    assert parse_args([]).command == "provision"
    with pytest.raises(SystemExit):
        parse_args(["gql"])
