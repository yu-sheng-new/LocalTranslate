# ================================================
#  LocalTranslate 一键安装脚本
#  作用：装依赖 -> 下翻译模型 -> 部署服务 -> 开机自启
# ================================================
$ErrorActionPreference = 'Continue'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$dest = Join-Path $env:LOCALAPPDATA 'LocalTranslate'

function Line($t) { Write-Host ''; Write-Host "== $t" -ForegroundColor Cyan }

Line "1/6 部署文件到 $dest"
New-Item -ItemType Directory -Force -Path $dest | Out-Null
foreach ($f in @('server.py','glossary.json','memory.jsonl','install_model.py','import_terms.py')) {
    $src = Join-Path $here $f
    if (Test-Path $src) { Copy-Item $src $dest -Force; Write-Host "   复制 $f" }
}

Line "2/6 检查 Python"
$py = $null
foreach ($cand in @('python','py')) {
    try {
        $v = & $cand --version 2>&1
        if ($LASTEXITCODE -eq 0) { $py = $cand; Write-Host "   找到 $cand : $v"; break }
    } catch {}
}
if (-not $py) {
    Write-Host ''
    Write-Host "未检测到 Python！" -ForegroundColor Red
    Write-Host "请先安装（勾选 Add Python to PATH）: https://www.python.org/downloads/" -ForegroundColor Yellow
    Read-Host '装好后按回车退出'
    exit 1
}

Line "3/6 安装依赖（可能几分钟）"
$mirror = 'https://pypi.tuna.tsinghua.edu.cn/simple'
& $py -m pip install --upgrade pip --quiet 2>&1 | Out-Null
& $py -m pip install argostranslate ctranslate2 sentencepiece --quiet -i $mirror 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "   清华镜像失败，改用官方源重试..." -ForegroundColor Yellow
    & $py -m pip install argostranslate ctranslate2 sentencepiece --quiet 2>&1 | Out-Null
}
& $py -c "import argostranslate, ctranslate2; print('   依赖 OK')"

Line "4/6 下载翻译模型（约 100MB）"
Push-Location $dest
& $py install_model.py
Pop-Location

Line "5/6 配置开机自启"
$startup = [Environment]::GetFolderPath('Startup')
$pythonw = $null
try {
    $pyPath = (Get-Command python).Source
    $pythonw = Join-Path (Split-Path $pyPath) 'pythonw.exe'
} catch {}
if (-not (Test-Path $pythonw)) { $pythonw = $py }
$vbs = Join-Path $startup 'LocalTranslate.vbs'
$line = 'CreateObject("WScript.Shell").Run """' + $pythonw + '"" ""' + (Join-Path $dest 'server.py') + '""", 0, False'
[IO.File]::WriteAllText($vbs, $line + "`r`n", (New-Object System.Text.UTF8Encoding($false)))
Write-Host "   已创建 $vbs"

Line "6/6 启动服务并自检"
Get-Process pythonw, python -ErrorAction SilentlyContinue |
    Where-Object { $_.Path -like '*python*' } | Out-Null
Start-Process -FilePath $pythonw -ArgumentList ('"' + (Join-Path $dest 'server.py') + '"') -WindowStyle Hidden
Start-Sleep -Seconds 10
try {
    $r = Invoke-RestMethod -Uri 'http://127.0.0.1:8787/health' -TimeoutSec 10
    Write-Host "   服务正常: $($r.service) / $($r.engine)" -ForegroundColor Green
} catch {
    Write-Host "   服务没起来，请手动运行: python `"$dest\server.py`"" -ForegroundColor Red
}

Write-Host ''
Write-Host '================ 安装完成 ================' -ForegroundColor Green
Write-Host '还差最后两步（在 Discord 上）：'
Write-Host '  1) 安装 BetterDiscord（https://betterdiscord.app）'
Write-Host '  2) 把 LocalTranslate.plugin.js 放进下面这个目录，然后重启 Discord：'
Write-Host "     $env:APPDATA\BetterDiscord\plugins" -ForegroundColor Yellow
Write-Host ''
Write-Host "服务目录: $dest"
Write-Host "日志:     $dest\requests.log"
Write-Host ''
Read-Host '按回车退出'