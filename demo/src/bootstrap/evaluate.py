"""Ask the deployed agent the evaluation questions and check that each answer mentions the expected facts.

This is a smoke test, not a quality score: it catches a broken deployment, an empty knowledge base or an agent
that no longer calls its tool. Read the answers as well.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from azure.ai.projects import AIProjectClient
from azure.core.credentials import TokenCredential

from .retry import retry_on_authorization
from .settings import EVALUATION_FILE, Settings

log = logging.getLogger("bootstrap")

MINUS_SIGNS = str.maketrans({"\u2212": "-", "\u2013": "-"})


@dataclass
class Result:
    question_id: str
    title: str
    answer: str
    missing: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.missing


def normalize(text: str) -> str:
    """Lower-case and unify minus signs so that '-8.5' also matches '−8.5'."""
    return text.translate(MINUS_SIGNS).lower()


def missing_terms(answer: str, must_mention: list[str]) -> list[str]:
    haystack = normalize(answer)
    return [term for term in must_mention if normalize(term) not in haystack]


def load_questions(path: Path = EVALUATION_FILE) -> list[dict]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))["questions"]


def ask(settings: Settings, credential: TokenCredential, question: str) -> str:
    project = AIProjectClient(endpoint=settings.project_endpoint, credential=credential)
    client = project.get_openai_client(agent_name=settings.agent_name)
    conversation = client.conversations.create()
    response = retry_on_authorization(
        lambda: client.responses.create(conversation=conversation.id, input=question),
        what="ask the agent",
    )
    return response.output_text


def run(settings: Settings, credential: TokenCredential, only: list[str] | None = None) -> list[Result]:
    results = []
    for item in load_questions():
        if only and item["id"] not in only:
            continue
        answer = ask(settings, credential, item["question"].strip())
        result = Result(item["id"], item["title"], answer, missing_terms(answer, item["must_mention"]))
        status = "PASS" if result.passed else f"FAIL (missing: {', '.join(result.missing)})"
        log.info("  %s %-34s %s", item["id"], item["title"], status)
        results.append(result)
    return results
