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

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> AppSettings:
        if environ is None:
            load_dotenv(ENV_FILE)
            environ = os.environ
        return cls(
            project_endpoint=environ.get("FOUNDRY_PROJECT_ENDPOINT", "").strip(),
            agent_name=environ.get("AGENT_NAME", "").strip(),
            offline=environ.get("APP_MODE", "").strip().lower() == "offline",
        )

    @property
    def configured(self) -> bool:
        return self.offline or bool(self.project_endpoint and self.agent_name)
