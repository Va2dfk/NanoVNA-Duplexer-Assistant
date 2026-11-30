$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

python -m pip install -r requirements.txt
python -m pip install -r requirements-build.txt

if (-not (Test-Path "assets\app_icon.ico")) {
    python scripts\make_icon.py
}

python -m PyInstaller --clean --noconfirm packaging\NanoVNADuplexerAssistant.spec
Write-Host "EXE build complete: dist\NanoVNA Duplexer Assistant\NanoVNADuplexerAssistant.exe"
