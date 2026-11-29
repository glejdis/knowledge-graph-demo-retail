// Store Product Incident Assistant: infrastructure entry point (azd, subscription scope).
//
//   monitoring -> storage -> search -> foundry -> web -> rbac
//
// Everything is keyless: services talk to each other with managed identities, and `rbac.bicep` lists every
// role assignment. Data-plane objects (knowledge sources, knowledge base, agent) are created afterwards by the
// bootstrap job in src/bootstrap, because ARM cannot express them.
targetScope = 'subscription'

@minLength(1)
@maxLength(32)
@description('Name of the azd environment. It is used to derive all resource names.')
param environmentName string

@description('Primary location: Foundry, Storage, Container Apps and monitoring.')
param location string

@description('Location of Foundry IQ (Azure AI Search). The preview features were validated in westcentralus.')
param searchLocation string = 'westcentralus'

@description('Object ID of the person running azd. azd fills this in automatically.')
param principalId string = ''

@allowed([
  'User'
  'ServicePrincipal'
  'Group'
])
param principalType string = 'User'

// --- Models -------------------------------------------------------------------------------------------------
param chatModelName string = 'gpt-6-luna'
param chatModelVersion string = '2026-09-22'
@description('Thousands of tokens per minute. Lower it to cap cost or to fit your quota.')
param chatModelCapacity int = 200
param embeddingModelName string = 'text-embedding-3-large'
param embeddingModelVersion string = '1'
param embeddingModelCapacity int = 30

// --- Search and security ----------------------------------------------------------------------------------------
@allowed([
  'serverless'
  'basic'
  'standard'
  'standard2'
  'standard3'
])
param searchSkuName string = 'serverless'
@allowed([
  'free'
  'standard'
])
param knowledgeRetrievalPlan string = 'standard'
@description('Turn off API keys on Search and Foundry. Set to false only if a preview feature needs keys.')
param disableLocalAuth bool = true

// --- Tenant policy ----------------------------------------------------------------------------------------
@description('''Optional tag, written name=value, that exempts the storage account from a tenant policy that disables public
network access on storage accounts. Off by default. Set it only if your organization allows the exception for this demo.''')
param storageExceptionTag string = ''

// --- Web app ----------------------------------------------------------------------------------------------
@description('True when the container app already exists. azd sets it through SERVICE_WEB_RESOURCE_EXISTS.')
param webAppExists bool = false

// Names shared with the bootstrap job. They are returned as outputs, so the job never hard-codes them.
var knowledgeBaseName = 'incident-kb'
var knowledgeBaseConnectionName = 'kb-mcp'
var agentName = 'incident-investigator'

var resourceToken = take(uniqueString(subscription().id, environmentName, location), 6)
var baseName = '${take(environmentName, 14)}-${resourceToken}'
var tags = {
  'azd-env-name': environmentName
  project: 'knowledge-graph-demo-retail'
}

resource rg 'Microsoft.Resources/resourceGroups@2024-03-01' = {
  name: 'rg-${environmentName}'
  location: location
  tags: tags
}

module monitoring 'modules/monitoring.bicep' = {
  scope: rg
  name: 'monitoring'
  params: {
    name: baseName
    location: location
    tags: tags
  }
}

module storage 'modules/storage.bicep' = {
  scope: rg
  name: 'storage'
  params: {
    name: baseName
    location: location
    tags: tags
    exceptionTag: storageExceptionTag
  }
}

module search 'modules/search.bicep' = {
  scope: rg
  name: 'search'
  params: {
    name: baseName
    location: searchLocation
    tags: tags
    skuName: searchSkuName
    knowledgeRetrievalPlan: knowledgeRetrievalPlan
    disableLocalAuth: disableLocalAuth
  }
}

module foundry 'modules/foundry.bicep' = {
  scope: rg
  name: 'foundry'
  params: {
    name: baseName
    location: location
    tags: tags
    chatModelName: chatModelName
    chatModelVersion: chatModelVersion
    chatModelCapacity: chatModelCapacity
    embeddingModelName: embeddingModelName
    embeddingModelVersion: embeddingModelVersion
    embeddingModelCapacity: embeddingModelCapacity
    disableLocalAuth: disableLocalAuth
    searchEndpoint: search.outputs.endpoint
    knowledgeBaseName: knowledgeBaseName
    knowledgeBaseConnectionName: knowledgeBaseConnectionName
  }
}

module web 'modules/web.bicep' = {
  scope: rg
  name: 'web'
  params: {
    name: baseName
    location: location
    tags: tags
    logAnalyticsName: monitoring.outputs.logAnalyticsName
    appInsightsConnectionString: monitoring.outputs.appInsightsConnectionString
    foundryProjectEndpoint: foundry.outputs.projectEndpoint
    agentName: agentName
    searchEndpoint: search.outputs.endpoint
    webAppExists: webAppExists
  }
}

module rbac 'modules/rbac.bicep' = {
  scope: rg
  name: 'rbac'
  params: {
    storageAccountName: storage.outputs.name
    searchServiceName: search.outputs.name
    foundryAccountName: foundry.outputs.accountName
    searchPrincipalId: search.outputs.principalId
    foundryProjectPrincipalId: foundry.outputs.projectPrincipalId
    webPrincipalId: web.outputs.principalId
    deployerPrincipalId: principalId
    deployerPrincipalType: principalType
  }
}

// Outputs become azd environment values and are read by the bootstrap job and the local app.
output AZURE_LOCATION string = location
output AZURE_TENANT_ID string = tenant().tenantId
output AZURE_RESOURCE_GROUP string = rg.name

output AZURE_SEARCH_ENDPOINT string = search.outputs.endpoint
output AZURE_STORAGE_ACCOUNT_ID string = storage.outputs.id
output AZURE_STORAGE_ACCOUNT_NAME string = storage.outputs.name
output AZURE_STORAGE_CONTAINER string = storage.outputs.containerName

output AZURE_OPENAI_ENDPOINT string = foundry.outputs.endpoint
output AZURE_FOUNDRY_ENDPOINT string = foundry.outputs.foundryEndpoint
output AZURE_OPENAI_CHAT_DEPLOYMENT string = foundry.outputs.chatDeploymentName
output AZURE_OPENAI_CHAT_MODEL string = chatModelName
output AZURE_OPENAI_EMBEDDING_DEPLOYMENT string = foundry.outputs.embeddingDeploymentName
output AZURE_OPENAI_EMBEDDING_MODEL string = embeddingModelName
output FOUNDRY_PROJECT_ENDPOINT string = foundry.outputs.projectEndpoint
output FOUNDRY_KB_CONNECTION_NAME string = foundry.outputs.knowledgeBaseConnectionName

output KNOWLEDGE_BASE_NAME string = knowledgeBaseName
output AGENT_NAME string = agentName

output AZURE_CONTAINER_REGISTRY_ENDPOINT string = web.outputs.registryLoginServer
output AZURE_CONTAINER_REGISTRY_NAME string = web.outputs.registryName
output AZURE_CONTAINER_APPS_ENVIRONMENT_NAME string = web.outputs.environmentName
output WEB_URL string = web.outputs.uri
output AZURE_LOG_ANALYTICS_WORKSPACE_ID string = monitoring.outputs.logAnalyticsId
