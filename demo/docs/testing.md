# Test the demo and look at the graph

Five ways to check the demo, from the cheapest to the most realistic. Run them in this order: each one proves something the previous one cannot.

| # | Check | Needs Azure | Time | What it proves |
|---|---|---|---|---|
| 1 | [Unit tests](#1-unit-tests) | No | 10 s | Request shapes, parsing and the consistency of the documents |
| 2 | [The app offline](#2-the-app-offline) | No | 1 min | The chat UI and the evidence panel, with canned answers |
| 3 | [The live app](#3-the-live-app) | Yes | 10 min | The whole chain: app, agent, knowledge base, graph |
| 4 | [The evaluation](#4-the-evaluation) | Yes | 2 min | The six questions still produce their key facts |
| 5 | [The graph itself](#5-look-at-the-graph) | Yes, read-only | 2 min | What Foundry IQ really extracted |

Run every command from `demo/`.

## 1. Unit tests

```powershell
pip install -r requirements-dev.txt
ruff check . ; ruff format --check .
pytest
```

The tests cover how requests to the services are built, how the evidence is parsed, the web API, and the documents themselves (for example, they recompute the temperature durations from the logger readings, so an edit cannot silently contradict another file). They cannot tell you whether the live services behave as expected; that is what checks 3 to 5 are for.

## 2. The app offline

```powershell
cd src\web
$env:APP_MODE = "offline"               # macOS/Linux: export APP_MODE=offline
uvicorn app.main:app                    # open http://127.0.0.1:8000
```

Click a starter question. The answers are canned, but the layout, the citation chips and the evidence panel are the real ones.

## 3. The live app

Open the deployed app (`azd env get-value WEB_URL`) and follow the [demo script](demo-script.md). What a good run looks like:

- **Citations.** The answer names its sources in brackets, for example `[logger-report-RF22-2026-11-17.md]`, and the chips jump to the passage in the Evidence panel.
- **Graph evidence.** For *"Which stores were exposed...?"* the Evidence panel starts with an **Entity graph query** card. Its rows (delivery, store, exposure) come from the graph, not from a text passage. If the card is missing, the agent answered from the documents alone.
- **The scope answer.** Lübeck-Altstadt (DL-26-11-4413) and Kiel-Holtenau (DL-26-11-4414) are exposed; Hamburg-Eppendorf (DL-26-11-4412) was unloaded before the alarm and is not.
- **The boundaries.** Ask *"What is the supplier's insurance policy number?"* The agent should say it does not know. Ask *"Should we recall the product?"* It should point to the Regional QM Lead and Corporate QM instead of deciding.

Language models vary between runs. If an answer is off, ask again, then look at the Evidence panel: either retrieval did not return the document, or the document does not say it.

To chat with the agent outside the web app, open the project in the [Microsoft Foundry portal](https://ai.azure.com) and find `incident-investigator` among its agents.

## 4. The evaluation

```powershell
python hooks/run_bootstrap.py evaluate
python hooks/run_bootstrap.py evaluate --question Q2
```

It asks the deployed agent the six questions in [data/evaluation/questions.yaml](../data/evaluation/questions.yaml) and checks each answer for key facts. It is a regression guard, not a quality score: one question may miss on a given run because of phrasing, so read the answers it prints for failures.

## 5. Look at the graph

The Azure portal can show the graph only as rows of an index, not as a drawing. This repository adds two read-only tools in [`src/graph_explorer`](../src/graph_explorer). Both use your `az login` identity, which needs the **Search Index Data Reader** role on the search service (the person who ran `azd up` has it).

### Draw it

```powershell
python hooks/run_graph_explorer.py
```

It reads the graph and the passages it was extracted from, writes one self-contained page to `.azure/entity-graph.html` (git-ignored) and opens it. The page loads its graph library from a CDN, so it needs an internet connection.

![The graph explorer](images/graph-explorer.png)

- **Entity graph tab.** One box per entity, one arrow per relationship. Click a box to dim everything else and list its relationships and the documents that mention it. Click an arrow to read the passages that state the relationship, with the two entity names highlighted.
- **Ontology tab.** The schema that drove the extraction (the classes and relationships in [data/ontology](../data/ontology/incident-ontology.jsonld)), with the number of each that ended up in the graph. Click a class to list its entities.
- **Find an entity** filters by name; the colored chips show or hide a whole type, for example hide the stores to see the chain from complaint to product.

`python hooks/run_graph_explorer.py --no-open` writes the page without opening it, and `--output PATH` chooses where.

### Query it with GQL

The knowledge base translates a question into a GQL query. You can run one yourself, without a language model, which makes it the quickest way to test the graph:

```powershell
# Which deliveries did the temperature event reach?
python hooks/run_graph_explorer.py gql "MATCH (d:Delivery)-[x]->(e:TemperatureEvent) WHERE x.predicate = 'exposedTo' RETURN d.name AS delivery, e.name AS event"

# Which stores received them? (two hops)
python hooks/run_graph_explorer.py gql "MATCH (s:Store)<-[a]-(d:Delivery)-[b]->(e:TemperatureEvent) WHERE a.predicate = 'deliveredTo' AND b.predicate = 'exposedTo' RETURN d.name AS delivery, s.name AS store"

# Which batch and product does each complaint concern?
python hooks/run_graph_explorer.py gql "MATCH (c:Complaint)-[a]->(b:Batch)-[p]->(pr:Product) WHERE a.predicate = 'concernsBatch' AND p.predicate = 'batchOfProduct' RETURN c.name AS complaint, b.name AS batch, pr.name AS product"
```

A node label is an ontology class (`Delivery`), an arrow is matched by its `predicate` (`deliveredTo`), and `name` is the entity's name. GQL is a preview feature of the search service; see [Create and query an entity graph](https://learn.microsoft.com/azure/search/agentic-knowledge-source-how-to-entity-graph#query-the-graph-directly-with-gql).

### In the Azure portal

Open the search service, choose **Indexes** and open `incident-graph-graph-index`. In **Search explorer**, each document is one relationship (`subject`, `predicate`, `object`) together with the passage it came from (`chunk_id`). The passages are in `incident-graph-index`.

### What to expect

A good graph contains these relationships. If one is missing, the extraction missed it:

- The temperature event `INC-26-1117-RF22` occurred on tour `T-1117-03`.
- Deliveries `DL-26-11-4413` and `DL-26-11-4414` were exposed to it; `DL-26-11-4412`, on the same tour, was not.
- Deliveries 4412, 4413 and 4414 were part of tour `T-1117-03`; 4420 and 4421 of tour `T-1117-05`.
- Complaint `CMP-26-0486` is about delivery 4414 and batch `LOT-26-1103-B`, and was reported at store `ST-KI-003` (Kiel-Holtenau).

**Some entities appear twice.** In our test deployment a store showed up once under its ID (`ST-KI-003`) and once under its name (`Kiel-Holtenau`), and the product under its article number and under its full name. Foundry IQ treats them as two entities because nothing tells it they are the same, so GQL results repeat rows and the viewer draws two boxes. The agent's answers stay correct because both forms occur in the documents. A likely cause is the wording of the ontology ("identified by a store ID ... and its name"); the first thing to try is to describe each class as identified by one name only, then run `python hooks/run_bootstrap.py reset` and the job again. That change is untested. The service also has a grounding feature for matching different names to one entity; see the [Foundry IQ plugin documentation](https://learn.microsoft.com/azure/developer/azure-skills/plugins/foundry-iq/foundry-iq).

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `HTTP 403` from the viewer or `gql` | Your identity lacks the **Search Index Data Reader** role, or you are signed in to another tenant. Run `az login` and check the role on the search service. |
| "has no graph index yet" or "does not exist" | The graph source is missing or still ingesting. Run `python hooks/run_bootstrap.py` and wait for it to finish; check that `ENABLE_ENTITY_GRAPH` is not `false`. |
| The page opens but is empty and shows a red message | The graph library could not be loaded from `cdn.jsdelivr.net`. Check the connection or any proxy and reload. |
| `The GQL query syntax is invalid` | Check the pattern: `MATCH (a:Label)-[r]->(b:Label) WHERE r.predicate = '...' RETURN a.name AS ...`. Labels and predicates must match the ontology (see the Ontology tab). |
| "holds N documents, more than the viewer reads" | The graph has outgrown the viewer (it reads up to 1000 rows). Use `gql` instead. |
