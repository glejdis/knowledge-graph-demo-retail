# Store Product Incident Assistant

A store manager asks why customers complain about a frozen product. The agent finds the answer across complaints, tour sheets, goods receipts, temperature logger reports, batch records and procedures, connects them through a knowledge graph, and replies with citations. It drafts and recommends; release, destruction and recall decisions stay with Quality Management.

Built on **Foundry IQ** (knowledge bases and entity graphs in Azure AI Search) and a **Microsoft Foundry** agent. All data is synthetic.

![The chat app](docs/images/ui-live.png)

*The deployed app answering the scope question. The Evidence tab shows what the agent asked the knowledge base, the entity-graph query result as a table, then the passages of the documents that the answer cites (marked), and below them the other retrieved passages. Tables, headings and lists are rendered, not shown as raw Markdown, and the file-name chips in the answer jump to their passages.*

![The Graph tab](docs/images/graph-tab.png)

*The Graph tab after the same answer. It reads the entity graph live from Foundry IQ and lights up what the answer is built on: the entities have a dark outline and are joined by blue arrows, and the rest of the graph fades. Click a box or an arrow to see how it connects and the passages that state it.*

> **Status: deployed and tested once** (Foundry, Storage and Container Apps in West US 3, Foundry IQ in West Central US). The Bicep, the bootstrap job and the web app ran end to end against a live subscription; the first run found and fixed several issues, most of them now covered by tests. Not tested: a second region, and a clean `azd up` in one command (each of its three phases was run on its own). The entity graph and the MCP project connection are preview features and can change. See [troubleshooting](docs/deployment.md#troubleshooting) if a step fails.

## The scenario

On 17 November a refrigeration unit (RF-22) fails for nearly five hours on delivery tour T-1117-03. Two stores that received ice cream from that tour get complaints. The same production lot reached other stores on a different tour at -18 °C without a single complaint.

No single document answers "is the batch bad, and which stores are affected?". The agent has to read the logger report, follow the tour to its deliveries, match the deliveries to stores and the lot, check the receiving records, and apply the company's procedure. That chain of "this event hit that tour, which carried those deliveries, which went to these stores" is what the **entity graph** captures; the **documents** supply the details and the citations.

| Question | What it shows |
|---|---|
| Is the batch itself the problem? | Cross-document reasoning: the same lot was fine on the control tour |
| Which stores were exposed, and which were not? | Graph traversal: event → tour → deliveries → stores |
| What does our procedure require, and who decides? | Grounding in a procedure; the agent does not decide |
| Did the store follow the receiving procedure? | Comparing a record with a work instruction |
| Draft a summary for the quality team | Structured output that leaves the decision to people |

The full walkthrough, with what to point out, is in [docs/demo-script.md](docs/demo-script.md).

## Architecture

![Architecture](docs/architecture.png)

1. The user asks a question in the chat web app (Azure Container Apps).
2. The app runs the **Foundry agent** through the Responses API, using its own managed identity.
3. The agent calls the **knowledge base** as an MCP tool (`knowledge_base_retrieve`) through a project connection.
4. The knowledge base plans sub-queries, chooses the **document** source, the **entity-graph** source or both for each question, runs the searches it chose in parallel, and returns the evidence.
5. Foundry IQ uses the Foundry models (chat and embeddings) for planning, vectors and graph extraction.
6. The agent writes a cited answer. The app shows the answer and the evidence next to each other.
7. The **Graph tab** reads the entity graph from Foundry IQ with the app's own identity (read-only), draws it, and lights up the entities that the answer is built on: the ones the graph query returned and the ones the answer mentions.

The diagram's source is [docs/architecture.drawio](docs/architecture.drawio) (open it in draw.io or the VS Code extension).

**What is in the knowledge base, how is a question answered, and how is the graph built?** [docs/how-it-works.md](docs/how-it-works.md) shows it in three pictures: the input documents, what is structured and what is not, where the files, the embeddings and the graph are stored; the retrieval, step by step; and how the graph is built from the documents, with the code behind each step.

### Where the code is

| What | Where |
|---|---|
| **The knowledge in Foundry IQ**: the documents, the knowledge sources (documents and entity graph) and the knowledge base | [`src/foundry_iq/`](src/foundry_iq) |
| **The agent** in Foundry Agent Service: its model, its instructions and the knowledge base as its tool | [`src/agent/`](src/agent) |
| The Azure resources: Foundry IQ service, Foundry account, project and models, Storage, web hosting, role assignments | [`infra/`](infra/README.md) (Bicep) |
| The chat web app and its Graph tab | [`src/web/`](src/web) |
| What the knowledge is made of: 16 documents, the ontology, the evaluation questions | [`data/`](data) |

The first two folders are run, one after the other, by the bootstrap job in [`src/bootstrap`](src/bootstrap), which `azd` starts after the Bicep deployment. [`src/README.md`](src/README.md) lists the six steps and the file for each.

The job uses the official SDKs, with no hand-written REST calls: the knowledge is built with the Azure AI Search SDK (`azure-search-documents`, in preview like Foundry IQ itself) and the agent with the Foundry SDK (`azure-ai-projects`). The web app uses the same two to read the graph and to talk to the agent. No agent framework is needed, because the agent is a Foundry *prompt agent*: Foundry Agent Service runs it, and there is no agent code to host.

## Quick start

### Prerequisites

- An Azure subscription where you can create resources **and role assignments** (Owner, or Contributor plus User Access Administrator).
- Quota for the models: `gpt-6-luna` (Global Standard, 200K tokens per minute) and `text-embedding-3-large` (30K). Lower `CHAT_MODEL_CAPACITY` if you have less; see [docs/deployment.md](docs/deployment.md#regions-and-quota).
- [Azure Developer CLI](https://learn.microsoft.com/azure/developer/azure-developer-cli/install-azd) (`azd`) and Python 3.12 or newer. Docker is not needed: the web image is built in Azure.

### Try the app without Azure

```powershell
cd demo
python -m venv .venv
.\.venv\Scripts\Activate.ps1           # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt

cd src\web
$env:APP_MODE = "offline"               # macOS/Linux: export APP_MODE=offline
uvicorn app.main:app                    # open http://127.0.0.1:8000
```

### Deploy

Run every `azd` command from this folder (`demo/`). The `azure.yaml` at the repository root belongs to the forked lab.

```powershell
cd demo
azd auth login
azd env new retail-demo                 # also names the resource group: rg-retail-demo
azd env set AZURE_LOCATION westus3
azd up
```

`azd up` does three things, in this order. In our test runs the infrastructure took about 4 minutes, the bootstrap job about 2.5 minutes (most of it ingestion) and the web deployment about 1.5 minutes. The first upload can wait a few more minutes while new role assignments take effect.

1. **Provision** ([infra/](infra/README.md)): resource group, Storage, Foundry IQ, Foundry with two model deployments and a project, the Container Apps environment and the role assignments.
2. **Bootstrap** ([`src/bootstrap`](src/README.md), started by the `postprovision` hook): builds the knowledge in Foundry IQ ([`src/foundry_iq`](src/foundry_iq): uploads the documents, creates the knowledge sources, waits for ingestion, creates the knowledge base, checks retrieval) and then the agent ([`src/agent`](src/agent)). ARM cannot express these objects, so a short Python job creates them with the Azure AI Search SDK (the knowledge) and the Foundry SDK (the agent).
3. **Deploy**: builds the web image in Azure Container Registry and updates the container app. The URL is printed as `WEB_URL`.

### Use it

Open `WEB_URL` (or run `azd env get-value WEB_URL`) and pick one of the starter questions. The Graph tab has its own link, `WEB_URL` followed by `#graph`; it shows the whole entity graph before any question is asked. To run the app on your machine against the deployed agent, start it as in the offline example without `APP_MODE`; the bootstrap job has written `src/web/.env` with the project endpoint, the agent name and the search endpoint, and your `az login` or `azd auth login` identity is used.

Check the agent against the six questions in [data/evaluation/questions.yaml](data/evaluation/questions.yaml):

```powershell
python hooks/run_bootstrap.py evaluate
python hooks/run_bootstrap.py evaluate --question Q1
```

The check looks for key facts in each answer (a cheap regression guard, not a quality score), so read the answers too.

### Look at the graph

Open the **Graph** tab next to the Evidence tab. It draws the entity graph as it is in Foundry IQ right now (it refreshes itself every 30 seconds while it is open), and after each answer it lights up the entities that the answer is built on. A badge on the tab shows how many while another tab is open. Select a box to see its relationships and source documents, an arrow to read the passages that state it, and use the chips to hide a type.

To query the graph directly, without a language model:

```powershell
python hooks/run_bootstrap.py gql "MATCH (d:Delivery)-[x]->(e:TemperatureEvent) WHERE x.predicate = 'exposedTo' RETURN d.name AS delivery"
```

[docs/testing.md](docs/testing.md) explains how to test the demo at every level and how to read the graph.

### Change the documents or the agent

Edit files under `data/`, the agent's instructions in `src/agent/instructions.md` or the knowledge base's in `src/foundry_iq/retrieval_instructions.md`, then run `python hooks/run_bootstrap.py` (or `azd hooks run postprovision`). It is safe to repeat. After you change documents, run the knowledge source's indexer from the Azure portal (Search service, Indexers) to ingest the changes immediately; otherwise Foundry IQ picks them up within a day. A changed ontology needs `python hooks/run_bootstrap.py reset` first, because the ontology of an existing graph cannot be changed. Details are in [docs/deployment.md](docs/deployment.md#changing-documents-the-ontology-or-the-agent).

### Clean up

```powershell
azd down --purge
```

`--purge` also removes the soft-deleted Foundry account so the name and quota are released.

## Repository layout

```
demo/
├─ azure.yaml                 azd project: web service + postprovision hook
├─ infra/                     Bicep: main.bicep and modules/ (see infra/README.md)
├─ hooks/                     postprovision.sh|ps1 and run_bootstrap.py
├─ src/
│  ├─ foundry_iq/             builds the knowledge in Foundry IQ (Azure AI Search SDK): documents, knowledge sources, knowledge base, its retrieval instructions
│  ├─ agent/                  builds the agent in Foundry Agent Service (Foundry SDK): its definition and instructions; also its evaluation
│  ├─ bootstrap/              the job that runs the two in order (python -m bootstrap), with the settings they share; also gql and reset
│  └─ web/                    FastAPI app + static chat UI with the Graph tab (+ Dockerfile)
├─ data/
│  ├─ documents/              16 synthetic documents (the knowledge)
│  ├─ ontology/               classes and relations for the entity graph
│  └─ evaluation/             six questions with the facts an answer must contain
├─ tests/                     unit tests (no Azure needed)
└─ docs/                      architecture, how it works (data, retrieval and graph build), demo script, testing guide, deployment guide, fork notes
```

## Configuration

Set values with `azd env set NAME value`. Defaults are in [infra/main.parameters.json](infra/main.parameters.json).

| Name | Default | Purpose |
|---|---|---|
| `AZURE_LOCATION` | (asked) | Region for Foundry, Storage and Container Apps |
| `AZURE_SEARCH_LOCATION` | `westcentralus` | Region for Foundry IQ; the preview features were validated there |
| `CHAT_MODEL_NAME`, `CHAT_MODEL_VERSION`, `CHAT_MODEL_CAPACITY` | `gpt-6-luna`, `2026-09-22`, `200` | Chat model and its capacity in thousands of tokens per minute |
| `EMBEDDING_MODEL_CAPACITY` | `30` | Embedding capacity in thousands of tokens per minute |
| `AZURE_SEARCH_SKU` | `serverless` | Foundry IQ SKU; use `basic` if serverless is not offered in the region |
| `DISABLE_LOCAL_AUTH` | `true` | Keyless: only Microsoft Entra ID is accepted by Search and Foundry |
| `ENABLE_ENTITY_GRAPH` | `true` | `false` skips the entity-graph source and uses documents only |
| `CONTENT_EXTRACTION_MODE` | `minimal` | `standard` adds Content Understanding for PDFs and scans (extra cost) |
| `STORAGE_EXCEPTION_TAG` | (empty) | A `name=value` tag for the storage account, only for tenants whose policy forces storage accounts private; see [Tenant policies](docs/deployment.md#tenant-policies) |

## Security and cost notes

- **The web app has no sign-in.** Anyone with the URL can ask questions and spend model tokens, and can see the entity graph and the passages behind it (the Graph tab reads them with a read-only role). That is acceptable for a short demo with synthetic data; for anything longer, turn on Container Apps authentication with Microsoft Entra ID or restrict the ingress. Scale-out is capped at two replicas.
- **Everything else is keyless.** Services call each other with managed identities, and every role assignment is listed in one file ([infra/modules/rbac.bicep](infra/modules/rbac.bicep)); the web app's identity can invoke the agent and read the search indexes, nothing more. The only secret is the Application Insights connection string, which is stored as a Container Apps secret.
- **The storage account is reachable over the internet, protected by identity.** Foundry IQ and the bootstrap job need to reach it. Shared keys and anonymous blob access are off. If your tenant forces storage accounts private, the job cannot upload; see [Tenant policies](docs/deployment.md#tenant-policies).
- **Small fixed costs, the rest pay per use.** The web app keeps one small replica running (0.5 vCPU, 1 GiB), and the container registry (Basic tier) and Log Analytics ingestion cost a little too. Models, Foundry IQ retrieval and ingestion are pay per use. Use the [Azure pricing calculator](https://azure.microsoft.com/pricing/calculator/) for an estimate, and run `azd down --purge` when you are done.
- **Preview features.** The entity graph and the MCP project connection are in preview and can change. If the service rejects the graph source, the job continues with documents only and says so in its log.

## Development

```powershell
cd demo
pip install -r requirements-dev.txt
ruff check . ; ruff format --check .
pytest
az bicep build --file infra/main.bicep --stdout > $null
```

The tests cover the service request shapes, the evidence parsing, the web API and the consistency of the synthetic documents (for example, they recompute the temperature durations from the logger readings), so edits to the documents cannot silently contradict each other. [docs/testing.md](docs/testing.md) lists the other ways to check the demo, from the offline app to the live graph.
