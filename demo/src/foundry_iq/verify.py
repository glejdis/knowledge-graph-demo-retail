"""Smoke test: ask the knowledge base one question and check that it returns grounding data."""

from __future__ import annotations

import json
import logging
from typing import Any

from azure.search.documents.knowledgebases import KnowledgeBaseRetrievalClient
from azure.search.documents.knowledgebases.models import (
    KnowledgeBaseMessage,
    KnowledgeBaseMessageTextContent,
    KnowledgeBaseRetrievalRequest,
    KnowledgeBaseRetrievalResponse,
)

log = logging.getLogger("bootstrap")

SMOKE_QUESTION = "Which deliveries were on board trailer unit RF-22 when it failed on 2026-11-17?"


class VerificationError(RuntimeError):
    """The knowledge base returned nothing for the smoke-test question."""


def grounding_records(response: KnowledgeBaseRetrievalResponse) -> list[Any]:
    """Extract the grounding records from a retrieve response.

    With extractive output, each text part is a JSON array of records; anything else is kept as one raw record.
    """
    records: list[Any] = []
    for message in response.response or []:
        for part in message.content or []:
            if not isinstance(part, KnowledgeBaseMessageTextContent):
                continue
            text = part.text or ""
            try:
                parsed = json.loads(text)
            except ValueError:
                parsed = text
            records.extend(parsed if isinstance(parsed, list) else [parsed])
    return [record for record in records if record]


def smoke_test(client: KnowledgeBaseRetrievalClient, knowledge_base: str, question: str = SMOKE_QUESTION) -> int:
    request = KnowledgeBaseRetrievalRequest(
        messages=[KnowledgeBaseMessage(role="user", content=[KnowledgeBaseMessageTextContent(text=question)])],
        include_activity=True,
    )
    records = grounding_records(client.retrieve(request))
    if not records:
        raise VerificationError(
            f"Knowledge base '{knowledge_base}' returned no grounding data for: {question} "
            "Check that the knowledge sources finished ingesting and that the Search identity can call the models."
        )
    log.info("  the knowledge base returned %d grounding records for the smoke-test question", len(records))
    return len(records)
