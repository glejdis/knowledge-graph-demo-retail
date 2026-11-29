# azd postprovision hook (Windows): see hooks/run_bootstrap.py.
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
python hooks/run_bootstrap.py @args
exit $LASTEXITCODE
