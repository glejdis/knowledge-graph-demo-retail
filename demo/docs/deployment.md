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
| `ENABLE_ENTITY_GRAPH` | `true` | `false` skips the entity-graph source |
| `CONTENT_EXTRACTION_MODE` | `minimal` | `standard` uses Content Understanding for layout-aware extraction (PDFs, scans). It adds cost, and is not needed for Markdown |
| `STORAGE_EXCEPTION_TAG` | (empty) | A `name=value` tag for the storage account, for tenants that force storage accounts private. See [Tenant policies](#tenant-policies) before you use it |

Set a value with `azd env set NAME value`, then run `azd provision` (infrastructure values) or `azd hooks run postprovision` (`ENABLE_ENTITY_GRAPH`, `CONTENT_EXTRACTION_MODE`).

## Changing documents, the ontology or the agent

Run `python hooks/run_bootstrap.py` (or `azd hooks run postprovision`) after you edit:

- `data/documents/**`: the job uploads the changes. Foundry IQ checks the container for changes once a day by default, so to ingest them now run the knowledge source's indexer from the Azure portal (Search service, Indexers). The job's wait step only covers the first ingestion.
- `data/ontology/incident-ontology.jsonld`: **the ontology of an existing graph cannot be changed** (that would need a reprocessing cache configured when the source is created, which this demo does not use). To apply a new ontology, run `python hooks/run_bootstrap.py reset` and then the job again. Reset deletes the knowledge base, the two knowledge sources and everything they generated (indexes, indexers, graph); the documents stay in Blob Storage, and the rebuild takes a couple of minutes. While it runs the agent has no knowledge base, so the app cannot answer. The class descriptions are instructions to the extraction: Store and Product name their entities by one identifier each, because naming both the ID and the name made two nodes for one store. To try a new wording without touching the live graph, create a second graph source with it, compare the graphs, and delete that source again.
- `src/bootstrap/agent/instructions.md` and `src/bootstrap/foundry_iq/retrieval_instructions.md`: the agent gets a new version with the new instructions; the retrieval instructions go into the knowledge base.

`python hooks/run_bootstrap.py --skip-upload`, `--no-graph` and `--skip-verify` skip the matching steps.

## Tenant policies

Some organizations enforce policies that rewrite resources while they are created. A common one has a *Modify* effect and sets `publicNetworkAccess` to `Disabled` on **every storage account**, whatever the template says. This demo needs the storage account to be reachable, because the bootstrap job uploads the documents from your machine and Foundry IQ reads them while indexing. With such a policy active, the job waits for ten minutes and then stops with `still not authorized ... network rules`.

**How to recognize it.**

```powershell
az storage account show --name <storage-account> --resource-group rg-<env> --query publicNetworkAccess
# "Disabled" although infra/modules/storage.bicep asks for "Enabled"
az monitor activity-log list --resource-group rg-<env> --offset 3h --query "[?contains(operationName.value, 'policies/modify')].operationName.value"
```

The activity log entries come from the policy. Their details name the assignment and the definition, and the definition shows whether it offers an exception.

**What you can do.**

| Option | Notes |
|---|---|
| **Use a subscription that the policy does not cover** | Nothing in the demo changes. This is the cleanest choice if you have one |
| **Tag the storage account with the exception the policy offers** | Some policies skip resources that carry an exception tag. Read the policy definition for the tag name and value, then run `azd env set STORAGE_EXCEPTION_TAG <name>=<value>` and `azd provision`. The tag goes on this one account only. It is a deliberate opt-out of a security control, so use it only where your organization allows that for a short-lived demo with synthetic data |
| **Keep storage private** | Needs private networking: a private endpoint (or a network security perimeter) for storage, a way for Foundry IQ to reach it, and a way to upload the documents from inside the network. This demo does not provide it |

The storage account stays protected by identity when it is public: shared keys are off, anonymous blob access is off, and only the Foundry IQ identity (read) and the person who ran `azd` (write) have roles on it. Remove the tag (`azd env set STORAGE_EXCEPTION_TAG ""`) and run `azd provision` again, or run `azd down --purge`, when you are done.

## Troubleshooting

| Symptom | Likely cause | What to do |
|---|---|---|
| Model deployment fails with a quota or capacity error | Not enough quota for the model in the region | Lower `CHAT_MODEL_CAPACITY`, request quota, or choose another `AZURE_LOCATION` |
| Search creation fails with a region or SKU error | Serverless or the preview features are not offered in `AZURE_SEARCH_LOCATION` | Set `AZURE_SEARCH_LOCATION`, or `AZURE_SEARCH_SKU=basic` |
| Bootstrap logs `not authorized yet (new role assignments can take a few minutes); retrying` | New role assignments take a few minutes to take effect | Wait; the job retries for up to 10 minutes |
| Bootstrap stops with `still not authorized after 600 seconds ... network rules` | Roles are missing, or the resource is not reachable from your machine, for example because a [tenant policy](#tenant-policies) disabled public network access on the storage account | Check `publicNetworkAccess` as shown above. Once fixed, run `azd hooks run postprovision`; the infrastructure is already in place |
| Bootstrap logs `entity graph skipped, continuing with documents only` | The service rejected the graph knowledge source (preview) | Read the message that follows. The demo still works without the graph, but the scope question gets weaker answers. Fix the cause and run the job again, or set `ENABLE_ENTITY_GRAPH=false` |
| Bootstrap stops with `failed to ingest N documents` | A document could not be processed | The log lists the first errors. Fix or remove the file and run the job again |
| Bootstrap stops creating the agent with 401 or 403 | Your identity does not yet have *Foundry User* on the Foundry account | Wait a few minutes and run `azd hooks run postprovision` |
| The web app says `not allowed to call the agent yet` | The app's role assignment is still propagating | Wait a few minutes and retry |
| The Graph tab says `not allowed to read the graph yet` | The app's *Search Index Data Reader* assignment is still propagating (new after an upgrade from an earlier version) | Wait a few minutes and press Refresh |
| The Graph tab says `The graph is not there yet` | The graph knowledge source is missing or still ingesting | Run `python hooks/run_bootstrap.py`, wait for it to finish, and press Refresh |
| The web app shows old behavior for a minute after `azd deploy` | The previous revision keeps serving until the new one is ready | Wait a minute and ask again |
| The web app says `The agent could not answer (...)` | The agent call failed | Check the app log: `az containerapp logs show --name <app> --resource-group rg-<env> --follow` (the app name is the first part of the `WEB_URL` host name) |
| Answers ignore a document you changed | The indexer has not run since the change | Run the indexer from the portal, then ask again |
| `azd` complains about the project or the template | It was started from the repository root | Run azd from `demo/`; the root `azure.yaml` belongs to the lab |

## Clean up

```powershell
azd down --purge
```

This deletes the resource group and purges the soft-deleted Foundry account. Delete the local environment folder `demo/.azure` if you want to start over.
