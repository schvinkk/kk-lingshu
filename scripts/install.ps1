# 灵素 Lingshu 一键安装脚本（Windows PowerShell）
# 功能：在仓库目录下创建独立虚拟环境 .venv，安装依赖与灵素，并运行环境自检。
# 不会修改系统 Python；不想用时删除 .venv 即可。
#
# 硬性规则：禁止安装在 Windows 的 C 盘系统盘（仓库、.venv、pip 缓存、临时目录、LINGSHU_HOME 都不行）。
# 请先把仓库放到 D: / E: / F: 等非系统盘，再在仓库目录运行本脚本。
# 用法（在仓库目录打开 PowerShell）：
#   powershell -ExecutionPolicy Bypass -File scripts\install.ps1
# 如果下载慢，可先设置镜像：
#   $env:PIP_INDEX_URL = "https://pypi.tuna.tsinghua.edu.cn/simple"

$ErrorActionPreference = "Stop"

function Get-NonCDrive {
    $drives = Get-PSDrive -PSProvider FileSystem -ErrorAction SilentlyContinue | Where-Object {
        $_.Name -and ($_.Name.ToUpper() -ne "C") -and ($_.Free -gt 1GB)
    } | Sort-Object Name
    if ($drives) { return $drives[0] }
    return $null
}

function Assert-NotCDrive {
    param([string]$Path, [string]$Label)
    if ($Path -match '^[Cc]:') {
        Write-Host "[错误] $Label 不能位于 C 盘系统盘：$Path" -ForegroundColor Red
        Write-Host "       灵素禁止安装或写入 C 盘。请将它改到 D: / E: 等非系统盘目录后重试。" -ForegroundColor Yellow
        exit 1
    }
}

$RepoDir = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if ($RepoDir -match '^[Cc]:') {
    $AltDrive = Get-NonCDrive
    if ($null -ne $AltDrive) {
        $ExampleDir = "$($AltDrive.Root.TrimEnd('\'))\Lingshu\kk-lingshu"
        Write-Host "[错误] 灵素禁止安装到 C 盘系统盘：当前仓库位于 $RepoDir" -ForegroundColor Red
        Write-Host "       请把整个仓库文件夹剪切到非系统盘（例如 $ExampleDir），再到新位置运行 scripts\install.ps1。" -ForegroundColor Yellow
    } else {
        Write-Host "[错误] 灵素禁止安装到 C 盘系统盘：当前仓库位于 $RepoDir" -ForegroundColor Red
        Write-Host "       未找到可用的非 C 盘（需要至少 1GB 空间）。请先准备 D: / E: 等非系统盘或外接盘，或使用云主机。" -ForegroundColor Yellow
    }
    exit 1
}
Set-Location $RepoDir
Write-Host "仓库目录：$RepoDir"

# 所有数据/缓存/临时目录都放在仓库所在的非 C 盘，不写入用户 C 盘
$DataHome = if ($env:LINGSHU_HOME) { $env:LINGSHU_HOME } else { Join-Path $RepoDir ".lingshu_home" }
Assert-NotCDrive $DataHome "LINGSHU_HOME"
$PipCache = if ($env:PIP_CACHE_DIR) { $env:PIP_CACHE_DIR } else { Join-Path $RepoDir ".pip-cache" }
Assert-NotCDrive $PipCache "PIP_CACHE_DIR"
$TmpDir = Join-Path $RepoDir ".tmp"
Assert-NotCDrive $TmpDir "临时目录"
New-Item -ItemType Directory -Force -Path $DataHome, $PipCache, $TmpDir | Out-Null
$env:LINGSHU_HOME = $DataHome
$env:PIP_CACHE_DIR = $PipCache
$env:TMP = $TmpDir
$env:TEMP = $TmpDir
Write-Host "数据目录（非 C 盘）：$DataHome"
Write-Host "缓存目录（非 C 盘）：$PipCache"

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
Assert-NotCDrive $VenvDir "虚拟环境 .venv"
if (-not (Test-Path $VenvDir)) {
    Write-Host "[1/4] 创建虚拟环境 .venv（位于非 C 盘）..."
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

# 生成便捷激活脚本：以后打开 PowerShell 只需运行它，环境和目录仍在非 C 盘
$ActivatePath = Join-Path $RepoDir "lingshu_activate.ps1"
$ActivateLines = @(
    "# 自动生成：激活灵素虚拟环境，并将数据/缓存/临时目录保持在非 C 盘",
    "`$env:LINGSHU_HOME = `"$DataHome`"",
    "`$env:PIP_CACHE_DIR = `"$PipCache`"",
    "`$env:TMP = `"$TmpDir`"",
    "`$env:TEMP = `"$TmpDir`"",
    "& `"$VenvDir\Scripts\Activate.ps1`""
)
Set-Content -Path $ActivatePath -Value $ActivateLines -Encoding UTF8

Write-Host ""
Write-Host "安装完成（全部位于非 C 盘：$RepoDir）。以后每次使用前在仓库目录运行：" -ForegroundColor Green
Write-Host "   .\lingshu_activate.ps1"
Write-Host "（或手动：.\.venv\Scripts\Activate.ps1 并保持 LINGSHU_HOME/PIP_CACHE_DIR/TEMP 指向非 C 盘）"
Write-Host ""
Write-Host "开始体验："
Write-Host "   lingshu --version"
Write-Host '   lingshu np demo --disease "diabetic nephropathy" --out .\out'
Write-Host "   lingshu rx demo --out .\rx_out"
Write-Host "   lingshu ui"
Write-Host ""
Write-Host "完整使用说明见：$RepoDir\使用说明.md"
