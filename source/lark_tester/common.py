"""
Common classes/methods not directly related to the project.
"""

from __future__ import annotations

import os
from typing import Any, TypeAlias

from PySide6 import QtWidgets, QtCore, QtGui

#: anything QtGui.QColor can be constructed from (as used here)
ColorLike: TypeAlias = 'QtGui.QColor | QtCore.Qt.GlobalColor | str'


def read_text(file: str | os.PathLike[str]) -> str:
    """
    Reads a whole text file. UTF-8 (with or without BOM) is expected; a file that is not valid UTF-8 is decoded as
    Windows-1252 instead, so no characters are lost (it is written back as UTF-8).
    """
    with open(file, mode='rb') as f:
        data = f.read()
    try:
        text = data.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = data.decode('cp1252', errors='replace')
    return text.replace('\r\n', '\n').replace('\r', '\n')


def write_text(file: str | os.PathLike[str], text: str) -> None:
    """
    Writes a whole text file (UTF-8 encoded).
    """
    with open(file, mode='w', encoding='utf-8') as f:
        f.write(text)


class LineNumberArea(QtWidgets.QWidget):
    """
    Translated from https://doc.qt.io/qt-5/qtwidgets-widgets-codeeditor-example.html
    """

    def __init__(self, editor: CodeEditor) -> None:
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self) -> QtCore.QSize:
        return QtCore.QSize(self.editor.lineNumberAreaWidth(), 0)

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        self.editor.lineNumberAreaPaintEvent(event)


class CodeEditor(QtWidgets.QPlainTextEdit):
    """
    Translated from https://doc.qt.io/qt-5/qtwidgets-widgets-codeeditor-example.html
    """

    def __init__(self, show_line_numbers: bool, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)

        self.show_line_numbers = show_line_numbers

        self.line_number_area = LineNumberArea(self)

        self.blockCountChanged.connect(self.updateLineNumberAreaWidth)
        self.updateRequest.connect(self.updateLineNumberArea)

        self.updateLineNumberAreaWidth(0)

    def cursorLineColumn(self) -> tuple[int, int]:
        """
        Return the one-based logical line and column at the moving end of the selection.
        """
        cursor = self.textCursor()
        cursor.clearSelection()
        cursor.movePosition(QtGui.QTextCursor.MoveOperation.StartOfBlock, QtGui.QTextCursor.MoveMode.KeepAnchor)
        # Lark counts Unicode code points, whereas Qt cursor offsets count UTF-16 code units.
        return cursor.blockNumber() + 1, len(cursor.selectedText()) + 1

    def goToLineColumn(self, line: int, column: int) -> bool:
        """
        Move to a one-based position, leaving the cursor untouched if it is outside the document.
        """
        if not 1 <= line <= self.blockCount():
            return False
        block = self.document().findBlockByNumber(line - 1)
        text = block.text()
        if not 1 <= column <= len(text) + 1:
            return False
        offset = len(text[:column - 1].encode('utf-16-le')) // 2
        cursor = QtGui.QTextCursor(block)
        cursor.setPosition(block.position() + offset)
        self.setTextCursor(cursor)
        self.centerCursor()
        self.setFocus()
        return True

    def updateLineNumberAreaWidth(self, newBlockCount: int) -> None:
        self.setViewportMargins(self.lineNumberAreaWidth(), 0, 0, 0)

    def resizeEvent(self, e: QtGui.QResizeEvent) -> None:
        super().resizeEvent(e)

        cr = self.contentsRect()
        self.line_number_area.setGeometry(QtCore.QRect(cr.left(), cr.top(), self.lineNumberAreaWidth(), cr.height()))

    def updateLineNumberArea(self, rect: QtCore.QRect, dy: int) -> None:
        if dy != 0:
            self.line_number_area.scroll(0, dy)
        else:
            self.line_number_area.update(0, rect.y(), self.line_number_area.width(), rect.height())

        if rect.contains(self.viewport().rect()):
            self.updateLineNumberAreaWidth(0)

    def lineNumberAreaWidth(self) -> int:
        if not self.show_line_numbers:
            return 0

        digits = 1
        maximum = max(1, self.blockCount())
        while maximum >= 10:
            maximum //= 10
            digits += 1

        space = 3 + self.fontMetrics().horizontalAdvance('9') * digits
        return space

    def lineNumberAreaPaintEvent(self, event: QtGui.QPaintEvent) -> None:
        painter = QtGui.QPainter(self.line_number_area)
        painter.fillRect(event.rect(), QtCore.Qt.GlobalColor.lightGray)

        block = self.firstVisibleBlock()
        blockNumber = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                number = str(blockNumber + 1)
                painter.setPen(QtCore.Qt.GlobalColor.black)
                painter.drawText(0, top, self.line_number_area.width(), self.fontMetrics().height(), QtCore.Qt.AlignmentFlag.AlignRight, number)

            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            blockNumber += 1

    def setTextNoScroll(self, text: str) -> None:
        """
        Addition: Tries to keep the vertical scroll bar position when setting a new text.
        """
        vertical_scroll_position = self.verticalScrollBar().sliderPosition()
        self.clear()
        self.setPlainText(text)
        self.verticalScrollBar().setSliderPosition(vertical_scroll_position)


