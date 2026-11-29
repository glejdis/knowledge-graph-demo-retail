"""Builds the viewer: one self-contained HTML file for a web browser (it loads the graph library from a CDN)."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
PLACEHOLDER = re.compile(r"\{\{(style|script|data)\}\}")


def render_page(payload: Mapping[str, Any]) -> str:
    """Fill the template with the styles, the script and the data. The data is a JSON script tag, so `<` is escaped."""
    parts = {
        "style": (ASSETS_DIR / "viewer.css").read_text(encoding="utf-8"),
        "script": (ASSETS_DIR / "viewer.js").read_text(encoding="utf-8"),
        "data": json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c"),
    }
    template = (ASSETS_DIR / "viewer.html").read_text(encoding="utf-8")
    # One pass over the template, so text inside the data can never be mistaken for a placeholder.
    return PLACEHOLDER.sub(lambda match: parts[match.group(1)], template)
