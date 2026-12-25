<#
.SYNOPSIS
    Silently installs the built Windows NSIS .exe installer, runs the packaged Electron
    desktop QA suite (including bundled RapidOCR verification), and cleanly uninstalls it.

.EXAMPLE
    pwsh desktop/scripts/verify_win_installer.ps1 -InstallerPath desktop/dist/RWA-Statutory-Audit-windows-x64.exe
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$InstallerPath
)

$ErrorActionPreference = "Stop"

$resolvedInstaller = (Resolve-Path $InstallerPath).Path
# The one-click installer may name its folder after the package rather than the product
$installDirs = "rwa-statutory-audit-desktop", "RWA Statutory Audit" |
    ForEach-Object { Join-Path $env:LOCALAPPDATA "Programs\$_" }
function Find-InstallDir {
    $installDirs | Where-Object { Test-Path (Join-Path $_ "RWA Statutory Audit.exe") } | Select-Object -First 1
}

Write-Host "Installing silently: $resolvedInstaller"
$proc = Start-Process -FilePath $resolvedInstaller -ArgumentList "/S" -Wait -PassThru
if ($proc.ExitCode -ne 0) {
    throw "NSIS silent install failed with exit code $($proc.ExitCode)"
}

# Wait up to 30s for NSIS child installer to finish extracting
$deadline = (Get-Date).AddSeconds(30)
while (-not ($installDir = Find-InstallDir) -and (Get-Date) -lt $deadline) {
    Start-Sleep -Milliseconds 500
}
if (-not $installDir) {
    throw "Installed executable not found under any of: $($installDirs -join ', ')"
}
$appExe = Join-Path $installDir "RWA Statutory Audit.exe"
$uninstaller = Join-Path $installDir "Uninstall RWA Statutory Audit.exe"

try {
    $env:RWA_QA_PACKAGED_APP = $appExe
    $env:RWA_QA_REQUIRE_PACKAGED = "1"
    $env:RWA_QA_REQUIRE_OCR = "1"
    Write-Host "Running packaged Electron desktop QA against: $appExe"
    npm --prefix frontend run test:desktop
    if ($LASTEXITCODE -ne 0) {
        throw "Desktop QA suite failed with exit code $LASTEXITCODE"
    }
}
finally {
    if (Test-Path $uninstaller) {
        Write-Host "Uninstalling silently: $uninstaller"
        $uproc = Start-Process -FilePath $uninstaller -ArgumentList "/S" -Wait -PassThru
        if ($uproc.ExitCode -ne 0) {
            throw "NSIS silent uninstall failed with exit code $($uproc.ExitCode)"
        }
        $uDeadline = (Get-Date).AddSeconds(30)
        while ((Test-Path $appExe) -and (Get-Date) -lt $uDeadline) {
            Start-Sleep -Milliseconds 500
        }
        if (Test-Path $appExe) {
            throw "Executable still present after uninstall: $appExe"
        }
    }
}

Write-Host "Windows NSIS installer verification passed."
