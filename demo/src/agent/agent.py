"""The Foundry agent: a prompt agent whose only tool is the knowledge base, reached over MCP."""

from __future__ import annotations

import logging
from pathlib import Path

from azure.ai.projects import AIProjectClient
from azure.ai.projects.models import MCPTool, PromptAgentDefinition
from azure.core.credentials import TokenCredential

from bootstrap.retry import retry_on_authorization
from bootstrap.settings import Settings

log = logging.getLogger("bootstrap")

INSTRUCTIONS_FILE = Path(__file__).with_name("instructions.md")
KNOWLEDGE_BASE_TOOL = "knowledge_base_retrieve"
KNOWLEDGE_BASE_LABEL = "knowledge-base"


def agent_definition(settings: Settings) -> PromptAgentDefinition:
    """Build the agent: model, instructions and the knowledge base as an MCP tool.

    The tool uses the project connection created in infra/modules/foundry.bicep, so the agent reaches the
    knowledge base with the project's managed identity and no secret.
    """
    knowledge_base = MCPTool(
        server_label=KNOWLEDGE_BASE_LABEL,
        server_url=settings.mcp_endpoint,
        require_approval="never",
        allowed_tools=[KNOWLEDGE_BASE_TOOL],
        project_connection_id=settings.kb_connection_name,
    )
    return PromptAgentDefinition(
        model=settings.chat_deployment,
        instructions=INSTRUCTIONS_FILE.read_text(encoding="utf-8"),
        tools=[knowledge_base],
    )


def create_agent_version(settings: Settings, credential: TokenCredential) -> str:
    """Create a new version of the agent. Repeating this is safe: each run adds a version."""
    client = AIProjectClient(endpoint=settings.project_endpoint, credential=credential)
    created = retry_on_authorization(
        lambda: client.agents.create_version(
            agent_name=settings.agent_name,
            definition=agent_definition(settings),
            description="Investigates frozen-goods cold-chain incidents using the incident knowledge base.",
        ),
        what="create agent",
    )
    log.info("  agent '%s' is at version %s", created.name, created.version)
    return str(created.version)
