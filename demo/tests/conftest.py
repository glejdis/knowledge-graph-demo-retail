"""Shared fixtures."""

from __future__ import annotations

import pytest

from bootstrap.settings import Settings

AZD_ENV = {
    "AZURE_SEARCH_ENDPOINT": "https://srch-demo.search.windows.net",
    "AZURE_STORAGE_ACCOUNT_ID": (
        "/subscriptions/sub/resourceGroups/rg/providers/Microsoft.Storage/storageAccounts/stdemo"
    ),
    "AZURE_STORAGE_ACCOUNT_NAME": "stdemo",
    "AZURE_STORAGE_CONTAINER": "knowledge",
    "AZURE_OPENAI_ENDPOINT": "https://aif-demo.cognitiveservices.azure.com/",
    "AZURE_OPENAI_CHAT_DEPLOYMENT": "gpt-6-luna",
    "AZURE_OPENAI_CHAT_MODEL": "gpt-6-luna",
    "AZURE_OPENAI_EMBEDDING_DEPLOYMENT": "text-embedding-3-large",
    "AZURE_OPENAI_EMBEDDING_MODEL": "text-embedding-3-large",
    "FOUNDRY_PROJECT_ENDPOINT": "https://aif-demo.services.ai.azure.com/api/projects/proj-demo",
    "FOUNDRY_KB_CONNECTION_NAME": "kb-mcp",
    "KNOWLEDGE_BASE_NAME": "incident-kb",
    "AGENT_NAME": "incident-investigator",
}


@pytest.fixture
def azd_env() -> dict[str, str]:
    return dict(AZD_ENV)


@pytest.fixture
def settings(azd_env: dict[str, str]) -> Settings:
    return Settings.from_env(azd_env)
