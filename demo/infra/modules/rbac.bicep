// Role assignments: who may do what, in one place.
//
//  Principal                     Role                              Scope             Why
//  ----------------------------  --------------------------------  ----------------  -------------------------------------------
//  Foundry IQ (Search) identity  Storage Blob Data Reader          Storage account   Reads the source documents while indexing
//  Foundry IQ (Search) identity  Cognitive Services OpenAI User    Foundry account   Embeddings, query planning, graph extraction
//  Foundry IQ (Search) identity  Cognitive Services User           Foundry account   Content Understanding and model access
//  Foundry project identity      Search Index Data Reader          Search service    The agent's MCP connection queries the KB
//  Web app identity              Foundry User                      Foundry account   Invokes the agent
//  Web app identity              Search Index Data Reader          Search service    The Graph tab reads the entity graph
//  Person who runs azd           Storage Blob Data Contributor     Storage account   Bootstrap job uploads the documents
//  Person who runs azd           Search Service / Index Data *     Search service    Bootstrap job creates knowledge sources + KB
//  Person who runs azd           Foundry User + Project Manager    Foundry account   Bootstrap job creates the agent; local runs
//
//  AcrPull for the web app identity is assigned by the AVM container-app pattern module (see web.bicep).
//  Foundry User and Foundry Project Manager were called Azure AI User and Azure AI Project Manager; the IDs did not change.
targetScope = 'resourceGroup'

param storageAccountName string
param searchServiceName string
param foundryAccountName string

@description('Object ID of the Foundry IQ (Search) system-assigned identity.')
param searchPrincipalId string

@description('Object ID of the Foundry project system-assigned identity.')
param foundryProjectPrincipalId string

@description('Object ID of the web app user-assigned identity.')
param webPrincipalId string

@description('Object ID of the person (or pipeline) that runs azd. Leave empty to skip these assignments.')
param deployerPrincipalId string = ''

@allowed([
  'User'
  'ServicePrincipal'
  'Group'
])
param deployerPrincipalType string = 'User'

var roles = {
  storageBlobDataReader: '2a2b9908-6ea1-4ae2-8e65-a410df84e7d1'
  storageBlobDataContributor: 'ba92f5b4-2d11-453d-a403-e96b0029c9fe'
  searchServiceContributor: '7ca78c08-252a-4471-8644-bb5ff32d4ba0'
  searchIndexDataContributor: '8ebe5a00-799e-43f5-93ac-243d3dce84a7'
  searchIndexDataReader: '1407120a-92aa-4202-b7e9-c0e197c71c8f'
  cognitiveServicesOpenAIUser: '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd'
  cognitiveServicesUser: 'a97b65f3-24c7-4388-baec-2e87135dc908'
  foundryUser: '53ca6127-db72-4b80-b1b0-d745d6d5456d'
  foundryProjectManager: 'eadc314b-1a2d-4efa-be10-5d325db5065e'
}

var hasDeployer = !empty(deployerPrincipalId)
var deployerSearchRoles = [
  roles.searchServiceContributor
  roles.searchIndexDataContributor
  roles.searchIndexDataReader
]
var deployerFoundryRoles = [
  roles.foundryUser
  roles.foundryProjectManager
]
var searchFoundryRoles = [
  roles.cognitiveServicesOpenAIUser
  roles.cognitiveServicesUser
]

resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' existing = {
  name: storageAccountName
}

resource search 'Microsoft.Search/searchServices@2026-09-01-preview' existing = {
  name: searchServiceName
}

resource foundry 'Microsoft.CognitiveServices/accounts@2025-04-01-preview' existing = {
  name: foundryAccountName
}

// --- Storage account ---------------------------------------------------------------------------------------

resource searchReadsBlobs 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(storage.id, searchPrincipalId, roles.storageBlobDataReader)
  scope: storage
  properties: {
    principalId: searchPrincipalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.storageBlobDataReader)
  }
}

resource deployerWritesBlobs 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (hasDeployer) {
  name: guid(storage.id, deployerPrincipalId, roles.storageBlobDataContributor)
  scope: storage
  properties: {
    principalId: deployerPrincipalId
    principalType: deployerPrincipalType
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.storageBlobDataContributor)
  }
}

// --- Search service ----------------------------------------------------------------------------------------

resource projectReadsSearch 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(search.id, foundryProjectPrincipalId, roles.searchIndexDataReader)
  scope: search
  properties: {
    principalId: foundryProjectPrincipalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.searchIndexDataReader)
  }
}

// Read-only: the web app draws the entity graph from the indexes, and cannot change anything in the search service.
resource webReadsGraph 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(search.id, webPrincipalId, roles.searchIndexDataReader)
  scope: search
  properties: {
    principalId: webPrincipalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.searchIndexDataReader)
  }
}

resource deployerManagesSearch 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for roleId in deployerSearchRoles: if (hasDeployer) {
    name: guid(search.id, deployerPrincipalId, roleId)
    scope: search
    properties: {
      principalId: deployerPrincipalId
      principalType: deployerPrincipalType
      roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleId)
    }
  }
]

// --- Foundry account ---------------------------------------------------------------------------------------

resource searchUsesModels 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for roleId in searchFoundryRoles: {
    name: guid(foundry.id, searchPrincipalId, roleId)
    scope: foundry
    properties: {
      principalId: searchPrincipalId
      principalType: 'ServicePrincipal'
      roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleId)
    }
  }
]

resource webInvokesAgent 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(foundry.id, webPrincipalId, roles.foundryUser)
  scope: foundry
  properties: {
    principalId: webPrincipalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.foundryUser)
  }
}

resource deployerUsesFoundry 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for roleId in deployerFoundryRoles: if (hasDeployer) {
    name: guid(foundry.id, deployerPrincipalId, roleId)
    scope: foundry
    properties: {
      principalId: deployerPrincipalId
      principalType: deployerPrincipalType
      roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleId)
    }
  }
]
