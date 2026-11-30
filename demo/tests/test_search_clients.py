"""The knowledge steps against the real Azure AI Search SDK, with a fake network underneath.

The SDK builds the requests and parses the answers, so these tests show what goes over the wire (the preview API, the
identity, the bodies) and how the SDK reports errors, which the steps and the retry helper rely on.
"""

from __future__ import annotations

import json

import pytest
from azure.core.exceptions import HttpResponseError
from support import FakeCredential, FakeSession, offline_options

from bootstrap.retry import is_authorization_error
from bootstrap.settings import ONTOLOGY_FILE, SEARCH_API_VERSION, Settings
from foundry_iq import clients, knowledge

ENDPOINT = "https://srch-demo.search.windows.net"
API = f"api-version={SEARCH_API_VERSION}"


def test_the_definitions_are_sent_as_built_with_the_identity_of_the_job(settings: Settings) -> None:
    session, credential = FakeSession({"name": "accepted"}), FakeCredential()
    session.answer(
        "/knowledgebases(",
        {"name": "incident-kb", "knowledgeSources": [{"name": "incident-docs"}, {"name": "incident-graph"}]},
    )
    index_client = clients.index_client(ENDPOINT, credential, **offline_options(session))
    ontology = json.loads(ONTOLOGY_FILE.read_text(encoding="utf-8"))
    source = knowledge.graph_source_definition(settings, ontology)
    base = knowledge.knowledge_base_definition(settings, ["incident-docs", "incident-graph"])

    knowledge.create_knowledge_source(index_client, source)
    # It reads the knowledge base first: the sources match, so the knowledge base is updated, not recreated.
    knowledge.ensure_knowledge_base(index_client, base)

    put_source, get_base, put_base = session.sent
    assert (put_source["method"], put_source["url"]) == ("PUT", f"{ENDPOINT}/knowledgesources('incident-graph')?{API}")
    assert FakeSession.json_body(put_source) == source.as_dict()
    assert (get_base["method"], get_base["url"]) == ("GET", f"{ENDPOINT}/knowledgebases('incident-kb')?{API}")
    assert (put_base["method"], put_base["url"]) == ("PUT", f"{ENDPOINT}/knowledgebases('incident-kb')?{API}")
    assert FakeSession.json_body(put_base) == base.as_dict()
    assert all(request["headers"]["Authorization"] == "Bearer token-123" for request in session.sent)
    assert set(credential.scopes) == {"https://search.azure.com/.default"}


def test_deleting_what_is_already_gone_is_not_an_error(settings: Settings) -> None:
    session = FakeSession({"error": {"message": "not found"}}, status=404)

    knowledge.delete_knowledge(clients.index_client(ENDPOINT, FakeCredential(), **offline_options(session)), settings)

    assert [(request["method"], request["url"].removeprefix(ENDPOINT).split("?")[0]) for request in session.sent] == [
        ("DELETE", "/knowledgebases('incident-kb')"),
        ("DELETE", "/knowledgesources('incident-graph')"),
        ("DELETE", "/knowledgesources('incident-docs')"),
    ]


@pytest.mark.parametrize("status", [401, 403])
def test_the_retry_helper_recognizes_the_sdk_errors_for_missing_permissions(status: int) -> None:
    session = FakeSession({"error": {"message": "no role yet"}}, status=status)
    index_client = clients.index_client(ENDPOINT, FakeCredential(), **offline_options(session))

    with pytest.raises(HttpResponseError) as error:
        index_client.get_knowledge_source_status("incident-docs")

    assert is_authorization_error(error.value)
