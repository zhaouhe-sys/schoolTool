param([string]$Node = 'node')
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$target = Join-Path $root 'vendor\yuketang-mcp'
$revision = '1e161eb5d9fcc5d36e416fbbfa3de59418252eb8'
if (!(Test-Path -LiteralPath $target)) {
    git clone https://github.com/powercess/yuketang-mcp.git $target
    if ($LASTEXITCODE) { throw '读取组件下载失败' }
    git -C $target checkout --detach $revision
    if ($LASTEXITCODE) { throw '无法锁定读取组件版本' }
}
$actual = git -C $target rev-parse HEAD
if ($actual -ne $revision) { throw '已有组件版本不同，已保留原目录；请另选目录，不自动覆盖' }
Push-Location $target
try {
    $patch = Join-Path $PSScriptRoot 'ykt-deps.patch'
    git apply --reverse --check --quiet $patch
    if ($LASTEXITCODE) {
        git apply $patch
        if ($LASTEXITCODE) { throw '雨课堂依赖锁文件与固定版本不匹配。已保留现有修改，请核对 vendor 目录。' }
    }
    npm ci
    if ($LASTEXITCODE) { throw '依赖安装失败，请安装带 npm 的 Node 24 LTS' }
    npm run build
    if ($LASTEXITCODE) { throw '读取组件构建失败' }
    & $Node --version
    if (!(Test-Path 'dist\index.js')) { throw '构建结果缺失' }
} finally { Pop-Location }
Push-Location (Join-Path $PSScriptRoot 'rain-attachments')
try {
    npm ci
    if ($LASTEXITCODE) { throw '公告附件解析依赖安装失败' }
} finally { Pop-Location }
Write-Host '雨课堂读取组件已安装。启动群务台后，在设置中扫码并选择课程。'
