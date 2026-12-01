$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $ProjectRoot

python -m pip install -e ".[test,build]"
python -m pytest

python -m PyInstaller `
  --noconfirm `
  --clean `
  --onefile `
  --windowed `
  --name "MetaVision-TimeDesk" `
  --add-data "assets;assets" `
  --icon "assets\timedesk.ico" `
  src\timedesk\app.py

Write-Host "Build hoàn tất: dist\MetaVision-TimeDesk.exe"

