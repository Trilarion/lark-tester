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
    return read_text_and_newline(file)[0]


def read_text_and_newline(file: str | os.PathLike[str]) -> tuple[str, str | None]:
    """
    Reads a whole text file like read_text(). Additionally returns the (most frequent) line ending of the file, or None
    if it has only a single line.
    """
    with open(file, mode='rb') as f:
        data = f.read()
    try:
        text = data.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = data.decode('cp1252', errors='replace')
    crlf = text.count('\r\n')
    counts = {'\n': text.count('\n') - crlf, '\r\n': crlf, '\r': text.count('\r') - crlf}
    newline = max(counts, key=lambda x: counts[x])
    return text.replace('\r\n', '\n').replace('\r', '\n'), newline if counts[newline] else None


def write_text(file: str | os.PathLike[str], text: str, newline: str | None = None) -> None:
    """
    Writes a whole text file (UTF-8 encoded).
    :param newline: The line ending to use, None for the default of the system.
    """
    with open(file, mode='w', encoding='utf-8', newline=newline) as f:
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

        # search results, the error mark and the source mark are all extra selections, of which there is only a single list
        self.search_selections: list[QtWidgets.QTextEdit.ExtraSelection] = []
        self.error_selections: list[QtWidgets.QTextEdit.ExtraSelection] = []
        self.error_text = ''  # the text the error mark belongs to
        self.source_selections: list[QtWidgets.QTextEdit.ExtraSelection] = []
        self.source_text = ''  # the text the source mark belongs to
        self.textChanged.connect(self.removeOutdatedMarks)

    def setSearchSelections(self, selections: list[QtWidgets.QTextEdit.ExtraSelection]) -> None:
        """
        Shows search results in addition to the marks.
        """
        self.search_selections = selections
        self.updateExtraSelections()

    def updateExtraSelections(self) -> None:
        """
        Shows the marks and search results, later ones are drawn on top.
        """
        self.setExtraSelections(self.source_selections + self.error_selections + self.search_selections)

    def textRange(self, start: int, end: int) -> QtGui.QTextCursor:
        """
        A cursor that selects a part of the text, moving end first. The positions count Unicode code points like Lark.
        """
        text = self.toPlainText()
        first, last = (len(text[:x].encode('utf-16-le')) // 2 for x in (start, end))
        cursor = QtGui.QTextCursor(self.document())
        cursor.setPosition(last)
        cursor.setPosition(first, QtGui.QTextCursor.MoveMode.KeepAnchor)
        return cursor

    def markSource(self, start: int, end: int) -> None:
        """
        Marks a part of the text (see textRange()) and scrolls to its start. Replaces an existing mark.
        """
        selection = QtWidgets.QTextEdit.ExtraSelection()
        cursor = self.textRange(start, end)
        selection.cursor = cursor  # type: ignore[attr-defined]  # missing in the PySide6 stubs
        selection.format = createTextCharFormat(  # type: ignore[attr-defined]
            background_color='#1f4a75' if is_dark() else '#c4dcff')
        self.source_selections = [selection]
        self.source_text = self.toPlainText()
        self.updateExtraSelections()
        # only the text cursor makes the editor scroll
        text_cursor = self.textCursor()
        text_cursor.setPosition(cursor.position())
        self.setTextCursor(text_cursor)

    def removeSourceMark(self) -> None:
        """
        Removes the source mark, if there is one.
        """
        if self.source_selections:
            self.source_selections = []
            self.updateExtraSelections()

    def markError(self, line: int, column: int | None, length: int) -> None:
        """
        Marks a one-based line as erroneous, replaces an existing mark. Does nothing if it is outside the document.
        :param column: Start of the underlined part of the line, None if unknown.
        :param length: Number of underlined characters.
        """
        self.removeErrorMark()
        start = self.linePosition(line, 1)
        if start is None:
            return
        dark = is_dark()
        block = self.document().findBlock(start)
        line_format = createTextCharFormat(background_color='#5a2626' if dark else '#ffdede')
        line_format.setProperty(QtGui.QTextFormat.Property.FullWidthSelection, True)
        ranges = [(start, start + block.length() - 1, line_format)]
        if column is not None:
            first, last = self.linePosition(line, column), self.linePosition(line, column + length)
            if first is not None:
                underline = QtGui.QTextCharFormat()
                underline.setUnderlineStyle(QtGui.QTextCharFormat.UnderlineStyle.WaveUnderline)
                underline.setUnderlineColor(QtGui.QColor('#ff7b72' if dark else 'red'))
                ranges.append((first, ranges[0][1] if last is None else last, underline))
        for first, last, char_format in ranges:
            selection = QtWidgets.QTextEdit.ExtraSelection()
            cursor = QtGui.QTextCursor(self.document())
            cursor.setPosition(first)
            cursor.setPosition(last, QtGui.QTextCursor.MoveMode.KeepAnchor)
            selection.cursor = cursor  # type: ignore[attr-defined]  # missing in the PySide6 stubs
            selection.format = char_format  # type: ignore[attr-defined]
            self.error_selections.append(selection)
        self.error_text = self.toPlainText()
        self.updateExtraSelections()

    def hasErrorMark(self) -> bool:
        """
        :return: True if an error is marked.
        """
        return bool(self.error_selections)

    def removeErrorMark(self) -> None:
        """
        Removes the error mark, if there is one.
        """
        if self.error_selections:
            self.error_selections = []
            self.updateExtraSelections()

    def removeOutdatedMarks(self) -> None:
        """
        Removes the marks if the text is another one. The signal textChanged alone does not tell this, it is also
        emitted for changes of the highlighting.
        """
        if self.error_selections and self.toPlainText() != self.error_text:
            self.removeErrorMark()
        if self.source_selections and self.toPlainText() != self.source_text:
            self.removeSourceMark()

    def linePosition(self, line: int, column: int) -> int | None:
        """
        Document position of a one-based line and column, None if it is outside the document.
        """
        if not 1 <= line <= self.blockCount():
            return None
        block = self.document().findBlockByNumber(line - 1)
        text = block.text()
        if not 1 <= column <= len(text) + 1:
            return None
        return block.position() + len(text[:column - 1].encode('utf-16-le')) // 2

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
        position = self.linePosition(line, column)
        if position is None:
            return False
        cursor = QtGui.QTextCursor(self.document())
        cursor.setPosition(position)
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
        background, foreground = ('#3c3c3c', '#c0c0c0') if is_dark() else ('#c0c0c0', '#000000')
        painter.fillRect(event.rect(), QtGui.QColor(background))

        block = self.firstVisibleBlock()
        blockNumber = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                number = str(blockNumber + 1)
                painter.setPen(QtGui.QColor(foreground))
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


def is_dark() -> bool:
    """
    :return: True if the application has a dark background. Uses the palette, because not every platform reports a
             color scheme.
    """
    return QtGui.QGuiApplication.palette().window().color().lightness() < 128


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

    # the same on a dark background
    dark_styles: dict[str, QtGui.QTextCharFormat] = {
        'keyword': createTextCharFormat('#6cb6ff', style='bold'),
        'operator': createTextCharFormat('#e0e0e0'),
        'brace': createTextCharFormat('#e0e0e0'),
        'defclass': createTextCharFormat('#6cb6ff', style='bold'),
        'string': createTextCharFormat('#4ec9b0', style='bold'),
        'string2': createTextCharFormat('#4ec9b0', style='bold'),
        'comment': createTextCharFormat('#a0a0a0', style='italic'),
        'self': createTextCharFormat('#d19aff'),
        'numbers': createTextCharFormat('#6cb6ff'),
    }

    # Python keywords
    keywords: list[str] = [
        'and', 'as', 'assert', 'async', 'await', 'break', 'class', 'continue',
        'def', 'del', 'elif', 'else', 'except', 'finally', 'for', 'from',
        'global', 'if', 'import', 'in', 'is', 'lambda', 'nonlocal', 'not',
        'or', 'pass', 'raise', 'return', 'try', 'while', 'with', 'yield',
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

    # triple quotes by capture group name
    multiline: dict[str, str] = {'single': "'''", 'double': '"""'}

    @staticmethod
    def multiline_rest(quotes: str, name: str) -> str:
        """
        Pattern for the text after the opening triple quotes up to the closing ones (captured as <name>_end) or, if
        there are none, up to the end of the block.
        """
        return rf'(?:\\.|(?!{quotes})[^\\])*+\\?(?<{name}_end>{quotes})?'

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """
        Defines the Basic rules as well as color scheme
        """
        super().__init__(*args, **kwargs)
        if is_dark():
            self.styles = self.dark_styles

        rules: list[tuple[str, int, QtGui.QTextCharFormat]] = []

        # keyword, operator, and brace rules
        rules += [(r'\b%s\b' % w, 0, self.styles['keyword']) for w in PythonHighlighter.keywords]
        rules += [(r'%s' % o, 0, self.styles['operator']) for o in PythonHighlighter.operators]
        rules += [(r'%s' % b, 0, self.styles['brace']) for b in PythonHighlighter.braces]

        # all other rules
        rules += [
            # 'self'
            (r'\bself\b', 0, self.styles['self']),

            # 'def' followed by an identifier
            (r'\bdef\b\s*(\w+)', 1, self.styles['defclass']),
            # 'class' followed by an identifier
            (r'\bclass\b\s*(\w+)', 1, self.styles['defclass']),

            # Numeric literals
            (r'\b[+-]?[0-9]+[lL]?\b', 0, self.styles['numbers']),
            (r'\b[+-]?0[xX][0-9A-Fa-f]+[lL]?\b', 0, self.styles['numbers']),
            (r'\b[+-]?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?\b', 0, self.styles['numbers']),
        ]

        # strings (also triple-quoted ones) and comments are matched in one pass (leftmost match wins), so that a '#'
        # inside a string is not a comment and quotes inside a comment or another string do not start a string
        self.string_or_comment = QtCore.QRegularExpression(
            '|'.join(f'(?<{name}>{quotes}{self.multiline_rest(quotes, name)})' for name, quotes in self.multiline.items())
            + r'''|(?<string>"(?:\\.|[^"\\])*+"|'(?:\\.|[^'\\])*+')|(?<comment>#.*)''')

        # the remainder of a triple-quoted string that started in a previous block, by block state
        self.continuations: dict[int, tuple[str, QtCore.QRegularExpression]] = {
            state: (name, QtCore.QRegularExpression(f'^{self.multiline_rest(quotes, name)}'))
            for state, (name, quotes) in enumerate(self.multiline.items(), start=1)}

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

        # strings and comments, they override the other rules
        self.setCurrentBlockState(0)
        offset = 0
        if self.previousBlockState() in self.continuations:
            name, regex = self.continuations[self.previousBlockState()]
            match = regex.match(text)
            self.setFormat(0, match.capturedLength(), self.styles['string2'])
            if not match.capturedLength(f'{name}_end'):
                self.setCurrentBlockState(self.previousBlockState())
                return
            offset = match.capturedEnd()

        matches = self.string_or_comment.globalMatch(text, offset)
        while matches.hasNext():
            match = matches.next()
            style = 'comment' if match.capturedLength('comment') else 'string'
            for state, (name, _) in self.continuations.items():
                if match.capturedLength(name):
                    style = 'string2'
                    if not match.capturedLength(f'{name}_end'):
                        self.setCurrentBlockState(state)
            self.setFormat(match.capturedStart(), match.capturedLength(), self.styles[style])
