"""Reads the entity graph from Foundry IQ (Azure AI Search) with the app's own identity, and keeps it for a moment.

The Graph tab asks for the graph often (every time it opens or refreshes, and with every answer), so a read is reused
for `graph_cache_seconds`. The identity only needs the Search Index Data Reader role. The reads use the Azure AI Search
SDK (`azure-search-documents`).
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Protocol

from azure.core.credentials import TokenCredential
from azure.core.exceptions import AzureError, ClientAuthenticationError, HttpResponseError
from azure.search.documents import SearchClient

from .graph import build_graph
from .schemas import GraphResponse
from .settings import AppSettings

API_VERSION = "2026-11-01-preview"
MAX_DOCUMENTS = 1000  # the most that one search request returns
# Fail fast: the Graph tab should explain a problem within seconds instead of leaving a request waiting.
CLIENT_OPTIONS = {"connection_timeout": 10, "read_timeout": 30, "retry_total": 1}

# Only the fields that the viewer draws.
GRAPH_FIELDS = [
    "edge_hash",
    "subject",
    "subject_type",
    "subject_id",
    "subject_id_display_name",
    "predicate",
    "object",
    "object_type",
    "object_id",
    "object_id_display_name",
    "chunk_id",
]
CHUNK_FIELDS = ["uid", "blob_url", "snippet"]


class GraphUnavailable(RuntimeError):
    """The graph cannot be shown. The message is safe to show in the UI."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class GraphReader(Protocol):
    """The seam that tests and the offline preview replace."""

    def read(self) -> GraphResponse: ...


def explain(status_code: int) -> str:
    if status_code in (401, 403):
        return "The app is not allowed to read the graph yet. Role assignments can take a few minutes."
    if status_code == 404:
        return "The graph is not there yet. Run the bootstrap job and wait until the knowledge sources have ingested."
    return f"The search service could not return the graph (HTTP {status_code})."


class SearchGraphReader:
    """Two reads per refresh: the graph index (the relationships) and the chunk index (the passages that state them).

    `client_options` go to the two SDK clients (for example a different transport); they override `CLIENT_OPTIONS`.
    """

    def __init__(
        self,
        settings: AppSettings,
        credential: TokenCredential,
        *,
        clock: Callable[[], float] = time.monotonic,
        **client_options: Any,
    ) -> None:
        options = {**CLIENT_OPTIONS, **client_options}

        def index(name: str) -> SearchClient:
            return SearchClient(settings.search_endpoint, name, credential, api_version=API_VERSION, **options)

        self._settings = settings
        self._graph_index = index(settings.graph_index_name)
        self._chunk_index = index(settings.graph_chunks_index_name)
        self._clock = clock
        self._lock = threading.Lock()
        self._cached: GraphResponse | None = None
        self._expires_at = 0.0

    def read(self) -> GraphResponse:
        with self._lock:  # one read at a time: concurrent requests share the result
            now = self._clock()
            if self._cached is None or now >= self._expires_at:
                self._cached = self._fetch()
                self._expires_at = now + self._settings.graph_cache_seconds
            return self._cached

    def _fetch(self) -> GraphResponse:
        triples = self._documents(self._graph_index, GRAPH_FIELDS)
        chunks = self._documents(self._chunk_index, CHUNK_FIELDS)
        return GraphResponse(
            **build_graph(triples, chunks),
            index=self._settings.graph_index_name,
            loaded_at=datetime.now(UTC).isoformat(timespec="seconds"),
        )

    def _documents(self, index: SearchClient, select: list[str]) -> list[dict[str, Any]]:
        try:
            results = index.search(search_text="*", include_total_count=True, top=MAX_DOCUMENTS, select=select)
            rows = list(results)
            total = results.get_count()
        except ClientAuthenticationError as error:  # the service answered 401, or the identity got no token
            raise GraphUnavailable(explain(401), 401) from error
        except HttpResponseError as error:
            raise GraphUnavailable(explain(error.status_code), error.status_code) from error
        except AzureError as error:  # the request did not get an answer
            raise GraphUnavailable("The search service could not be reached.") from error
        if (total or 0) > MAX_DOCUMENTS:
            raise GraphUnavailable(f"The graph is larger than the {MAX_DOCUMENTS} rows that the Graph tab reads.")
        return rows
