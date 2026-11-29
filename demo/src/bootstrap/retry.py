"""Retry helpers for the first minutes after provisioning."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

log = logging.getLogger("bootstrap")

AUTHORIZATION_STATUS_CODES = (401, 403)


class AuthorizationTimeout(RuntimeError):
    """A call was still rejected with 401 or 403 after the retry window."""


def is_authorization_error(error: Exception) -> bool:
    """True for HTTP 401/403 from our REST client and from the Azure SDK (both expose `status_code`)."""
    return getattr(error, "status_code", None) in AUTHORIZATION_STATUS_CODES


def retry_on_authorization[T](
    action: Callable[[], T],
    *,
    what: str,
    timeout: float = 600,
    interval: float = 20,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> T:
    """Run `action`, retrying 401/403 responses.

    Azure role assignments need a few minutes to take effect after `azd provision` creates them, so the first
    data-plane calls of the bootstrap job can be rejected even though the roles are correct. A call that is still
    rejected when `timeout` has passed has another cause, and the error says what to check.
    """
    deadline = clock() + timeout
    attempt = 0
    while True:
        try:
            return action()
        except Exception as error:
            if not is_authorization_error(error):
                raise
            if clock() >= deadline:
                raise AuthorizationTimeout(still_rejected_message(what, timeout, error)) from error
            attempt += 1
            if attempt % 3 == 1:  # the first retry and then every third one keep the output short
                log.info("  %s: not authorized yet (new role assignments can take a few minutes); retrying", what)
            sleep(interval)


def still_rejected_message(what: str, timeout: float, error: Exception) -> str:
    reason = (str(error).splitlines() or [type(error).__name__])[0]
    return (
        f"{what}: still not authorized after {int(timeout)} seconds ({reason}). "
        "New role assignments usually take effect within a few minutes, so also check that your identity has the "
        "role and that the resource's network rules allow this machine. A tenant policy can switch off public "
        "network access on a resource (see docs/deployment.md, 'Tenant policies')."
    )
