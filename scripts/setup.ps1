$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$venvPython = Join-Path $PWD '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $venvPython)) {
    $choices = @($env:AQT_PYTHON)
    $choices += @(Get-Command python.exe -All -ErrorAction SilentlyContinue |
        Where-Object { $_.Source -notmatch 'WindowsApps' } | Select-Object -ExpandProperty Source)
    $choices += @(Get-ChildItem -Path "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty FullName)
    foreach ($drive in [IO.DriveInfo]::GetDrives() | Where-Object { $_.IsReady -and $_.DriveType -eq 'Fixed' }) {
        $choices += @(Get-ChildItem -Path (Join-Path $drive.Name 'devtools\Anaconda*\python.exe') -ErrorAction SilentlyContinue |
            Select-Object -ExpandProperty FullName)
    }
    if (Get-Command py.exe -ErrorAction SilentlyContinue) {
        $choices += @(& py.exe -3.12 -c "import sys; print(sys.executable)")
    }
    foreach ($candidate in $choices) {
        if (!$candidate -or !(Test-Path -LiteralPath $candidate -PathType Leaf)) { continue }
        & $candidate -c "import sys; sys.exit(sys.version_info[:2] != (3,12))"
        if ($LASTEXITCODE -eq 0) {
            & $candidate -m venv .venv
            if ($LASTEXITCODE) { throw 'Virtual environment creation failed' }
            break
        }
    }
}
if (!(Test-Path -LiteralPath $venvPython)) { throw 'Set AQT_PYTHON to a Python 3.12 executable for this terminal.' }
& $venvPython scripts/tasks.py setup
if ($LASTEXITCODE) { exit $LASTEXITCODE }
