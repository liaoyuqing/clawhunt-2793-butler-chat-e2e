# e2e/run_automator_e2e.ps1 — 真实 miniprogram-automator 通道的一键复现脚本。
# 步骤：清库 → 起接口桩 → 等健康检查 → node 驱动模拟器 → 收服务 → 打印结果。
# 需要：微信开发者工具已登录，且已单独执行 cli.bat auto --project <repo> --auto-port 9420。
$ErrorActionPreference = "Continue"
$OutputEncoding = [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$Repo = Split-Path -Parent $PSScriptRoot
$Root = Split-Path -Parent $Repo
$OutDir = Join-Path $Root "evidence"
$DbPath = Join-Path $PSScriptRoot "out\butler.db"
New-Item -ItemType Directory -Force -Path (Join-Path $PSScriptRoot "out") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $OutDir "shots") | Out-Null

function Stop-Stub {
  Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -like "*serve.py*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}

Stop-Stub
Start-Sleep -Seconds 2
Remove-Item $DbPath -Force -ErrorAction SilentlyContinue

$env:BUTLER_DATABASE_URL = "sqlite:///" + $DbPath.Replace([char]92, [char]47)
$env:BUTLER_ALLOW_SQLITE_FILE = "1"
Start-Process -FilePath python -ArgumentList "scripts/serve.py" -WorkingDirectory $Repo `
  -RedirectStandardOutput (Join-Path $PSScriptRoot "out\server.log") `
  -RedirectStandardError (Join-Path $PSScriptRoot "out\server.err") -WindowStyle Hidden

$ok = $false
for ($i = 0; $i -lt 20; $i++) {
  Start-Sleep -Milliseconds 800
  try {
    $r = Invoke-WebRequest -Uri "http://127.0.0.1:8000/healthz" -UseBasicParsing -TimeoutSec 3
    if ($r.StatusCode -eq 200) { $ok = $true; break }
  } catch { }
}
if (-not $ok) { Write-Host "接口桩没起来，先看 e2e/out/server.err"; Stop-Stub; exit 2 }

$env:E2E_API_BASE = "http://127.0.0.1:8000"
$env:E2E_OUT = $OutDir.Replace([char]92, [char]47)
$env:E2E_COPY_STATE = "1"
Push-Location $Repo
try {
  node e2e/automator_e2e.js 2>&1 | Tee-Object -FilePath (Join-Path $OutDir "e2e-run.log")
  $code = $LASTEXITCODE
} finally {
  Pop-Location
  Stop-Stub
  Remove-Item $DbPath -Force -ErrorAction SilentlyContinue
}
Write-Host ("exit=" + $code)
exit $code