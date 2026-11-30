"""Builds the knowledge in Foundry IQ (Azure AI Search): everything the agent reads from.

It uses the Azure AI Search SDK (`azure-search-documents`, preview) and the Azure Storage Blob SDK
(`azure-storage-blob`).

    documents.py                  step 1     upload the documents to Blob Storage
    knowledge.py                  steps 2-4  the knowledge sources (documents, entity graph) and the knowledge base
    verify.py                     step 5     smoke test: ask the knowledge base one question
    clients.py                    the SDK clients that the files above use, on the preview API of Foundry IQ
    graph_query.py                `python -m bootstrap gql`: run a GQL query against the entity graph
    retrieval_instructions.md     what the knowledge base's planner is told

The agent that reads this knowledge is built in ../agent, with the Foundry SDK (`azure-ai-projects`).
"""
