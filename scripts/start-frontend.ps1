param(
    [int]$Port = 3000,
    [string]$ApiBase = "http://127.0.0.1:8000"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location "$Root\frontend"

if (-not (Test-Path "node_modules")) {
    npm.cmd install
}

$env:VITE_API_BASE = $ApiBase
npm.cmd run dev -- --host 127.0.0.1 --port $Port

