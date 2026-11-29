from __future__ import annotations

from pathlib import Path

from bootstrap.local_env import write_web_env
from bootstrap.settings import Settings


def test_the_web_env_file_holds_the_endpoints_and_names_that_the_app_needs_and_nothing_else(
    settings: Settings, tmp_path: Path
) -> None:
    path = write_web_env(settings, tmp_path / ".env")

    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]
    assert dict(line.split("=", 1) for line in lines) == {
        "FOUNDRY_PROJECT_ENDPOINT": settings.project_endpoint,
        "AGENT_NAME": settings.agent_name,
        "AZURE_SEARCH_ENDPOINT": settings.search_endpoint,
    }
