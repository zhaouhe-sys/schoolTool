param([string]$Database = (Join-Path $PSScriptRoot "local.sqlite"), [int]$Port=8765)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (-not $env:CAMPUS_TOKEN) {
    $secure = Read-Host '输入至少24字符的本地访问令牌（不写入文件）' -AsSecureString
    $env:CAMPUS_TOKEN = [System.Net.NetworkCredential]::new('', $secure).Password
}
if (Test-Path ".venv\Scripts\python.exe") { & ".\.venv\Scripts\python.exe" server.py --db $Database --port $Port } else { python server.py --db $Database --port $Port }
