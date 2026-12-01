#!/usr/bin/env bash
set -euo pipefail

export WINEARCH=win64
export WINEPREFIX=/tmp/timedesk-wine
export WINEDEBUG=-all
export WINEDLLOVERRIDES=winemenubuilder.exe=d

mkdir -p /tmp/python-package "$WINEPREFIX/drive_c" /src/build/windows /src/dist/windows
unzip -q /src/scripts/python.3.12.8.nupkg 'tools/*' -d /tmp/python-package
mv /tmp/python-package/tools "$WINEPREFIX/drive_c/Python312"

win_python="$WINEPREFIX/drive_c/Python312/python.exe"
wine_runner=(xvfb-run -a /usr/lib/wine/wine64)

"${wine_runner[@]}" "$win_python" --version
"${wine_runner[@]}" "$win_python" -m pip install \
  --no-index --progress-bar off --find-links 'Z:\src\scripts\wheelhouse' \
  openpyxl==3.1.5 PySide6==6.8.1.1 reportlab==4.4.9 pyinstaller==6.11.1

"${wine_runner[@]}" "$win_python" -m PyInstaller \
  --noconfirm \
  --clean \
  --onefile \
  --windowed \
  --name MetaVision-TimeDesk \
  --paths 'Z:\src\src' \
  --add-data 'Z:\src\assets\metavision-logo-restored.png;assets' \
  --add-data 'Z:\src\assets\metavision-app-icon.png;assets' \
  --add-data 'Z:\src\assets\DejaVuSans.ttf;assets' \
  --add-data 'Z:\src\assets\DejaVuSans-Bold.ttf;assets' \
  --add-data 'Z:\src\assets\LICENSE-DejaVu.txt;assets' \
  --add-data 'Z:\src\assets\master-data.json;assets' \
  --add-data 'Z:\src\assets\icons;assets\icons' \
  --icon 'Z:\src\assets\timedesk.ico' \
  --distpath 'Z:\src\dist\windows' \
  --workpath 'Z:\src\build\windows' \
  --specpath 'Z:\src\build' \
  'Z:\src\src\timedesk\app.py'
