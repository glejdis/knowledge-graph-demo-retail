"""Talking to the agent. `AgentClient` is the seam that tests and the offline preview replace."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Protocol

from azure.ai.projects import AIProjectClient
from azure.core.credentials import TokenCredential
from azure.identity import DefaultAzureCredential, ManagedIdentityCredential

from .evidence import extract_answer, extract_evidence, extract_graph_values, extract_tool_calls
from .schemas import EvidenceItem, ToolCall
from .settings import AppSettings


@dataclass
class AgentReply:
    conversation_id: str
    answer: str
    evidence: list[EvidenceItem] = field(default_factory=list)
    tool_calls: list[ToolCall] = field(default_factory=list)
    graph_values: list[str] = field(default_factory=list)  # cells of the entity-graph query results


class AgentClient(Protocol):
    def ask(self, question: str, conversation_id: str | None) -> AgentReply: ...


def build_credential() -> TokenCredential:
    """Managed identity in Azure, developer sign-in (az login) on your machine.

    Only the deployed app has AZURE_CLIENT_ID (set in infra/modules/web.bicep), so the choice needs no extra flag.
    """
    client_id = os.getenv("AZURE_CLIENT_ID")
    return ManagedIdentityCredential(client_id=client_id) if client_id else DefaultAzureCredential()


class FoundryAgentClient:
    """Calls the Foundry agent through the Responses API. The conversation lives in Foundry, not in this app."""

    def __init__(self, settings: AppSettings, credential: TokenCredential | None = None) -> None:
        project = AIProjectClient(endpoint=settings.project_endpoint, credential=credential or build_credential())
        self._openai = project.get_openai_client(agent_name=settings.agent_name)

    def ask(self, question: str, conversation_id: str | None) -> AgentReply:
        conversation_id = conversation_id or self._openai.conversations.create().id
        response = self._openai.responses.create(conversation=conversation_id, input=question)
        return AgentReply(
            conversation_id=conversation_id,
            answer=extract_answer(response.output),
            evidence=extract_evidence(response.output),
            tool_calls=extract_tool_calls(response.output),
            graph_values=extract_graph_values(response.output),
        )