def createTextCharFormat(foreground_color: ColorLike | None = None, background_color: ColorLike | None = None,
                         style: str | None = None) -> QtGui.QTextCharFormat:
    """
    Return a QTextCharFormat with the given attributes.
    """
    char_format = QtGui.QTextCharFormat()
    if foreground_color:
        char_format.setForeground(QtGui.QColor(foreground_color))

    if background_color:
        char_format.setBackground(QtGui.QColor(background_color))

    if style:
        if 'bold' in style:
            char_format.setFontWeight(QtGui.QFont.Weight.Bold)
        if 'italic' in style:
            char_format.setFontItalic(True)

    return char_format


class PythonHighlighter(QtGui.QSyntaxHighlighter):
    """
    Highlighter for Python. Follows a bit the highlighting scheme used in PyCharm.
    Code inspired by https://wiki.python.org/moin/PyQt/Python%20syntax%20highlighting.
    """

    styles: dict[str, QtGui.QTextCharFormat] = {
        'keyword': createTextCharFormat('mediumblue', style='bold'),
        'operator': createTextCharFormat('black'),
        'brace': createTextCharFormat('black'),
        'defclass': createTextCharFormat('mediumblue', style='bold'),
        'string': createTextCharFormat('darkcyan', style='bold'),
        'string2': createTextCharFormat('darkcyan', style='bold'),
        'comment': createTextCharFormat('darkgray', style='italic'),
        'self': createTextCharFormat('darkorchid'),
        'numbers': createTextCharFormat('mediumblue'),
    }

    # Python keywords
    keywords: list[str] = [
        'and', 'assert', 'break', 'class', 'continue', 'def',
        'del', 'elif', 'else', 'except', 'exec', 'finally',
        'for', 'from', 'global', 'if', 'import', 'in',
        'is', 'lambda', 'not', 'or', 'pass', 'print',
        'raise', 'return', 'try', 'while', 'yield',
        'None', 'True', 'False',
    ]

    # Python operators
    operators: list[str] = [
         '=',
         '==', '!=', '<', '<=', '>', '>=',  # Comparison
         r'\+', '-', r'\*', '/', '//', '%', r'\*\*',  # Arithmetic
         r'\+=', '-=', r'\*=', '/=', '%=',  # In-place
         r'\^', r'\|', '&', '~', '>>', '<<']  # Bitwise

    # Python braces
    braces: list[str] = [r'\{', r'\}', r'\(', r'\)', r'\[', r'\]']

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """
        Defines the Basic rules as well as color scheme
        """
        super().__init__(*args, **kwargs)

        # Multi-line strings (expression, flag, style)
        # FIXME: The triple-quotes in these two lines will mess up the syntax highlighting from this point onward
        self.tri_single: tuple[QtCore.QRegularExpression, int, QtGui.QTextCharFormat] = (QtCore.QRegularExpression("'''"), 1, PythonHighlighter.styles['string2'])
        self.tri_double: tuple[QtCore.QRegularExpression, int, QtGui.QTextCharFormat] = (QtCore.QRegularExpression('"""'), 2, PythonHighlighter.styles['string2'])

        rules: list[tuple[str, int, QtGui.QTextCharFormat]] = []

        # keyword, operator, and brace rules
        rules += [(r'\b%s\b' % w, 0, PythonHighlighter.styles['keyword']) for w in PythonHighlighter.keywords]
        rules += [(r'%s' % o, 0, PythonHighlighter.styles['operator']) for o in PythonHighlighter.operators]
        rules += [(r'%s' % b, 0, PythonHighlighter.styles['brace']) for b in PythonHighlighter.braces]

        # all other rules
        rules += [
            # 'self'
            (r'\bself\b', 0, PythonHighlighter.styles['self']),

            # 'def' followed by an identifier
            (r'\bdef\b\s*(\w+)', 1, PythonHighlighter.styles['defclass']),
            # 'class' followed by an identifier
            (r'\bclass\b\s*(\w+)', 1, PythonHighlighter.styles['defclass']),

            # Numeric literals
            (r'\b[+-]?[0-9]+[lL]?\b', 0, PythonHighlighter.styles['numbers']),
            (r'\b[+-]?0[xX][0-9A-Fa-f]+[lL]?\b', 0, PythonHighlighter.styles['numbers']),
            (r'\b[+-]?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?\b', 0, PythonHighlighter.styles['numbers']),
        ]

        # strings and comments are matched in one pass (leftmost match wins), so that a '#' inside a string is not a
        # comment and quotes inside a comment are not strings
        self.string_or_comment = QtCore.QRegularExpression(
            r"""(?<string>"[^"\\]*(\\.[^"\\]*)*"|'[^'\\]*(\\.[^'\\]*)*')|(?<comment>#[^\n]*)""")

        # Build a QRegularExpression for each pattern
        self.rules: list[tuple[QtCore.QRegularExpression, int, QtGui.QTextCharFormat]] = [
            (QtCore.QRegularExpression(pattern), index, fmt) for (pattern, index, fmt) in rules]

    def highlightBlock(self, text: str) -> None:
        """
        Highlights a given block of text.
        """
        # Do other syntax formatting
        for expression, nth, format in self.rules:
            matches = expression.globalMatch(text)
            while matches.hasNext():
                match = matches.next()
                # We actually want the position of the nth captured group
                self.setFormat(match.capturedStart(nth), match.capturedLength(nth), format)

        matches = self.string_or_comment.globalMatch(text)
        while matches.hasNext():
            match = matches.next()
            name = 'string' if match.capturedStart('string') >= 0 else 'comment'
            self.setFormat(match.capturedStart(), match.capturedLength(), PythonHighlighter.styles[name])

        self.setCurrentBlockState(0)

        # Do multi-line strings; a block that continues a triple-double-quoted string must look for its delimiter first
        delimiters = [self.tri_single, self.tri_double]
        if self.previousBlockState() == self.tri_double[1]:
            delimiters.reverse()
        for delimiter in delimiters:
            if self.match_multiline(text, *delimiter):
                break

    def match_multiline(self, text: str, delimiter: QtCore.QRegularExpression, in_state: int,
                        style: QtGui.QTextCharFormat) -> bool:
        """
        Do highlighting of multi-line strings. ``delimiter`` should be a
        ``QRegularExpression`` for triple-single-quotes or triple-double-quotes, and
        ``in_state`` should be a unique integer to represent the corresponding
        state changes when inside those strings. Returns True if we're still
        inside a multi-line string when this function is finished.
        """
        # If inside triple-single quotes, start at 0
        if self.previousBlockState() == in_state:
            start = 0
            add = 0
        # Otherwise, look for the delimiter on this line
        else:
            match = delimiter.match(text)
            start = match.capturedStart()
            # Move past this match
            add = match.capturedLength()

        # As long as there's a delimiter match on this line...
        while start >= 0:
            # Look for the ending delimiter
            match = delimiter.match(text, start + add)
            end = match.capturedStart()
            # Ending delimiter on this line?
            if end >= add:
                length = end - start + add + match.capturedLength()
                self.setCurrentBlockState(0)
            # No; multi-line string
            else:
                self.setCurrentBlockState(in_state)
                length = len(text) - start + add
            # Apply formatting
            self.setFormat(start, length, style)
            # Look for the next match
            start = delimiter.match(text, start + length).capturedStart()

        # Return True if still inside a multi-line string, False otherwise
        if self.currentBlockState() == in_state:
            return True
        else:
            return False
