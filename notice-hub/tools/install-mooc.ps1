$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$python = Join-Path $root '.venv\Scripts\python.exe'
$vendor = Join-Path $root 'vendor'
$zip = Join-Path $vendor 'mooc-reminder-v1.2.2.zip'
$extension = Join-Path $vendor 'mooc-reminder-1.2.2'
New-Item -ItemType Directory -Path $vendor -Force | Out-Null
if (!(Test-Path $zip)) {
    Invoke-WebRequest 'https://github.com/furina061006/MOOC_reminder/releases/download/v1.2.2/mooc-reminder-v1.2.2.zip' -OutFile $zip
}
if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne '7443B1226E57466F421E9E72E7B3D5611822594E998BF676D3C21CD7F16F378F') {
    throw 'MOOC Reminder 发布包校验失败。'
}
if (!(Test-Path $extension)) { Expand-Archive -LiteralPath $zip -DestinationPath $extension }
if (!(Test-Path (Join-Path $extension 'MOOC_reminder\manifest.json'))) { throw 'MOOC Reminder 扩展文件不完整。' }
& $python -m pip install 'playwright==1.65.3'
if ($LASTEXITCODE) { throw 'MOOC 浏览器组件安装失败。' }
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $vendor 'mooc-browser'
& $python -m playwright install chromium --no-shell
if ($LASTEXITCODE) { throw 'MOOC 专用浏览器下载失败。' }
