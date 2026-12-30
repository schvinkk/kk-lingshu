# 灵素 Lingshu 一键安装脚本（Windows PowerShell）
# 功能：在仓库目录下创建独立虚拟环境 .venv，安装依赖与灵素，并运行环境自检。
# 不会修改系统 Python；不想用时删除 .venv 即可。
# 用法（在仓库目录打开 PowerShell）：
#   powershell -ExecutionPolicy Bypass -File scripts\install.ps1
# 如果下载慢，可先设置镜像：
#   $env:PIP_INDEX_URL = "https://pypi.tuna.tsinghua.edu.cn/simple"

$ErrorActionPreference = "Stop"

$RepoDir = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $RepoDir
Write-Host "仓库目录：$RepoDir"

function Test-PythonVersion {
    param([string]$Exe)
    try {
        & $Exe -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" *> $null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    }
}

$PythonExe = $null
foreach ($candidate in @("py -3.12", "py -3.11", "py -3.10", "py -3", "python", "python3")) {
    $parts = $candidate.Split(" ")
    $exe = Get-Command $parts[0] -ErrorAction SilentlyContinue
    if ($null -eq $exe) { continue }
    # 验证版本：py 启动器需传 -3.x 参数；普通 python 直接跑
    try {
        if ($parts.Length -gt 1) {
            & $parts[0] $parts[1] -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" *> $null
        } else {
            & $parts[0] -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" *> $null
        }
        if ($LASTEXITCODE -eq 0) { $PythonExe = $candidate; break }
    } catch { }
}

if ($null -eq $PythonExe) {
    Write-Host "[错误] 找不到 Python 3.9 及以上。请先从 https://www.python.org/downloads/ 安装 Python（安装时勾选 Add Python to PATH），再重试。" -ForegroundColor Red
    exit 1
}
Write-Host "使用 Python：$PythonExe"

$VenvDir = Join-Path $RepoDir ".venv"
if (-not (Test-Path $VenvDir)) {
    Write-Host "[1/4] 创建虚拟环境 .venv ..."
    if ($PythonExe -like "py *") {
        $ver = $PythonExe.Split(" ")[1]
        & py $ver -m venv $VenvDir
    } else {
        & $PythonExe -m venv $VenvDir
    }
} else {
    Write-Host "[1/4] 复用已有虚拟环境 .venv"
}

$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "[错误] 虚拟环境创建失败：$VenvPython 不存在" -ForegroundColor Red
    exit 1
}

Write-Host "[2/4] 升级 pip ..."
& $VenvPython -m pip install --upgrade pip | Out-Null

Write-Host "[3/4] 安装灵素及依赖（首次较慢，请耐心等待）..."
$Wheel = $env:LINGSHU_WHEEL
if ($Wheel -and (Test-Path $Wheel)) {
    & $VenvPython -m pip install $Wheel
} else {
    & $VenvPython -m pip install -e $RepoDir
}
if ($LASTEXITCODE -ne 0) {
    Write-Host "[错误] 安装失败。可尝试设置国内镜像后重试：" -ForegroundColor Red
    Write-Host '  $env:PIP_INDEX_URL = "https://pypi.tuna.tsinghua.edu.cn/simple"'
    exit 1
}

Write-Host "[4/4] 环境自检 ..."
$LingshuExe = Join-Path $VenvDir "Scripts\lingshu.exe"
& $LingshuExe doctor
if ($LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Host "[提示] 部分在线接口不可达，不影响本地处方分析（lingshu rx run）。网络恢复后可重新运行 doctor。" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "安装完成。以后每次使用前先激活虚拟环境：" -ForegroundColor Green
Write-Host "   .\.venv\Scripts\Activate.ps1"
Write-Host ""
Write-Host "开始体验："
Write-Host "   lingshu --version"
Write-Host '   lingshu np demo --disease "diabetic nephropathy" --out .\out'
Write-Host "   lingshu rx demo --out .\rx_out"
Write-Host "   lingshu ui"
Write-Host ""
Write-Host "完整使用说明见：$RepoDir\使用说明.md"