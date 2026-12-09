$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$prefs = @{}
foreach ($line in Get-Content -LiteralPath (Join-Path $root '.env') -Encoding UTF8) {
    if ($line -match '^(NOTICEHUB_\w+)=(.*)$') { $prefs[$Matches[1]] = $Matches[2].Trim().Trim('"') }
}
$base = 'http://127.0.0.1:' + $prefs.NOTICEHUB_WEB_PORT
$headers = @{ 'X-Token' = $prefs.NOTICEHUB_WEB_TOKEN }
function Test-Board {
    try { return $null -ne (Invoke-RestMethod "$base/api/tasks" -Headers $headers -TimeoutSec 3).stats }
    catch { return $false }
}
if (!(Test-Board)) {
    if (Get-NetTCPConnection -LocalPort $prefs.NOTICEHUB_WEB_PORT -State Listen -ErrorAction SilentlyContinue) {
        throw '网页端口已有服务，但待办校验失败。请检查群务台配置。'
    }
    $python = Join-Path $root '.venv\Scripts\python.exe'
    Start-Process $python -ArgumentList 'main.py','run' -WorkingDirectory $root -WindowStyle Hidden
    for ($i=0; $i -lt 20 -and !(Test-Board); $i++) { Start-Sleep -Seconds 1 }
    if (!(Test-Board)) { throw '群务台没有启动成功，请查看项目 logs 目录。' }
}
Write-Host '待办网页已就绪，正在打开。'
try {
    $mooc = Invoke-RestMethod "$base/api/mooc" -Headers $headers -TimeoutSec 3
    if ($mooc.installed -and !$mooc.paused -and !$mooc.live -and !$mooc.busy) {
        $null = Invoke-RestMethod "$base/api/mooc" -Headers $headers -Method Post -ContentType 'application/json' -Body '{"action":"sync"}' -TimeoutSec 5
    }
} catch { Write-Warning '请到群务台「设置 → 中国大学 MOOC」查看连接状态。' }
Start-Process ($base + '/?token=' + [uri]::EscapeDataString($prefs.NOTICEHUB_WEB_TOKEN))

$cfg = Get-Content -Raw -Encoding UTF8 -LiteralPath "$env:USERPROFILE\.dsh\plugins-data\aurabot\config.json" | ConvertFrom-Json
if (!$cfg.enabled -or !$cfg.snowluma.autoStart -or !$cfg.snowluma.autoAttach) {
    throw '请在 DSH 的 Aurabot 面板启用机器人、自动启动和自动连接，再双击本入口。'
}
$dsh = 'D:\DSH\DeepSeek Harness.exe'
if (!(Get-Process -Name 'DeepSeek Harness' -ErrorAction SilentlyContinue)) {
    Start-Process $dsh -WorkingDirectory (Split-Path $dsh) -WindowStyle Hidden
}
$manager = 'http://127.0.0.1:' + $cfg.snowluma.webuiPort
$net = (Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $cfg.snowluma.dir ("config\onebot_" + $cfg.botQQ + ".json")) | ConvertFrom-Json).networks
$http = @($net.httpServers)[0]
$ws = @($net.wsServers)[0]
Write-Host '正在等机器人上线。如果弹出 QQ 登录窗口，请确认登录机器人号。'
$openedQQ = $false
$session = $null
for ($i=0; $i -lt 60; $i++) {
    try {
        $identity = Invoke-RestMethod ("http://127.0.0.1:" + $http.port + "/get_login_info") -Method Post -Body '{}' -ContentType 'application/json' -Headers @{ Authorization = 'Bearer ' + $http.accessToken } -TimeoutSec 2
        if ($identity.data.user_id -and [string]$identity.data.user_id -ne [string]$cfg.botQQ) { throw '账号不匹配' }
        if ([string]$identity.data.user_id -eq [string]$cfg.botQQ) {
            $links = Get-NetTCPConnection -RemotePort $ws.port -State Established -ErrorAction SilentlyContinue
            if ($links | Where-Object { (Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue).ProcessName -eq 'DeepSeek Harness' }) {
                Write-Host ("机器人 " + $cfg.botQQ + ' 已连接，群务台可用。')
                return
            }
        }
    } catch { if ($_.Exception.Message -eq '账号不匹配') { throw '网关登录的账号与 Aurabot 的机器人号不同，请在连接面板核对。' } }
    if (!$openedQQ) {
        try {
            if (!$session) {
                $session = (Invoke-RestMethod "$manager/api/login" -Method Post -ContentType 'application/json' -Body (@{password=$cfg.snowluma.webuiPassword} | ConvertTo-Json -Compress) -TimeoutSec 2).token
            }
            if ($session) {
                $accounts = Invoke-RestMethod "$manager/api/processes" -Headers @{Authorization="Bearer $session"} -TimeoutSec 2
                if ($null -ne $accounts.list -and !@($accounts.list | Where-Object { !$_.account.uin -or [string]$_.account.uin -eq [string]$cfg.botQQ }).Count) {
                    Start-Process 'D:\QQNT\QQ.exe'
                    $openedQQ = $true
                }
            }
        } catch {
            if ([int]$_.Exception.Response.StatusCode -in 401,403) {
                throw 'SnowLuma 管理登录失败，请在 DSH → Aurabot 核对管理密码，再重新启动。'
            }
        }
    }
    Start-Sleep -Seconds 2
}
throw ('待办网页已打开。机器人连接仍未确认，请在桌面 QQ 登录 ' + $cfg.botQQ + '，再到 DSH → Aurabot → 连接 查看状态。')
