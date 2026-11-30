from __future__ import annotations

import pytest
from azure.core.exceptions import HttpResponseError
from support import http_error

from bootstrap.retry import AuthorizationTimeout, is_authorization_error, retry_on_authorization


def forbidden() -> HttpResponseError:
    return http_error(403, "no role yet")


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
        raise http_error(400, "bad request")

    with pytest.raises(HttpResponseError):
        retry_on_authorization(action, what="test", sleep=lambda _: None)


def test_gives_up_with_an_explanation_when_the_timeout_passes() -> None:
    ticks = iter([0, 10, 20, 30, 40])

    def action() -> str:
        raise forbidden()

    with pytest.raises(AuthorizationTimeout) as raised:
        retry_on_authorization(action, what="upload a.md", timeout=25, sleep=lambda _: None, clock=lambda: next(ticks))

    message = str(raised.value)
    assert message.startswith("upload a.md: still not authorized after 25 seconds")
    assert "network rules" in message
    assert isinstance(raised.value.__cause__, HttpResponseError)


def test_the_explanation_quotes_only_the_first_line_of_a_multi_line_error() -> None:
    class StorageError(Exception):
        status_code = 403

    def action() -> str:
        raise StorageError("This request is not authorized.\nRequestId:abc\nTime:now")

    with pytest.raises(AuthorizationTimeout) as raised:
        retry_on_authorization(action, what="upload", timeout=0, sleep=lambda _: None, clock=lambda: 1)

    assert "(This request is not authorized.)" in str(raised.value)
    assert "RequestId" not in str(raised.value)


def test_recognizes_sdk_errors_by_status_code() -> None:
    assert is_authorization_error(http_error(401))
    assert is_authorization_error(http_error(403))
    assert not is_authorization_error(http_error(404))
    assert not is_authorization_error(ValueError("x"))
