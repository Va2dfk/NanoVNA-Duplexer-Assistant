$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

if (-not (Test-Path "dist\NanoVNA Duplexer Assistant\NanoVNADuplexerAssistant.exe")) {
    powershell -ExecutionPolicy Bypass -File scripts\build_exe.ps1
}

$iscc = Get-Command ISCC.exe -ErrorAction SilentlyContinue
if (-not $iscc) {
    $candidates = @(
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
    )
    foreach ($candidate in $candidates) {
        if (Test-Path $candidate) {
            $iscc = Get-Item $candidate
            break
        }
    }
}

if (-not $iscc) {
    throw "Inno Setup ISCC.exe introuvable. Installe Inno Setup 6, puis relance scripts\build_setup.ps1."
}

& $iscc.FullName packaging\inno\NanoVNADuplexerAssistant.iss
Write-Host "Setup build complete: installer-output\NanoVNA-Duplexer-Assistant-Setup.exe"
