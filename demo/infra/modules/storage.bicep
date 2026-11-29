// Storage account that holds the synthetic source documents (blob container "knowledge").
targetScope = 'resourceGroup'

@description('Base name; the storage account name is derived from it (lowercase letters and digits only).')
param name string
param location string = resourceGroup().location
param tags object = {}

@description('Blob container that holds the source documents.')
param containerName string = 'knowledge'

@description('''Optional tag, written name=value, for tenants whose policy switches off public network access on storage accounts.
Foundry IQ and the bootstrap job must reach the blobs, so such a policy blocks the demo; a tag that the policy honors
exempts this one account. Empty (the default) adds no tag. See docs/deployment.md, "Tenant policies".''')
param exceptionTag string = ''

var storageAccountName = take('st${replace(name, '-', '')}', 24)
var exceptionTagParts = split(exceptionTag, '=')
var exceptionTags = empty(exceptionTag) ? {} : { '${exceptionTagParts[0]}': join(skip(exceptionTagParts, 1), '=') }

module storage 'br/public:avm/res/storage/storage-account:0.33.3' = {
  // Deployment names must be unique within the resource group, so this differs from the 'storage' module in main.bicep.
  name: 'storage-avm'
  params: {
    name: storageAccountName
    location: location
    tags: union(tags, exceptionTags)
    kind: 'StorageV2'
    skuName: 'Standard_LRS'
    // Keyless by design: Foundry IQ and the bootstrap job authenticate with Microsoft Entra ID.
    allowSharedKeyAccess: false
    defaultToOAuthAuthentication: true
    allowBlobPublicAccess: false
    minimumTlsVersion: 'TLS1_2'
    publicNetworkAccess: 'Enabled'
    networkAcls: {
      bypass: 'AzureServices'
      defaultAction: 'Allow'
    }
    blobServices: {
      // A graph-enabled knowledge source needs blob soft delete on and blob versioning off.
      deleteRetentionPolicyEnabled: true
      deleteRetentionPolicyDays: 7
      isVersioningEnabled: false
      containers: [
        {
          name: containerName
          publicAccess: 'None'
        }
      ]
    }
  }
}

output id string = storage.outputs.resourceId
output name string = storage.outputs.name
output containerName string = containerName
