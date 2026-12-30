import sys
from pathlib import Path

BASE_DIR=Path(__file__).resolve().parent
ICON_PATH=BASE_DIR / "assets" / "edit-logo.png"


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

    app=QApplication(sys.argv)
    app.setApplicationName("Edit The Best Text-Editor Ever!")
    app.setApplicationDisplayName("Edit The Best Text-Editor Ever!")
    app.setOrganizationName("Edit The Best Text-Editor Ever!")
    app.setDesktopFileName("Edit The Best Text-Editor Ever!")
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

