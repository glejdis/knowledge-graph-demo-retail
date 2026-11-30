from __future__ import annotations

import re

from fastapi.testclient import TestClient

from app.agent_client import AgentReply
from app.main import create_app
from app.schemas import EvidenceItem, ToolCall
from app.settings import AppSettings

CONFIGURED = AppSettings(
    project_endpoint="https://aif.services.ai.azure.com/api/projects/p", agent_name="incident-investigator"
)
ANSWER = "RF-22 failed at 07:05 [logger-report-RF22-2026-11-17.md]."


class FakeAgent:
    def __init__(self, error: Exception | None = None, answer: str = ANSWER) -> None:
        self.error = error
        self.answer = answer
        self.questions: list[tuple[str, str | None]] = []

    def ask(self, question: str, conversation_id: str | None) -> AgentReply:
        self.questions.append((question, conversation_id))
        if self.error:
            raise self.error
        return AgentReply(
            conversation_id=conversation_id or "conv-1",
            answer=self.answer,
            evidence=[EvidenceItem(ref_id="0", title="logger-report-RF22-2026-11-17.md", snippet="Alarm A-17")],
            tool_calls=[ToolCall(name="knowledge_base_retrieve", arguments="{}", status="completed")],
        )


def client_for(agent: FakeAgent | None = None, settings: AppSettings = CONFIGURED) -> TestClient:
    return TestClient(create_app(settings, agent))


def test_chat_returns_answer_evidence_and_activity() -> None:
    agent = FakeAgent()

    response = client_for(agent).post("/api/chat", json={"message": "What happened?", "conversation_id": "conv-9"})

    body = response.json()
    assert response.status_code == 200
    assert body["conversation_id"] == "conv-9"
    assert "RF-22" in body["answer"]
    assert body["evidence"][0]["title"] == "logger-report-RF22-2026-11-17.md"
    assert body["evidence"][0]["cited"] is True  # the answer cites that file
    assert body["unverified_citations"] == []
    assert body["tool_calls"][0]["name"] == "knowledge_base_retrieve"
    assert agent.questions == [("What happened?", "conv-9")]


def test_chat_names_a_citation_that_has_no_retrieved_passage() -> None:
    agent = FakeAgent(answer="RF-22 failed [logger-report-RF22-2026-11-17.md][cold-chain-logger-report.md].")

    body = client_for(agent).post("/api/chat", json={"message": "What happened?"}).json()

    assert body["unverified_citations"] == ["cold-chain-logger-report.md"]


def test_empty_and_oversized_messages_are_rejected() -> None:
    client = client_for(FakeAgent())

    assert client.post("/api/chat", json={"message": ""}).status_code == 422
    assert client.post("/api/chat", json={"message": "x" * 4001}).status_code == 422


def test_agent_failures_become_a_502_without_internal_details() -> None:
    response = client_for(FakeAgent(error=RuntimeError("secret internals"))).post("/api/chat", json={"message": "hi"})

    assert response.status_code == 502
    assert "RuntimeError" in response.json()["detail"]
    assert "secret internals" not in response.json()["detail"]


def test_authorization_failures_explain_role_propagation() -> None:
    class Forbidden(Exception):
        status_code = 403

    response = client_for(FakeAgent(error=Forbidden())).post("/api/chat", json={"message": "hi"})

    assert response.status_code == 502
    assert "Role assignments" in response.json()["detail"]


def test_unconfigured_app_reports_it_instead_of_failing() -> None:
    client = TestClient(create_app(AppSettings()))

    assert client.get("/api/config").json()["configured"] is False
    assert client.post("/api/chat", json={"message": "hi"}).status_code == 503


def test_offline_preview_answers_without_azure() -> None:
    client = TestClient(create_app(AppSettings(offline=True)))

    body = client.post("/api/chat", json={"message": "hi"}).json()

    assert body["offline"] is True
    assert "Offline preview" in body["answer"]


def test_the_offline_answer_cites_only_documents_that_the_offline_evidence_holds() -> None:
    """The preview shows which sources an answer cites and the jump from a citation to its passage."""
    body = TestClient(create_app(AppSettings(offline=True))).post("/api/chat", json={"message": "hi"}).json()

    cited = set(re.findall(r"\[([^\]\n]+\.md)\]", body["answer"]))
    assert cited
    assert cited <= {item["title"] for item in body["evidence"]}
    assert body["evidence"][0]["snippet"].startswith("| store | delivery | exposure_status |")
    assert body["tool_calls"][0]["queries"] == ["hi"]


def test_config_lists_the_sample_questions() -> None:
    config = client_for(FakeAgent()).get("/api/config").json()

    assert config["configured"] is True
    assert config["agent_name"] == "incident-investigator"
    assert len(config["samples"]) >= 3


def test_health_and_ui_are_served() -> None:
    client = client_for(FakeAgent())

    assert client.get("/healthz").json() == {"status": "ok"}
    assert "Store Product Incident Assistant" in client.get("/").text
    assert client.get("/app.js").status_code == 200


def test_browsers_check_the_static_files_again_on_every_load() -> None:
    """Otherwise a browser keeps its copy of the script for a while and shows the old app after a deployment."""
    client = client_for(FakeAgent())

    for path in ("/", "/app.js", "/graph.js", "/styles.css"):
        assert client.get(path).headers["cache-control"] == "no-cache"

    etag = client.get("/app.js").headers["etag"]
    assert client.get("/app.js", headers={"if-none-match": etag}).status_code == 304  # unchanged: a cheap reply
