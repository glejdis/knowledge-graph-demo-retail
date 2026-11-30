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
    # True when the answer cites the document of this passage.
    cited: bool = False


class ToolCall(BaseModel):
    """One call of the knowledge base tool, shown as retrieval activity."""

    name: str
    arguments: str | None = None
    # The questions that the agent put to the knowledge base in this call, when the arguments hold them.
    queries: list[str] = []
    status: str | None = None


class ChatResponse(BaseModel):
    conversation_id: str
    answer: str
    evidence: list[EvidenceItem]
    tool_calls: list[ToolCall]
    # Names of the graph entities that the answer is built on: the ones the graph query returned, and the ones the
    # answer mentions. The Graph tab lights them up.
    graph_entities: list[str] = []
    # Files that the answer cites although the knowledge base returned no passage of them. The UI marks these citations
    # instead of offering a link to a passage that does not exist.
    unverified_citations: list[str] = []
    offline: bool = False


class AppConfig(BaseModel):
    configured: bool
    offline: bool
    agent_name: str
    samples: list[str]
    graph: bool = False


class GraphNode(BaseModel):
    id: str
    name: str
    type: str


class GraphEdge(BaseModel):
    id: str
    source: str
    target: str
    predicate: str
    passages: list[str]


class GraphPassage(BaseModel):
    file: str
    text: str


class GraphResponse(BaseModel):
    """The entity graph that the Graph tab draws, read from the search service."""

    nodes: list[GraphNode]
    edges: list[GraphEdge]
    passages: dict[str, GraphPassage]
    index: str  # name of the graph index the data came from
    loaded_at: str  # ISO 8601 time of the read
