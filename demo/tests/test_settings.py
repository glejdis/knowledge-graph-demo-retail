from __future__ import annotations

import pytest

from bootstrap.settings import Settings, SettingsError


def test_reads_all_values_from_the_azd_environment(settings: Settings) -> None:
    assert settings.search_endpoint == "https://srch-demo.search.windows.net"
    assert settings.agent_name == "incident-investigator"
    assert settings.enable_entity_graph is True
    assert settings.content_extraction_mode == "minimal"


def test_lists_every_missing_value(azd_env: dict[str, str]) -> None:
    del azd_env["AZURE_SEARCH_ENDPOINT"]
    del azd_env["AGENT_NAME"]

    with pytest.raises(SettingsError) as error:
        Settings.from_env(azd_env)

    assert "AZURE_SEARCH_ENDPOINT" in str(error.value)
    assert "AGENT_NAME" in str(error.value)


def test_entity_graph_can_be_switched_off(azd_env: dict[str, str]) -> None:
    azd_env["ENABLE_ENTITY_GRAPH"] = "false"

    assert Settings.from_env(azd_env).enable_entity_graph is False


def test_rejects_unknown_content_extraction_mode(azd_env: dict[str, str]) -> None:
    azd_env["CONTENT_EXTRACTION_MODE"] = "turbo"

    with pytest.raises(SettingsError):
        Settings.from_env(azd_env)


def test_mcp_endpoint_matches_the_project_connection_target(settings: Settings) -> None:
    # infra/modules/foundry.bicep builds the same URL for the connection target.
    assert settings.mcp_endpoint == (
        "https://srch-demo.search.windows.net/knowledgebases/incident-kb/mcp?api-version=2026-11-01-preview"
    )
