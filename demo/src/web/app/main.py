"""FastAPI application: a JSON chat API, the entity graph, and the static chat UI."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Response
from fastapi.staticfiles import StaticFiles

from .agent_client import AgentClient, AgentReply, FoundryAgentClient, build_credential
from .evidence import cited_first, unverified_citations
from .graph import mentioned_names
from .graph_source import GraphReader, GraphUnavailable, SearchGraphReader
from .offline import OfflineAgentClient, OfflineGraphReader
from .schemas import AppConfig, ChatRequest, ChatResponse, GraphResponse
from .settings import SAMPLE_QUESTIONS, AppSettings

log = logging.getLogger("app")

STATIC_DIR = Path(__file__).parent / "static"
AUTHORIZATION_STATUS_CODES = (401, 403)


class RevalidatedStaticFiles(StaticFiles):
    """Static files that the browser checks with the server on every load. An unchanged file costs a 304 reply, and a
    new deployment shows at once instead of after the browser's own guess of how long its copy stays fresh."""

    def file_response(self, *args: Any, **kwargs: Any) -> Response:
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


def explain_failure(error: Exception) -> str:
    """A message for the UI. The details stay in the server log, not in the response."""
    if getattr(error, "status_code", None) in AUTHORIZATION_STATUS_CODES:
        return "The app is not allowed to call the agent yet. Role assignments can take a few minutes."
    return f"The agent could not answer ({type(error).__name__}). See the server log."


def enable_telemetry() -> None:
    """Send traces and logs to Application Insights when the deployment provides a connection string."""
    if not os.getenv("APPLICATIONINSIGHTS_CONNECTION_STRING"):
        return
    from azure.monitor.opentelemetry import configure_azure_monitor

    configure_azure_monitor()


def create_app(
    settings: AppSettings | None = None,
    agent_client: AgentClient | None = None,
    graph_reader: GraphReader | None = None,
) -> FastAPI:
    settings = settings or AppSettings.from_env()
    app = FastAPI(title="Store Product Incident Assistant", docs_url=None, redoc_url=None)
    clients: dict[str, AgentClient] = {}
    if agent_client is not None:
        clients["agent"] = agent_client
    readers: dict[str, GraphReader] = {}
    if graph_reader is not None:
        readers["graph"] = graph_reader
    graph_available = settings.graph_enabled or graph_reader is not None

    def get_agent_client() -> AgentClient:
        """Create the client on first use, so the app starts (and reports what is missing) without Azure access."""
        if "agent" not in clients:
            clients["agent"] = OfflineAgentClient() if settings.offline else FoundryAgentClient(settings)
        return clients["agent"]

    def get_graph_reader() -> GraphReader:
        if "graph" not in readers:
            readers["graph"] = (
                OfflineGraphReader() if settings.offline else SearchGraphReader(settings, build_credential())
            )
        return readers["graph"]

    def entities_behind(reply: AgentReply) -> list[str]:
        """Names of the graph entities that the answer is built on, for the Graph tab to light up: those that the
        entity-graph query returned, and those that the answer mentions. The chat works without the graph."""
        if not graph_available:
            return []
        try:
            names = [node.name for node in get_graph_reader().read().nodes]
        except GraphUnavailable as error:
            log.warning("Graph entities are not marked: %s", error)
            return []
        returned = [value for value in reply.graph_values if value in set(names)]
        return list(dict.fromkeys([*returned, *mentioned_names(reply.answer, names)]))

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/config", response_model=AppConfig)
    def config() -> AppConfig:
        return AppConfig(
            configured=settings.configured or agent_client is not None,
            offline=settings.offline,
            agent_name=settings.agent_name,
            samples=SAMPLE_QUESTIONS,
            graph=graph_available,
        )

    @app.get("/api/graph", response_model=GraphResponse)
    def graph() -> GraphResponse:
        if not graph_available:
            raise HTTPException(503, "The graph is not configured: set AZURE_SEARCH_ENDPOINT.")
        try:
            return get_graph_reader().read()
        except GraphUnavailable as error:
            log.warning("The graph could not be read: %s", error)
            raise HTTPException(502, str(error)) from error

    @app.post("/api/chat", response_model=ChatResponse)
    def chat(request: ChatRequest) -> ChatResponse:
        if not (settings.configured or agent_client is not None):
            raise HTTPException(503, "The app is not configured: set FOUNDRY_PROJECT_ENDPOINT and AGENT_NAME.")
        try:
            reply = get_agent_client().ask(request.message, request.conversation_id)
        except Exception as error:
            log.exception("The agent call failed")
            raise HTTPException(502, explain_failure(error)) from error
        return ChatResponse(
            conversation_id=reply.conversation_id,
            answer=reply.answer,
            evidence=cited_first(reply.evidence, reply.answer),
            tool_calls=reply.tool_calls,
            graph_entities=entities_behind(reply),
            unverified_citations=unverified_citations(reply.evidence, reply.answer),
            offline=settings.offline,
        )

    app.mount("/", RevalidatedStaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app


enable_telemetry()
app = create_app()
