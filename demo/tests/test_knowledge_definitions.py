from __future__ import annotations

import json
from dataclasses import replace

from bootstrap.settings import ONTOLOGY_FILE, Settings
from foundry_iq import knowledge


def test_docs_source_reads_the_container_with_the_search_identity(settings: Settings) -> None:
    definition = knowledge.docs_source_definition(settings).as_dict()
    blob = definition["azureBlobParameters"]

    assert definition["kind"] == "azureBlob"
    assert blob["connectionString"].startswith("ResourceId=/subscriptions/")
    assert blob["containerName"] == "knowledge"
    assert "graphExtraction" not in blob


def test_models_use_the_deployment_names_and_the_foundry_endpoint(settings: Settings) -> None:
    ontology = json.loads(ONTOLOGY_FILE.read_text(encoding="utf-8"))
    docs = knowledge.docs_source_definition(settings).as_dict()["azureBlobParameters"]["ingestionParameters"]
    graph = knowledge.graph_source_definition(settings, ontology).as_dict()["azureBlobParameters"][
        "ingestionParameters"
    ]

    assert graph["chatCompletionModel"]["azureOpenAIParameters"] == {
        "resourceUri": "https://aif-demo.cognitiveservices.azure.com/",
        "deploymentId": "gpt-6-luna",
        "modelName": "gpt-6-luna",
    }
    for ingestion in (docs, graph):
        assert ingestion["embeddingModel"]["azureOpenAIParameters"]["modelName"] == "text-embedding-3-large"
        assert ingestion["contentExtractionMode"] == "minimal"


def test_only_the_graph_source_has_an_ingestion_chat_model(settings: Settings) -> None:
    """The service rejects a chat model together with disableImageVerbalization (HTTP 400, seen on a live service)."""
    ontology = json.loads(ONTOLOGY_FILE.read_text(encoding="utf-8"))
    docs = knowledge.docs_source_definition(settings).as_dict()["azureBlobParameters"]["ingestionParameters"]
    graph = knowledge.graph_source_definition(settings, ontology).as_dict()["azureBlobParameters"][
        "ingestionParameters"
    ]

    assert docs["disableImageVerbalization"] is True
    assert "chatCompletionModel" not in docs
    assert "chatCompletionModel" in graph
    assert "disableImageVerbalization" not in graph


def test_standard_extraction_adds_the_foundry_services_endpoint(settings: Settings) -> None:
    standard = replace(
        settings, content_extraction_mode="standard", foundry_endpoint="https://aif-demo.services.ai.azure.com"
    )

    definition = knowledge.docs_source_definition(standard).as_dict()
    ingestion = definition["azureBlobParameters"]["ingestionParameters"]

    assert ingestion["aiServices"] == {"uri": "https://aif-demo.services.ai.azure.com"}


def test_graph_source_embeds_the_ontology_as_a_json_string(settings: Settings) -> None:
    ontology = json.loads(ONTOLOGY_FILE.read_text(encoding="utf-8"))

    definition = knowledge.graph_source_definition(settings, ontology).as_dict()
    extraction = definition["azureBlobParameters"]["graphExtraction"]

    assert definition["resultsProcessing"] == "none"
    assert extraction["ontology"]["kind"] == "inline"
    assert isinstance(extraction["ontology"]["value"], str)
    assert json.loads(extraction["ontology"]["value"]) == ontology


def test_knowledge_base_returns_extractive_data_for_the_agent(settings: Settings) -> None:
    definition = knowledge.knowledge_base_definition(settings, ["incident-docs", "incident-graph"]).as_dict()

    assert definition["knowledgeSources"] == [{"name": "incident-docs"}, {"name": "incident-graph"}]
    assert definition["outputMode"] == "extractiveData"
    assert definition["retrievalReasoningEffort"] == {"kind": "low"}
    assert definition["models"][0]["azureOpenAIParameters"]["deploymentId"] == "gpt-6-luna"
    assert "graph search" in definition["retrievalInstructions"]
