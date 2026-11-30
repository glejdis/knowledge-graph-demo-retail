from __future__ import annotations

import json

import pytest

from bootstrap.agent import agent, evaluate
from bootstrap.foundry_iq import verify
from bootstrap.settings import Settings


def test_agent_uses_the_knowledge_base_as_its_only_tool(settings: Settings) -> None:
    definition = agent.agent_definition(settings).as_dict()

    assert definition["kind"] == "prompt"
    assert definition["model"] == "gpt-6-luna"
    (tool,) = definition["tools"]
    assert tool["type"] == "mcp"
    assert tool["server_url"] == settings.mcp_endpoint
    assert tool["project_connection_id"] == "kb-mcp"
    assert tool["allowed_tools"] == ["knowledge_base_retrieve"]
    assert tool["require_approval"] == "never"


def test_agent_instructions_keep_decisions_with_quality_management(settings: Settings) -> None:
    instructions = agent.agent_definition(settings).as_dict()["instructions"]

    assert "Never decide" in instructions
    assert "knowledge base" in instructions


def test_grounding_records_parse_a_json_array() -> None:
    text = json.dumps([{"ref_id": "0", "snippet": "a"}, {"ref_id": "1", "snippet": "b"}])
    response = {"response": [{"content": [{"type": "text", "text": text}]}]}

    assert [record["ref_id"] for record in verify.grounding_records(response)] == ["0", "1"]


def test_grounding_records_keep_plain_text_and_ignore_empty_responses() -> None:
    plain = {"response": [{"content": [{"type": "text", "text": "graph rows: 3"}]}]}

    assert verify.grounding_records(plain) == ["graph rows: 3"]
    assert verify.grounding_records({}) == []


class FakeSearch:
    def __init__(self, response: dict) -> None:
        self.response = response

    def retrieve(self, knowledge_base: str, question: str) -> dict:
        return self.response


def test_smoke_test_fails_when_nothing_is_retrieved() -> None:
    with pytest.raises(verify.VerificationError):
        verify.smoke_test(FakeSearch({"response": []}), "incident-kb")  # type: ignore[arg-type]


def test_answers_match_expected_terms_regardless_of_case_and_minus_sign() -> None:
    answer = "Core temperature was \u22128.5 °C, above the limit in wi-log-007."

    assert evaluate.missing_terms(answer, ["-8.5", "WI-LOG-007"]) == []
    assert evaluate.missing_terms(answer, ["RF-22"]) == ["RF-22"]


def test_a_term_with_alternatives_is_met_by_any_of_them() -> None:
    answer = "The same lot on tour T-1117-05 was fine."

    assert evaluate.missing_terms(answer, ["Bremen|T-1117-05"]) == []
    assert evaluate.missing_terms(answer, ["Bremen|DL-26-11-4420"]) == ["Bremen|DL-26-11-4420"]


def test_citation_markers_are_removed_from_the_answer_text() -> None:
    answer = "Peak -5.8 °C [logger-report-RF22-2026-11-17.md]\u30105:12\u2020source\u3011."

    assert evaluate.strip_markers(answer) == "Peak -5.8 °C [logger-report-RF22-2026-11-17.md]."


def test_evaluation_questions_are_well_formed() -> None:
    questions = evaluate.load_questions()

    ids = [question["id"] for question in questions]
    assert len(ids) == len(set(ids))
    for question in questions:
        assert question["question"].strip()
        assert question["must_mention"]
        assert question["evidence"]
