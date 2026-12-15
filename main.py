"""Lumina — entry point.

    python main.py            # choose an image
    python main.py photo.jpg  # open a photo straight into the full-screen viewer
"""

from __future__ import annotations

import sys
import traceback

def _fatal(message: str) -> None:
    """Last-resort dialog for a windowed build that has no console."""
    title = "Lumina"
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, title, 0x10)
    except Exception:
        pass


def _run() -> int:
    from PyQt6.QtGui import QFont
    from PyQt6.QtWidgets import QApplication

    from lumina import __version__, native
    from lumina.icons import make_app_icon
    from lumina.theme import base_qss, pick_ui_font
    from lumina.window import MainWindow

    native.set_app_user_model_id()

    app = QApplication(sys.argv)
    app.setApplicationName("Lumina")
    app.setApplicationDisplayName("Lumina")
    app.setApplicationVersion(__version__)
    app.setOrganizationName("Lumina")
    app.setDesktopFileName("Lumina")
    app.setStyle("Fusion")

    family = pick_ui_font()
    font = QFont(family)
    font.setPointSizeF(9.75)
    app.setFont(font)
    app.setStyleSheet(base_qss(family))
    app.setWindowIcon(make_app_icon())

    app.lastWindowClosed.connect(lambda: print("last window closed", flush=True))
    app.aboutToQuit.connect(lambda: print("event loop quit", flush=True))

    window = MainWindow()
    window.start(sys.argv[1] if len(sys.argv) > 1 else None)

    return app.exec()


def main() -> int:
    if len(sys.argv) == 3 and sys.argv[1] == "--cleanup-update":
        from lumina.update_files import remove_after_setup

        return 0 if remove_after_setup(sys.argv[2]) else 1

    if sys.argv[1:2] == ["--thumbnail"]:
        from lumina.thumbnail import main as render_thumbnail

        return render_thumbnail(sys.argv[2:])

    from lumina import log

    log_file = log.install()
    if "--uninstall" in sys.argv[1:]:
        # Registered in Windows' "Apps & features" as `Lumina.exe --uninstall`.
        from lumina.setup.ui import run_uninstaller

        return run_uninstaller(silent="--silent" in sys.argv[1:])
    try:
        code = _run()
    except Exception:
        traceback.print_exc()
        _fatal(
            "Lumina hit an unexpected error and has to stop.\n\n"
            f"Details were written to:\n{log_file}"
        )
        return 1
    print(f"[{log_file}] exited with code {code}", flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
