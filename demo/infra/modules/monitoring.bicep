// Log Analytics workspace and workspace-based Application Insights.
// Uses the AVM+AZD pattern module so that the wiring (workspace, instrumentation, dashboard) is vetted upstream.
targetScope = 'resourceGroup'

@description('Base name; resources are prefixed with their Cloud Adoption Framework abbreviation.')
param name string
param location string = resourceGroup().location
param tags object = {}

module monitoring 'br/public:avm/ptn/azd/monitoring:0.2.1' = {
  // Deployment names must be unique within the resource group, so this differs from the 'monitoring' module in main.bicep.
  name: 'monitoring-avm'
  params: {
    logAnalyticsName: 'log-${name}'
    applicationInsightsName: 'appi-${name}'
    applicationInsightsDashboardName: 'dash-${name}'
    location: location
    tags: tags
  }
}

output logAnalyticsName string = monitoring.outputs.logAnalyticsWorkspaceName
output logAnalyticsId string = monitoring.outputs.logAnalyticsWorkspaceResourceId
output appInsightsName string = monitoring.outputs.applicationInsightsName

@secure()
output appInsightsConnectionString string = monitoring.outputs.applicationInsightsConnectionString
