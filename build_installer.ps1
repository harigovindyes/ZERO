param(
    [string]$InnoSetupCompiler = ""
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

if (-not $InnoSetupCompiler) {
    $candidates = @(
        (Get-Command ISCC.exe -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -First 1),
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
    ) | Where-Object { $_ -and (Test-Path $_) }
    $InnoSetupCompiler = $candidates | Select-Object -First 1
}

if (-not $InnoSetupCompiler -or -not (Test-Path $InnoSetupCompiler)) {
    throw "Inno Setup 6 compiler not found. Install Inno Setup 6 or pass -InnoSetupCompiler."
}

$env:ZERO_DIAGNOSTIC = "0"
$productionDist = "$root\dist\ZERO-InstallerBuild"
$productionWork = "$root\build\ZERO-InstallerBuild"
& python -B -m PyInstaller --clean --noconfirm --distpath $productionDist --workpath $productionWork "$root\ZERO.spec"
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller production build failed with exit code $LASTEXITCODE."
}

$version = (Select-String -Path "$root\version.py" -Pattern '^\s*VERSION\s*=\s*"([^"]+)"').Matches.Groups[1].Value
if (-not $version) {
    throw "Could not read VERSION from version.py."
}
if (-not (Test-Path "$productionDist\ZERO\ZERO.exe")) {
    throw "Production PyInstaller build is missing: dist\ZERO-InstallerBuild\ZERO\ZERO.exe"
}
if (-not (Test-Path "$root\assets\zero.ico")) {
    throw "ZERO icon is missing: assets\zero.ico"
}

& $InnoSetupCompiler "/DAppVersion=$version" "$root\ZERO.iss"
if ($LASTEXITCODE -ne 0) {
    throw "Inno Setup compiler failed with exit code $LASTEXITCODE."
}

Write-Host "Installer: $root\output\ZERO-$version-Setup-x64.exe"
