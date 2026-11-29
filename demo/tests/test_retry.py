from __future__ import annotations

import pytest

from bootstrap.retry import is_authorization_error, retry_on_authorization
from bootstrap.search_api import SearchApiError


def forbidden() -> SearchApiError:
    return SearchApiError(403, "GET", "/x", "no role yet")


def test_retries_authorization_errors_until_the_call_succeeds() -> None:
    attempts = {"count": 0}
    sleeps: list[float] = []

    def action() -> str:
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise forbidden()
        return "ok"

    assert retry_on_authorization(action, what="test", interval=5, sleep=sleeps.append) == "ok"
    assert sleeps == [5, 5]


def test_does_not_retry_other_errors() -> None:
    def action() -> str:
        raise SearchApiError(400, "PUT", "/x", "bad request")

    with pytest.raises(SearchApiError):
        retry_on_authorization(action, what="test", sleep=lambda _: None)


def test_gives_up_when_the_timeout_passes() -> None:
    ticks = iter([0, 10, 20, 30, 40])

    def action() -> str:
        raise forbidden()

    with pytest.raises(SearchApiError):
        retry_on_authorization(action, what="test", timeout=25, sleep=lambda _: None, clock=lambda: next(ticks))


def test_recognizes_sdk_errors_by_status_code() -> None:
    class SdkError(Exception):
        status_code = 401

    assert is_authorization_error(SdkError())
    assert not is_authorization_error(ValueError("x"))
