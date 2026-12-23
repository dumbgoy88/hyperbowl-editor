"""Help menu: getting started and the keyboard shortcuts."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QScrollArea, QVBoxLayout

GUIDE = "https://github.com/dumbgoy88/hyperbowl-editor#the-editor"
REPORT = "https://github.com/dumbgoy88/hyperbowl-editor/issues"

START = """
<h3>Make your first lane</h3>
<ol>
<li><b>Look around.</b> Hold the right mouse button and use W A S D to fly. Alt + left-drag orbits, middle-drag
slides, the wheel zooms.</li>
<li><b>Add something.</b> Use the <b>Add</b> menu for shapes, or drag a prop from <b>Prefabs</b> into the view.</li>
<li><b>Put it in place.</b> Click it and drag the coloured arrows. <b>End</b> drops it onto the floor.
Everything can be undone with Ctrl+Z.</li>
<li><b>Bowl on it.</b> Press <b>Install &amp; Play</b> (top right). The game's own files are backed up first.</li>
</ol>
<p>To change one of the game's six lanes instead, use <b>File › New Map from Lane…</b></p>
<p><b>Game › Restore Originals…</b> puts the game back the way it was, whenever you like.</p>
"""

SHORTCUTS = (
    ("Look around", (("Right-drag + W A S D", "Fly (Q / E down / up, Shift faster, Ctrl slower, wheel sets speed)"),
                     ("Alt + left-drag", "Orbit"), ("Middle-drag", "Slide the view"), ("Wheel", "Zoom"),
                     ("F", "Go to the selection"), ("Home", "Show the whole lane"),
                     ("Ctrl+7 / 1 / 3 / 9", "Top / front / side / opposite side"),
                     ("Ctrl+Alt+1–9, Alt+1–9", "Save / recall a view"))),
    ("Move things", (("W / E / R", "Move / Rotate / Scale tool"), ("S", "Scale with the mouse (X, Y, Z: one axis)"),
                     ("Shift while dragging", "Snap"), ("Right-click or Esc while dragging", "Cancel the drag"),
                     ("V while dragging", "Join two corners exactly"), ("L", "Use the piece's own axes"),
                     ("P, then click", "Rotate or scale around a point you pick"), ("End", "Drop to the floor"),
                     ("M", "Measure between two points"))),
    ("Edit", (("Click, Shift+click", "Select, add to the selection"), ("Ctrl+A", "Select every visible piece"),
              ("Ctrl+C / Ctrl+V", "Copy / paste where the mouse points"), ("Ctrl+D", "Duplicate in place"),
              ("Ctrl+Shift+D", "Duplicate in a row"), ("Delete", "Delete"), ("Ctrl+Z / Ctrl+Shift+Z", "Undo / redo"),
              ("H / Alt+H / Shift+H", "Hide / show all / show only the selection"))),
    ("Files", (("Ctrl+N", "New blank map"), ("Ctrl+Shift+N", "New map from one of the game's lanes"),
               ("Ctrl+O / Ctrl+S", "Open / save"), ("Ctrl+I", "Import a 3D model"), ("F5", "Install & Play"))),
)


def shortcuts_html() -> str:
    parts = ["<p>Single-letter keys work while the 3D view is active (click it once).</p>"]
    for title, rows in SHORTCUTS:
        parts.append(f"<h3>{title}</h3><table cellpadding='4'>")
        parts += [f"<tr><td width='230'><b>{keys}</b></td><td>{what.replace('&', '&amp;')}</td></tr>"
                  for keys, what in rows]
        parts.append("</table>")
    return "".join(parts)


def show_help(parent, title: str, html: str) -> QDialog:
    """A window that can stay open beside the editor."""
    dialog = QDialog(parent)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    dialog.setWindowTitle(title)
    dialog.resize(660, 620 if len(html) > 2000 else 430)
    label = QLabel(html)
    label.setTextFormat(Qt.TextFormat.RichText)
    label.setWordWrap(True)
    label.setAlignment(Qt.AlignmentFlag.AlignTop)
    label.setMargin(14)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setWidget(label)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    buttons.rejected.connect(dialog.reject)
    layout = QVBoxLayout(dialog)
    layout.addWidget(scroll, 1)
    layout.addWidget(buttons)
    dialog.show()
    return dialog
