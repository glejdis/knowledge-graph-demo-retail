"""Static checks on the Bicep files. They run without the Bicep CLI, so they also run in the unit tests."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

INFRA = Path(__file__).resolve().parents[1] / "infra"

# `module <symbol> '<path>' = { ... name: '<deployment name>' ...`: the name comes before the first closing brace.
MODULE_DEPLOYMENT_NAME = re.compile(r"^module\s+\w+\s+'[^']+'\s*=\s*\{[^}]*?^\s+name:\s*'([^']+)'", re.MULTILINE)


def deployment_names() -> list[str]:
    files = sorted(INFRA.rglob("*.bicep"))
    return [name for file in files for name in MODULE_DEPLOYMENT_NAME.findall(file.read_text(encoding="utf-8"))]


def test_module_deployment_names_are_unique() -> None:
    """A module that wraps another module must not reuse its own deployment name.

    ARM rejects the template with "Duplicate parent and nested deployment ID". Neither `bicep build` nor the what-if
    of `azd provision --preview` reports it; `az deployment sub validate` does.
    """
    names = deployment_names()

    assert {"monitoring", "storage", "search", "foundry", "web", "rbac"} <= set(names)
    assert [name for name, count in Counter(names).items() if count > 1] == []
