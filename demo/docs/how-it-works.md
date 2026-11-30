# How it works: the data, the retrieval and the graph

Three pictures answer three questions: what is in the knowledge base and where it lives, what happens when you ask something, and how the graph is built. The numbers come from the deployed demo; they change if you change the documents or the ontology.

## 1. The data

![What goes in, where it lives and what gets built](data-and-indexing.png)

| Thing | What it is | Structured or not? | Where it lives |
|---|---|---|---|
| Source documents | 16 Markdown files: prose with tables inside | Unstructured text (the tables are only text to the pipeline) | Blob Storage, container `knowledge` |
| Chunks | 22 pieces of those files, kept as text | Unstructured text | `incident-docs-index`, field `snippet` (Azure AI Search) |
| Embeddings | One vector of 3,072 numbers per chunk, made by `text-embedding-3-large` | Numbers, derived from the text by a model | The same index, field `snippet_vector` |
| Knowledge graph | 95 rows of subject → predicate → object that make 18 entities and 26 relationships | Structured, derived from the text by an LLM | `incident-graph-graph-index` (Azure AI Search) |

- **Input.** The 16 documents in [data/documents](../data/documents) are Markdown files in seven folders: records (complaints, goods receipts, a batch record), readings and reports (logger reports, a carrier report), logistics and master data (tour sheets, store master data, contacts) and procedures. Most hold narrative plus tables. There is no database, CSV or JSON input; the bootstrap job uploads the files to Blob Storage.
- **Two knowledge sources read the same container.** The *document source* (`incident-docs`) cuts the files into chunks and embeds them. The *graph source* (`incident-graph`) has an LLM read the chunks, guided by the [ontology](../data/ontology/incident-ontology.jsonld) (7 classes, 9 relations), and write down the entities and relationships it finds.
- **Why embeddings.** Chunks that mean the same are close as vectors, so a question can find a passage that uses other words. The question is embedded with the same model at question time.
- **Why a graph.** It answers what is connected to what (event → tour → deliveries → stores), which no single passage says. Each graph row keeps the chunk that states it, which is how the app can show the evidence. The 95 rows repeat what several files say; the Graph tab shows the 26 distinct relationships.
- Both stores sit behind one **knowledge base** (`incident-kb`), which the agent reaches as an MCP tool.

## 2. The retrieval

![What happens when you ask a question](retrieval-flow.png)

