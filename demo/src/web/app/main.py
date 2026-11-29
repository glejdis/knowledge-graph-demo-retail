"""FastAPI application: a JSON chat API and the static chat UI."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

from .agent_client import AgentClient, FoundryAgentClient
from .offline import OfflineAgentClient
from .schemas import AppConfig, ChatRequest, ChatResponse
from .settings import SAMPLE_QUESTIONS, AppSettings

log = logging.getLogger("app")

STATIC_DIR = Path(__file__).parent / "static"
AUTHORIZATION_STATUS_CODES = (401, 403)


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


def create_app(settings: AppSettings | None = None, agent_client: AgentClient | None = None) -> FastAPI:
    settings = settings or AppSettings.from_env()
    app = FastAPI(title="Store Product Incident Assistant", docs_url=None, redoc_url=None)
    clients: dict[str, AgentClient] = {}
    if agent_client is not None:
        clients["agent"] = agent_client

    def get_agent_client() -> AgentClient:
        """Create the client on first use, so the app starts (and reports what is missing) without Azure access."""
        if "agent" not in clients:
            clients["agent"] = OfflineAgentClient() if settings.offline else FoundryAgentClient(settings)
        return clients["agent"]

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
        )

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
            evidence=reply.evidence,
            tool_calls=reply.tool_calls,
            offline=settings.offline,
        )

    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app


enable_telemetry()
app = create_app()
