param(
    [string]$Output = "service-management-release.zip"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$PackagePath = Join-Path $Root $Output
$TempPath = Join-Path $Root ".release-package"

if (Test-Path $TempPath) {
    Remove-Item -LiteralPath $TempPath -Recurse -Force
}
if (Test-Path $PackagePath) {
    Remove-Item -LiteralPath $PackagePath -Force
}

New-Item -ItemType Directory -Path $TempPath | Out-Null

$include = @("backend", "frontend\dist", "deploy", "scripts", "docs", "README.md", ".env.example")
foreach ($item in $include) {
    $source = Join-Path $Root $item
    if (Test-Path $source) {
        $destination = Join-Path $TempPath $item
        $parent = Split-Path -Parent $destination
        if ($parent -and -not (Test-Path $parent)) {
            New-Item -ItemType Directory -Path $parent -Force | Out-Null
        }
        Copy-Item -LiteralPath $source -Destination $destination -Recurse -Force
    }
}

Get-ChildItem -Path $TempPath -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
Get-ChildItem -Path $TempPath -Recurse -Directory -Filter ".pytest_cache" | Remove-Item -Recurse -Force

Compress-Archive -Path (Join-Path $TempPath "*") -DestinationPath $PackagePath -Force
Remove-Item -LiteralPath $TempPath -Recurse -Force

Write-Host "Created $PackagePath"

