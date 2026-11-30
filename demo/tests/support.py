"""Test doubles for the Azure SDK clients, shared by the tests of the knowledge code and of the web app."""

from __future__ import annotations

import io
import json
import time
from typing import Any

import requests
from azure.core.credentials import AccessToken
from azure.core.exceptions import HttpResponseError
from azure.core.pipeline.transport import RequestsTransport
from urllib3.response import HTTPResponse


def http_error(status_code: int, message: str = "failed") -> HttpResponseError:
    """What an SDK client raises when the service answers with an error status."""
    error = HttpResponseError(message)
    error.status_code = status_code
    return error


class FakeCredential:
    """Hands out a token without calling Azure and remembers which scopes were asked for."""

    def __init__(self) -> None:
        self.scopes: list[str] = []

    def get_token(self, *scopes: str, **_: Any) -> AccessToken:
        self.scopes.extend(scopes)
        return AccessToken("token-123", int(time.time()) + 3600)


class FakeSession(requests.Session):
    """The network under an SDK client: answers requests with canned responses and records them.

    Every request gets the default answer unless a URL matches one that `answer` or `fail` registered. The SDK builds
    the real requests (URL, API version, headers, JSON body) and parses the answers as it would from the service, so the
    tests see what would go over the wire.
    """

    def __init__(self, body: dict[str, Any] | None = None, status: int = 200) -> None:
        super().__init__()
        self.default: tuple[int, dict[str, Any]] | Exception = (status, {} if body is None else body)
        self.routes: dict[str, tuple[int, dict[str, Any]] | Exception] = {}
        self.sent: list[dict[str, Any]] = []

    def answer(self, url_part: str, body: dict[str, Any] | None = None, status: int = 200) -> None:
        self.routes[url_part] = (status, {} if body is None else body)

    def fail(self, url_part: str, error: Exception) -> None:
        self.routes[url_part] = error

    def request(self, method: str, url: str, **kwargs: Any) -> requests.Response:  # type: ignore[override]
        self.sent.append({"method": method, "url": url, **kwargs})
        answer = next((answer for part, answer in self.routes.items() if part in url), self.default)
        if isinstance(answer, Exception):
            raise answer
        status, body = answer
        data = json.dumps(body).encode()
        headers = {"Content-Type": "application/json", "Content-Length": str(len(data))}
        response = requests.Response()
        response.status_code = status
        response.reason = "OK" if status < 400 else "Error"
        response.url = url
        response.headers.update(headers)
        response.raw = HTTPResponse(body=io.BytesIO(data), status=status, headers=headers, preload_content=False)
        return response

    @staticmethod
    def json_body(request: dict[str, Any]) -> Any:
        return json.loads(request["data"])


def offline_options(session: FakeSession) -> dict[str, Any]:
    """Client options that send the SDK's requests to `session`, and fail at once instead of retrying."""
    return {"transport": RequestsTransport(session=session, session_owner=False), "retry_total": 0}
