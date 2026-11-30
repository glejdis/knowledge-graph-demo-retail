# What is in `src/`

Three things are built here, one folder each. A small job runs the first two, one after the other, after the Bicep deployment.

| Folder | What it is | Where it ends up |
|---|---|---|
| [`foundry_iq/`](foundry_iq) | **The knowledge**: uploads the documents, creates the two knowledge sources (documents and entity graph) and the knowledge base, with the Azure AI Search SDK | Blob Storage and Foundry IQ (Azure AI Search) |
| [`agent/`](agent) | **The agent**: its model, its instructions and the knowledge base as its tool, created with the Foundry SDK; also its evaluation | Foundry Agent Service |
| [`web/`](web) | **The chat app**, with the evidence tab and the Graph tab | Azure Container Apps |
| [`bootstrap/`](bootstrap) | **The job** that runs `foundry_iq` and then `agent` (`python -m bootstrap`), with the settings and the retry helper that both use | Your machine, or the `azd` hook (see [`hooks/`](../hooks)) |

## The six steps

The job logs them as `[1/6]` to `[6/6]`. [`bootstrap/__main__.py`](bootstrap/__main__.py) runs them in this order. You can run it again at any time.

| Step | What happens | Code |
|---|---|---|
| 1 | Upload the documents to Blob Storage | [`foundry_iq/documents.py`](foundry_iq/documents.py) |
| 2 | Create the knowledge sources: one over the documents, one that builds the entity graph from the ontology | [`foundry_iq/knowledge.py`](foundry_iq/knowledge.py): `docs_source_definition`, `graph_source_definition` |
| 3 | Wait until Foundry IQ has ingested the files | [`foundry_iq/knowledge.py`](foundry_iq/knowledge.py): `wait_for_ingestion` |
| 4 | Create the knowledge base that both sources sit behind. What its planner is told: [`retrieval_instructions.md`](foundry_iq/retrieval_instructions.md) | [`foundry_iq/knowledge.py`](foundry_iq/knowledge.py): `knowledge_base_definition` |
| 5 | Check retrieval: ask the knowledge base one question | [`foundry_iq/verify.py`](foundry_iq/verify.py) |
| 6 | Create the agent. What it is told: [`instructions.md`](agent/instructions.md) | [`agent/agent.py`](agent/agent.py): `agent_definition`, `create_agent_version` |

The other commands: `evaluate` asks the deployed agent the evaluation questions ([`agent/evaluate.py`](agent/evaluate.py)), `gql` runs a query against the entity graph ([`foundry_iq/graph_query.py`](foundry_iq/graph_query.py)), and `reset` deletes the knowledge base and the knowledge sources so that a changed ontology can be applied (`delete_knowledge` in [`foundry_iq/knowledge.py`](foundry_iq/knowledge.py)).

## The SDKs

No code here calls a service with hand-written REST requests.

- **Foundry IQ** uses the Azure AI Search SDK (`azure-search-documents`, a preview release because Foundry IQ is in preview). [`foundry_iq/clients.py`](foundry_iq/clients.py) creates its three clients, all on the preview API version `SEARCH_API_VERSION` ([`bootstrap/settings.py`](bootstrap/settings.py)): `SearchIndexClient` creates, reads and deletes knowledge sources and knowledge bases, `KnowledgeBaseRetrievalClient` asks a knowledge base a question, and `SearchClient` queries an index (the graph).
- **The agent** uses the Foundry SDK (`azure-ai-projects`): `AIProjectClient` creates the agent version in [`agent/agent.py`](agent/agent.py) and calls the agent in [`agent/evaluate.py`](agent/evaluate.py). A prompt agent runs in Foundry Agent Service, so there is no agent code to host and no agent framework is needed.
- **The documents** go to Blob Storage with `azure-storage-blob` ([`foundry_iq/documents.py`](foundry_iq/documents.py)).

## Shared by both builds

- [`bootstrap/settings.py`](bootstrap/settings.py): the values from the azd environment, the paths of the data files and the preview API version of Foundry IQ.
- [`bootstrap/retry.py`](bootstrap/retry.py): waits while new role assignments take effect.
- [`bootstrap/errors.py`](bootstrap/errors.py): one readable line for an error of an SDK client.
- [`bootstrap/local_env.py`](bootstrap/local_env.py): writes the `.env` file of the web app for a run on your machine.

## What is not here

The Azure resources, the project connection that lets the agent reach the knowledge base, and the role assignments are Bicep, in [`infra/`](../infra/README.md).
