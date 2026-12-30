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
Exec=${DIR}/venv/bin/python ${DIR}/main.py
Icon=${DIR}/assets/edit-logo.png
StartupWMClass=edit-editor
Terminal=false
Categories=Utility;TextEditor;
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

