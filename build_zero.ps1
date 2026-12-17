param(
    [switch]$Diagnostic
)

$ErrorActionPreference = "Stop"

$env:ZERO_DIAGNOSTIC = if ($Diagnostic) { "1" } else { "0" }
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

python -B -m PyInstaller --clean --noconfirm "$root\ZERO.spec"
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed with exit code $LASTEXITCODE."
}

if ($Diagnostic) {
    Write-Host "Diagnostic build: $root\dist\ZERO-Diagnostic\ZERO-Diagnostic.exe"
} else {
    $buildOutput = Join-Path $root "dist\ZERO"
    $installRoot = Join-Path $env:LOCALAPPDATA "Programs\ZERO"
    $installedExe = Join-Path $installRoot "ZERO.exe"
    $running = Get-Process -Name ZERO -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -and $_.Path -ieq $installedExe }
    if ($running) {
        throw "Close the installed ZERO app before deploying this build, then run build_zero.ps1 again."
    }

    $programsRoot = Split-Path -Parent $installRoot
    New-Item -ItemType Directory -Path $programsRoot -Force | Out-Null
    $stage = "$installRoot.stage-$PID"
    $backup = "$installRoot.previous-$PID"
    try {
        New-Item -ItemType Directory -Path $stage -Force | Out-Null
        Copy-Item -Path (Join-Path $buildOutput "*") -Destination $stage -Recurse -Force

        if (Test-Path $installRoot) {
            Move-Item -LiteralPath $installRoot -Destination $backup
        }
        try {
            Move-Item -LiteralPath $stage -Destination $installRoot
        } catch {
            if (Test-Path $backup) {
                Move-Item -LiteralPath $backup -Destination $installRoot
            }
            throw
        }
        if (Test-Path $backup) {
            Remove-Item -LiteralPath $backup -Recurse -Force
        }
    } finally {
        if (Test-Path $stage) {
            Remove-Item -LiteralPath $stage -Recurse -Force
        }
    }

    $shell = New-Object -ComObject WScript.Shell
    $icon = Join-Path $installRoot "_internal\assets\zero.ico"
    $desktop = [Environment]::GetFolderPath([Environment+SpecialFolder]::DesktopDirectory)
    $startMenu = [Environment]::GetFolderPath([Environment+SpecialFolder]::Programs)
    $legacyTargets = @(
        (Join-Path $root "dist\ZERO\ZERO.exe"),
        (Join-Path $root "dist\ZERO-InstallerBuild\ZERO\ZERO.exe")
    )
    $targetPaths = @($installedExe) + $legacyTargets
    $shortcutFiles = @()
    foreach ($folder in @($desktop, $startMenu)) {
        if (Test-Path $folder) {
            $shortcutFiles += Get-ChildItem -LiteralPath $folder -Filter "*.lnk" -Recurse -ErrorAction SilentlyContinue
        }
    }
    foreach ($shortcutFile in $shortcutFiles) {
        $shortcut = $shell.CreateShortcut($shortcutFile.FullName)
        if ($targetPaths -contains $shortcut.TargetPath) {
            $shortcut.TargetPath = $installedExe
            $shortcut.WorkingDirectory = $installRoot
            $shortcut.IconLocation = "$icon,0"
            $shortcut.Save()
        }
    }

    foreach ($shortcutPath in @(
        (Join-Path $desktop "ZERO.lnk"),
        (Join-Path $startMenu "ZERO.lnk")
    )) {
        $shortcut = $shell.CreateShortcut($shortcutPath)
        $shortcut.TargetPath = $installedExe
        $shortcut.WorkingDirectory = $installRoot
        $shortcut.IconLocation = "$icon,0"
        $shortcut.Save()
    }

    Write-Host "Updated executable: $installedExe"
    Write-Host "Updated desktop and Start Menu shortcuts to the installed build."
}
