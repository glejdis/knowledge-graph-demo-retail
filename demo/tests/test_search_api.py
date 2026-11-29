from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from bootstrap.search_api import API_VERSION, SEARCH_SCOPE, SearchAdminClient, SearchApiError


class FakeCredential:
    def __init__(self) -> None:
        self.scopes: list[str] = []

    def get_token(self, scope: str) -> SimpleNamespace:
        self.scopes.append(scope)
        return SimpleNamespace(token="token-123")


class FakeResponse:
    def __init__(self, status_code: int = 200, body: dict[str, Any] | None = None, text: str = "") -> None:
        self.status_code = status_code
        self._body = body
        self.text = text or ("" if body is None else "{}")
        self.content = b"x" if body is not None else b""
        self.ok = status_code < 400

    def json(self) -> dict[str, Any]:
        if self._body is None:
            raise ValueError("no json")
        return self._body


class FakeSession:
    def __init__(self, response: FakeResponse) -> None:
        self.response = response
        self.requests: list[dict[str, Any]] = []

    def request(self, method: str, url: str, **kwargs: Any) -> FakeResponse:
        self.requests.append({"method": method, "url": url, **kwargs})
        return self.response


def client_with(response: FakeResponse) -> tuple[SearchAdminClient, FakeSession, FakeCredential]:
    session, credential = FakeSession(response), FakeCredential()
    return SearchAdminClient("https://srch.search.windows.net/", credential, session), session, credential  # type: ignore[arg-type]


def test_sends_a_bearer_token_and_the_preview_api_version() -> None:
    client, session, credential = client_with(FakeResponse(body={"name": "incident-kb"}))

    client.put_knowledge_base({"name": "incident-kb"})

    request = session.requests[0]
    assert request["method"] == "PUT"
    assert request["url"] == "https://srch.search.windows.net/knowledgebases('incident-kb')"
    assert request["params"] == {"api-version": API_VERSION}
    assert request["headers"] == {"Authorization": "Bearer token-123"}
    assert credential.scopes == [SEARCH_SCOPE]


def test_missing_objects_return_none_when_allowed() -> None:
    client, _, _ = client_with(FakeResponse(status_code=404, body={"error": {"message": "not found"}}))

    assert client.get_knowledge_base("incident-kb") is None


def test_errors_carry_the_status_and_the_service_message() -> None:
    client, _, _ = client_with(FakeResponse(status_code=403, body={"error": {"message": "no role"}}))

    with pytest.raises(SearchApiError) as error:
        client.get_knowledge_source_status("incident-docs")

    assert error.value.status_code == 403
    assert "no role" in str(error.value)


def test_deleting_something_that_is_already_gone_is_not_an_error() -> None:
    client, session, _ = client_with(FakeResponse(status_code=404, body={"error": {"message": "not found"}}))

    client.delete_knowledge_source("incident-graph")

    request = session.requests[0]
    assert request["method"] == "DELETE"
    assert request["url"].endswith("/knowledgesources('incident-graph')")


def test_search_index_asks_for_a_count_and_only_the_selected_fields() -> None:
    client, session, _ = client_with(FakeResponse(body={"@odata.count": 1, "value": [{"uid": "c1"}]}))

    result = client.search_index("incident-graph-index", select="uid,snippet")

    request = session.requests[0]
    assert request["method"] == "POST"
    assert request["url"].endswith("/indexes('incident-graph-index')/docs/search.post.search")
    assert request["json"] == {"search": "*", "count": True, "top": 1000, "select": "uid,snippet"}
    assert result["value"] == [{"uid": "c1"}]


def test_query_graph_posts_the_gql_to_the_graph_index() -> None:
    client, session, _ = client_with(FakeResponse(body={"value": [{"delivery": "DL-26-11-4413"}]}))

    result = client.query_graph("incident-graph-graph-index", "MATCH (d:Delivery) RETURN d.name AS delivery")

    request = session.requests[0]
    assert request["url"].endswith("/indexes('incident-graph-graph-index')/docs/search.graph")
    assert request["json"] == {"gql": "MATCH (d:Delivery) RETURN d.name AS delivery"}
    assert result["value"] == [{"delivery": "DL-26-11-4413"}]


def test_retrieve_asks_for_activity_and_posts_the_question() -> None:
    client, session, _ = client_with(FakeResponse(body={"response": []}))

    client.retrieve("incident-kb", "What happened?")

    request = session.requests[0]
    assert request["url"].endswith("/knowledgebases('incident-kb')/retrieve")
    assert request["json"]["messages"][0]["content"][0] == {"type": "text", "text": "What happened?"}
    assert request["json"]["includeActivity"] is True
