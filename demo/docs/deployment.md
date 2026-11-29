# Deployment guide

How the demo is deployed, what you can change, and what to do when a step fails. For the short version, see the [quick start](../README.md#quick-start).

## Prerequisites

| Need | Why |
|---|---|
| An Azure subscription where you can create resources **and role assignments** (Owner, or Contributor plus User Access Administrator) | [`rbac.bicep`](../infra/modules/rbac.bicep) assigns roles to the services, the web app and you |
| [Azure Developer CLI](https://learn.microsoft.com/azure/developer/azure-developer-cli/install-azd) | Runs the deployment. Developed with 1.38 |
| Python 3.12 or newer | Runs the bootstrap job (`hooks/run_bootstrap.py` creates `demo/.venv` itself) |
| Quota for the models in your region | See below |

Docker is not needed. The web image is built remotely in Azure Container Registry (`remoteBuild: true` in [`azure.yaml`](../azure.yaml)).

## Regions and quota

The defaults need **200K tokens per minute** of `gpt-6-luna` (Global Standard) and **30K** of `text-embedding-3-large`. Check what you have in the Foundry portal (Quota page) or with the Azure CLI `quota` extension:

```powershell
az quota list --scope /subscriptions/<subscription-id>/providers/Microsoft.CognitiveServices/locations/westus3
```

If you have less, lower `CHAT_MODEL_CAPACITY` and `EMBEDDING_MODEL_CAPACITY`. The demo is small; the defaults are generous.

The infrastructure uses two regions:

| Setting | Default | Used for |
|---|---|---|
| `AZURE_LOCATION` | you choose (tested: `westus3`) | Foundry, Storage, Container Apps, monitoring, the resource group |
| `AZURE_SEARCH_LOCATION` | `westcentralus` | Foundry IQ. The preview features (entity graph, agentic retrieval) were validated there, as in the lab |

**EU data residency.** Try Sweden Central for everything:

```powershell
azd env set AZURE_LOCATION swedencentral
azd env set AZURE_SEARCH_LOCATION swedencentral
```

Germany West Central and North Europe could not create new Search services for this feature set when this was written, so they are not suggested. Check that both models and the preview features are offered in the region before you commit to it.

## What `azd up` does

1. **`azd provision`** deploys [`infra/main.bicep`](../infra/main.bicep) at subscription scope. Modules run in this order: monitoring, storage, search, foundry, web, rbac. The Container Apps resource is created with a placeholder image.
2. **`postprovision` hook** runs [`hooks/run_bootstrap.py`](../hooks/run_bootstrap.py), which creates `demo/.venv` and starts `python -m bootstrap`. The six steps are logged as `[1/6]` to `[6/6]`:
   1. upload the documents to Blob Storage (and remove blobs that no longer exist locally);
   2. create the knowledge sources: **incident-docs** (documents) and **incident-graph** (entity graph, using [`data/ontology/incident-ontology.jsonld`](../data/ontology/incident-ontology.jsonld));
   3. wait for the first ingestion of each source;
   4. create the knowledge base **incident-kb** over the sources that exist;
   5. run a retrieval smoke test;
   6. create a new version of the agent **incident-investigator** and write `src/web/.env` for local runs.
3. **`azd deploy`** builds the web image in Container Registry and updates the container app. On later runs azd sets `SERVICE_WEB_RESOURCE_EXISTS=true`, so provisioning keeps the deployed image.

Every step of the job can be repeated. The knowledge base is deleted and recreated when its set of knowledge sources changes, because a knowledge base cannot gain an entity graph later.

## Options

| Name | Default | Effect |
|---|---|---|
| `CHAT_MODEL_NAME`, `CHAT_MODEL_VERSION` | `gpt-6-luna`, `2026-09-22` | Model for the agent, query planning and graph extraction |
| `CHAT_MODEL_CAPACITY`, `EMBEDDING_MODEL_CAPACITY` | `200`, `30` | Thousands of tokens per minute |
| `AZURE_SEARCH_SKU` | `serverless` | Use `basic` if serverless is not offered in the region |
| `KNOWLEDGE_RETRIEVAL_PLAN` | `standard` | Foundry IQ retrieval plan (`free` or `standard`) |
| `DISABLE_LOCAL_AUTH` | `true` | Keyless. Set `false` only if a preview feature needs API keys |
| `WEB_MIN_REPLICAS` | `0` | `0` scales the web app to zero when idle (first request is slower) |
| `ENABLE_ENTITY_GRAPH` | `true` | `false` skips the entity-graph source |
| `CONTENT_EXTRACTION_MODE` | `minimal` | `standard` uses Content Understanding for layout-aware extraction (PDFs, scans). It adds cost, and is not needed for Markdown |

Set a value with `azd env set NAME value`, then run `azd provision` (infrastructure values) or `azd hooks run postprovision` (`ENABLE_ENTITY_GRAPH`, `CONTENT_EXTRACTION_MODE`).

## Changing documents, the ontology or the agent

Run `python hooks/run_bootstrap.py` (or `azd hooks run postprovision`) after you edit:

- `data/documents/**`: the job uploads the changes. The knowledge source's generated indexer ingests them when it next runs; to refresh immediately, run the indexer from the Azure portal (Search service, Indexers). The job's wait step only covers the first ingestion.
- `data/ontology/incident-ontology.jsonld`: the job sends the new ontology to the graph source. Whether the service re-extracts an existing graph after an ontology change is up to the preview; if the graph does not change, delete the `incident-graph` knowledge source and the `incident-kb` knowledge base in the Azure portal and run the job again.
- `src/bootstrap/prompts/*.md`: the agent gets a new version with the new instructions; the retrieval instructions go into the knowledge base.

`python hooks/run_bootstrap.py --skip-upload`, `--no-graph` and `--skip-verify` skip the matching steps.

## Troubleshooting

| Symptom | Likely cause | What to do |
|---|---|---|
| Model deployment fails with a quota or capacity error | Not enough quota for the model in the region | Lower `CHAT_MODEL_CAPACITY`, request quota, or choose another `AZURE_LOCATION` |
| Search creation fails with a region or SKU error | Serverless or the preview features are not offered in `AZURE_SEARCH_LOCATION` | Set `AZURE_SEARCH_LOCATION`, or `AZURE_SEARCH_SKU=basic` |
| Bootstrap logs `not authorized yet ... retrying` | New role assignments take a few minutes to take effect | Wait; the job retries for up to 10 minutes |
| Bootstrap logs `entity graph skipped, continuing with documents only` | The service rejected the graph knowledge source (preview) | Read the message that follows. The demo still works without the graph, but the scope question gets weaker answers. Fix the cause and run the job again, or set `ENABLE_ENTITY_GRAPH=false` |
| Bootstrap stops with `failed to ingest N documents` | A document could not be processed | The log lists the first errors. Fix or remove the file and run the job again |
| Bootstrap stops creating the agent with 401 or 403 | Your identity does not yet have *Foundry User* on the Foundry account | Wait a few minutes and run `azd hooks run postprovision` |
| The web app says `not allowed to call the agent yet` | The app's role assignment is still propagating | Wait a few minutes and retry |
| The web app says `The agent could not answer (...)` | The agent call failed | Check the app log: `az containerapp logs show --name <app> --resource-group rg-<env> --follow` (the app name is the first part of the `WEB_URL` host name) |
| Answers ignore a document you changed | The indexer has not run since the change | Run the indexer from the portal, then ask again |
| `azd` complains about the project or the template | It was started from the repository root | Run azd from `demo/`; the root `azure.yaml` belongs to the lab |

## Clean up

```powershell
azd down --purge
```

This deletes the resource group and purges the soft-deleted Foundry account. Delete the local environment folder `demo/.azure` if you want to start over.
