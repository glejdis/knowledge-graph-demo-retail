"""Offline preview: lets you try the UI without any Azure connection (APP_MODE=offline).

The reply is a fixed example. It is labelled as such in the answer and the UI, so it cannot be mistaken for the agent.
The Graph tab shows a snapshot of the entity graph that ships with the app.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from .agent_client import AgentReply
from .evidence import GRAPH_TITLE, graph_table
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
OFFLINE_GRAPH_COLUMNS = ("store", "delivery", "exposure_status")
OFFLINE_GRAPH_ROWS = [
    ("ST-LU-007", "DL-26-11-4413", "exposed"),
    ("ST-KI-003", "DL-26-11-4414", "exposed"),
    ("ST-HH-014", "DL-26-11-4412", "not exposed"),
]

# Passages as the knowledge base returns them: parts of the documents in data/documents, in Markdown.
LOGGER_PASSAGE = "\n".join(
    [
        "## Temperature event INC-26-1117-RF22",
        "",
        "The excursion is registered as temperature event INC-26-1117-RF22 on tour T-1117-03.",
        "",
        "- Start: alarm A-17 at 07:05.",
        "- Time above -15 °C: 07:44 to 12:32, in total 4 h 48 min.",
        "- Time above -10 °C: 08:48 to 11:10, in total 2 h 22 min.",
        "- Peak: -5.8 °C at 10:18.",
        "- Unit RF-22 restarted at 10:40.",
    ]
)

TOUR_PASSAGE = "\n".join(
    [
        "## Stops: plan versus actual",
        "",
        "| Stop | Delivery | Store | Lot | Cartons | Window | Arrival | Unloading finished |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
        "| 1 | DL-26-11-4412 | Contoso Fresh Market Hamburg-Eppendorf (ST-HH-014) | LOT-26-0929-A | 10 | "
        "06:00-07:00 | 06:25 | 06:40 |",
        "| 2 | DL-26-11-4413 | Contoso Fresh Market Lübeck-Altstadt (ST-LU-007) | LOT-26-1103-B | 12 | "
        "08:00-09:00 | 10:05 | 10:25 |",
        "| 3 | DL-26-11-4414 | Contoso Fresh Market Kiel-Holtenau (ST-KI-003) | LOT-26-1103-B | 8 | "
        "09:30-10:30 | 11:40 | 11:55 |",
    ]
)

COMPLAINT_PASSAGE = "\n".join(
    [
        "# Customer complaint CMP-26-0481",
        "",
        "*Synthetic demo document. Contoso, Fabrikam and Adatum are fictional companies; all people, IDs and figures "
        "are invented.*",
        "",
        "| Field | Value |",
        "| --- | --- |",
        "| Complaint number | CMP-26-0481 |",
        "| Received | 2026-11-18 16:20 |",
        "| Store | Contoso Fresh Market Lübeck-Altstadt (ST-LU-007) |",
        "| Recorded by | Tobias Nowak, store manager |",
        "| Product | Adatum Bourbon Vanilla Ice Cream 500 ml (ART-100245) |",
        "| Lot code on tub | LOT-26-1103-B |",
        "| Traced to delivery | DL-26-11-4413 (received 2026-11-17) |",
        "…",
    ]
)

GRAPH_QUERY_RESULT = {
    "columns": list(OFFLINE_GRAPH_COLUMNS),
    "rows": [dict(zip(OFFLINE_GRAPH_COLUMNS, row, strict=True)) for row in OFFLINE_GRAPH_ROWS],
}

OFFLINE_EVIDENCE = [
    EvidenceItem(
        ref_id="0",
        title=GRAPH_TITLE,
        snippet=graph_table(GRAPH_QUERY_RESULT, fallback=""),
        source="mcp://graphsearch/offline-preview",
    ),
    EvidenceItem(ref_id="1", title="logger-report-RF22-2026-11-17.md", snippet=LOGGER_PASSAGE),
    EvidenceItem(ref_id="2", title="tour-sheet-T-1117-03.md", snippet=TOUR_PASSAGE),
    EvidenceItem(ref_id="3", title="CMP-26-0481-luebeck-altstadt.md", snippet=COMPLAINT_PASSAGE),
]


class OfflineAgentClient:
    def ask(self, question: str, conversation_id: str | None) -> AgentReply:
        return AgentReply(
            conversation_id=conversation_id or "offline-preview",
            answer=OFFLINE_ANSWER,
            evidence=OFFLINE_EVIDENCE,
            tool_calls=[
                ToolCall(
                    name="knowledge_base_retrieve",
                    arguments=json.dumps({"query_variants": [question[:200]]}),
                    queries=[question[:200]],
                    status="completed",
                )
            ],
            graph_values=[value for row in OFFLINE_GRAPH_ROWS for value in row],
        )


class OfflineGraphReader:
    def read(self) -> GraphResponse:
        graph = json.loads(GRAPH_FIXTURE.read_text(encoding="utf-8"))
        return GraphResponse(
            **graph, index="offline-preview", loaded_at=datetime.now(UTC).isoformat(timespec="seconds")
        )
