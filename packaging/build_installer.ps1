param(
    [string]$Version = "2.0.0",
    [string]$OutputRoot = "",
    [string]$PythonExe = "python",
    [string]$Iscc = "",
    [switch]$SkipPortable,
    [string]$CertificatePath = "",
    [string]$SignTool = "signtool"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
if (-not $OutputRoot) { $OutputRoot = Join-Path $Root "dist" }
$Stage = Join-Path $OutputRoot "LuHui播放器"
$Iss = Join-Path $PSScriptRoot "installer.iss"
New-Item -ItemType Directory -Path $OutputRoot -Force | Out-Null

if (-not $SkipPortable) {
    & $PythonExe (Join-Path $PSScriptRoot "build_portable.py") --output-dir $OutputRoot
    if ($LASTEXITCODE -ne 0) { throw "便携包构建失败（退出码 $LASTEXITCODE）" }
}
if (-not (Test-Path (Join-Path $Stage "SHA256SUMS.txt"))) {
    throw "便携目录未就绪或缺 SHA256SUMS.txt：$Stage"
}

if (-not $Iscc) {
    $cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($cmd) { $Iscc = $cmd.Source }
    elseif (Test-Path "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") {
        $Iscc = "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
    }
    elseif (Test-Path "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe") {
        $Iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
    }
}
if (-not $Iscc -or -not (Test-Path $Iscc)) {
    throw "未找到 Inno Setup 6 编译器 ISCC.exe。请使用 Inno Setup 6.5.4（经典许可允许商业应用）或已购商业授权的新版，再重跑本脚本（不会伪造安装包）。"
}
# 商业发布门禁：Inno Setup 6.7.4 实测 ISCC 横幅打印 Non-commercial use only；除非你已购买商业授权并明确改脚本，否则拒绝编译
$banner = (& $Iscc 2>&1 | Out-String)
if ($banner -match "Non-commercial use only") {
    throw "当前 ISCC 标为非商用版（Non-commercial use only）。商业发行请改用 Inno Setup 6.5.4（许可明确允许 commercial applications），或购买新版商业授权并自行移除本门禁。"
}

& $Iscc /DAppVersion=$Version "/DSourceDir=$Stage" "/DOutputDir=$OutputRoot" $Iss
if ($LASTEXITCODE -ne 0) { throw "ISCC 编译失败（退出码 $LASTEXITCODE）" }

$SetupExe = Join-Path $OutputRoot "LuHuiPlayer-Setup-$Version.exe"
if (-not (Test-Path $SetupExe)) { throw "安装器产物未生成：$SetupExe" }

if ($CertificatePath) {
    & $SignTool sign /fd SHA256 /f $CertificatePath $SetupExe
    if ($LASTEXITCODE -ne 0) { throw "安装器签名失败" }
    & $SignTool verify /pa $SetupExe
    if ($LASTEXITCODE -ne 0) { throw "安装器签名验证失败" }
}

$Hash = (Get-FileHash -Algorithm SHA256 $SetupExe).Hash.ToLowerInvariant()
"$Hash  $(Split-Path $SetupExe -Leaf)" | Set-Content -Encoding ascii "$SetupExe.sha256"
Write-Host "[OK] 安装器就绪：$SetupExe (SHA256=$Hash)"
