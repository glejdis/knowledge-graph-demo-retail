"""Settings for the web app, read from environment variables (and from src/web/.env for local runs)."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"

# Starter questions shown in the UI. They follow the demo scenario in demo/data.
SAMPLE_QUESTIONS = [
    (
        "Customers in our Kiel-Holtenau store say the Adatum vanilla ice cream is grainy and icy. "
        "What happened, and is the batch itself the problem?"
    ),
    "Which stores were exposed to the temperature excursion on tour T-1117-03, and which were not?",
    (
        "What does our procedure require when frozen goods are above -15 °C, "
        "and who decides what happens to the product?"
    ),
    "Draft a short incident summary for the quality team. Do not decide on release or recall.",
]


@dataclass(frozen=True)
class AppSettings:
    project_endpoint: str = ""
    agent_name: str = ""
    offline: bool = False
    search_endpoint: str = ""
    graph_source_name: str = "incident-graph"
    graph_cache_seconds: int = 30

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> AppSettings:
        if environ is None:
            load_dotenv(ENV_FILE)
            environ = os.environ
        return cls(
            project_endpoint=environ.get("FOUNDRY_PROJECT_ENDPOINT", "").strip(),
            agent_name=environ.get("AGENT_NAME", "").strip(),
            offline=environ.get("APP_MODE", "").strip().lower() == "offline",
            search_endpoint=environ.get("AZURE_SEARCH_ENDPOINT", "").strip(),
            graph_source_name=environ.get("GRAPH_SOURCE_NAME", "incident-graph").strip(),
        )

    @property
    def configured(self) -> bool:
        return self.offline or bool(self.project_endpoint and self.agent_name)

    @property
    def graph_enabled(self) -> bool:
        """The Graph tab needs the search endpoint (or the offline preview)."""
        return self.offline or bool(self.search_endpoint)

    # Foundry IQ names the indexes it creates for a knowledge source after the source.
    @property
    def graph_index_name(self) -> str:
        return f"{self.graph_source_name}-graph-index"

    @property
    def graph_chunks_index_name(self) -> str:
        return f"{self.graph_source_name}-index"
