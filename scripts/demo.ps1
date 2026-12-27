$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
& .\.venv\Scripts\python.exe scripts/tasks.py demo
if ($LASTEXITCODE) { exit $LASTEXITCODE }
