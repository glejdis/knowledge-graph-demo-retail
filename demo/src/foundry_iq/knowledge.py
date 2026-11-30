"""Knowledge sources and the knowledge base: the definitions, and the steps that create them.

The `*_definition` functions are pure and build the REST payloads; the other functions call the service.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from bootstrap.retry import retry_on_authorization
from bootstrap.settings import Settings

from .search_api import SearchAdminClient, SearchApiError

log = logging.getLogger("bootstrap")

GRAPH_NAME = "incident-graph"
ONTOLOGY_NAME = "incident-ontology-v1"
RETRIEVAL_INSTRUCTIONS_FILE = Path(__file__).with_name("retrieval_instructions.md")
INGESTION_TIMEOUT_SECONDS = 30 * 60
INGESTION_POLL_SECONDS = 20


class IngestionError(RuntimeError):
    """A knowledge source did not finish ingesting its documents."""


# --- Definitions ---------------------------------------------------------------------------------------------


def _azure_openai_model(settings: Settings, deployment: str, model: str) -> dict[str, Any]:
    return {
        "kind": "azureOpenAI",
        "azureOpenAIParameters": {
            "resourceUri": settings.openai_endpoint,
            "deploymentId": deployment,
            "modelName": model,
        },
    }


def _ingestion_parameters(settings: Settings, *, extract_graph: bool) -> dict[str, Any]:
    parameters: dict[str, Any] = {
        "contentExtractionMode": settings.content_extraction_mode,
        "embeddingModel": _azure_openai_model(settings, settings.embedding_deployment, settings.embedding_model),
    }
    if extract_graph:
        # Entity extraction runs on the ingestion chat model. The service rejects a chat model together with
        # disableImageVerbalization, so the graph source leaves image descriptions on (the demo files have no images).
        parameters["chatCompletionModel"] = _azure_openai_model(settings, settings.chat_deployment, settings.chat_model)
    else:
        # The documents contain no images, so no chat model is needed and image descriptions stay off.
        parameters["disableImageVerbalization"] = True
    if settings.content_extraction_mode == "standard":
        # Content Understanding reads PDFs and scans through the Foundry resource.
        parameters["aiServices"] = {"uri": settings.foundry_endpoint}
    return parameters


def docs_source_definition(settings: Settings) -> dict[str, Any]:
    """Blob knowledge source: documents -> chunks + vectors, searched with hybrid retrieval."""
    return {
        "name": settings.docs_source_name,
        "kind": "azureBlob",
        "description": (
            "Frozen-goods incident documents: complaints, tour sheets, receiving records, logger reports, "
            "a carrier incident report, a batch record, procedures and a contacts directory."
        ),
        "azureBlobParameters": {
            "connectionString": f"ResourceId={settings.storage_account_id}",
            "containerName": settings.storage_container,
            "isADLSGen2": False,
            "ingestionParameters": _ingestion_parameters(settings, extract_graph=False),
        },
    }


def graph_source_definition(settings: Settings, ontology: dict[str, Any]) -> dict[str, Any]:
    """Graph-enabled blob knowledge source: the same documents, extracted into an entity graph (preview)."""
    return {
        "name": settings.graph_source_name,
        "kind": "azureBlob",
        "description": "Entity graph of products, lots, deliveries, tours, stores, complaints and temperature events.",
        "resultsProcessing": "none",
        "azureBlobParameters": {
            "connectionString": f"ResourceId={settings.storage_account_id}",
            "containerName": settings.storage_container,
            "ingestionParameters": _ingestion_parameters(settings, extract_graph=True),
            "graphExtraction": {
                "graphName": GRAPH_NAME,
                "pageDegreeOfParallelism": 2,
                "ontology": {
                    "kind": "inline",
                    "name": ONTOLOGY_NAME,
                    # The service expects the JSON-LD document as a string.
                    "value": json.dumps(ontology, separators=(",", ":")),
                },
            },
        },
    }


def knowledge_base_definition(settings: Settings, source_names: list[str]) -> dict[str, Any]:
    """The knowledge base the agent talks to. Extractive output lets the agent write the answer itself."""
    return {
        "name": settings.knowledge_base_name,
        "description": "Evidence for investigating frozen-goods cold-chain incidents.",
        "knowledgeSources": [{"name": name} for name in source_names],
        "models": [_azure_openai_model(settings, settings.chat_deployment, settings.chat_model)],
        "retrievalReasoningEffort": {"kind": "low"},
        "outputMode": "extractiveData",
        "retrievalInstructions": RETRIEVAL_INSTRUCTIONS_FILE.read_text(encoding="utf-8").strip(),
    }


# --- Steps ---------------------------------------------------------------------------------------------------


def create_knowledge_source(client: SearchAdminClient, definition: dict[str, Any]) -> None:
    name = definition["name"]
    retry_on_authorization(lambda: client.put_knowledge_source(definition), what=f"create knowledge source {name}")
    log.info("  knowledge source '%s' created or updated", name)


@dataclass
class IngestionResult:
    name: str
    processed: int = 0
    failed: int = 0
    errors: list[str] = field(default_factory=list)


def wait_for_ingestion(
    client: SearchAdminClient,
    name: str,
    *,
    timeout: float = INGESTION_TIMEOUT_SECONDS,
    interval: float = INGESTION_POLL_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> IngestionResult:
    """Wait until the first synchronization of a knowledge source has finished."""
    deadline = clock() + timeout
    while True:
        status = client.get_knowledge_source_status(name)
        last = status.get("lastSynchronizationState") or {}
        running = status.get("currentSynchronizationState") or {}
        if last.get("endTime") and not running:
            return IngestionResult(
                name=name,
                processed=int(last.get("itemsUpdatesProcessed") or 0),
                failed=int(last.get("itemsUpdatesFailed") or 0),
                errors=[_describe_ingestion_error(e) for e in (last.get("errors") or [])[:3]],
            )
        if clock() >= deadline:
            raise IngestionError(f"Knowledge source '{name}' did not finish ingesting within {int(timeout)} seconds.")
        processed = running.get("itemsUpdatesProcessed", 0)
        log.info("  %s: ingesting (%s items processed so far)", name, processed)
        sleep(interval)


def _describe_ingestion_error(error: dict[str, Any]) -> str:
    return f"{error.get('key') or error.get('docURL') or 'item'}: {error.get('errorMessage') or error}"


def ensure_knowledge_base(client: SearchAdminClient, definition: dict[str, Any]) -> None:
    """Create the knowledge base. A knowledge base cannot gain an entity graph later, so it is rebuilt when the
    set of knowledge sources changed."""
    name = definition["name"]
    existing = client.get_knowledge_base(name)
    wanted = {source["name"] for source in definition["knowledgeSources"]}
    current = {source["name"] for source in (existing or {}).get("knowledgeSources", [])}
    if existing is not None and current != wanted:
        log.info("  knowledge base '%s' uses different knowledge sources; recreating it", name)
        client.delete_knowledge_base(name)
    client.put_knowledge_base(definition)
    log.info("  knowledge base '%s' created or updated with sources: %s", name, ", ".join(sorted(wanted)))


def try_create_graph_source(client: SearchAdminClient, definition: dict[str, Any]) -> bool:
    """The entity graph is a preview feature. If the service rejects it, continue with documents only."""
    try:
        create_knowledge_source(client, definition)
    except SearchApiError as error:
        if error.status_code in (401, 403):
            raise
        log.warning("  entity graph skipped, continuing with documents only: %s", error)
        return False
    return True


def delete_knowledge(client: SearchAdminClient, settings: Settings) -> None:
    """Delete the knowledge base, then the knowledge sources it uses (each source also removes the index, indexer
    and graph it generated). The uploaded documents stay in Blob Storage, so the next run can start from scratch."""
    client.delete_knowledge_base(settings.knowledge_base_name)
    log.info("  deleted knowledge base '%s'", settings.knowledge_base_name)
    for name in (settings.graph_source_name, settings.docs_source_name):
        client.delete_knowledge_source(name)
        log.info("  deleted knowledge source '%s'", name)
