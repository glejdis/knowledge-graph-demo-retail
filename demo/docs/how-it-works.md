# How it works: the data and the retrieval

Two pictures answer two questions: what is in the knowledge base and where it lives, and what happens when you ask something. The numbers come from the deployed demo; they change if you change the documents or the ontology.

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
4. **Query planning.** An LLM (`gpt-6-luna`, reasoning effort *low*) reads the question and the knowledge base's [retrieval instructions](../src/bootstrap/prompts/retrieval_instructions.md) (graph for connections, documents for details, identifiers searched exactly) and decides which sources to ask.
5. **Two searches run at the same time.** The *graph source* has an LLM write a read-only GQL query from the question and the schema, and runs it on the graph index, which returns rows. The *document source* embeds the question, searches `incident-docs-index` by keywords and by vector, and a semantic ranker orders the best chunks.
6. **Merge.** The rows and the best passages come back together, each with its source. The knowledge base returns this evidence as it is (extractive); it does not write the answer.
7. The agent reads the evidence, may ask again (for example for the trade names of the stores), and writes the answer with `[file.md]` citations, following [its instructions](../src/bootstrap/prompts/investigator.md).
8. The app shows the answer with citation chips, the Evidence tab (what was asked, the graph rows, the passages with the cited ones first) and the Graph tab (the entities behind the answer, lit up).

## Look at it yourself

- **The files:** Azure portal → the storage account → Containers → `knowledge`.
- **Chunks and embeddings:** Azure portal → the search service → Indexes → `incident-docs-index` → Search explorer. The field `snippet_vector` holds the embedding.
- **The graph:** the same place, index `incident-graph-graph-index`; or the **Graph tab**; or `python hooks/run_bootstrap.py gql "MATCH ..."` (see the [testing guide](testing.md#5-look-at-the-graph)).
- **What the agent asked and got back:** the Evidence tab after any answer.

The sources of the pictures are [data-and-indexing.drawio](data-and-indexing.drawio) and [retrieval-flow.drawio](retrieval-flow.drawio) (open them in draw.io or the VS Code extension).
