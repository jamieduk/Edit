#!/usr/bin/env bash
set -e

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

DESKTOP_FILE="$HOME/.local/share/applications/edit-editor.desktop"
if [ ! -f "$DESKTOP_FILE" ]; then
    mkdir -p "$HOME/.local/share/applications"
    cat <<EOF > "$DESKTOP_FILE"
[Desktop Entry]
Type=Application
Name=Edit-Editor
Exec=/home/jay/Documents/Scripts/AI/Opencode/Projects/DESKTOP-APPS/Edit-Editor/venv/bin/python /home/jay/Documents/Scripts/AI/Opencode/Projects/DESKTOP-APPS/Edit-Editor/main.py %F
Icon=/home/jay/Documents/Scripts/AI/Opencode/Projects/DESKTOP-APPS/Edit-Editor/assets/edit-logo.png
StartupWMClass=edit-editor
Terminal=false
Categories=Utility;TextEditor;
MimeType=text/plain;text/x-python;application/x-shellscript;text/markdown;application/json;text/html;text/css;application/javascript;application/xml;

EOF
    desktop-file-validate "$DESKTOP_FILE"
    update-desktop-database "$HOME/.local/share/applications/" 2>/dev/null || true
fi

if [ ! -x "venv/bin/python" ]; then
    echo "Setting up virtual environment..."
    python3 -m venv venv
    ./venv/bin/python -m pip install --upgrade pip
    ./venv/bin/python -m pip install -r requirements.txt
fi
exec ./venv/bin/python main.py "$@"

