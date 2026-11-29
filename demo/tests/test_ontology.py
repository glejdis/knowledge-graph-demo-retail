from __future__ import annotations

import json

from bootstrap.settings import ONTOLOGY_FILE


def load_graph() -> list[dict]:
    return json.loads(ONTOLOGY_FILE.read_text(encoding="utf-8"))["@graph"]


def test_every_relationship_connects_declared_classes() -> None:
    graph = load_graph()
    classes = {node["@id"] for node in graph if node["@type"] == "owl:Class"}
    relationships = [node for node in graph if node["@type"] == "owl:ObjectProperty"]

    assert classes
    assert relationships
    for relationship in relationships:
        assert relationship["rdfs:domain"]["@id"] in classes, relationship["@id"]
        assert relationship["rdfs:range"]["@id"] in classes, relationship["@id"]


def test_names_are_unique_and_namespaced() -> None:
    ids = [node["@id"] for node in load_graph()]

    assert len(ids) == len(set(ids))
    assert all(identifier.startswith("ex:") for identifier in ids)


def test_every_class_takes_part_in_a_relationship() -> None:
    graph = load_graph()
    classes = {node["@id"] for node in graph if node["@type"] == "owl:Class"}
    used = {
        end["@id"]
        for node in graph
        if node["@type"] == "owl:ObjectProperty"
        for end in (node["rdfs:domain"], node["rdfs:range"])
    }

    assert classes == used


def test_ontology_answers_the_scope_question() -> None:
    """The demo question 'which stores received a delivery that a temperature event touched' needs this path."""
    relationships = {node["@id"] for node in load_graph() if node["@type"] == "owl:ObjectProperty"}

    assert {"ex:exposedTo", "ex:deliveredTo", "ex:partOfTour", "ex:aboutDelivery"} <= relationships


def test_stores_and_products_are_named_by_one_identifier() -> None:
    """Stores and products appear in the documents by ID and by name. Told to identify them by both, the extraction
    made two entities for one store (ST-KI-003 and Kiel-Holtenau), so the class descriptions pick one name."""
    comments = {node["@id"]: node.get("rdfs:comment", "") for node in load_graph()}

    assert "store ID" in comments["ex:Store"]
    assert "article number" in comments["ex:Product"]
    assert "never create a separate entity" in comments["ex:Store"]
    assert "never create a separate entity" in comments["ex:Product"]
