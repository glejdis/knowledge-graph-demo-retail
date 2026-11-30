"""Settings for the bootstrap job, read from the environment values that azd provides."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

# The preview API of Azure AI Search that offers Foundry IQ (knowledge sources, knowledge bases, entity graphs). The
# project connection of the agent targets the same version (infra/modules/foundry.bicep).
SEARCH_API_VERSION = "2026-11-01-preview"

DEMO_DIR = Path(__file__).resolve().parents[2]
DOCUMENTS_DIR = DEMO_DIR / "data" / "documents"
ONTOLOGY_FILE = DEMO_DIR / "data" / "ontology" / "incident-ontology.jsonld"
EVALUATION_FILE = DEMO_DIR / "data" / "evaluation" / "questions.yaml"
WEB_ENV_FILE = DEMO_DIR / "src" / "web" / ".env"

# Environment variable -> Settings field. These are outputs of infra/main.bicep.
REQUIRED_VARIABLES = {
    "AZURE_SEARCH_ENDPOINT": "search_endpoint",
    "AZURE_STORAGE_ACCOUNT_ID": "storage_account_id",
    "AZURE_STORAGE_ACCOUNT_NAME": "storage_account_name",
    "AZURE_STORAGE_CONTAINER": "storage_container",
    "AZURE_OPENAI_ENDPOINT": "openai_endpoint",
    "AZURE_OPENAI_CHAT_DEPLOYMENT": "chat_deployment",
    "AZURE_OPENAI_CHAT_MODEL": "chat_model",
    "AZURE_OPENAI_EMBEDDING_DEPLOYMENT": "embedding_deployment",
    "AZURE_OPENAI_EMBEDDING_MODEL": "embedding_model",
    "FOUNDRY_PROJECT_ENDPOINT": "project_endpoint",
    "FOUNDRY_KB_CONNECTION_NAME": "kb_connection_name",
    "KNOWLEDGE_BASE_NAME": "knowledge_base_name",
    "AGENT_NAME": "agent_name",
}

TRUE_VALUES = {"1", "true", "yes", "on"}
CONTENT_EXTRACTION_MODES = {"minimal", "standard"}


class SettingsError(RuntimeError):
    """The environment is missing values or contains an invalid one."""


@dataclass(frozen=True)
class Settings:
    search_endpoint: str
    storage_account_id: str
    storage_account_name: str
    storage_container: str
    openai_endpoint: str
    chat_deployment: str
    chat_model: str
    embedding_deployment: str
    embedding_model: str
    project_endpoint: str
    kb_connection_name: str
    knowledge_base_name: str
    agent_name: str
    foundry_endpoint: str = ""
    enable_entity_graph: bool = True
    content_extraction_mode: str = "minimal"
    docs_source_name: str = "incident-docs"
    graph_source_name: str = "incident-graph"

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if environ is None else environ

        missing = [name for name in REQUIRED_VARIABLES if not env.get(name)]
        if missing:
            raise SettingsError(
                "Missing environment values: " + ", ".join(missing) + ". "
                "Run the job through azd (`azd provision`), or load the azd values first "
                "(`azd env get-values`)."
            )

        mode = env.get("CONTENT_EXTRACTION_MODE", "minimal").strip().lower()
        if mode not in CONTENT_EXTRACTION_MODES:
            raise SettingsError(
                f"CONTENT_EXTRACTION_MODE must be one of {sorted(CONTENT_EXTRACTION_MODES)}, got '{mode}'."
            )

        values = {field: env[name].strip() for name, field in REQUIRED_VARIABLES.items()}
        return cls(
            **values,
            foundry_endpoint=env.get("AZURE_FOUNDRY_ENDPOINT", "").strip(),
            enable_entity_graph=env.get("ENABLE_ENTITY_GRAPH", "true").strip().lower() in TRUE_VALUES,
            content_extraction_mode=mode,
        )

    @property
    def mcp_endpoint(self) -> str:
        """MCP endpoint of the knowledge base. It must match the target of the project connection."""
        base = self.search_endpoint.rstrip("/")
        return f"{base}/knowledgebases/{self.knowledge_base_name}/mcp?api-version={SEARCH_API_VERSION}"
