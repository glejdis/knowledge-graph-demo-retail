from __future__ import annotations

from typing import Any

import pytest
from azure.core.exceptions import HttpResponseError, ResourceNotFoundError
from azure.search.documents.indexes.models import AzureBlobKnowledgeSource, KnowledgeBase
from azure.search.documents.knowledgebases.models import KnowledgeSourceStatus
from support import http_error

from bootstrap.settings import Settings
from foundry_iq import knowledge


class FakeSearch:
    """Just enough of SearchIndexClient for the knowledge steps. Statuses and the existing knowledge base are given
    as the JSON that the service returns."""

    def __init__(self, statuses: list[dict[str, Any]] | None = None, existing_kb: dict[str, Any] | None = None) -> None:
        self.statuses = [KnowledgeSourceStatus(status) for status in statuses or []]
        self.existing_kb = None if existing_kb is None else KnowledgeBase(existing_kb)
        self.calls: list[tuple[str, str]] = []
        self.put_error: HttpResponseError | None = None

    def get_knowledge_source_status(self, name: str) -> KnowledgeSourceStatus:
        return self.statuses.pop(0)

    def get_knowledge_base(self, name: str) -> KnowledgeBase:
        if self.existing_kb is None:
            raise ResourceNotFoundError("The knowledge base does not exist.")
        return self.existing_kb

    def delete_knowledge_base(self, name: str) -> None:
        self.calls.append(("delete", name))

    def delete_knowledge_source(self, name: str) -> None:
        self.calls.append(("delete-source", name))

    def create_or_update_knowledge_base(self, knowledge_base: KnowledgeBase) -> KnowledgeBase:
        self.calls.append(("put", knowledge_base.name))
        return knowledge_base

    def create_or_update_knowledge_source(self, source: AzureBlobKnowledgeSource) -> AzureBlobKnowledgeSource:
        if self.put_error:
            raise self.put_error
        self.calls.append(("put-source", source.name))
        return source


def no_sleep(_: float) -> None:
    return None


@pytest.fixture(autouse=True)
def no_retry_delay(monkeypatch: pytest.MonkeyPatch) -> None:
    """The 401/403 retry loop is covered in test_retry.py. Here a failing call must surface at once."""
    monkeypatch.setattr(knowledge, "retry_on_authorization", lambda action, **_: action())


# Status payloads as returned by a live service (API 2026-11-01-preview), trimmed to what matters.
RUNNING_STATUS = {
    "kind": "azureBlob",
    "synchronizationStatus": "active",
    "currentSynchronizationState": {
        "startTime": "2026-11-29T12:08:49.44Z",
        "endTime": None,
        "itemsUpdatesProcessed": 5,
        "itemsUpdatesFailed": 0,
        "itemsSkipped": 0,
        "errors": [],
    },
    "lastSynchronizationState": None,
}
FINISHED_STATUS = {
    "kind": "azureBlob",
    "synchronizationStatus": "active",
    "currentSynchronizationState": None,
    "lastSynchronizationState": {
        "startTime": "2026-11-29T12:08:42.299Z",
        "endTime": "2026-11-29T12:08:51.351Z",
        "itemsUpdatesProcessed": 16,
        "itemsUpdatesFailed": 0,
        "itemsSkipped": 0,
        "errors": [],
    },
}


def test_wait_for_ingestion_returns_after_the_first_synchronization_ends() -> None:
    search = FakeSearch([{}, RUNNING_STATUS, FINISHED_STATUS])

    result = knowledge.wait_for_ingestion(search, "incident-docs", sleep=no_sleep)

    assert (result.processed, result.failed) == (16, 0)
    assert search.statuses == []


def test_wait_for_ingestion_keeps_waiting_while_a_synchronization_is_running() -> None:
    """A finished earlier synchronization must not end the wait while a new one is in progress."""
    still_running = {**FINISHED_STATUS, "currentSynchronizationState": RUNNING_STATUS["currentSynchronizationState"]}
    search = FakeSearch([still_running, FINISHED_STATUS])

    knowledge.wait_for_ingestion(search, "incident-docs", sleep=no_sleep)

    assert search.statuses == []


def test_wait_for_ingestion_reports_failed_items() -> None:
    search = FakeSearch(
        [
            {
                "lastSynchronizationState": {
                    "endTime": "2026-11-29T10:00:00Z",
                    "itemsUpdatesFailed": 1,
                    "errors": [{"key": "a.md", "errorMessage": "could not parse"}],
                }
            }
        ]
    )

    result = knowledge.wait_for_ingestion(search, "incident-docs", sleep=no_sleep)

    assert result.failed == 1
    assert result.errors == ["a.md: could not parse"]


def test_wait_for_ingestion_gives_up_after_the_timeout() -> None:
    ticks = iter(range(0, 1000, 100))
    search = FakeSearch([{}] * 20)

    with pytest.raises(knowledge.IngestionError):
        knowledge.wait_for_ingestion(
            search,
            "incident-docs",
            timeout=250,
            sleep=no_sleep,
            clock=lambda: next(ticks),
        )


def test_knowledge_base_is_recreated_when_its_sources_change(settings: Settings) -> None:
    search = FakeSearch(existing_kb={"knowledgeSources": [{"name": "incident-docs"}]})
    definition = knowledge.knowledge_base_definition(settings, ["incident-docs", "incident-graph"])

    knowledge.ensure_knowledge_base(search, definition)

    assert search.calls == [("delete", "incident-kb"), ("put", "incident-kb")]


def test_knowledge_base_is_updated_in_place_when_sources_match(settings: Settings) -> None:
    search = FakeSearch(existing_kb={"knowledgeSources": [{"name": "incident-docs"}]})

    knowledge.ensure_knowledge_base(search, knowledge.knowledge_base_definition(settings, ["incident-docs"]))

    assert search.calls == [("put", "incident-kb")]


def test_knowledge_base_is_created_when_it_does_not_exist_yet(settings: Settings) -> None:
    search = FakeSearch()

    knowledge.ensure_knowledge_base(search, knowledge.knowledge_base_definition(settings, ["incident-docs"]))

    assert search.calls == [("put", "incident-kb")]


def test_reset_deletes_the_knowledge_base_before_the_sources_it_uses(settings: Settings) -> None:
    search = FakeSearch()

    knowledge.delete_knowledge(search, settings)

    assert search.calls == [
        ("delete", "incident-kb"),
        ("delete-source", "incident-graph"),
        ("delete-source", "incident-docs"),
    ]


def test_graph_source_failure_falls_back_to_documents_only() -> None:
    search = FakeSearch()
    search.put_error = http_error(400, "unsupported")

    assert knowledge.try_create_graph_source(search, AzureBlobKnowledgeSource(name="incident-graph")) is False


def test_graph_source_authorization_errors_are_not_swallowed() -> None:
    search = FakeSearch()
    search.put_error = http_error(403, "forbidden")

    with pytest.raises(HttpResponseError):
        knowledge.try_create_graph_source(search, AzureBlobKnowledgeSource(name="incident-graph"))
