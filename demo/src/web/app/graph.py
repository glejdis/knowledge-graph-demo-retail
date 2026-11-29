"""The entity graph as the Graph tab draws it: entities, relationships and the passages that state them.

The managed graph index of Foundry IQ holds one row per relationship *and* supporting passage, so a relationship that
several passages state appears several times. `build_graph` folds those rows into one edge per relationship.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any
from urllib.parse import unquote, urlparse

Row = Mapping[str, Any]


def file_name(blob_url: str) -> str:
    return unquote(urlparse(blob_url).path.rsplit("/", 1)[-1])


def build_graph(triples: Iterable[Row], chunks: Iterable[Row]) -> dict[str, Any]:
    """One node per entity, one edge per distinct relationship, and the passages that state each relationship.

    Rows without an object entity hold attribute values rather than relationships and are skipped. The service's long
    identifiers are replaced by short ones (n1, e1, p1) so the output is compact, stable for the same graph, and free
    of the names of Azure resources.
    """
    entities: dict[str, dict[str, str]] = {}
    relationships: dict[str, dict[str, Any]] = {}
    for row in triples:
        if not row.get("object_id"):
            continue
        for role in ("subject", "object"):
            entities.setdefault(
                row[f"{role}_id"],
                {"name": row.get(f"{role}_id_display_name") or row[role], "type": row[f"{role}_type"]},
            )
        relationship = relationships.setdefault(
            row["edge_hash"],
            {"source": row["subject_id"], "target": row["object_id"], "predicate": row["predicate"], "chunks": []},
        )
        if row["chunk_id"] not in relationship["chunks"]:
            relationship["chunks"].append(row["chunk_id"])

    sorted_entities = sorted(entities.items(), key=lambda item: (item[1]["type"], item[1]["name"]))
    node_ids = {key: f"n{number}" for number, (key, _) in enumerate(sorted_entities, 1)}
    sorted_relationships = sorted(
        relationships.values(),
        key=lambda r: (entities[r["source"]]["name"], r["predicate"], entities[r["target"]]["name"]),
    )

    texts = {chunk["uid"]: chunk for chunk in chunks}
    used = sorted(
        {chunk_id for r in sorted_relationships for chunk_id in r["chunks"] if chunk_id in texts},
        key=lambda chunk_id: (file_name(texts[chunk_id]["blob_url"]), chunk_id),
    )
    passage_ids = {chunk_id: f"p{number}" for number, chunk_id in enumerate(used, 1)}

    return {
        "nodes": [{"id": node_ids[key], **entity} for key, entity in sorted_entities],
        "edges": [
            {
                "id": f"e{number}",
                "source": node_ids[r["source"]],
                "target": node_ids[r["target"]],
                "predicate": r["predicate"],
                "passages": [passage_ids[chunk_id] for chunk_id in r["chunks"] if chunk_id in passage_ids],
            }
            for number, r in enumerate(sorted_relationships, 1)
        ],
        "passages": {
            passage_ids[chunk_id]: {
                "file": file_name(texts[chunk_id]["blob_url"]),
                "text": texts[chunk_id]["snippet"],
            }
            for chunk_id in used
        },
    }


def mentioned_names(text: str, names: Iterable[str]) -> list[str]:
    """The entity names that occur in `text` as whole identifiers, in the order of `names`.

    A name counts only if no letter, digit or hyphen touches it, so T-1117-03 is not found inside T-1117-030.
    """
    return [name for name in names if name and re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text, re.IGNORECASE)]
