"""Request and response models of the chat API."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = None


class EvidenceItem(BaseModel):
    """One retrieved source record, shown in the evidence panel."""

    ref_id: str
    title: str
    snippet: str
    source: str | None = None


class ToolCall(BaseModel):
    """One call of the knowledge base tool, shown as retrieval activity."""

    name: str
    arguments: str | None = None
    status: str | None = None


class ChatResponse(BaseModel):
    conversation_id: str
    answer: str
    evidence: list[EvidenceItem]
    tool_calls: list[ToolCall]
    offline: bool = False


class AppConfig(BaseModel):
    configured: bool
    offline: bool
    agent_name: str
    samples: list[str]
