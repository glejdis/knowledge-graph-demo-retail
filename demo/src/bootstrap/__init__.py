"""Bootstrap job: creates everything that ARM cannot deploy. One folder for each thing it builds:

    foundry_iq/   the knowledge in Foundry IQ: documents, knowledge sources and knowledge base
    agent/        the agent in Foundry Agent Service, wired to the knowledge base

`__main__.py` runs the steps in order: `python -m bootstrap`.
"""
