"""Run the native HyperBowl editor."""
import argparse
from pathlib import Path
import sys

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
    if args.project:
        window.workflow.open_path(args.project)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
