"""Builds the agent in Foundry Agent Service: a prompt agent whose only tool is the knowledge base.

It uses the Foundry SDK (`azure-ai-projects`). A prompt agent is defined in Foundry and runs in the service, so there
is no agent code to host and no agent framework is needed.

    agent.py            step 6  the agent (model, instructions, knowledge base as an MCP tool) and its new version
    instructions.md     what the agent is told
    evaluate.py         `python -m bootstrap evaluate`: ask the deployed agent the evaluation questions

The knowledge that the agent reads is built in ../foundry_iq.
"""
