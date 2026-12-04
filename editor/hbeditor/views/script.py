"""Two-way script editor with line numbers and validator ranges."""
import re
import time

from PySide6.QtCore import QRect, QSignalBlocker, QSize, Qt
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QSyntaxHighlighter, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QPlainTextEdit, QTextEdit, QWidget

from ..commands.document import Document, normalized
from ..model.stage import Diagnostic

NUMBER = re.compile(r"(?<![\w.])[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?[fF]?(?![\w.])")
COMMAND = re.compile(r"^\s*([^\s;]+)")


class Highlighter(QSyntaxHighlighter):
    def highlightBlock(self, text: str) -> None:
        code, marker, comment = text.partition(";")
        for match in NUMBER.finditer(code):
            self.setFormat(match.start(), len(match[0]), QColor("#eac48c"))
        if match := COMMAND.match(code):
            self.setFormat(match.start(1), len(match[1]), QColor("#75cfdf"))
        if marker:
            self.setFormat(len(code), len(comment) + 1, QColor("#859aac"))


class LineNumbers(QWidget):
    def __init__(self, editor: "Script") -> None:
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self) -> QSize:
        return QSize(self.editor.gutter_width(), 0)

    def paintEvent(self, event) -> None:
        editor = self.editor
        painter = QPainter(self)
        painter.fillRect(event.rect(), QColor("#18232e"))
        painter.setPen(QColor("#8a9dad"))
        block = editor.firstVisibleBlock()
        top = editor.blockBoundingGeometry(block).translated(editor.contentOffset()).top()
        while block.isValid() and top < event.rect().bottom():
            height = editor.blockBoundingRect(block).height()
            if block.isVisible() and top + height >= event.rect().top():
                painter.drawText(0, int(top), self.width() - 8, editor.fontMetrics().height(),
                                 Qt.AlignmentFlag.AlignRight, str(block.blockNumber() + 1))
            block = block.next()
            top += height
        painter.end()


class Script(QPlainTextEdit):
    def __init__(self, model: Document) -> None:
        super().__init__()
        self.model = model
        self.last_edit = 0.
        self.edit_group = 0
        self.setObjectName("stageScript")
        self.setFont(QFont("DejaVu Sans Mono", 9))
        self.setUndoRedoEnabled(False)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self.numbers = LineNumbers(self)
        self.highlighter = Highlighter(self.document())
        self.blockCountChanged.connect(self.update_margin)
        self.updateRequest.connect(self.update_gutter)
        self.textChanged.connect(self.write_to_model)
        model.changed.connect(self.refresh)
        model.reset.connect(self.reset_view)
        self.update_margin()
        self.refresh()

    def gutter_width(self) -> int:
        return 13 + self.fontMetrics().horizontalAdvance("9") * max(2, len(str(self.blockCount())))

    def update_margin(self) -> None:
        self.setViewportMargins(self.gutter_width(), 0, 0, 0)

    def update_gutter(self, rect: QRect, dy: int) -> None:
        if dy:
            self.numbers.scroll(0, dy)
        else:
            self.numbers.update(0, rect.y(), self.numbers.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self.update_margin()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        rect = self.contentsRect()
        self.numbers.setGeometry(rect.left(), rect.top(), self.gutter_width(), rect.height())

    def reset_view(self) -> None:
        self.last_edit = 0.
        self.setExtraSelections([])

    def write_to_model(self) -> None:
        now = time.monotonic()
        if now - self.last_edit >= .65:
            self.edit_group += 1
        text = self.document().toRawText().replace("\u2029", "\n")
        self.model.script(text, merge=self.edit_group)
        self.last_edit = now

    def refresh(self) -> None:
        text = normalized(self.model.stage.text)
        if self.document().toRawText().replace("\u2029", "\n") == text:
            return
        self.last_edit = 0.
        position = self.textCursor().position()
        scroll = self.verticalScrollBar().value()
        with QSignalBlocker(self):
            self.setPlainText(text)
            cursor = self.textCursor()
            cursor.setPosition(min(position, self.document().characterCount() - 1))
            self.setTextCursor(cursor)
            self.verticalScrollBar().setValue(scroll)
        self.update_margin()
        self.numbers.update()

    def keyPressEvent(self, event) -> None:
        if event.matches(QKeySequence.StandardKey.Undo):
            self.model.undo.undo()
            self.last_edit = 0.
        elif event.matches(QKeySequence.StandardKey.Redo):
            self.model.undo.redo()
            self.last_edit = 0.
        else:
            super().keyPressEvent(event)

    def focusOutEvent(self, event) -> None:
        self.last_edit = 0.
        super().focusOutEvent(event)

    def diagnostics(self, issues: tuple[Diagnostic, ...]) -> None:
        selections = []
        for issue in issues:
            block = self.document().findBlockByNumber(issue.line - 1)
            if issue.line <= 0 or not block.isValid():
                continue
            selection = QTextEdit.ExtraSelection()
            selection.cursor = QTextCursor(block)
            selection.cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
            selection.format.setUnderlineStyle(QTextCharFormat.UnderlineStyle.WaveUnderline)
            selection.format.setUnderlineColor(QColor("#ff818c" if issue.severity == "error" else "#f6bf6a"))
            selection.format.setToolTip(issue.message)
            selections.append(selection)
        self.setExtraSelections(selections)

    def goto(self, line: int) -> None:
        block = self.document().findBlockByNumber(line - 1)
        if block.isValid():
            self.setTextCursor(QTextCursor(block))
            self.centerCursor()
        self.setFocus()
