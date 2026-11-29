"""Offline preview: lets you try the UI without any Azure connection (APP_MODE=offline).

The reply is a fixed example. It is labelled as such in the answer and the UI, so it cannot be mistaken for the agent.
The Graph tab shows a snapshot of the entity graph that ships with the app.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from .agent_client import AgentReply
from .evidence import GRAPH_TITLE
from .schemas import EvidenceItem, GraphResponse, ToolCall

GRAPH_FIXTURE = Path(__file__).with_name("offline_graph.json")

OFFLINE_ANSWER = "\n".join(
    [
        "**Offline preview.** This is a fixed example, not an answer from the agent.",
        "",
        "**What happened**",
        "- Refrigeration unit RF-22 on tour T-1117-03 raised alarm A-17 at 07:05 and cooling stopped until 10:40 "
        "[logger-report-RF22-2026-11-17.md].",
        "- The air temperature peaked at -5.8 °C and stayed above -15 °C for 4 h 48 min "
        "[logger-report-RF22-2026-11-17.md].",
        "",
        "**Scope**",
        "- DL-26-11-4413 (Lübeck-Altstadt, ST-LU-007) and DL-26-11-4414 (Kiel-Holtenau, ST-KI-003) were on board; "
        "DL-26-11-4412 (Hamburg-Eppendorf, ST-HH-014) was unloaded at 06:40, before the alarm "
        "[tour-sheet-T-1117-03.md].",
        "",
        "Connect the app to your Foundry project to get real answers.",
    ]
)

# What the entity-graph query of a real answer to the scope question returns: store, delivery, exposure.
OFFLINE_GRAPH_ROWS = [
    ("ST-LU-007", "DL-26-11-4413", "exposed"),
    ("ST-KI-003", "DL-26-11-4414", "exposed"),
    ("ST-HH-014", "DL-26-11-4412", "not exposed"),
]

OFFLINE_EVIDENCE = [
    EvidenceItem(
        ref_id="0",
        title=GRAPH_TITLE,
        snippet="\n".join(["store | delivery | exposure_status", *(" | ".join(row) for row in OFFLINE_GRAPH_ROWS)]),
        source="mcp://graphsearch/offline-preview",
    ),
    EvidenceItem(
        ref_id="1",
        title="logger-report-RF22-2026-11-17.md",
        snippet="Alarm A-17: compressor high-pressure cut-out, refrigeration unit stopped (07:05). "
        "Time above -15 °C: 07:44 to 12:32, in total 4 h 48 min. Peak: -5.8 °C at 10:18.",
    ),
    EvidenceItem(
        ref_id="2",
        title="tour-sheet-T-1117-03.md",
        snippet="Deliveries DL-26-11-4412, DL-26-11-4413 and DL-26-11-4414 are part of tour T-1117-03.",
    ),
]


class OfflineAgentClient:
    def ask(self, question: str, conversation_id: str | None) -> AgentReply:
        return AgentReply(
            conversation_id=conversation_id or "offline-preview",
            answer=OFFLINE_ANSWER,
            evidence=OFFLINE_EVIDENCE,
            tool_calls=[ToolCall(name="knowledge_base_retrieve", arguments=question[:200], status="completed")],
            graph_values=[value for row in OFFLINE_GRAPH_ROWS for value in row],
        )


class OfflineGraphReader:
    def read(self) -> GraphResponse:
        graph = json.loads(GRAPH_FIXTURE.read_text(encoding="utf-8"))
        return GraphResponse(
            **graph, index="offline-preview", loaded_at=datetime.now(UTC).isoformat(timespec="seconds")
        )
