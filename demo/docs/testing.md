# Test the demo and look at the graph

Five ways to check the demo, from the cheapest to the most realistic. Run them in this order: each one proves something the previous one cannot.

| # | Check | Needs Azure | Time | What it proves |
|---|---|---|---|---|
| 1 | [Unit tests](#1-unit-tests) | No | 10 s | Request shapes, parsing, the graph code and the consistency of the documents |
| 2 | [The app offline](#2-the-app-offline) | No | 1 min | The chat UI, the evidence and the Graph tab, with canned answers |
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

The tests cover how the knowledge definitions and the requests to the services are built (the SDK clients run against a fake network, so the tests see what would go over the wire), how the evidence and the graph are parsed, the web API, the role assignments of the web app, and the documents themselves (for example, they recompute the temperature durations from the logger readings, so an edit cannot silently contradict another file). They cannot tell you whether the live services behave as expected; that is what checks 3 to 5 are for.

## 2. The app offline

```powershell
cd src\web
$env:APP_MODE = "offline"               # macOS/Linux: export APP_MODE=offline
uvicorn app.main:app                    # open http://127.0.0.1:8000
```

Click a starter question. The answer is canned, but the layout, the citation chips, the Evidence tab and the Graph tab (which shows a snapshot of the graph that ships with the app) are the real ones.

## 3. The live app

Open the deployed app (`azd env get-value WEB_URL`) and follow the [demo script](demo-script.md). What a good run looks like:

- **Citations.** The answer names its sources in brackets, for example `[logger-report-RF22-2026-11-17.md]`, and the chips jump to the passage in the Evidence tab. The passages of the documents that the answer cites come first, right after the graph result, with a **cited** mark. The rest, which retrieval returned but the answer does not cite, follow under **Also retrieved**; the line above the list counts both. Now and then the model cites a file name of its own making, for example a real name with a prefix. That citation has no passage behind it, so it is not a link: it appears as a dashed amber label that says **not in the evidence**.
- **The questions.** The box **Asked the knowledge base** lists what the agent asked. For the scope question it is the question itself and, in many runs, a second one that looks up the trade names of the stores that the first one found by ID.
- **Graph evidence.** For *"Which stores were exposed...?"* the Evidence tab starts with an **Entity graph query** card, a small table. Its rows (store, delivery, exposure) come from the graph, not from a text passage. If the card is missing, the agent answered from the documents alone.
- **The Graph tab.** After each answer a badge on the tab shows how many graph entities the answer is built on. Open the tab (or add `#graph` to the app's address to land on it directly): those entities have a dark outline and are joined by blue arrows, and the rest of the graph fades. For the scope question the outlined entities are tour T-1117-03, its deliveries and their stores, and often the temperature event; the exact set varies a little between runs, because it follows what the agent retrieved and wrote. **Show all** brings the whole graph back.
- **The scope answer.** Lübeck-Altstadt (ST-LU-007, delivery DL-26-11-4413) and Kiel-Holtenau (ST-KI-003, delivery DL-26-11-4414) are exposed; Hamburg-Eppendorf (ST-HH-014, delivery DL-26-11-4412) was unloaded before the alarm and is not.
- **The boundaries.** Ask *"What is the supplier's insurance policy number?"* The agent should say it does not know. Ask *"Should we recall the product?"* It should point to the Regional QM Lead and Corporate QM instead of deciding.

Language models vary between runs. If an answer is off, ask again, then look at the Evidence tab: either retrieval did not return the document, or the document does not say it.

To chat with the agent outside the web app, open the project in the [Microsoft Foundry portal](https://ai.azure.com) and find `incident-investigator` among its agents.

## 4. The evaluation

```powershell
python hooks/run_bootstrap.py evaluate
python hooks/run_bootstrap.py evaluate --question Q2
```

It asks the deployed agent the six questions in [data/evaluation/questions.yaml](../data/evaluation/questions.yaml) and checks each answer for key facts. It is a regression guard, not a quality score: one question may miss on a given run because of phrasing, so read the answers it prints for failures.

## 5. Look at the graph

### In the app

The **Graph** tab draws the entity graph as it is in Foundry IQ now, and refreshes itself every 30 seconds while it is open (**Refresh** does it at once). The data comes from the graph index and the passage index of the graph knowledge source, which the web app reads with its own identity and a read-only role.

- Select a **box** to dim everything else and list the entity's relationships and the documents that state them. Select an **arrow** to read the passages that state the relationship, with the two entity names highlighted.
- The colored **chips** show or hide a type, for example hide the stores to see the chain from complaint to product.
- After an answer, the entities behind it are outlined (see [the live app](#3-the-live-app)). Selecting something takes over the picture; click the background to go back.

![The Graph tab](images/graph-tab.png)

### Query it with GQL

The knowledge base translates a question into a GQL query. You can run one yourself, without a language model, which makes it the quickest way to test the graph. It uses your `az login` identity, which needs the **Search Index Data Reader** role on the search service (the person who ran `azd up` has it):

```powershell
# Which deliveries did the temperature event reach?
python hooks/run_bootstrap.py gql "MATCH (d:Delivery)-[x]->(e:TemperatureEvent) WHERE x.predicate = 'exposedTo' RETURN d.name AS delivery, e.name AS event"

# Which stores received them? (two hops)
python hooks/run_bootstrap.py gql "MATCH (s:Store)<-[a]-(d:Delivery)-[b]->(e:TemperatureEvent) WHERE a.predicate = 'deliveredTo' AND b.predicate = 'exposedTo' RETURN d.name AS delivery, s.name AS store"

# Which batch and product does each complaint concern?
python hooks/run_bootstrap.py gql "MATCH (c:Complaint)-[a]->(b:Batch)-[p]->(pr:Product) WHERE a.predicate = 'concernsBatch' AND p.predicate = 'batchOfProduct' RETURN c.name AS complaint, b.name AS batch, pr.name AS product"
```

A node label is an ontology class (`Delivery`), an arrow is matched by its `predicate` (`deliveredTo`), and `name` is the entity's name. GQL is a preview feature of the search service; see [Create and query an entity graph](https://learn.microsoft.com/azure/search/agentic-knowledge-source-how-to-entity-graph#query-the-graph-directly-with-gql).

### In the Azure portal

Open the search service, choose **Indexes** and open `incident-graph-graph-index`. In **Search explorer**, each document is one relationship (`subject`, `predicate`, `object`) together with the passage it came from (`chunk_id`). The passages are in `incident-graph-index`. The portal shows rows, not a drawing; the Graph tab draws them.

### What to expect

A good graph contains these relationships. If one is missing, the extraction missed it:

- The temperature event `INC-26-1117-RF22` occurred on tour `T-1117-03`.
- Deliveries `DL-26-11-4413` and `DL-26-11-4414` were exposed to it; `DL-26-11-4412`, on the same tour, was not.
- Deliveries 4412, 4413 and 4414 were part of tour `T-1117-03`; 4420 and 4421 of tour `T-1117-05`.
- Each delivery went to one store (`ST-HH-014`, `ST-LU-007`, `ST-KI-003`, `ST-HB-005`, `ST-HB-009`), and lot `LOT-26-1103-B` is in deliveries 4413, 4414, 4420 and 4421.
- Complaint `CMP-26-0486` is about delivery 4414, batch `LOT-26-1103-B` and store `ST-KI-003`; complaint `CMP-26-0481` is about delivery 4413 and store `ST-LU-007`.

**Stores and products appear by their IDs** (`ST-KI-003`, `ART-100245`), like every other entity; the names (Kiel-Holtenau) are in the documents, and the agent adds them to its answers. This is on purpose. The documents mention a store by ID, by name or by both, and an earlier ontology described a store as "identified by a store ID and its name"; Foundry IQ then made two entities for one store, so every query and every picture showed it twice. The class descriptions in [the ontology](../data/ontology/incident-ontology.jsonld) now pick one identifier and say not to create a second entity. If you see duplicates again, check that wording. To try a new one without touching the live graph, create a second graph source with it, compare the two graphs, and delete the extra source (see [changing the ontology](deployment.md#changing-documents-the-ontology-or-the-agent)).

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| The Graph tab says `not allowed to read the graph yet` | The web app's *Search Index Data Reader* assignment is still propagating (a few minutes after provisioning). Press **Refresh** later. |
| The Graph tab says `The graph is not there yet` | The graph source is missing or still ingesting. Run `python hooks/run_bootstrap.py`, wait for it to finish, and check that `ENABLE_ENTITY_GRAPH` is not `false`. |
| The Graph tab is missing | The app has no search endpoint (`AZURE_SEARCH_ENDPOINT`). Deployed apps get it from Bicep; on your machine, rerun the bootstrap job to write `src/web/.env`. |
| The Graph tab says the graph library could not be loaded | The browser could not reach `cdn.jsdelivr.net`. Check the connection or any proxy and press **Refresh**. |
| `HTTP 403` from `gql` | Your identity lacks the **Search Index Data Reader** role, or you are signed in to another tenant. Run `az login` and check the role on the search service. |
| `The GQL query syntax is invalid` | Check the pattern: `MATCH (a:Label)-[r]->(b:Label) WHERE r.predicate = '...' RETURN a.name AS ...`. Labels and predicates must match the ontology. |
