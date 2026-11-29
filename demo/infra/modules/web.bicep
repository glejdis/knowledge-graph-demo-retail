// Chat web app: user-assigned identity, Container Apps environment, Container Registry and the container app.
// Built from AVM+AZD pattern modules. azd builds the image remotely in the registry and then updates the app;
// `webAppExists` keeps the deployed image when the infrastructure is provisioned again.
targetScope = 'resourceGroup'

@description('Base name; resources are prefixed with their Cloud Adoption Framework abbreviation.')
param name string
param location string = resourceGroup().location
param tags object = {}

@description('Name of the Log Analytics workspace (same resource group) that receives the environment logs.')
param logAnalyticsName string

@secure()
@description('Application Insights connection string, stored as a Container Apps secret.')
param appInsightsConnectionString string

@description('Endpoint of the Foundry project that hosts the agent.')
param foundryProjectEndpoint string

@description('Name of the agent that the web app calls.')
param agentName string

@description('Endpoint of Foundry IQ (Azure AI Search). The Graph tab reads the entity graph from it.')
param searchEndpoint string

@description('True when the container app already exists, so provisioning keeps its current image.')
param webAppExists bool = false

// The container-app Verified Module needs at least one replica, so this app cannot scale to zero.
@minValue(1)
param minReplicas int = 1
param maxReplicas int = 2

module identity 'br/public:avm/res/managed-identity/user-assigned-identity:0.6.0' = {
  name: 'web-identity'
  params: {
    name: 'id-web-${name}'
    location: location
    tags: tags
  }
}

module stack 'br/public:avm/ptn/azd/container-apps-stack:0.4.0' = {
  name: 'container-apps-stack'
  params: {
    containerAppsEnvironmentName: 'cae-${name}'
    containerRegistryName: take('cr${replace(name, '-', '')}', 50)
    logAnalyticsWorkspaceName: logAnalyticsName
    appInsightsConnectionString: appInsightsConnectionString
    acrSku: 'Basic'
    zoneRedundant: false
    publicNetworkAccess: 'Enabled'
    storages: []
    location: location
    tags: tags
  }
}

module web 'br/public:avm/ptn/azd/container-app-upsert:0.4.0' = {
  name: 'web-app'
  params: {
    name: 'ca-web-${name}'
    location: location
    // azd finds the app to deploy to through the azd-service-name tag.
    tags: union(tags, { 'azd-service-name': 'web' })
    containerAppsEnvironmentName: stack.outputs.environmentName
    containerRegistryName: stack.outputs.registryName
    exists: webAppExists
    identityType: 'UserAssigned'
    identityName: identity.outputs.name
    identityPrincipalId: identity.outputs.principalId
    userAssignedIdentityResourceId: identity.outputs.resourceId
    containerName: 'web'
    targetPort: 8000
    external: true
    containerCpuCoreCount: '0.5'
    containerMemory: '1.0Gi'
    containerMinReplicas: minReplicas
    containerMaxReplicas: maxReplicas
    allowedOrigins: []
    containerProbes: []
    secrets: [
      {
        name: 'appinsights-connection-string'
        value: appInsightsConnectionString
      }
    ]
    env: [
      {
        name: 'FOUNDRY_PROJECT_ENDPOINT'
        value: foundryProjectEndpoint
      }
      {
        name: 'AGENT_NAME'
        value: agentName
      }
      {
        name: 'AZURE_SEARCH_ENDPOINT'
        value: searchEndpoint
      }
      {
        // Tells the Azure SDK which user-assigned identity to use inside the container.
        name: 'AZURE_CLIENT_ID'
        value: identity.outputs.clientId
      }
      {
        name: 'APPLICATIONINSIGHTS_CONNECTION_STRING'
        secretRef: 'appinsights-connection-string'
      }
    ]
    volumes: []
    volumeMounts: []
  }
}

output name string = web.outputs.name
output uri string = web.outputs.uri
output principalId string = identity.outputs.principalId
output registryName string = stack.outputs.registryName
output registryLoginServer string = stack.outputs.registryLoginServer
output environmentName string = stack.outputs.environmentName
