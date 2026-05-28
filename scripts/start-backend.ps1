param(
    [int]$Port = 8000
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not (Test-Path ".venv")) {
    py -m venv .venv
}

.\.venv\Scripts\pip install -r backend\requirements.txt
.\.venv\Scripts\uvicorn backend.app.main:app --host 127.0.0.1 --port $Port --reload

