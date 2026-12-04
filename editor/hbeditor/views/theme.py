"""Palette for the native editor widgets."""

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
QTabBar::tab { background: #1d2934; padding: 7px 12px; color: #a2b4c4; }
QTabBar::tab:selected { background: #2b4354; color: #ebfaff; }
QTabWidget::pane { border: 0; }
QStatusBar { background: #131c25; color: #aebfcc; padding-left: 5px; }
QStatusBar::item { border: 0; }
"""
