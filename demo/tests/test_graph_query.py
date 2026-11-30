from __future__ import annotations

from typing import Any

import pytest

from bootstrap.__main__ import parse_args
from bootstrap.foundry_iq import graph_query
from bootstrap.settings import Settings


def knowledge_source(**created: str) -> dict[str, Any]:
    resources = {"index": "incident-graph-index", "graphIndex": "incident-graph-graph-index", **created}
    return {"name": "incident-graph", "azureBlobParameters": {"createdResources": resources}}


class FakeSearch:
    """Stands in for SearchAdminClient and remembers what was asked."""

    def __init__(self, source: dict[str, Any] | None) -> None:
        self.source = source
        self.gql: list[tuple[str, str]] = []

    def get_knowledge_source(self, name: str) -> dict[str, Any] | None:
        return self.source

    def query_graph(self, index: str, gql: str) -> dict[str, Any]:
        self.gql.append((index, gql))
        rows = [{"delivery": "DL-26-11-4413", "event": "INC-26-1117-RF22"}]
        return {"value": rows, "@search.graphStats": {"totalMs": 39}}


def test_gql_runs_against_the_graph_index_that_the_source_created(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeSearch(knowledge_source())
    query = "MATCH (d:Delivery)-[x]->(e:TemperatureEvent) RETURN d.name AS delivery, e.name AS event"

    graph_query.run_gql(fake, settings, query)  # type: ignore[arg-type]

    assert fake.gql == [("incident-graph-graph-index", query)]
    printed = capsys.readouterr().out
    assert "DL-26-11-4413  INC-26-1117-RF22" in printed
    assert "1 row in 39 ms" in printed


def test_a_missing_graph_source_says_how_to_create_it(settings: Settings) -> None:
    with pytest.raises(graph_query.GraphNotReady, match="ENABLE_ENTITY_GRAPH"):
        graph_query.graph_index_name(FakeSearch(None), settings)  # type: ignore[arg-type]


def test_a_source_without_a_graph_index_says_that_ingestion_may_still_run(settings: Settings) -> None:
    source = {"name": "incident-graph", "azureBlobParameters": {}}

    with pytest.raises(graph_query.GraphNotReady, match="no graph index yet"):
        graph_query.graph_index_name(FakeSearch(source), settings)  # type: ignore[arg-type]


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
