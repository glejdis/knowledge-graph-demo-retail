"""Reads the classes and relationships of an ontology in JSON-LD, for the ontology view."""

from __future__ import annotations

import json
from typing import Any


def local_name(identifier: str) -> str:
    """`ex:Store` -> `Store`: the graph index stores the names without the namespace prefix."""
    return identifier.rsplit(":", 1)[-1]


def read_ontology(jsonld: str) -> dict[str, Any]:
    nodes = json.loads(jsonld)["@graph"]
    return {
        "classes": [
            {"name": local_name(node["@id"]), "comment": node.get("rdfs:comment", "")}
            for node in nodes
            if node["@type"] == "owl:Class"
        ],
        "relations": [
            {
                "name": local_name(node["@id"]),
                "domain": local_name(node["rdfs:domain"]["@id"]),
                "range": local_name(node["rdfs:range"]["@id"]),
                "comment": node.get("rdfs:comment", ""),
            }
            for node in nodes
            if node["@type"] == "owl:ObjectProperty"
        ],
    }
