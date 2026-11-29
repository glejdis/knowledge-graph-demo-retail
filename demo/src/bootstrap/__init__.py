"""Bootstrap job: creates everything that ARM cannot deploy.

It uploads the synthetic documents, creates the Foundry IQ knowledge sources and knowledge base, and creates the
Foundry agent that is wired to the knowledge base. Run it with `python -m bootstrap` (see `__main__.py`).
"""
