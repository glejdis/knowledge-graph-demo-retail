# Fork notes

This repository is a fork of [microsoft/ignite26-LAB673](https://github.com/microsoft/ignite26-LAB673) (MIT license), the Microsoft Ignite 2026 lab "Foundry IQ: Hands-on with knowledge graphs and agentic retrieval". It was forked at commit `7c5b48f` ("Merge pull request #44 from microsoft/fix/remove-deprecated-decision-model", 2026-11-25).

## Where the line is

| Path | Origin |
|---|---|
| `demo/` | **New.** Everything we built |
| `.github/README.md` | **New.** Landing page for the repository |
| Everything else (`README.md`, `infra/`, `src/`, `data/`, `scripts/`, `tests/`, `instructions/`, `azure.yaml`, `AGENTS.md`, `deploy_yourself.md`, `LAB673.pptx`, licenses, ...) | **Forked, unchanged** |

Nothing in `demo/` reads a file outside `demo/` at run time, so the demo works the same if you copy the folder into a repository of its own. To check that the forked files are untouched:

```powershell
git diff --stat 7c5b48f HEAD -- . ':(exclude)demo' ':(exclude).github'
```

The command prints nothing when only the new paths changed.

## What the demo takes from the lab

The lab is where the ideas and several resource shapes come from. The demo does not import its code.

| From the lab | Where it shows up in the demo |
|---|---|
| The Foundry account, project, model deployment and `RemoteTool` connection resources in `infra/main.bicep` | [`infra/modules/foundry.bicep`](../infra/modules/foundry.bicep) |
| The Foundry IQ (Azure AI Search) resource and its preview properties | [`infra/modules/search.bicep`](../infra/modules/search.bicep) |
| The role assignments between Search, Foundry and Storage | [`infra/modules/rbac.bicep`](../infra/modules/rbac.bicep) |
| The knowledge source, knowledge base and MCP-agent sequence in the notebooks | [`src`](../src/README.md): the same steps, written as one repeatable job (the knowledge in [`foundry_iq/`](../src/foundry_iq), the agent in [`agent/`](../src/agent), run in order by [`bootstrap/`](../src/bootstrap)) |
| An ontology that drives the entity graph | [`data/ontology/incident-ontology.jsonld`](../data/ontology/incident-ontology.jsonld) |
| The graph explorer (`src/explorer`): Cytoscape with a layered layout | The **Graph tab** of the chat app ([`graph.js`](../src/web/app/static/graph.js), [`graph.py`](../src/web/app/graph.py), [`graph_source.py`](../src/web/app/graph_source.py)): a new, smaller viewer that reads the demo's own graph live. The lab's explorer is written for the Cocoarynth indexes and authenticates with an admin key, which this deployment turns off; only the choice of libraries (Cytoscape with a layered layout) is the same |
| Model choices and the Search region (`gpt-6-luna`, `text-embedding-3-large`, `westcentralus`) | Defaults in [`infra/main.parameters.json`](../infra/main.parameters.json) |

## What is different on purpose

| Topic | Lab | Demo |
|---|---|---|
| Audience | Workshop attendees on a prepared VM | One person deploying to their own subscription with `azd up` |
| Scenario | Cocoarynth chocolate, fictional | A retailer's frozen-goods incident, fictional |
| Infrastructure | One Bicep file with lifecycle scripts for Skillable | Bicep modules plus [Azure Verified Modules](https://azure.github.io/Azure-Verified-Modules/) where they cover the resource; raw resources only for preview features |
| Authentication | Lab defaults | Keyless: managed identities and Microsoft Entra ID; every role in one file |
| Setup of the data plane | Notebooks | A Python job that `azd` runs after provisioning, safe to repeat |
| App | Notebooks and a graph explorer | A chat app with a cited answer, an evidence tab and a live graph tab |

**Why Bicep and not Terraform.** The lab and `azd` are Bicep-first, the Verified Modules used here are Bicep modules, and Bicep types follow new ARM API versions directly, which suits the preview resources in this demo. One language and one tool (`azd`) keep the deployment short. If you prefer Terraform, the module boundaries in [`infra/`](../infra/README.md) map one to one.

## Taking lab updates

```powershell
git fetch upstream
git merge upstream/main
```

The merge has nothing to conflict with because the demo only adds files under `demo/` and `.github/`. If the lab ever adds its own `.github/README.md` or a workflow with the same name, keep ours.

## Keeping the line clear

- Put new work under `demo/`. Change forked files only in a separate branch and pull request, so the difference stays easy to review.
- Do not make `demo/` depend on the lab's files. If something is useful, copy it into `demo/` and record where it came from in this file.
- Keep the demo's data fictional and neutral: no real customer names, people or data.
