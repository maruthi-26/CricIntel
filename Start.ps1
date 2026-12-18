# Run from PowerShell. See README.md for the one-time dependency install.
[CmdletBinding()]
param(
    [ValidateRange(1024, 65535)]
    [int]$Port = 8027,
    [switch]$Rebuild,
    [switch]$CheckOnly
)

$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
        throw 'The local Python environment is missing. Follow First setup in README.md.'
    }
    foreach ($file in @('data\yesterday.json', 'data\early.json', 'data\bios.json', 'data\history.zip')) {
        if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {
            throw "Missing $file. Restore the reviewed classroom data before starting."
        }
    }
    if ($Rebuild -or -not (Test-Path -LiteralPath 'dist\index.html' -PathType Leaf)) {
        if (-not (Test-Path -LiteralPath 'node_modules\.bin\vite.cmd' -PathType Leaf)) {
            throw 'The frontend needs one-time setup. Run npm ci --ignore-scripts as documented in README.md.'
        }
        & npm.cmd run build
        if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed.' }
    }
    if ($CheckOnly) {
        & $python -m backend.store list
        if ($LASTEXITCODE -ne 0) { throw 'Snapshot check failed.' }
        & $python -m backend.forecast --input data/yesterday.json --team LSG --focus opener | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Sample forecast failed.' }
        Write-Output 'CricIntel passed the offline startup checks.'
    }
    else {
        Write-Output "Open http://127.0.0.1:$Port after startup completes. Press Ctrl+C to stop."
        & $python -m uvicorn backend.app:app --host 127.0.0.1 --port $Port
        if ($LASTEXITCODE -ne 0) { throw "CricIntel could not start on port $Port. Check the error above." }
    }
}
finally {
    Pop-Location
}
