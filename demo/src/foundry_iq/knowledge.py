"""Knowledge sources and the knowledge base: the definitions, and the steps that create them.

The `*_definition` functions are pure and build models of the Azure AI Search SDK (`azure-search-documents`); the other
functions send them to the service with a `SearchIndexClient`.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from azure.core.exceptions import HttpResponseError, ResourceNotFoundError
from azure.search.documents.indexes import SearchIndexClient
from azure.search.documents.indexes.models import (
    AzureBlobKnowledgeSource,
    AzureBlobKnowledgeSourceParameters,
    AzureOpenAIVectorizerParameters,
    KnowledgeBase,
    KnowledgeBaseAzureOpenAIModel,
    KnowledgeSourceContentExtractionMode,
    KnowledgeSourceGraphExtractionParameters,
    KnowledgeSourceGraphOntology,
    KnowledgeSourceGraphOntologySourceKind,
    KnowledgeSourceReference,
    KnowledgeSourceResultsProcessing,
)
from azure.search.documents.knowledgebases.models import (
    AIServices,
    KnowledgeRetrievalLowReasoningEffort,
    KnowledgeRetrievalOutputMode,
    KnowledgeSourceAzureOpenAIVectorizer,
    KnowledgeSourceIngestionParameters,
)

from bootstrap.errors import summarize
from bootstrap.retry import is_authorization_error, retry_on_authorization
from bootstrap.settings import Settings

log = logging.getLogger("bootstrap")

GRAPH_NAME = "incident-graph"
ONTOLOGY_NAME = "incident-ontology-v1"
RETRIEVAL_INSTRUCTIONS_FILE = Path(__file__).with_name("retrieval_instructions.md")
INGESTION_TIMEOUT_SECONDS = 30 * 60
INGESTION_POLL_SECONDS = 20


class IngestionError(RuntimeError):
    """A knowledge source did not finish ingesting its documents."""


# --- Definitions ---------------------------------------------------------------------------------------------


def _openai_parameters(settings: Settings, deployment: str, model: str) -> AzureOpenAIVectorizerParameters:
    return AzureOpenAIVectorizerParameters(
        resource_url=settings.openai_endpoint, deployment_name=deployment, model_name=model
    )


def _chat_model(settings: Settings) -> KnowledgeBaseAzureOpenAIModel:
    return KnowledgeBaseAzureOpenAIModel(
        azure_open_ai_parameters=_openai_parameters(settings, settings.chat_deployment, settings.chat_model)
    )


def _embedding_model(settings: Settings) -> KnowledgeSourceAzureOpenAIVectorizer:
    return KnowledgeSourceAzureOpenAIVectorizer(
        azure_open_ai_parameters=_openai_parameters(settings, settings.embedding_deployment, settings.embedding_model)
    )


def _ingestion_parameters(settings: Settings, *, extract_graph: bool) -> KnowledgeSourceIngestionParameters:
    parameters = KnowledgeSourceIngestionParameters(
        content_extraction_mode=KnowledgeSourceContentExtractionMode(settings.content_extraction_mode),
        embedding_model=_embedding_model(settings),
    )
    if extract_graph:
        # Entity extraction runs on the ingestion chat model. The service rejects a chat model together with
        # disable_image_verbalization, so the graph source leaves image descriptions on (the demo files have no images).
        parameters.chat_completion_model = _chat_model(settings)
    else:
        # The documents contain no images, so no chat model is needed and image descriptions stay off.
        parameters.disable_image_verbalization = True
    if settings.content_extraction_mode == "standard":
        # Content Understanding reads PDFs and scans through the Foundry resource.
        parameters.ai_services = AIServices(uri=settings.foundry_endpoint)
    return parameters


def docs_source_definition(settings: Settings) -> AzureBlobKnowledgeSource:
    """Blob knowledge source: documents -> chunks + vectors, searched with hybrid retrieval."""
    return AzureBlobKnowledgeSource(
        name=settings.docs_source_name,
        description=(
            "Frozen-goods incident documents: complaints, tour sheets, receiving records, logger reports, "
            "a carrier incident report, a batch record, procedures and a contacts directory."
        ),
        azure_blob_parameters=AzureBlobKnowledgeSourceParameters(
            connection_string=f"ResourceId={settings.storage_account_id}",
            container_name=settings.storage_container,
            is_adls_gen2=False,
            ingestion_parameters=_ingestion_parameters(settings, extract_graph=False),
        ),
    )


def graph_source_definition(settings: Settings, ontology: dict[str, Any]) -> AzureBlobKnowledgeSource:
    """Graph-enabled blob knowledge source: the same documents, extracted into an entity graph (preview)."""
    return AzureBlobKnowledgeSource(
        name=settings.graph_source_name,
        description="Entity graph of products, lots, deliveries, tours, stores, complaints and temperature events.",
        results_processing=KnowledgeSourceResultsProcessing.NONE,
        azure_blob_parameters=AzureBlobKnowledgeSourceParameters(
            connection_string=f"ResourceId={settings.storage_account_id}",
            container_name=settings.storage_container,
            ingestion_parameters=_ingestion_parameters(settings, extract_graph=True),
            graph_extraction=KnowledgeSourceGraphExtractionParameters(
                graph_name=GRAPH_NAME,
                page_degree_of_parallelism=2,
                ontology=KnowledgeSourceGraphOntology(
                    kind=KnowledgeSourceGraphOntologySourceKind.INLINE,
                    name=ONTOLOGY_NAME,
                    # The service expects the JSON-LD document as a string.
                    value=json.dumps(ontology, separators=(",", ":")),
                ),
            ),
        ),
    )


def knowledge_base_definition(settings: Settings, source_names: list[str]) -> KnowledgeBase:
    """The knowledge base the agent talks to. Extractive output lets the agent write the answer itself."""
    return KnowledgeBase(
        name=settings.knowledge_base_name,
        description="Evidence for investigating frozen-goods cold-chain incidents.",
        knowledge_sources=[KnowledgeSourceReference(name=name) for name in source_names],
        models=[_chat_model(settings)],
        retrieval_reasoning_effort=KnowledgeRetrievalLowReasoningEffort(),
        output_mode=KnowledgeRetrievalOutputMode.EXTRACTIVE_DATA,
        retrieval_instructions=RETRIEVAL_INSTRUCTIONS_FILE.read_text(encoding="utf-8").strip(),
    )


# --- Steps ---------------------------------------------------------------------------------------------------


def create_knowledge_source(client: SearchIndexClient, definition: AzureBlobKnowledgeSource) -> None:
    retry_on_authorization(
        lambda: client.create_or_update_knowledge_source(definition), what=f"create knowledge source {definition.name}"
    )
    log.info("  knowledge source '%s' created or updated", definition.name)


@dataclass
class IngestionResult:
    name: str
    processed: int = 0
    failed: int = 0
    errors: list[str] = field(default_factory=list)


def wait_for_ingestion(
    client: SearchIndexClient,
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
        last, running = status.last_synchronization_state, status.current_synchronization_state
        if last is not None and last.end_time and running is None:
            return IngestionResult(
                name=name,
                processed=last.items_updates_processed or 0,
                failed=last.items_updates_failed or 0,
                # The SDK model of a finished synchronization has no `errors` property, but the service sends them and
                # the model keeps them like a dictionary.
                errors=[_describe_ingestion_error(e) for e in (last.get("errors") or [])[:3]],
            )
        if clock() >= deadline:
            raise IngestionError(f"Knowledge source '{name}' did not finish ingesting within {int(timeout)} seconds.")
        processed = getattr(running, "items_updates_processed", None) or 0
        log.info("  %s: ingesting (%s items processed so far)", name, processed)
        sleep(interval)


def _describe_ingestion_error(error: dict[str, Any]) -> str:
    return f"{error.get('key') or error.get('docURL') or 'item'}: {error.get('errorMessage') or error}"


def ensure_knowledge_base(client: SearchIndexClient, definition: KnowledgeBase) -> None:
    """Create the knowledge base. A knowledge base cannot gain an entity graph later, so it is rebuilt when the
    set of knowledge sources changed."""
    name = definition.name
    wanted = {source.name for source in definition.knowledge_sources or []}
    try:
        existing = client.get_knowledge_base(name)
    except ResourceNotFoundError:
        existing = None
    current = {source.name for source in existing.knowledge_sources or []} if existing is not None else set()
    if existing is not None and current != wanted:
        log.info("  knowledge base '%s' uses different knowledge sources; recreating it", name)
        client.delete_knowledge_base(name)
    client.create_or_update_knowledge_base(definition)
    log.info("  knowledge base '%s' created or updated with sources: %s", name, ", ".join(sorted(wanted)))


def try_create_graph_source(client: SearchIndexClient, definition: AzureBlobKnowledgeSource) -> bool:
    """The entity graph is a preview feature. If the service rejects it, continue with documents only."""
    try:
        create_knowledge_source(client, definition)
    except HttpResponseError as error:
        if is_authorization_error(error):
            raise
        log.warning(
            "  entity graph skipped, continuing with documents only: %s (HTTP %s)", summarize(error), error.status_code
        )
        return False
    return True


def delete_knowledge(client: SearchIndexClient, settings: Settings) -> None:
    """Delete the knowledge base, then the knowledge sources it uses (each source also removes the index, indexer
    and graph it generated). The uploaded documents stay in Blob Storage, so the next run can start from scratch.
    Deleting something that is already gone is not an error."""
    client.delete_knowledge_base(settings.knowledge_base_name)
    log.info("  deleted knowledge base '%s'", settings.knowledge_base_name)
    for name in (settings.graph_source_name, settings.docs_source_name):
        client.delete_knowledge_source(name)
        log.info("  deleted knowledge source '%s'", name)
