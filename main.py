import os
import sys
from pathlib import Path

BASE_DIR=Path(__file__).resolve().parent
ICON_PATH=BASE_DIR / "assets" / "edit-logo.png"


def _resolve_python_executable() -> Path:
    venv_python=BASE_DIR / "venv" / "bin" / "python"
    if venv_python.exists():
        return venv_python
    return Path(sys.executable).resolve()


def ensure_desktop_file() -> Path | None:
    if not sys.platform.startswith("linux"):
        return None

    applications_dir=Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "applications"
    desktop_file=applications_dir / "edit-editor.desktop"
    if desktop_file.exists():
        return desktop_file

    python_exec=_resolve_python_executable()
    main_script=BASE_DIR / "main.py"
    icon_entry=f"Icon={ICON_PATH}\n" if ICON_PATH.exists() else ""

    content=(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Edit-Editor\n"
        f"Exec={python_exec} {main_script} %F\n"
        f"{icon_entry}"
        "StartupWMClass=edit-editor\n"
        "Terminal=false\n"
        "Categories=Utility;TextEditor;\n"
        "MimeType=text/plain;text/x-python;application/x-shellscript;text/markdown;application/json;text/html;text/css;application/javascript;application/xml;\n"
    )


    try:
        applications_dir.mkdir(parents=True, exist_ok=True)
        temp_file=desktop_file.with_suffix(".desktop.tmp")
        temp_file.write_text(content, encoding="utf-8")
        temp_file.replace(desktop_file)
    except OSError as exc:
        print(f"Warning: could not create desktop entry at {desktop_file}: {exc}", file=sys.stderr)
        return None

    return desktop_file


def main():
    if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help"):
        print("Edit — a gedit-style PyQt6 text editor")
        print("Usage: python main.py [files...]")
        print("AI: set OPENCODE_API_KEY or configure a key in AI Settings.")
        return 0
    if len(sys.argv) > 1 and sys.argv[1] in ("-V", "--version"):
        print("Edit-Editor 1.0")
        return 0
    try:
        from PyQt6.QtGui import QFont, QIcon
        from PyQt6.QtWidgets import QApplication
        from PyQt6 import QtSvg
    except ImportError as exc:
        print("Edit-Editor requires PyQt6 (including QtSvg).", file=sys.stderr)
        print("Install dependencies with: python -m pip install -r requirements.txt", file=sys.stderr)
        print(
            "PySide6 fallback note: this build targets PyQt6. If PyQt6 is unavailable on your platform, "
            "install PySide6 and adapt the PyQt6 imports (pyqtSignal/pyqtSlot -> Signal/Slot and enum access) "
            "or use a platform with PyQt6 wheels.",
            file=sys.stderr,
        )
        print("Import error: %s" % exc, file=sys.stderr)
        return 1
    try:
        from edit_editor.config import Config
        from edit_editor.window import MainWindow
    except ImportError as exc:
        print("Could not load Edit-Editor modules: %s" % exc, file=sys.stderr)
        print("Run from the project folder and install requirements: python -m pip install -r requirements.txt", file=sys.stderr)
        return 1

    ensure_desktop_file()

    app=QApplication(sys.argv)
    app.setApplicationName("Edit The Best Text-Editor Ever!")
    app.setApplicationDisplayName("Edit The Best Text-Editor Ever!")
    app.setOrganizationName("Edit The Best Text-Editor Ever!")
    app.setDesktopFileName("edit-editor")

    app.setStyle("Fusion")

    if ICON_PATH.exists():
        app_icon=QIcon(str(ICON_PATH))
        app.setWindowIcon(app_icon)
    else:
        app_icon=None
        print(f"Warning: icon not found at {ICON_PATH}", file=sys.stderr)

    try:
        font=QFont()
        font.setPointSize(10)
        app.setFont(font)
    except Exception:
        pass

    config=Config()
    files=[arg for arg in sys.argv[1:] if not arg.startswith("-")]
    window=MainWindow(config, files=files)
    if app_icon is not None:
        window.setWindowIcon(app_icon)
    window.show_window()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

