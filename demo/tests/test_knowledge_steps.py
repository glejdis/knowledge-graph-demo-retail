from __future__ import annotations

from typing import Any

import pytest

from bootstrap.foundry_iq import knowledge
from bootstrap.foundry_iq.search_api import SearchApiError
from bootstrap.settings import Settings


class FakeSearch:
    """Just enough of SearchAdminClient for the knowledge steps."""

    def __init__(self, statuses: list[dict[str, Any]] | None = None, existing_kb: dict[str, Any] | None = None) -> None:
        self.statuses = list(statuses or [])
        self.existing_kb = existing_kb
        self.calls: list[tuple[str, str]] = []
        self.put_error: SearchApiError | None = None

    def get_knowledge_source_status(self, name: str) -> dict[str, Any]:
        return self.statuses.pop(0)

    def get_knowledge_base(self, name: str) -> dict[str, Any] | None:
        return self.existing_kb

    def delete_knowledge_base(self, name: str) -> None:
        self.calls.append(("delete", name))

    def delete_knowledge_source(self, name: str) -> None:
        self.calls.append(("delete-source", name))

    def put_knowledge_base(self, definition: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(("put", definition["name"]))
        return definition

    def put_knowledge_source(self, definition: dict[str, Any]) -> dict[str, Any]:
        if self.put_error:
            raise self.put_error
        self.calls.append(("put-source", definition["name"]))
        return definition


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
    search.put_error = SearchApiError(400, "PUT", "/knowledgesources('incident-graph')", "unsupported")

    assert knowledge.try_create_graph_source(search, {"name": "incident-graph"}) is False


def test_graph_source_authorization_errors_are_not_swallowed() -> None:
    search = FakeSearch()
    search.put_error = SearchApiError(403, "PUT", "/knowledgesources('incident-graph')", "forbidden")

    with pytest.raises(SearchApiError):
        knowledge.try_create_graph_source(search, {"name": "incident-graph"})
