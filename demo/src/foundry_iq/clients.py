"""The Azure AI Search SDK clients (`azure-search-documents`) that the knowledge code uses.

Foundry IQ is a preview feature of Azure AI Search, so every client is pinned to the preview API version that offers it.
They sign in with the credential that the caller passes (Microsoft Entra ID, no keys). `options` go to the SDK client,
for example a different transport.
"""

from __future__ import annotations

from typing import Any

from azure.core.credentials import TokenCredential
from azure.search.documents import SearchClient
from azure.search.documents.indexes import SearchIndexClient
from azure.search.documents.knowledgebases import KnowledgeBaseRetrievalClient

from bootstrap.settings import SEARCH_API_VERSION


def index_client(endpoint: str, credential: TokenCredential, **options: Any) -> SearchIndexClient:
    """Creates, reads and deletes knowledge sources and knowledge bases."""
    return SearchIndexClient(endpoint, credential, api_version=SEARCH_API_VERSION, **options)


def retrieval_client(
    endpoint: str, credential: TokenCredential, knowledge_base: str, **options: Any
) -> KnowledgeBaseRetrievalClient:
    """Asks one knowledge base a question."""
    return KnowledgeBaseRetrievalClient(
        endpoint, credential, knowledge_base_name=knowledge_base, api_version=SEARCH_API_VERSION, **options
    )


def search_client(endpoint: str, credential: TokenCredential, index: str, **options: Any) -> SearchClient:
    """Queries one index, for example the graph index of a knowledge source (GQL)."""
    return SearchClient(endpoint, index, credential, api_version=SEARCH_API_VERSION, **options)
