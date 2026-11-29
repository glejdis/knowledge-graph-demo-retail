from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

HOOK = Path(__file__).resolve().parents[1] / "hooks" / "run_bootstrap.py"


def load_hook() -> ModuleType:
    spec = importlib.util.spec_from_file_location("run_bootstrap", HOOK)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_parses_the_values_that_azd_prints() -> None:
    text = 'AZURE_LOCATION="westus3"\nAGENT_NAME="incident-investigator"\nPLAIN=value\n\nnot a pair\nEMPTY=\n'

    values = load_hook().parse_env_values(text)

    assert values == {"AZURE_LOCATION": "westus3", "AGENT_NAME": "incident-investigator", "PLAIN": "value", "EMPTY": ""}


def test_urls_with_equals_signs_keep_their_query_string() -> None:
    values = load_hook().parse_env_values('WEB_URL="https://x.example/?a=1&b=2"\n')

    assert values["WEB_URL"] == "https://x.example/?a=1&b=2"


def test_azd_is_not_called_when_the_values_are_already_in_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    hook = load_hook()

    def fail(*args: object, **kwargs: object) -> None:
        raise AssertionError("azd was called")

    monkeypatch.setenv("AZURE_SEARCH_ENDPOINT", "https://srch.search.windows.net")
    monkeypatch.setattr(hook.subprocess, "run", fail)

    assert hook.azd_values() == {}
