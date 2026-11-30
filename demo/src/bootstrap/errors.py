"""Readable text for errors from the Azure SDK clients."""

from __future__ import annotations


def summarize(error: Exception) -> str:
    """The first line of an error. An Azure SDK error repeats the service's code and message on the lines after it."""
    return (str(error).splitlines() or [type(error).__name__])[0]
