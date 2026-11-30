"""Run a GQL query against the entity graph and print the rows (`python -m bootstrap gql`).

The knowledge base translates a question into GQL when the agent asks for connections. This runs a query of your own
against the same managed graph index, without a language model, which makes it the quickest way to test the graph.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from azure.core.exceptions import ResourceNotFoundError
from azure.search.documents import SearchClient
from azure.search.documents.indexes import SearchIndexClient
from azure.search.documents.indexes.models import AzureBlobKnowledgeSource

from bootstrap.settings import Settings


class GraphNotReady(RuntimeError):
    """The entity graph does not exist yet."""


def graph_index_name(client: SearchIndexClient, settings: Settings) -> str:
    """The managed graph index that the graph knowledge source created."""
    try:
        source = client.get_knowledge_source(settings.graph_source_name)
    except ResourceNotFoundError as error:
        raise GraphNotReady(
            f"The knowledge source '{settings.graph_source_name}' does not exist. Run `python hooks/run_bootstrap.py` "
            "with ENABLE_ENTITY_GRAPH=true to create it."
        ) from error
    parameters = source.azure_blob_parameters if isinstance(source, AzureBlobKnowledgeSource) else None
    name = ((parameters.created_resources if parameters else None) or {}).get("graphIndex")
    if not name:
        raise GraphNotReady(
            f"The knowledge source '{settings.graph_source_name}' has no graph index yet. Ingestion may still be "
            "running; run `python hooks/run_bootstrap.py` and wait for it to finish."
        )
    return name


def format_cell(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def format_table(rows: list[dict[str, Any]]) -> str:
    """Left-aligned columns, in the order in which the query returned them."""
    if not rows:
        return "No rows."
    columns = list(rows[0])
    lines = [[format_cell(row.get(column)) for column in columns] for row in rows]
    widths = [max(len(column), *(len(line[index]) for line in lines)) for index, column in enumerate(columns)]

    def render(cells: Sequence[str]) -> str:
        return "  ".join(cell.ljust(width) for cell, width in zip(cells, widths, strict=True)).rstrip()

    return "\n".join([render(columns), render(["-" * width for width in widths]), *(render(line) for line in lines)])


def run_gql(graph: SearchClient, query: str) -> None:
    """Run the query on the graph index (a `SearchClient` for it) and print the rows."""
    result = graph.graph(gql=query)
    rows = list(result.value or [])
    print(format_table(rows))
    took = (result.statistics or {}).get("totalMs")
    print(f"\n{len(rows)} {'row' if len(rows) == 1 else 'rows'}" + (f" in {took} ms" if took is not None else ""))
