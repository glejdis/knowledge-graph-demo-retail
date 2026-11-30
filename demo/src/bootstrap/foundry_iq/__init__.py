"""Builds the knowledge in Foundry IQ (Azure AI Search): everything the agent reads from.

    documents.py                  step 1     upload the documents to Blob Storage
    knowledge.py                  steps 2-4  the knowledge sources (documents, entity graph) and the knowledge base
    verify.py                     step 5     smoke test: ask the knowledge base one question
    search_api.py                 the REST client that the files above use
    graph_query.py                `python -m bootstrap gql`: run a GQL query against the entity graph
    retrieval_instructions.md     what the knowledge base's planner is told

The agent that reads this knowledge is built in ../agent.
"""