1. You type a question in the chat web app.
2. The app runs the Foundry agent (Responses API, the app's managed identity).
3. The agent calls the knowledge base as a tool, `knowledge_base_retrieve`, with the question as `query_variants`.
4. **Query planning.** An LLM (`gpt-6-luna`, reasoning effort *low*) reads the question and the knowledge base's [retrieval instructions](../src/foundry_iq/retrieval_instructions.md) (graph for connections, documents for details, identifiers searched exactly) and decides which sources to ask: the graph, the documents or both. It decides for each question, and the choice can differ from run to run.
5. **The chosen searches run at the same time.** If it chose the *graph source*, an LLM writes a read-only GQL query from the question and the schema and runs it on the graph index, which returns rows. If it chose the *document source*, the question is embedded, `incident-docs-index` is searched by keywords and by vector, and a semantic ranker orders the best chunks.
6. **Merge.** Whatever the searches returned, rows, passages or both, comes back together, each with its source. The knowledge base returns this evidence as it is (extractive); it does not write the answer.
7. The agent reads the evidence, may ask again (for example for the trade names of the stores), and writes the answer with `[file.md]` citations, following [its instructions](../src/agent/instructions.md).
8. The app shows the answer with citation chips, the Evidence tab (what was asked, the graph rows, the passages with the cited ones first) and the Graph tab (the entities behind the answer, lit up).

## 3. How the graph is built

![How the knowledge graph is built](graph-build.png)

The demo has no code that extracts entities. The *graph source* of Foundry IQ (Azure AI Search) does it: it reads the documents, asks a model for the entities and relationships in every chunk, and stores them as rows. The demo supplies the source definition, the ontology and the permissions, and creates the source with the Azure AI Search SDK (`azure-search-documents`). The bootstrap job logs six steps of its own (`[1/6]` to `[6/6]`); step 1 below is its `[2/6]` and step 4 is its `[3/6]`. Steps 2 and 3 happen inside Azure AI Search while the job waits.

### Step 1. The bootstrap job defines the graph source

The job loads the [ontology](../data/ontology/incident-ontology.jsonld) and builds the definition (`provision()` in [`__main__.py`](../src/bootstrap/__main__.py)):

```python
ontology = json.loads(ONTOLOGY_FILE.read_text(encoding="utf-8"))
graph = knowledge.graph_source_definition(settings, ontology)
if knowledge.try_create_graph_source(index_client, graph):
    sources.append(settings.graph_source_name)
```

The definition is a model of the SDK. It says where the files are, which models to use and what to look for (`graph_source_definition` and `_ingestion_parameters` in [`foundry_iq/knowledge.py`](../src/foundry_iq/knowledge.py)):

```python
definition = AzureBlobKnowledgeSource(
    name=settings.graph_source_name,
    results_processing=KnowledgeSourceResultsProcessing.NONE,
    azure_blob_parameters=AzureBlobKnowledgeSourceParameters(
        connection_string=f"ResourceId={settings.storage_account_id}",
        container_name=settings.storage_container,
        ingestion_parameters=_ingestion_parameters(settings, extract_graph=True),
        graph_extraction=KnowledgeSourceGraphExtractionParameters(
            graph_name=GRAPH_NAME,
            page_degree_of_parallelism=2,
            ontology=KnowledgeSourceGraphOntology(
                kind=KnowledgeSourceGraphOntologySourceKind.INLINE,
                name=ONTOLOGY_NAME,
                # The service expects the JSON-LD document as a string.
                value=json.dumps(ontology, separators=(",", ":")),
            ),
        ),
    ),
)
```

```python
parameters = KnowledgeSourceIngestionParameters(
    content_extraction_mode=KnowledgeSourceContentExtractionMode(settings.content_extraction_mode),
    embedding_model=_embedding_model(settings),
)
if extract_graph:
    # Entity extraction runs on the ingestion chat model. ...
    parameters.chat_completion_model = _chat_model(settings)
```

One call sends it (`create_knowledge_source` in the same file). The SDK turns it into one `PUT` request to `knowledgesources('incident-graph')`, authenticated with the identity of the job:

```python
client.create_or_update_knowledge_source(definition)  # client is a SearchIndexClient, from foundry_iq/clients.py
```

The ontology has 7 classes and 9 relations. Its comments are instructions to the model: the class `Store` says to name a store by its ID and never to create a second entity for its trade name (see [changing the ontology](deployment.md#changing-documents-the-ontology-or-the-agent)).

```json
{
  "@id": "ex:Store",
  "@type": "owl:Class",
  "rdfs:comment": "A retail store. Name the entity by its store ID exactly as written in the documents, for example ST-KI-003. The trade name of the store (for example Kiel-Holtenau) is another name for the same store: never create a separate entity for it."
},
{
  "@id": "ex:exposedTo",
  "@type": "owl:ObjectProperty",
  "rdfs:domain": { "@id": "ex:Delivery" },
  "rdfs:range": { "@id": "ex:TemperatureEvent" },
  "rdfs:comment": "A temperature event that happened while the delivery was on board."
}
```

### Step 2. Search reads and chunks the files

The search service creates an indexer for the source and runs it. It reads the 16 files from the container under its own managed identity (the definition holds only the resource ID of the storage account, no key), splits them into 22 chunks and embeds each chunk with `text-embedding-3-large`. The chunks and their vectors go to `incident-graph-index`: the graph source keeps its own copy, separate from the `incident-docs-index` of the document source.

The demo adds only the permission: [`search.bicep`](../infra/modules/search.bicep) gives the service a system-assigned identity, and [`rbac.bicep`](../infra/modules/rbac.bicep) lets it read the blobs:

```bicep
resource searchReadsBlobs 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(storage.id, searchPrincipalId, roles.storageBlobDataReader)
  scope: storage
  properties: {
    principalId: searchPrincipalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.storageBlobDataReader)
  }
}
```

### Step 3. A model lists the entities and relationships

For each chunk, Search calls the chat model `gpt-6-luna`, again with its own identity, and asks for the entities and relationships that the ontology allows: the chunk and the ontology go in, entities and relationships come out. The prompt belongs to the service; it is not in this repository. The identity needs two roles on the Foundry account (`searchUsesModels` in [`rbac.bicep`](../infra/modules/rbac.bicep) assigns them):

```bicep
var searchFoundryRoles = [
  roles.cognitiveServicesOpenAIUser
  roles.cognitiveServicesUser
]
```

Every relationship becomes a row in `incident-graph-graph-index`: one row per relationship per passage that states it. This passage (chunk 2 of `logger-report-RF22-2026-11-17.md`, shortened)

> - DL-26-11-4413 (store ST-LU-007) was on board from the alarm at 07:05 until unloading at 10:05-10:25. It was exposed to temperature event INC-26-1117-RF22.
> - DL-26-11-4414 (store ST-KI-003) was on board from the alarm at 07:05 until unloading at 11:40-11:55. It was exposed to temperature event INC-26-1117-RF22.
> - DL-26-11-4412 (store ST-HH-014) was unloaded between 06:25 and 06:40, before the alarm. It was not exposed.

gave nine rows. One of them, with the fields that matter (the real row also has the entity IDs and display names, and the full `chunk_id`):

```json
{
  "subject": "DL-26-11-4413", "subject_type": "Delivery",
  "predicate": "exposedTo",
  "object": "INC-26-1117-RF22", "object_type": "TemperatureEvent",
  "chunk_id": "<...>_pages_1",
  "edge_hash": "696123d4086d8a5c89e17c4056f493c0"
}
```

There is no `exposedTo` row for DL-26-11-4412: the text says it was not exposed, and the graph holds only what the text states. Over all chunks the live demo has 95 rows, which are 26 relationships, from 14 of the 22 chunks.

### Step 4. The run finishes and reports

The job's `[3/6] Waiting for ingestion` polls the status of the source until the run has ended (`wait_for_ingestion` in [`foundry_iq/knowledge.py`](../src/foundry_iq/knowledge.py)):

```python
status = client.get_knowledge_source_status(name)
last, running = status.last_synchronization_state, status.current_synchronization_state
if last is not None and last.end_time and running is None:
    return IngestionResult(
        name=name,
        processed=last.items_updates_processed or 0,
        failed=last.items_updates_failed or 0,
        errors=[_describe_ingestion_error(e) for e in (last.get("errors") or [])[:3]],
    )
```

The live demo's run took 52 seconds: 16 files processed, 0 failed (the numbers in the picture come from this status). It was the run after a `reset`: the ontology of an existing graph cannot be changed, so a new ontology means deleting the sources and running the job again. The source then reads the container again every day (`synchronizationInterval` is `1d`).

### What the Graph tab does with the rows

The rows repeat what several files say. The Graph tab (`build_graph` in [`graph.py`](../src/web/app/graph.py)) keeps one node per entity and one edge per relationship:

```python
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
```

The 95 rows become **18 entities** and **26 relationships**. The most repeated relationship, `DL-26-11-4413 partOfTour T-1117-03`, is stated in 8 passages in 6 files: 8 rows, one edge, and the edge keeps its 8 passages as evidence. Seven relationships are stated once; the other 19 in 3 to 8 passages.

## Look at it yourself

- **The files:** Azure portal → the storage account → Containers → `knowledge`.
- **Chunks and embeddings:** Azure portal → the search service → Indexes → `incident-docs-index` → Search explorer. The field `snippet_vector` holds the embedding.
- **The graph:** the same place, index `incident-graph-graph-index`; or the **Graph tab**; or `python hooks/run_bootstrap.py gql "MATCH ..."` (see the [testing guide](testing.md#5-look-at-the-graph)).
- **How the graph was built:** the chunks the graph is built from are in `incident-graph-index`; each graph row names its chunk in `chunk_id`. The bootstrap job logs `incident-graph: 16 items processed, 0 failed` when the run has ended.
- **What the agent asked and got back:** the Evidence tab after any answer.

The sources of the pictures are [data-and-indexing.drawio](data-and-indexing.drawio), [retrieval-flow.drawio](retrieval-flow.drawio) and [graph-build.drawio](graph-build.drawio) (open them in draw.io or the VS Code extension).
