"""Reads the managed graph of the entity-graph knowledge source from Foundry IQ (Azure AI Search)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from bootstrap.search_api import MAX_DOCUMENTS_PER_REQUEST, SearchAdminClient
from bootstrap.settings import ONTOLOGY_FILE, Settings


class GraphUnavailable(RuntimeError):
    """The graph does not exist yet, or it is larger than the viewer can draw."""


@dataclass(frozen=True)
class GraphSnapshot:
    graph_index: str  # the managed index with one row per relationship and supporting passage
    triples: list[dict[str, Any]]
    chunks: list[dict[str, Any]]  # the passages that the triples were extracted from
    ontology: str  # JSON-LD text of the ontology that the graph was extracted with


def get_graph_source(client: SearchAdminClient, settings: Settings) -> dict[str, Any]:
    source = client.get_knowledge_source(settings.graph_source_name)
    if source is None:
        raise GraphUnavailable(
            f"The knowledge source '{settings.graph_source_name}' does not exist. Run `python hooks/run_bootstrap.py` "
            "with ENABLE_ENTITY_GRAPH=true to create it."
        )
    return source


def graph_index_name(source: dict[str, Any]) -> str:
    created = source.get("azureBlobParameters", {}).get("createdResources", {})
    name = created.get("graphIndex")
    if not name:
        raise GraphUnavailable(
            f"The knowledge source '{source['name']}' has no graph index yet. "
            "Ingestion may still be running; run `python hooks/run_bootstrap.py` and wait for it to finish."
        )
    return name


def read_all(client: SearchAdminClient, index: str, select: str) -> list[dict[str, Any]]:
    result = client.search_index(index, select=select)
    rows = result.get("value", [])
    total = result.get("@odata.count", len(rows))
    if total > MAX_DOCUMENTS_PER_REQUEST:
        raise GraphUnavailable(
            f"Index '{index}' holds {total} documents, more than the viewer reads ({MAX_DOCUMENTS_PER_REQUEST}). "
            "Query it with the `gql` command instead."
        )
    return rows


def read_snapshot(client: SearchAdminClient, settings: Settings) -> GraphSnapshot:
    source = get_graph_source(client, settings)
    parameters = source["azureBlobParameters"]
    graph_index = graph_index_name(source)

    triples = read_all(client, graph_index, select="*")
    chunks = read_all(client, parameters["createdResources"]["index"], select="uid,blob_url,snippet")
    # Show the ontology the graph was really extracted with; the local file only matters if the service hides it.
    ontology = parameters.get("graphExtraction", {}).get("ontology", {}).get("value")
    return GraphSnapshot(
        graph_index=graph_index,
        triples=triples,
        chunks=chunks,
        ontology=ontology or ONTOLOGY_FILE.read_text(encoding="utf-8"),
    )
