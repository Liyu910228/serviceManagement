$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

Set-Location "$Root\frontend"
$env:VITE_API_BASE = ""
npm.cmd install
npm.cmd run build

Set-Location "$Root\backend"
& "$Root\.venv\Scripts\pytest"
