# Knowledge-graph demo for retail

An agent that investigates a frozen-goods incident across complaints, tour sheets, goods receipts, temperature logger reports, batch records and procedures, and answers with citations. It is built on **Foundry IQ** (knowledge bases and entity graphs in Azure AI Search) and a **Microsoft Foundry** agent, and deployed with **Bicep** and the Azure Developer CLI. All data is synthetic.

<p align="center">
  <img src="../demo/docs/architecture.png" alt="Architecture of the demo" width="100%"/>
</p>

## What is forked and what is new

This repository is a fork of [microsoft/ignite26-LAB673](https://github.com/microsoft/ignite26-LAB673), the Microsoft Ignite 2026 lab on Foundry IQ. **Everything we built lives in one folder, [`demo/`](../demo).** Everything outside `demo/` is the lab, unchanged.

| | Forked from the lab (unchanged) | Built on top (new) |
|---|---|---|
| **Where** | Repository root: `README.md`, `infra/`, `src/`, `data/`, `scripts/`, `tests/`, `instructions/`, `azure.yaml`, `deploy_yourself.md`, `LAB673.pptx` | [`demo/`](../demo) and this page |
| **Scenario** | Cocoarynth, a fictional chocolate maker | A regional grocery retailer investigating a frozen-ice-cream complaint |
| **Data** | Chocolate documents and a pre-built graph | 16 synthetic Markdown documents, an ontology and six evaluation questions |
| **Infrastructure** | Lab environment for workshop attendees | Bicep for the demo: Foundry, Foundry IQ, Storage, Container Apps, role assignments |
| **Setup** | Notebooks and lifecycle scripts | A Python job that builds the knowledge in Foundry IQ ([`foundry_iq/`](../demo/src/bootstrap/foundry_iq)) and the agent ([`agent/`](../demo/src/bootstrap/agent)) |
| **App** | Notebooks and a graph explorer | A chat app with cited answers, an evidence tab and a live graph tab that lights up what an answer is built on |

The lab is the starting point for the ideas (knowledge bases, ontology-driven entity graphs, agents that call a knowledge base over MCP) and for the shape of a few Bicep resources. See [`demo/docs/fork-notes.md`](../demo/docs/fork-notes.md) for what was reused and how to pull in lab updates.

## Try it

```powershell
cd demo
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt

pytest                                 # unit tests, no Azure needed
cd src\web
$env:APP_MODE = "offline"              # macOS/Linux: export APP_MODE=offline
uvicorn app.main:app                   # open http://127.0.0.1:8000
```

To deploy it to your own Azure subscription, follow the [quick start in `demo/README.md`](../demo/README.md#quick-start).

## Status

Deployed and tested once against a live subscription: the Bicep, the bootstrap job and the chat app run end to end, and the agent answers the six evaluation questions with citations and entity-graph results. Not tested: another region, and a clean one-command `azd up`. The entity graph and the MCP project connection are preview features. Details are in [`demo/README.md`](../demo/README.md#quick-start).

## License

Same as the lab: [MIT](../LICENSE). The documents in `demo/data` are fictional; the companies, people, stores and product are invented.
