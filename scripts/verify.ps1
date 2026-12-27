$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
& .\.venv\Scripts\python.exe scripts/tasks.py verify
if ($LASTEXITCODE) { exit $LASTEXITCODE }
