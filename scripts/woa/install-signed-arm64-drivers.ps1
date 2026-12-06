<#
.SYNOPSIS
    Download, verify, and install official vendor-signed Windows ARM64 drivers for Sunshine.
.DESCRIPTION
    Installs only official vendor-signed ARM64 drivers (no test-signing or unsigned binaries):
      - ViGEmBus v1.22.0 (Xbox 360 / DualShock 4 virtual gamepad)
      - usbip-win2 v0.9.8.1 ARM64 (DualSense adaptive trigger / audio haptics over USB/IP)
    For virtual displays on Snapdragon / WoA without test-signing, use the separate
    signed ARM64 Virtual-Display-Driver project printed by this script.
#>
[CmdletBinding()]
param(
    [switch]$Gamepad,
    [switch]$Usbip,
    [switch]$All
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$osArch = [System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString()
if ($osArch -ne 'Arm64') {
    throw "This helper is intended for Windows ARM64 (detected: $osArch)."
}

if (-not ($Gamepad -or $Usbip -or $All)) {
    Write-Host 'Usage:' -ForegroundColor Cyan
    Write-Host '  .\install-signed-arm64-drivers.ps1 -Gamepad   # Install signed ViGEmBus v1.22.0 (ARM64)'
    Write-Host '  .\install-signed-arm64-drivers.ps1 -Usbip     # Install signed usbip-win2 v0.9.8.1 (ARM64)'
    Write-Host '  .\install-signed-arm64-drivers.ps1 -All       # Install both signed ARM64 drivers'
    Write-Host ''
    Write-Host 'Virtual Display (Optional, external signed ARM64 VDD):' -ForegroundColor Yellow
    Write-Host '  https://github.com/VirtualDrivers/Virtual-Display-Driver/releases'
    Write-Host '  (Choose the ARM64 driver package if you need a virtual display without enabling test-signing.)'
    exit 0
}

$principal = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Please run this script in an elevated (Administrator) PowerShell terminal.'
}

$cacheDir = Join-Path $env:TEMP 'sunshine-woa-drivers'
New-Item -ItemType Directory -Force -Path $cacheDir | Out-Null

function Install-SignedPackage {
    param(
        [string]$Name,
        [string]$Url,
        [string]$FileName,
        [string]$ExpectedSha256 = '',
        [string[]]$ExpectedSubjectPatterns,
        [string[]]$SilentArgs
    )

    $dest = Join-Path $cacheDir $FileName
    Write-Host "==> Downloading $Name ($FileName)..." -ForegroundColor Cyan
    Invoke-WebRequest -Uri $Url -OutFile $dest -UseBasicParsing

    if ($ExpectedSha256) {
        $actual = (Get-FileHash -LiteralPath $dest -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($actual -ne $ExpectedSha256.ToLowerInvariant()) {
            Remove-Item -LiteralPath $dest -Force -ErrorAction SilentlyContinue
            throw "$Name SHA-256 mismatch! Expected $ExpectedSha256, got $actual"
        }
        Write-Host "    SHA-256 verified: $actual" -ForegroundColor Green
    }

    $sig = Get-AuthenticodeSignature -LiteralPath $dest
    if ($sig.Status.ToString() -ne 'Valid') {
        throw "$Name Authenticode signature is not Valid: $($sig.Status) ($($sig.StatusMessage))"
    }
    $subject = $sig.SignerCertificate.Subject
    $matched = $false
    foreach ($pat in $ExpectedSubjectPatterns) {
        if ($subject -match $pat) { $matched = $true; break }
    }
    if (-not $matched) {
        throw "$Name signer mismatch: $subject"
    }
    Write-Host "    Signature verified: $subject" -ForegroundColor Green

    Write-Host "==> Running installer..." -ForegroundColor Cyan
    $proc = Start-Process -FilePath $dest -ArgumentList $SilentArgs -Wait -NoNewWindow -PassThru
    Write-Host "    Exit code: $($proc.ExitCode)"
    if ($proc.ExitCode -notin @(0, 3010, 1641)) {
        throw "$Name installer failed with exit code $($proc.ExitCode)"
    }
    if ($proc.ExitCode -in @(3010, 1641)) {
        Write-Warning "$Name requests a reboot to finish driver activation."
    }
}

if ($Gamepad -or $All) {
    Install-SignedPackage `
        -Name 'ViGEmBus v1.22.0' `
        -Url 'https://github.com/nefarius/ViGEmBus/releases/download/v1.22.0/ViGEmBus_1.22.0_x64_x86_arm64.exe' `
        -FileName 'ViGEmBus_1.22.0_x64_x86_arm64.exe' `
        -ExpectedSha256 '89220a7865076b342892f98865f3499fb7c4cfd673159e89d352c360fd014c6a' `
        -ExpectedSubjectPatterns @('Nefarius') `
        -SilentArgs @('/quiet', '/norestart')
}

if ($Usbip -or $All) {
    Install-SignedPackage `
        -Name 'usbip-win2 v0.9.8.1 (ARM64)' `
        -Url 'https://github.com/vadimgrn/usbip-win2/releases/download/v.0.9.8.1/USBip-0.9.8.1-arm64.exe' `
        -FileName 'USBip-0.9.8.1-arm64.exe' `
        -ExpectedSubjectPatterns @('Vadim Grinko', 'Open Source Developer', 'usbip') `
        -SilentArgs @('/VERYSILENT', '/NORESTART', '/SUPPRESSMSGBOXES')
}

Write-Host ''
Write-Host 'Done! Note on Virtual Display:' -ForegroundColor Green
Write-Host '  ZakoVDD does not publish a signed ARM64 release. If you need a virtual monitor without'
Write-Host '  enabling Windows test-signing, download the signed ARM64 Virtual-Display-Driver from:'
Write-Host '  https://github.com/VirtualDrivers/Virtual-Display-Driver/releases'
