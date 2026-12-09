$ErrorActionPreference = 'Stop'
$project = Split-Path $PSScriptRoot -Parent
$botData = Join-Path $env:USERPROFILE '.dsh/plugins-data/aurabot'
$target = Join-Path $botData 'modules/campus-tasks/index.mjs'
$envPath = (Resolve-Path (Join-Path $project '.env')).Path
$source = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'aurabot-tasks.mjs') -Raw -Encoding utf8
$source += "`nexport default campusTasks(" + (ConvertTo-Json $envPath -Compress) + ");`n"
if (Test-Path -LiteralPath $target) {
    if ([IO.File]::ReadAllText($target) -eq $source) { return }
    $backupDir = Join-Path $botData 'modules-data/campus-tasks'
    [IO.Directory]::CreateDirectory($backupDir) | Out-Null
    Copy-Item -LiteralPath $target -Destination (Join-Path $backupDir ("index-" + (Get-Date -Format 'yyyyMMdd-HHmmssfff') + ".mjs.bak"))
}
[IO.Directory]::CreateDirectory((Split-Path $target -Parent)) | Out-Null
[IO.File]::WriteAllText($target, $source, [Text.UTF8Encoding]::new($false))
