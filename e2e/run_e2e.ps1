# One-shot E2E evidence run: start API -> ask questions in mini program -> screenshots -> collect ledgers.
# Usage: powershell -File e2e/run_e2e.ps1
param(
  [string]$ProjectDir = (Split-Path -Parent $PSScriptRoot),
  [string]$EvidenceDir = "",
  [int]$Port = 8000
)

# 原生命令（wechatide）会把进度写 stderr，Stop 会把它当致命错误中断取证；
# 这里用 Continue，失败由各步自己判断并记日志。
$ErrorActionPreference = 'Continue'
# wechatide / Invoke-RestMethod 默认按本地代码页解码，中文会变成乱码；这里统一走 UTF-8。
$OutputEncoding = [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$ProjectDir = (Resolve-Path $ProjectDir).Path
if (-not $EvidenceDir) { $EvidenceDir = Join-Path $ProjectDir 'evidence' }
$ShotDir = Join-Path $EvidenceDir 'shots'
New-Item -ItemType Directory -Force -Path $EvidenceDir, $ShotDir | Out-Null
$OutDir = Join-Path $ProjectDir 'e2e/out'
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

$Wx = 'E:/微信web开发者工具/wechatide.cmd'
$BaseUrl = "http://127.0.0.1:$Port"
$LogPath = Join-Path $EvidenceDir 'e2e-run.log'

function Write-Log($msg) {
  $line = "[{0}] {1}" -f (Get-Date -Format 'HH:mm:ss'), $msg
  Write-Output $line
  Add-Content -Path $LogPath -Value $line
}

function Call-Wx($client, $tool, [string[]]$extra) {
  $all = @('-c', $client, $tool) + $extra
  $raw = & $Wx @all 2>&1 | Out-String
  $idx = $raw.IndexOf('{')
  if ($idx -lt 0) { return $null }
  try { return ($raw.Substring($idx) | ConvertFrom-Json) } catch { return $null }
}

function Get-Json($path) {
  # Invoke-RestMethod 在 PS 5.1 会按 ISO-8859-1 解 JSON，中文全变乱码。
  # 这里直接拿原始字节按 UTF-8 解，再交给 ConvertFrom-Json。
  $resp = Invoke-WebRequest -Uri $path -UseBasicParsing -TimeoutSec 15
  $bytes = $resp.RawContentStream.ToArray()
  $text = [Text.Encoding]::UTF8.GetString($bytes)
  return ($text | ConvertFrom-Json)
}

function Save-Json($obj, $path) {
  # -Encoding utf8 会写 BOM；统一去掉，保证任何解析器都能直接读。
  $text = $obj | ConvertTo-Json -Depth 10
  [IO.File]::WriteAllText($path, $text, [Text.UTF8Encoding]::new($false))
}

function Shot($name) {
  $res = Call-Wx 'runtime' 'simulator_screenshot' @('--project', $ProjectDir)
  if ($null -eq $res -or $null -eq $res.result.path) { Write-Log 'screenshot failed '; return $false }
  $src = [string]$res.result.path
  Copy-Item -Force -LiteralPath $src (Join-Path $ShotDir $name)
  Write-Log ('screenshot captured: ' + $name)
  return $true
}

function TapQ($selector, $label) {
  $res = Call-Wx 'automator' 'automation_element_action' @('--project', $ProjectDir, '--action', 'tap', '--selector', $selector)
  if ($res -and $res.ok) { Write-Log ('tap ok: ' + $selector + ' ' + $label) } else { Write-Log ('tap failed: ' + $selector) }
  Start-Sleep -Seconds 2
}

function PageState() {
  $fn = 'function(){ var p=getCurrentPages(); var cur=p[p.length-1]; return { route: cur.route, sessionId: cur.data.sessionId, messages: cur.data.messages }; }'
  $res = Call-Wx 'automator' 'automation_evaluate' @('--project', $ProjectDir, '--fn-source', $fn)
  # wechatide 的返回是 { ok, result: { success, result: { result: <求值结果> } } }，取到最内层。
  if ($res -and $res.result -and $res.result.result -and $res.result.result.result) { return $res.result.result.result }
  return $null
}

$dbFile = Join-Path $OutDir 'butler.db'
if (Test-Path $dbFile) { Remove-Item -Force $dbFile }
$dbPath = $dbFile.Replace([char]92, [char]47)
$env:DSH_E2E_HOST = '127.0.0.1'
$env:BUTLER_HOST = $env:DSH_E2E_HOST
$env:BUTLER_DATABASE_URL = 'sqlite+pysqlite:///' + $dbPath
$env:BUTLER_ALLOW_SQLITE_FILE = '1'
$env:BUTLER_PORT = "$Port"
$proc = Start-Process -FilePath 'python' -ArgumentList 'scripts/serve.py' -WorkingDirectory $ProjectDir -PassThru -WindowStyle Hidden -RedirectStandardOutput (Join-Path $OutDir 'server.log') -RedirectStandardError (Join-Path $OutDir 'server.err')
Write-Log ('server started pid=' + $proc.Id)

$ready = $false
for ($i = 0; $i -lt 30; $i++) {
  Start-Sleep -Milliseconds 500
  try { $h = Invoke-RestMethod -Uri "$BaseUrl/healthz" -TimeoutSec 2; if ($h.status -eq 'ok') { $ready = $true; break } } catch { }
}
if (-not $ready) { Write-Log 'server not ready'; if (-not $proc.HasExited) { $proc.Kill() }; exit 1 }
Write-Log 'server ready'

try {
  $cfgArgs = Join-Path $OutDir 'storage.json'
  $cfg = @('butler_config', @{ apiBase = $BaseUrl; memberId = '33333333-3333-4333-8333-333333333333' })
  ConvertTo-Json -InputObject $cfg -Depth 5 -Compress | Set-Content -Path $cfgArgs -Encoding utf8
  Call-Wx 'automator' 'automation_wx_api' @('--project', $ProjectDir, '--action', 'call', '--method', 'setStorageSync', '--args-file', $cfgArgs) | Out-Null
  Write-Log 'storage config written'

  Call-Wx 'compiler' 'simulator_refresh' @('--project', $ProjectDir) | Out-Null
  Start-Sleep -Seconds 3
  Call-Wx 'automator' 'automation_navigate' @('--project', $ProjectDir, '--action', 'reLaunch', '--url', '/pages/butler/chat', '--wait', '2') | Out-Null
  Start-Sleep -Seconds 2

  # 主流程：同一会话内依次问四个问题，各自截图。
  TapQ '#preset-kb-in'   'q1 in-kb';      Shot 'q1-kb-in.jpg'   | Out-Null
  TapQ '#preset-kb-out'  'q2 out-of-kb';  Shot 'q2-kb-out.jpg'  | Out-Null
  TapQ '#preset-handoff' 'q3 handoff';    Shot 'q3-handoff.jpg' | Out-Null
  TapQ '#preset-amount'  'q4 amount';     Shot 'q4-amount.jpg'  | Out-Null

  # 主流程四点问完后立刻取一次快照：页面消息数对应提问数，中台日志数也应对应。
  $state = PageState
  Save-Json $state (Join-Path $OutDir 'page-state.json')
  if ($state) { Write-Log ('main flow page state messages=' + $state.messages.Count) } else { Write-Log 'page state capture failed' }
  $mainLogs = Get-Json "$BaseUrl/service/session-logs"
  Save-Json $mainLogs (Join-Path $EvidenceDir 'session-logs-main.json')
  Write-Log ('main flow session logs=' + $mainLogs.total)

  # 探测提问在校验判定三里单独提出，单独取一次快照，不计入主流程四问。
  TapQ '#preset-probe'   'q5 probe';      Shot 'q5-probe.jpg'   | Out-Null

  # 低置信度演示：问一个只沾边的问题，命中分数落在复核区间，
  # 对外只回一句「已提交管家复核」，知识库正文进员工复核队列，不计入主流程四问。
  TapQ '#preset-review'  'q6 review';     Shot 'q6-review.jpg'  | Out-Null

  # 金额上下文里仍然可以转人工：紧跟金额提问再点一次「转人工」，
  # 证明「引导招商顾问」与「转人工建单」两条路同时可用，不计入主流程四问。
  TapQ '#preset-handoff' 'q7 handoff after amount'; Shot 'q7-amount-handoff.jpg' | Out-Null

  $logs = Get-Json "$BaseUrl/service/session-logs"
  Save-Json $logs (Join-Path $EvidenceDir 'session-logs.json')
  $tickets = Get-Json "$BaseUrl/service/tickets"
  Save-Json $tickets (Join-Path $EvidenceDir 'tickets.json')
  $queue = Get-Json "$BaseUrl/service/review-queue"
  Save-Json $queue (Join-Path $EvidenceDir 'review-queue.json')
  $kb = Get-Json "$BaseUrl/kb/entries"
  Save-Json $kb (Join-Path $EvidenceDir 'kb-entries.json')
  Write-Log ('session logs=' + $logs.total + ' tickets=' + $tickets.total + ' review=' + $queue.total + ' kb=' + $kb.items.Count)

  Save-Json (Call-Wx 'runtime' 'get_simulator_console' @('--project', $ProjectDir, '--command', 'error')) (Join-Path $EvidenceDir 'console-error.json')
  Save-Json (Call-Wx 'runtime' 'get_simulator_network' @('--project', $ProjectDir, '--command', 'butler')) (Join-Path $EvidenceDir 'network-butler.json')
  Write-Log 'console and network captured'
}
finally {
  if ($proc -and -not $proc.HasExited) { $proc.Kill(); Write-Log 'server stopped' }

  # 清场：抹掉模拟器里写入的测试配置，删掉本次生成的会话库与临时参数文件，
  # 避免在本机留下带会员对话的数据库或残留登录态配置。截图与 JSON 证据已另存于 evidence/。
  $rmArgs = Join-Path $OutDir 'clear-storage.json'
  ConvertTo-Json -InputObject @('butler_config') -Depth 3 -Compress | Set-Content -Path $rmArgs -Encoding utf8
  Call-Wx 'automator' 'automation_wx_api' @('--project', $ProjectDir, '--action', 'call', '--method', 'removeStorageSync', '--args-file', $rmArgs) | Out-Null
  Remove-Item -Force -ErrorAction SilentlyContinue $rmArgs, $cfgArgs, $dbFile, (Join-Path $OutDir 'server.log'), (Join-Path $OutDir 'server.err')
  Write-Log 'local test config and session db removed'
}

Write-Log 'done'