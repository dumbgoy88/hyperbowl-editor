"""Palette for the native editor widgets."""
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"

STYLE = """
* { font-family: "DejaVu Sans"; }
QMainWindow, QWidget { background: #19232e; color: #dce6ef; }
QMainWindow::separator { background: #101921; width: 4px; height: 4px; }
QMenuBar { background: #151e28; padding: 2px 6px; }
QMenuBar::item { padding: 4px 8px; border-radius: 3px; }
QMenuBar::item:selected, QMenu::item:selected { background: #2a4255; }
QMenu { background: #202d39; border: 1px solid #3c5062; padding: 3px; }
QMenu::item { padding: 5px 28px 5px 13px; }
QMenu::item:disabled, QToolButton:disabled { color: #718294; }
QToolBar { background: #202d39; border: 0; padding: 4px 7px; spacing: 4px; }
QToolBar::separator { width: 1px; background: #3b4a57; margin: 5px 6px; }
QToolButton, QPushButton, QComboBox {
    background: #253443; border: 1px solid #3a4d5e; border-radius: 4px;
    padding: 4px 8px; min-height: 18px;
}
QToolBar QToolButton { padding: 4px 5px; }
QToolButton:hover, QPushButton:hover, QComboBox:hover { background: #30475a; }
QToolButton:checked { background: #234c5b; border-color: #4f98ab; color: #c4f5ff; }
QDockWidget { color: #dce8ef; font-weight: bold; }
QDockWidget::title { background: #263746; text-align: left; padding: 6px 9px; }
QTreeView, QListView, QPlainTextEdit, QScrollArea {
    background: #151f2a; border: 0; selection-background-color: #28596d;
    selection-color: #f4fcff;
}
QTreeView::item, QListView::item { padding: 4px 4px; }
QTreeView::item:hover, QListView::item:hover { background: #233c4e; }
QTreeView::item:selected, QListView::item:selected { background: #28596d; }
QLineEdit, QSpinBox, QDoubleSpinBox {
    background: #121c25; border: 1px solid #405362; border-radius: 3px;
    padding: 3px; selection-background-color: #286181;
}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus { border-color: #58a2ba; }
QPlainTextEdit#stageScript { font-family: "DejaVu Sans Mono"; }
QLabel#propertyTitle { color: #b7eff8; font-size: 15px; font-weight: bold; }
QPushButton#solidToggle {
    font-size: 13px; font-weight: bold; text-align: left; padding: 10px 12px; border-radius: 5px;
}
QPushButton#solidToggle[state="solid"] { background: #1d4430; color: #c3f7d2; border: 2px solid #3fb950; }
QPushButton#solidToggle[state="solid"]:hover { background: #255a3e; }
QPushButton#solidToggle[state="ghost"] { background: #4a2b1c; color: #ffd8bf; border: 2px dashed #f0883e; }
QPushButton#solidToggle[state="ghost"]:hover { background: #5e3824; }
QPushButton#solidToggle[state="mixed"] { background: #3d371c; color: #f6e8a6; border: 2px solid #d29922; }
QPushButton#solidToggle[state="mixed"]:hover { background: #4d4524; }
QTabBar::tab { background: #1d2934; padding: 7px 12px; color: #a2b4c4; }
QTabBar::tab:selected { background: #2b4354; color: #ebfaff; }
QTabWidget::pane { border: 0; }
QStatusBar { background: #131c25; color: #aebfcc; padding-left: 5px; }
QStatusBar::item { border: 0; }
QLabel#hint { color: #9fb0be; }
QLabel#warning { color: #f5cd88; }
QToolTip { background: #263746; color: #e8f1f7; border: 1px solid #4b6377; padding: 4px; }
QPushButton#primary {
    background: #1f7a8c; border: 1px solid #38a3b8; color: #ffffff; font-weight: bold;
    padding: 3px 14px; margin: 3px 7px 3px 0;
}
QPushButton#primary:hover { background: #2891a6; }
QPushButton:disabled, QComboBox:disabled { color: #718294; background: #1f2a35; border-color: #2d3b48; }
QPushButton:focus, QComboBox:focus { border-color: #58a2ba; }
QDockWidget::title { border-bottom: 1px solid #101921; }
QScrollBar:vertical { background: #151f2a; width: 11px; margin: 0; }
QScrollBar:horizontal { background: #151f2a; height: 11px; margin: 0; }
QScrollBar::handle { background: #3b5063; border-radius: 4px; margin: 2px; }
QScrollBar::handle:vertical { min-height: 28px; }
QScrollBar::handle:horizontal { min-width: 28px; }
QScrollBar::handle:hover { background: #557188; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QCheckBox::indicator, QMenu::indicator { width: 14px; height: 14px; }
QCheckBox::indicator { background: #121c25; border: 1px solid #5b7488; border-radius: 3px; }
QCheckBox::indicator:checked { background: #38a3b8; border-color: #8be0ef; }
"""

STYLE += """
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {
    background: transparent; border: 0; width: 16px;
}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {
    background: #30475a;
}
QComboBox::drop-down { border: 0; width: 20px; }
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow { image: url("DATA/up.svg"); width: 10px; height: 10px; }
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow, QComboBox::down-arrow {
    image: url("DATA/down.svg"); width: 10px; height: 10px;
}
QCheckBox::indicator:checked, QMenu::indicator:checked { image: url("DATA/check.svg"); }
""".replace("DATA", DATA.as_posix())
