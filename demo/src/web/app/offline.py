"""Offline preview: lets you try the UI without any Azure connection (APP_MODE=offline).

The reply is a fixed example. It is labelled as such in the answer and the UI, so it cannot be mistaken for the agent.
"""

from __future__ import annotations

from .agent_client import AgentReply
from .schemas import EvidenceItem, ToolCall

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
        "- DL-26-11-4413 (Lübeck-Altstadt) and DL-26-11-4414 (Kiel-Holtenau) were on board; "
        "DL-26-11-4412 was unloaded at 06:40, before the alarm [tour-sheet-T-1117-03.md].",
        "",
        "Connect the app to your Foundry project to get real answers.",
    ]
)

OFFLINE_EVIDENCE = [
    EvidenceItem(
        ref_id="0",
        title="logger-report-RF22-2026-11-17.md",
        snippet="Alarm A-17: compressor high-pressure cut-out, refrigeration unit stopped (07:05). "
        "Time above -15 °C: 07:44 to 12:32, in total 4 h 48 min. Peak: -5.8 °C at 10:18.",
    ),
    EvidenceItem(
        ref_id="1",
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
        )
