$ErrorActionPreference = 'Stop'
$appRoot = $PSScriptRoot
$pythonPath = Join-Path $appRoot '.venv/Scripts/pythonw.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    Write-Host 'Set up the .venv environment first. See README.md.'
    Read-Host 'Press Enter to close'
    exit 1
}
Start-Process -FilePath $pythonPath -ArgumentList @(('"' + (Join-Path $appRoot 'app.py') + '"')) -WorkingDirectory $appRoot -WindowStyle Normal
