"""A thin REST client for the Foundry IQ (Azure AI Search) APIs that the bootstrap job and the graph explorer use."""

from __future__ import annotations

from typing import Any

import requests
from azure.core.credentials import TokenCredential

API_VERSION = "2026-11-01-preview"
SEARCH_SCOPE = "https://search.azure.com/.default"
REQUEST_TIMEOUT_SECONDS = 120
MAX_DOCUMENTS_PER_REQUEST = 1000  # the most that one search request can return


class SearchApiError(RuntimeError):
    """The search service rejected a request."""

    def __init__(self, status_code: int, method: str, path: str, detail: str) -> None:
        super().__init__(f"{method} {path} failed with HTTP {status_code}: {detail}")
        self.status_code = status_code


class SearchAdminClient:
    def __init__(
        self,
        endpoint: str,
        credential: TokenCredential,
        session: requests.Session | None = None,
    ) -> None:
        self._endpoint = endpoint.rstrip("/")
        self._credential = credential
        self._session = session or requests.Session()

    # --- knowledge sources -------------------------------------------------------------------------------------

    def put_knowledge_source(self, definition: dict[str, Any]) -> dict[str, Any]:
        return self._request("PUT", f"/knowledgesources('{definition['name']}')", json=definition) or {}

    def get_knowledge_source(self, name: str) -> dict[str, Any] | None:
        return self._request("GET", f"/knowledgesources('{name}')", allow_missing=True)

    def get_knowledge_source_status(self, name: str) -> dict[str, Any]:
        return self._request("GET", f"/knowledgesources('{name}')/status") or {}

    def delete_knowledge_source(self, name: str) -> None:
        self._request("DELETE", f"/knowledgesources('{name}')", allow_missing=True)

    # --- knowledge bases ---------------------------------------------------------------------------------------

    def put_knowledge_base(self, definition: dict[str, Any]) -> dict[str, Any]:
        return self._request("PUT", f"/knowledgebases('{definition['name']}')", json=definition) or {}

    def get_knowledge_base(self, name: str) -> dict[str, Any] | None:
        return self._request("GET", f"/knowledgebases('{name}')", allow_missing=True)

    def delete_knowledge_base(self, name: str) -> None:
        self._request("DELETE", f"/knowledgebases('{name}')", allow_missing=True)

    def retrieve(self, knowledge_base: str, question: str) -> dict[str, Any]:
        body = {
            "messages": [{"role": "user", "content": [{"type": "text", "text": question}]}],
            "includeActivity": True,
        }
        return self._request("POST", f"/knowledgebases('{knowledge_base}')/retrieve", json=body) or {}

    # --- indexes and graph queries (read-only) -----------------------------------------------------------------

    def search_index(
        self, index: str, *, select: str | None = None, top: int = MAX_DOCUMENTS_PER_REQUEST
    ) -> dict[str, Any]:
        """Return up to `top` documents of an index. `@odata.count` in the result is the total in the index."""
        body: dict[str, Any] = {"search": "*", "count": True, "top": top}
        if select:
            body["select"] = select
        return self._request("POST", f"/indexes('{index}')/docs/search.post.search", json=body) or {}

    def query_graph(self, index: str, gql: str) -> dict[str, Any]:
        """Run a GQL query against a managed graph index. The rows are in `value`."""
        return self._request("POST", f"/indexes('{index}')/docs/search.graph", json={"gql": gql}) or {}

    # --- plumbing ----------------------------------------------------------------------------------------------

    def _request(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None = None,
        allow_missing: bool = False,
    ) -> dict[str, Any] | None:
        token = self._credential.get_token(SEARCH_SCOPE).token
        response = self._session.request(
            method,
            f"{self._endpoint}{path}",
            params={"api-version": API_VERSION},
            json=json,
            headers={"Authorization": f"Bearer {token}"},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        if response.status_code == 404 and allow_missing:
            return None
        if not response.ok:
            raise SearchApiError(response.status_code, method, path, _error_detail(response))
        return response.json() if response.content else {}


def _error_detail(response: requests.Response) -> str:
    try:
        error = response.json().get("error", {})
        return error.get("message") or response.text[:500]
    except ValueError:
        return response.text[:500]
