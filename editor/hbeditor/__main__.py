"""Run the native HyperBowl editor."""
import argparse
from pathlib import Path
import sys
from PySide6.QtCore import QTimer

from PySide6.QtGui import QSurfaceFormat
from PySide6.QtWidgets import QApplication

from .viewport.widget import surface_format
from .views.window import MainWindow


def main() -> int:
    parser = argparse.ArgumentParser(description="HyperBowl Arcade Edition Level Editor")
    parser.add_argument("project", nargs="?", type=Path, help="Open a .hbproj file")
    args = parser.parse_args()
    QSurfaceFormat.setDefaultFormat(surface_format())
    app = QApplication([sys.argv[0]])
    app.setStyle("Fusion")
    app.setOrganizationName("HyperBowlEditor")
    app.setApplicationName("HyperBowl Level Editor")
    window = MainWindow()
    window.restore_layout()

    def report(kind, error, trace) -> None:
        """An unexpected error: say so and keep a copy of the work, instead of failing silently."""
        sys.__excepthook__(kind, error, trace)
        if issubclass(kind, KeyboardInterrupt):
            return
        window.workflow.autosave()
        window.note(f"Something went wrong ({kind.__name__}: {error}). Undo the last step, and save under a new name.")

    sys.excepthook = report
    app.aboutToQuit.connect(window.workflow.normal_close)
    if args.project:
        window.workflow.open_path(args.project)
    window.show()

    def start() -> None:
        recovered = window.workflow.recover_autosave()
        if not recovered and not args.project and window.document.project.backend == "demo":
            window.workflow.new_blank(ask=False)  # start ready to build (stays on the demo without the game)

    QTimer.singleShot(0, start)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
