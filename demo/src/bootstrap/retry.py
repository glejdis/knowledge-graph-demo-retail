"""Retry helpers for the first minutes after provisioning."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

log = logging.getLogger("bootstrap")

AUTHORIZATION_STATUS_CODES = (401, 403)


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
    data-plane calls of the bootstrap job can be rejected even though the roles are correct.
    """
    deadline = clock() + timeout
    while True:
        try:
            return action()
        except Exception as error:
            if not is_authorization_error(error) or clock() >= deadline:
                raise
            log.info("  %s: not authorized yet (role assignments are propagating); retrying in %ss", what, interval)
            sleep(interval)
