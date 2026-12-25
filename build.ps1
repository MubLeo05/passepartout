# Baut dist\Passepartout.exe
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
python -m PyInstaller --noconfirm --clean --onefile --windowed --name Passepartout `
    --icon assets/icon.ico --add-data "assets/icon.ico;assets" start.py
if ($LASTEXITCODE) { exit $LASTEXITCODE }
