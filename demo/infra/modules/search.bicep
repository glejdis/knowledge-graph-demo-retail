// Foundry IQ (Azure AI Search): knowledge sources, knowledge base and agentic retrieval.
// Resource shape adapted from infra/main.bicep of the forked lab (microsoft/ignite26-LAB673).
// A raw resource is used because the AVM search module does not expose the preview properties below.
targetScope = 'resourceGroup'

@description('Base name; the service name is derived from it.')
param name string

@description('Search is deployed where the preview features are available, which can differ from the app region.')
param location string
param tags object = {}

@description('serverless is pay-per-use. Use a dedicated SKU such as basic when serverless is not offered in the region.')
@allowed([
  'serverless'
  'basic'
  'standard'
  'standard2'
  'standard3'
])
param skuName string = 'serverless'

@description('Knowledge Retrieval plan. microsoft-retriever-1 needs standard; it is billed per use.')
@allowed([
  'free'
  'standard'
])
param knowledgeRetrievalPlan string = 'standard'

@description('Turn off API keys so that only Microsoft Entra ID is accepted.')
param disableLocalAuth bool = true

resource search 'Microsoft.Search/searchServices@2026-09-01-preview' = {
  name: 'srch-${name}'
  location: location
  tags: tags
  sku: {
    name: skuName
  }
  // The system-assigned identity reads blobs and calls the Foundry models during indexing and retrieval.
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    publicNetworkAccess: 'enabled'
    disableLocalAuth: disableLocalAuth
    authOptions: disableLocalAuth ? null : {
      aadOrApiKey: {
        aadAuthFailureMode: 'http401WithBearerChallenge'
      }
    }
    semanticSearch: 'standard'
    knowledgeRetrieval: knowledgeRetrievalPlan
  }
}

output id string = search.id
output name string = search.name
output endpoint string = 'https://${search.name}.search.windows.net'
output principalId string = search.identity.principalId
