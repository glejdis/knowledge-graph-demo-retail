# Infrastructure

Bicep for the demo, deployed by `azd provision` (or `azd up`). The entry point is [`main.bicep`](main.bicep) at subscription scope; it creates the resource group and calls one module per concern.

```
main.bicep
└─ modules/
   ├─ monitoring.bicep   Log Analytics workspace + Application Insights
   ├─ storage.bicep      Storage account and the "knowledge" blob container
   ├─ search.bicep       Foundry IQ (Azure AI Search) with agentic retrieval
   ├─ foundry.bicep      Foundry account, project, two model deployments, knowledge-base connection
   ├─ web.bicep          Container Apps environment, registry, web app and its identity
   └─ rbac.bicep         every role assignment, in one place
```

Modules run in the order above; each one receives only what it needs, and `main.bicep` returns the values that the bootstrap job and the web app read as azd environment values (`AZURE_SEARCH_ENDPOINT`, `FOUNDRY_PROJECT_ENDPOINT`, `AGENT_NAME`, `WEB_URL`, ...).

## Modules

| Module | Resources | Built from |
|---|---|---|
| `monitoring` | Log Analytics, Application Insights | AVM `ptn/azd/monitoring` 0.2.1 |
| `storage` | Storage account (no shared keys, no public blob access, soft delete on, versioning off), container `knowledge`, optional exception tag (`STORAGE_EXCEPTION_TAG`, empty by default) | AVM `res/storage/storage-account` 0.33.3 |
| `search` | Search service with system-assigned identity, semantic ranker, knowledge retrieval plan | Raw resource (preview properties) |
| `foundry` | `AIServices` account, project, `gpt-6-luna` and `text-embedding-3-large` deployments, `RemoteTool` connection to the knowledge base MCP endpoint | Raw resources (preview surface) |
| `web` | User-assigned identity, Container Apps environment, Container Registry (Basic), container app on port 8000 (0.5 vCPU, 1 GiB, 1 to 2 replicas) that knows the project endpoint, the agent name and the search endpoint | AVM `res/managed-identity/user-assigned-identity` 0.6.0, `ptn/azd/container-apps-stack` 0.4.0, `ptn/azd/container-app-upsert` 0.4.0 |
| `rbac` | Role assignments (table below) | Raw resources |

API versions: Search `2026-09-01-preview`, Foundry account, project and deployments `2025-04-01-preview`, project connection `2025-10-01-preview`. The Search data-plane calls in the bootstrap job, which uses the Azure AI Search SDK, are pinned to `2026-11-01-preview`; the connection that the agent uses to reach the knowledge base targets the same version.

Blob soft delete must stay on and versioning off: an entity-graph knowledge source requires it.

## Role assignments

All service-to-service access uses managed identities and Microsoft Entra ID; no keys are stored (`disableLocalAuth` defaults to `true` on Search and Foundry, and Storage has shared keys disabled).

| Principal | Role | Scope | Why |
|---|---|---|---|
| Foundry IQ (Search) identity | Storage Blob Data Reader | Storage account | Reads the source documents while indexing |
| Foundry IQ (Search) identity | Cognitive Services OpenAI User | Foundry account | Embeddings, query planning, graph extraction |
| Foundry IQ (Search) identity | Cognitive Services User | Foundry account | Content Understanding and model access |
| Foundry project identity | Search Index Data Reader | Search service | The agent's MCP connection queries the knowledge base |
| Web app identity | Foundry User | Foundry account | Invokes the agent |
| Web app identity | Search Index Data Reader | Search service | The Graph tab reads the entity graph. Read-only: the app is public, so its identity can change nothing |
| Person who runs azd | Storage Blob Data Contributor | Storage account | The bootstrap job uploads the documents |
| Person who runs azd | Search Service Contributor, Search Index Data Contributor, Search Index Data Reader | Search service | The bootstrap job creates knowledge sources and the knowledge base |
| Person who runs azd | Foundry User, Foundry Project Manager | Foundry account | The bootstrap job creates the agent; local runs of the app |

The web app also gets `AcrPull` on the registry; the Verified Module for the container app assigns it. The two Foundry roles were called *Azure AI User* and *Azure AI Project Manager* until recently, so you may still see those names in older documentation and in the lab; the role definition IDs are the same.

## Preview notes

- The project connection uses `authType: ProjectManagedIdentity`, which the service documents but the published Bicep type definitions do not know yet. `foundry.bicep` suppresses the single `BCP036` warning with a comment explaining why.
- Search and Foundry resources are raw `Microsoft.*` resources because the Verified Modules do not expose the preview properties yet. Move to the modules when they do.
- Data-plane objects (knowledge sources, knowledge base, agent) are not in Bicep because ARM cannot express them. The bootstrap job ([`../src/bootstrap`](../src/README.md)) creates them with the SDKs: the knowledge in [`../src/foundry_iq`](../src/foundry_iq) (Azure AI Search SDK), the agent in [`../src/agent`](../src/agent) (Foundry SDK).

## Check your changes

```powershell
az bicep build --file main.bicep --stdout > $null    # compile
az bicep lint --file main.bicep                      # lint
azd provision --preview                              # what-if against your subscription (needs an azd environment)
```
