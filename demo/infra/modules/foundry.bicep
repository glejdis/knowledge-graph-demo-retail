// Microsoft Foundry: account, project, model deployments and the project connection that lets the agent
// call the knowledge base over MCP.
// Resource shapes adapted from infra/main.bicep of the forked lab (microsoft/ignite26-LAB673). Raw resources are
// used because project management and the RemoteTool connection are preview API surface.
targetScope = 'resourceGroup'

@description('Base name; account and project names are derived from it.')
param name string
param location string = resourceGroup().location
param tags object = {}

@description('Chat/reasoning model used by the agent, the knowledge base and graph extraction.')
param chatModelName string = 'gpt-6-luna'
param chatModelVersion string = '2026-09-22'

@description('Capacity of the chat deployment in thousands of tokens per minute (GlobalStandard).')
param chatModelCapacity int = 200

@description('Embedding model used to vectorize chunks and queries.')
param embeddingModelName string = 'text-embedding-3-large'
param embeddingModelVersion string = '1'

@description('Capacity of the embedding deployment in thousands of tokens per minute (GlobalStandard).')
param embeddingModelCapacity int = 30

@description('Turn off API keys so that only Microsoft Entra ID is accepted.')
param disableLocalAuth bool = true

@description('Endpoint of the Foundry IQ (Azure AI Search) service that hosts the knowledge base.')
param searchEndpoint string

@description('Name of the knowledge base; it is created later by the bootstrap job.')
param knowledgeBaseName string

@description('Name of the project connection that points at the knowledge base MCP endpoint.')
param knowledgeBaseConnectionName string = 'kb-mcp'

var accountName = 'aif-${name}'
var foundryEndpoint = 'https://${accountName}.services.ai.azure.com'

resource account 'Microsoft.CognitiveServices/accounts@2025-04-01-preview' = {
  name: accountName
  location: location
  tags: tags
  kind: 'AIServices'
  sku: {
    name: 'S0'
  }
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    allowProjectManagement: true
    customSubDomainName: accountName
    publicNetworkAccess: 'Enabled'
    disableLocalAuth: disableLocalAuth
    networkAcls: {
      defaultAction: 'Allow'
      virtualNetworkRules: []
      ipRules: []
    }
  }
}

resource chatDeployment 'Microsoft.CognitiveServices/accounts/deployments@2025-04-01-preview' = {
  parent: account
  name: chatModelName
  sku: {
    name: 'GlobalStandard'
    capacity: chatModelCapacity
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: chatModelName
      version: chatModelVersion
    }
  }
}

// Deployments on one account are created one after another to avoid conflicting updates.
resource embeddingDeployment 'Microsoft.CognitiveServices/accounts/deployments@2025-04-01-preview' = {
  parent: account
  name: embeddingModelName
  sku: {
    name: 'GlobalStandard'
    capacity: embeddingModelCapacity
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: embeddingModelName
      version: embeddingModelVersion
    }
  }
  dependsOn: [
    chatDeployment
  ]
}

resource project 'Microsoft.CognitiveServices/accounts/projects@2025-04-01-preview' = {
  parent: account
  name: 'proj-${name}'
  location: location
  tags: tags
  identity: {
    type: 'SystemAssigned'
  }
  properties: {}
  dependsOn: [
    embeddingDeployment
  ]
}

// The agent reaches the knowledge base through this connection. It authenticates as the project's managed
// identity, which gets the Search Index Data Reader role in rbac.bicep.
resource knowledgeBaseConnection 'Microsoft.CognitiveServices/accounts/projects/connections@2025-10-01-preview' = {
  parent: project
  name: knowledgeBaseConnectionName
  properties: {
    category: 'RemoteTool'
    // ProjectManagedIdentity is documented for this connection but missing from the published Bicep type definitions.
    #disable-next-line BCP036
    authType: 'ProjectManagedIdentity'
    target: '${searchEndpoint}/knowledgebases/${knowledgeBaseName}/mcp?api-version=2026-11-01-preview'
    isSharedToAll: true
    audience: 'https://search.azure.com/'
    metadata: {
      ApiType: 'Azure'
    }
  }
}

output accountName string = account.name
@description('Azure OpenAI-style endpoint of the account; the lab passes this as `resourceUri` of the model definitions.')
output endpoint string = account.properties.endpoint
@description('Foundry resource endpoint; only used when the knowledge source runs Content Understanding (standard extraction).')
output foundryEndpoint string = foundryEndpoint
output projectName string = project.name
output projectEndpoint string = '${foundryEndpoint}/api/projects/${project.name}'
output projectPrincipalId string = project.identity.principalId
output chatDeploymentName string = chatDeployment.name
output embeddingDeploymentName string = embeddingDeployment.name
output knowledgeBaseConnectionName string = knowledgeBaseConnection.name
