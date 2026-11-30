"""
  Lark (version 1.x) grammar tester with a convenient GUI based on PySide6 (Qt 6).
  For more information, see README.md.
"""

from __future__ import annotations

import sys
import os
import traceback
from collections.abc import Callable
from functools import partial
import json
from types import TracebackType
from typing import Any, Literal, TypeAlias
import lark
from lark import Lark, Transformer, Discard, v_args  # Transformer, Discard, v_args might be used in the Transformer
from PySide6 import QtWidgets, QtCore, QtGui
import common

# constants
lark_parsers = ('earley', 'lalr', 'cyk')
lark_parser_names = ('Earley', 'LALR(1)', 'CYK')
lark_ambiguities = ('resolve', 'explicit')  # only used by the Earley parser
lark_ambiguity_names = ('Resolve (choose one derivation)', 'Explicit (show all derivations as _ambig nodes)')
minimal_window_size = (1200, 800)
number_tabs = 4
automatic_save_preferences = ['Ask for every open file', 'Always save', 'Never save']

#: modes of the read-only output displays
DisplayMode: TypeAlias = Literal['parsed', 'transformed']
#: modes of the editable text edits
EditMode: TypeAlias = Literal['grammar', 'transformer', 'content']

# default settings
default_settings: dict[str, Any] = {
    'options.edit.tabs.replace': True,
    'options.edit.tabs.replacement_spaces': 4,
    'options.edit.wrap_lines': True,
    'options.edit.show_line_numbers': True,
    'options.edit.automatic_save_preference': 0,
    'options.lark.parser': 0,
    'options.lark.starting_rule': 'start',
    'options.lark.ambiguity': 0,
    'options.lark.maybe_placeholders': True,
    'options.lark.propagate_positions': False,
    'window.size.width': minimal_window_size[0],
    'window.size.height': minimal_window_size[1],
    'path.current': '',  # last used directory in file dialogs, set to the root path at start if missing or invalid
    'window.splitter.columns.size': None,
    'window.splitter.left.size': None,
    'content.active_tab': 0,
    'content.files': [None] * number_tabs,
    'grammar.active_tab': 0,
    'grammar.files': [None] * number_tabs,
    'transformer.active_tab': 0,
    'transformer.files': [None] * number_tabs
}

# module level state, set at start (see __main__ below)
root_path: str
readme_text: str
settings_file: str
settings: dict[str, Any]


class TextDisplay(common.CodeEditor):
    """
    A text display that can store text to file.
    The mode is one of ('parsed', 'transformed').
    """

    def __init__(self, mode: DisplayMode) -> None:
        """
        Initializes the widget. Sets the mode.
        """
        super().__init__(settings['options.edit.show_line_numbers'])
        if mode not in ('parsed', 'transformed'):
            raise RuntimeError('unknown mode')
        self.mode = mode
        self.file_filter = "All files (*.*)"

    def save(self) -> None:
        """
        Saves the content to file.
        """
        # show file save dialog
        file, _ = QtWidgets.QFileDialog.getSaveFileName(self, 'Save {} to file'.format(self.mode), settings['path.current'], "All files (*.*)")

        #  if the open save dialog was canceled or no file is given, do nothing
        if not file:
            return

        # we should save
        settings['path.current'] = os.path.dirname(file)
        content = self.toPlainText()
        common.write_text(file, content)


class TextEdit(common.CodeEditor):
    """
    A code editor that can load and store text from and to file.
    The mode is one of ('grammar', 'transformer', 'content') and influences the file filter.
    """

    def __init__(self, mode: EditMode, tooltip_changer: Callable[[str | None], object]) -> None:
        """
        Initializes the widget. Sets the mode.
        """
        super().__init__(settings['options.edit.show_line_numbers'])
        if mode not in ('grammar', 'transformer', 'content'):
            raise RuntimeError('unknown mode')
        self.mode = mode
        self.tooltip_changer = tooltip_changer
        self.file: str | None = None
        self.read_content = ''
        if self.mode == 'grammar':
            self.file_filter = "Lark grammar (*.lark);;All files (*.*)"
        elif self.mode == 'transformer':
            self.file_filter = "Lark grammar (*.py);;All files (*.*)"
        else:
            self.file_filter = "All files (*.*)"

    def keyPressEvent(self, e: QtGui.QKeyEvent) -> None:
        """
        Replace tab inputs with spaces, if desired (for 'grammar' and 'transformer' mode only)
        """
        if self.mode in ('grammar', 'transformer') and settings['options.edit.tabs.replace'] and e.key() == QtCore.Qt.Key.Key_Tab:
            self.insertPlainText(' ' * settings['options.edit.tabs.replacement_spaces'])
        else:
            super().keyPressEvent(e)

    def new(self) -> None:
        """
        Sets a new default text depending on the mode.
        """
        if self.mode == 'transformer':
            content = '# transformer\n\nclass MyTransformer(Transformer):\n    null = lambda self, _: None\n    true = lambda self, _: True\n    false = lambda self, _: False\n'
        elif self.mode == 'grammar':
            content = '// grammar\n\nstart:'
        else:
            content = ''
        self.setPlainText(content)
        self.file = None
        self.tooltip_changer(self.file)
        self.read_content = ''

    def load(self, file: str | None = None) -> None:
        """
        Loads content from a file.
        :param file: If given, the file that content should be loaded from.
        """
        if file:
            # check if file is existing, if not do nothing
            if not os.path.isfile(file):
                return
        else:
            # no file specified, show file open dialog
            file, _ = QtWidgets.QFileDialog.getOpenFileName(self, 'Open File', settings['path.current'], self.file_filter)
            #  if the open file dialog was canceled, do nothing
            if not file:
                return

        # file exists, we should load it
        settings['path.current'] = os.path.dirname(file)
        content = common.read_text(file)
        self.file = file
        self.tooltip_changer(self.file)
        self.read_content = content

        # replace tabs if desired and set as content
        if settings['options.edit.tabs.replace']:
            content = content.replace('\t', ' ' * settings['options.edit.tabs.replacement_spaces'])
        self.setPlainText(content)

    def save(self) -> None:
        """
        Saves the content to file (either specified before or asks for a name.).
        """
        if self.file:
            file = self.file
        else:
            # show file save dialog
            file, _ = QtWidgets.QFileDialog.getSaveFileName(self, 'Save File', settings['path.current'], self.file_filter)

        #  if the open save dialog was canceled or no file is given, do nothing
        if not file:
            return

        # we should save
        settings['path.current'] = os.path.dirname(file)
        content = self.toPlainText()
        common.write_text(file, content)
        self.file = file
        self.tooltip_changer(self.file)
        self.read_content = content

    def is_modified(self) -> bool:
        """
        :return: True if the content has been modified since the last load/save operation.
        """
        return self.read_content != self.toPlainText()


class TabWidget(QtWidgets.QTabWidget):
    """
    A tabwidget that can select a tab based on keyboard input Ctrl+Number.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """
        Just
        """
        super().__init__(*args, **kwargs)

    def keyPressEvent(self, e: QtGui.QKeyEvent) -> None:
        """
        Directly select tabs with Ctrl+Digit
        """
        if e.modifiers() == QtCore.Qt.KeyboardModifier.ControlModifier and QtCore.Qt.Key.Key_1 <= e.key() < QtCore.Qt.Key.Key_1 + min(10, self.count()):
            self.setCurrentIndex(e.key() - QtCore.Qt.Key.Key_1)
        else:
            super().keyPressEvent(e)


class SettingsWindow(QtWidgets.QWidget):
    """
    Settings window.
    """

    def __init__(self, parent: QtWidgets.QWidget) -> None:
        """
        Sets up the settings window.
        """
        super().__init__(parent)
        self.setWindowTitle('Settings')
        self.setWindowModality(QtCore.Qt.WindowModality.WindowModal)
        self.setWindowFlags(QtCore.Qt.WindowType.Window)
        self.setMinimumWidth(600)

        # Lark group box
        lark_groupbox = QtWidgets.QGroupBox('Lark')

        self.lark_parser_combobox = QtWidgets.QComboBox(self)
        self.lark_parser_combobox.addItems(lark_parser_names)
        self.lark_parser_combobox.setCurrentIndex(settings['options.lark.parser'])

        self.lark_ambiguity_combobox = QtWidgets.QComboBox(self)
        self.lark_ambiguity_combobox.addItems(lark_ambiguity_names)
        self.lark_ambiguity_combobox.setCurrentIndex(settings['options.lark.ambiguity'])
        self.lark_ambiguity_combobox.setToolTip('Only used by the Earley parser.')

        self.lark_start_rule_edit = QtWidgets.QLineEdit(settings['options.lark.starting_rule'])

        self.lark_maybe_placeholders = QtWidgets.QCheckBox()
        self.lark_maybe_placeholders.setChecked(settings['options.lark.maybe_placeholders'])
        self.lark_maybe_placeholders.setToolTip('If checked, an unmatched optional [...] yields None (Lark 1.x default).')

        self.lark_propagate_positions = QtWidgets.QCheckBox()
        self.lark_propagate_positions.setChecked(settings['options.lark.propagate_positions'])
        self.lark_propagate_positions.setToolTip('If checked, tree nodes get line/column information (tree.meta).')

        l = QtWidgets.QFormLayout(lark_groupbox)
        l.addRow('Parser', self.lark_parser_combobox)
        l.addRow('Ambiguity (Earley)', self.lark_ambiguity_combobox)
        l.addRow('Starting rule', self.lark_start_rule_edit)
        l.addRow('Maybe placeholders', self.lark_maybe_placeholders)
        l.addRow('Propagate positions', self.lark_propagate_positions)

        # edits group box
        edits_groupbox = QtWidgets.QGroupBox('Edit')

        self.edit_replace_tabs = QtWidgets.QCheckBox()
        self.edit_replace_tabs.setChecked(settings['options.edit.tabs.replace'])
        self.edit_number_spaces = QtWidgets.QSpinBox()
        self.edit_number_spaces.setRange(0, 20)
        self.edit_number_spaces.setValue(settings['options.edit.tabs.replacement_spaces'])
        self.edit_wrap_lines = QtWidgets.QCheckBox()
        self.edit_wrap_lines.setChecked(settings['options.edit.wrap_lines'])
        self.edit_show_line_numbers = QtWidgets.QCheckBox()
        self.edit_show_line_numbers.setChecked(settings['options.edit.show_line_numbers'])
        self.edit_automatic_save = QtWidgets.QComboBox()
        self.edit_automatic_save.addItems(automatic_save_preferences)
        self.edit_automatic_save.setCurrentIndex(settings['options.edit.automatic_save_preference'])

        l = QtWidgets.QFormLayout(edits_groupbox)
        l.addRow('Replace tabs', self.edit_replace_tabs)
        l.addRow('with how many spaces', self.edit_number_spaces)
        l.addRow('Wrap lines', self.edit_wrap_lines)
        l.addRow('Show line numbers', self.edit_show_line_numbers)
        l.addRow('Automatic save on exit', self.edit_automatic_save)

        # put all the group boxes in one layout
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(lark_groupbox)
        layout.addWidget(edits_groupbox)
        layout.addStretch()

    def closeEvent(self, a0: QtGui.QCloseEvent) -> None:
        """
        Need to save the state of the dialog in the settings when closed.
        """

        # update settings
        settings['options.lark.parser'] = self.lark_parser_combobox.currentIndex()
        starting_rule = self.lark_start_rule_edit.text()
        if starting_rule:
            settings['options.lark.starting_rule'] = starting_rule
        settings['options.lark.ambiguity'] = self.lark_ambiguity_combobox.currentIndex()
        settings['options.lark.maybe_placeholders'] = self.lark_maybe_placeholders.isChecked()
        settings['options.lark.propagate_positions'] = self.lark_propagate_positions.isChecked()
        settings['options.edit.tabs.replace'] = self.edit_replace_tabs.isChecked()
        settings['options.edit.tabs.replacement_spaces'] = self.edit_number_spaces.value()
        settings['options.edit.wrap_lines'] = self.edit_wrap_lines.isChecked()
        settings['options.edit.show_line_numbers'] = self.edit_show_line_numbers.isChecked()
        settings['options.edit.automatic_save_preference'] = self.edit_automatic_save.currentIndex()


class LarkHighlighter(QtGui.QSyntaxHighlighter):
    """
    Highlighter for the Lark Grammar. Follows the typical pattern for QSyntaxHighlighter and unfortunately doesn't use
    Lark.
    """

    styles: dict[str, QtGui.QTextCharFormat] = {
        'statement': common.createTextCharFormat('mediumblue', style='bold'),
        'comment': common.createTextCharFormat('darkgray', style='italic'),
        'string': common.createTextCharFormat('darkcyan', style='bold')
    }

    statements: tuple[str, ...] = ('%ignore', '%import', '%declare', '%override', '%extend')

    operators: tuple[str, ...] = ('|', '?', '*', '+', '~')

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """
        Defines the Basic rules as well as color schemes.
        """
        super().__init__(*args, **kwargs)

        rules: list[tuple[str, str]] = []

        # rules
        rules += [(r'{}\b'.format(s), 'statement') for s in LarkHighlighter.statements]

        rules += [
            # from '//' until a newline
            (r'//[^\n]*', 'comment'),

            # Double-quoted string, possibly containing escape sequences
            (r'"[^"\\]*(\\.[^"\\]*)*"', 'string'),
        ]

        self.rules: list[tuple[QtCore.QRegularExpression, QtGui.QTextCharFormat]] = [
            (QtCore.QRegularExpression(pattern), LarkHighlighter.styles[format]) for (pattern, format) in rules]

    def highlightBlock(self, text: str) -> None:
        """
        Highlights a block.
        """

        for regex, fmt in self.rules:

            i = regex.globalMatch(text)
            while i.hasNext():
                match = i.next()
                self.setFormat(match.capturedStart(), match.capturedLength(), fmt)


class SearchWidget(QtWidgets.QWidget):
    """
    The search widget.
    """

    def __init__(self) -> None:
        """
        Sets up the widget.
        """
        super().__init__()

        # label
        self.label = QtWidgets.QLabel('')

        # line edit
        self.edit = QtWidgets.QLineEdit()
        self.edit.setMaximumWidth(500)
        self.edit.textChanged.connect(self.update_search)

        # previous button
        self.button_previous = QtWidgets.QPushButton('<')
        self.button_previous.setFixedWidth(24)
        self.button_previous.pressed.connect(self.previous_action)

        # next button
        self.button_next = QtWidgets.QPushButton('>')
        self.button_next.setFixedWidth(24)
        self.button_next.pressed.connect(self.next_action)

        # internal parameters
        self.target: TextEdit | TextDisplay | None = None
        self.all_extra_selections: list[QtWidgets.QTextEdit.ExtraSelection] = []
        self.current_extra_selection: list[QtWidgets.QTextEdit.ExtraSelection] = []

        # layout window
        layout = QtWidgets.QHBoxLayout(self)
        layout.addWidget(self.label)
        layout.addWidget(self.edit)
        layout.addWidget(self.button_previous)
        layout.addWidget(self.button_next)
        layout.addStretch()

        # format for highlighting all search results
        self.fmt_all = common.createTextCharFormat(background_color=QtCore.Qt.GlobalColor.yellow)

        # format for highlighting the next search result
        self.fmt_current = common.createTextCharFormat(QtCore.Qt.GlobalColor.white, QtCore.Qt.GlobalColor.blue)

    def start_search(self, target: TextEdit | TextDisplay) -> None:
        """
        Initializes itself with a new target and makes itself visible.
        :param target: A derivative of QPlainTextEdit/QTextEdit
        """
        # update target and connect
        self.target = target
        self.target.textChanged.connect(self.update_search)
        # update display
        self.label.setText('Search in ({})'.format(target.mode))
        self.edit.setText('')
        self.edit.setFocus()

    def update_search(self) -> None:
        """
        The search text has changed. Update the selections.
        """
        if self.target is None:
            return
        search_text = self.edit.text()

        self.all_extra_selections = []
        self.current_extra_selection = []

        if search_text:
            document = self.target.document()

            # find all occurrences of the search string in the document and highlight them
            cursor = self.target.textCursor()
            cursor.setPosition(0)
            while True:
                cursor = document.find(search_text, cursor)
                if cursor.position() == -1:
                    break
                extra_selection = QtWidgets.QTextEdit.ExtraSelection()
                extra_selection.cursor = cursor  # type: ignore[attr-defined]  # missing in the PySide6 stubs
                extra_selection.format = self.fmt_all  # type: ignore[attr-defined]
                self.all_extra_selections.append(extra_selection)

        self.update()

    def update_current(self, mode: Literal['forward', 'backward']) -> None:
        """
        Updates the current selection.
        :param mode: 'forward' or 'backward'
        """
        if self.target is None:
            return
        search_text = self.edit.text()

        self.current_extra_selection = []

        if search_text:

            cursor = self.target.textCursor()
            document = self.target.document()
            if mode == 'forward':
                cursor = document.find(search_text, cursor)
            else:
                cursor = document.find(search_text, cursor, QtGui.QTextDocument.FindFlag.FindBackward)

            if cursor.position() != -1:

                extra_selection = QtWidgets.QTextEdit.ExtraSelection()
                extra_selection.cursor = cursor  # type: ignore[attr-defined]  # missing in the PySide6 stubs
                extra_selection.format = self.fmt_current  # type: ignore[attr-defined]
                self.current_extra_selection = [extra_selection]

                if mode == 'forward':
                    cursor.clearSelection()
                else:
                    cursor.setPosition(cursor.anchor())
                self.target.setTextCursor(cursor)

        self.update()

    def previous_action(self) -> None:
        """
        Updates the current selection in backward direction.
        """
        self.update_current('backward')

    def next_action(self) -> None:
        """
        Updates the current selection in forward direction.
        """
        self.update_current('forward')

    def update(self) -> None:  # type: ignore[override]
        """
        Sets the updated selections on the target, tests if previous/next buttons should be enabled or disabled.
        """
        if self.target is None:
            return
        self.target.setExtraSelections(self.all_extra_selections + self.current_extra_selection)

        # determine if search forward, backward is possible
        previous_search_possible = False
        next_search_possible = False
        search_text = self.edit.text()
        if search_text:
            document = self.target.document()
            cursor = self.target.textCursor()
            cursor = document.find(search_text, cursor)
            next_search_possible = cursor.position() != -1
            cursor = self.target.textCursor()
            cursor = document.find(search_text, cursor, QtGui.QTextDocument.FindFlag.FindBackward)
            previous_search_possible = cursor.position() != -1

        # enable/disable buttons
        self.button_previous.setEnabled(previous_search_possible)
        self.button_next.setEnabled(next_search_possible)

    def reset_and_hide(self) -> None:
        """
        Resets the search text, hides the widget and returns the focus to the target.
        """
        target = self.target
        if target is not None:
            target.textChanged.disconnect(self.update_search)
        self.edit.setText('')
        self.hide()
        if target is not None:
            target.setFocus()

    def keyPressEvent(self, e: QtGui.QKeyEvent) -> None:
        """
        Whenever the escape key is pressed, we want to hide the search widget and abandon the search.
        """
        if e.key() == QtCore.Qt.Key.Key_Escape:
            self.reset_and_hide()
        else:
            super().keyPressEvent(e)


class MainWindow(QtWidgets.QWidget):
    """
    The main window of the Lark tester.
    """

    #: signal, update button has been pressed
    update = QtCore.Signal()  # type: ignore[assignment]  # intentionally shadows QWidget.update

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """
        Sets up the graphics view, the toolbar and the tracker rectangle.
        """
        super().__init__(*args, **kwargs)

        # window size
        self.setMinimumSize(minimal_window_size[0], minimal_window_size[1])
        self.resize(settings['window.size.width'], settings['window.size.height'])
        self.setWindowTitle('Lark Tester (Lark {})'.format(lark.__version__))

        # use a fixed size font
        font = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont)
        font_metrics = QtGui.QFontMetrics(font)
        tabstopwidth = 4 * font_metrics.horizontalAdvance(' ')

        # options that are used multiple times
        wrap_lines = settings['options.edit.wrap_lines']

        # grammar tabs
        grammar_groupbox = QtWidgets.QGroupBox('Grammar')
        self.grammar_tabs = TabWidget()
        self.grammars: list[TextEdit] = []
        self.grammar_highlighters: list[LarkHighlighter] = []
        files = settings['grammar.files']
        for i in range(number_tabs):
            tooltip_changer = partial(self.grammar_tabs.setTabToolTip, i)
            edit = TextEdit('grammar', tooltip_changer)
            edit.setFont(font)
            edit.setTabStopDistance(tabstopwidth)
            if not wrap_lines:
                edit.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
            self.grammar_tabs.addTab(edit, '{}'.format(i+1))
            self.grammars.append(edit)
            self.grammar_highlighters.append(LarkHighlighter(edit.document()))
            if files[i]:
                edit.load(files[i])
        self.grammar_tabs.setCurrentIndex(settings['grammar.active_tab'])
        l = QtWidgets.QVBoxLayout()
        l.addWidget(self.grammar_tabs)
        grammar_groupbox.setLayout(l)

        # transformer tabs
        transformer_groupbox = QtWidgets.QGroupBox('Transformer')
        self.transformer_tabs = TabWidget()
        self.transformers: list[TextEdit] = []
        self.transformer_highlighters: list[common.PythonHighlighter] = []
        files = settings['transformer.files']
        for i in range(number_tabs):
            tooltip_changer = partial(self.transformer_tabs.setTabToolTip, i)
            edit = TextEdit('transformer', tooltip_changer)
            edit.setFont(font)
            edit.setTabStopDistance(tabstopwidth)
            if not wrap_lines:
                edit.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
            self.transformer_tabs.addTab(edit, '{}'.format(i+1))
            self.transformers.append(edit)
            self.transformer_highlighters.append(common.PythonHighlighter(edit.document()))
            if files[i]:
                edit.load(files[i])
        self.transformer_tabs.setCurrentIndex(settings['transformer.active_tab'])
        l = QtWidgets.QVBoxLayout()
        l.addWidget(self.transformer_tabs)
        transformer_groupbox.setLayout(l)

        # test content tabs
        content_groupbox = QtWidgets.QGroupBox('Test content')
        self.content_tabs = TabWidget()
        self.contents: list[TextEdit] = []
        files = settings['content.files']
        for i in range(number_tabs):
            tooltip_changer = partial(self.content_tabs.setTabToolTip, i)
            edit = TextEdit('content', tooltip_changer)
            edit.setFont(font)
            edit.setTabStopDistance(tabstopwidth)
            if not wrap_lines:
                edit.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
            self.content_tabs.addTab(edit, '{}'.format(i+1))
            self.contents.append(edit)
            if files[i]:
                edit.load(files[i])
        self.content_tabs.setCurrentIndex(settings['content.active_tab'])
        l = QtWidgets.QVBoxLayout()
        l.addWidget(self.content_tabs)
        content_groupbox.setLayout(l)

        # parsed tree output
        parsed_groupbox = QtWidgets.QGroupBox('Parsed Tree')
        self.parsed = TextDisplay('parsed')
        self.parsed.setReadOnly(True)
        self.parsed.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse | QtCore.Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self.parsed.setFont(font)
        if not wrap_lines:
            self.parsed.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
        l = QtWidgets.QVBoxLayout()
        l.addWidget(self.parsed)
        parsed_groupbox.setLayout(l)

        # transformed output
        transformed_groupbox = QtWidgets.QGroupBox('Transformed')
        self.transformed = TextDisplay('transformed')
        self.transformed.setReadOnly(True)
        self.transformed.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse | QtCore.Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self.transformed.setFont(font)
        if not wrap_lines:
            self.transformed.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
        l = QtWidgets.QVBoxLayout()
        l.addWidget(self.transformed)
        transformed_groupbox.setLayout(l)

        # help window
        self.help_window = QtWidgets.QTextEdit(self)
        self.help_window.setWindowTitle('Help')
        self.help_window.setMinimumSize(int(minimal_window_size[0] * 0.8), int(minimal_window_size[1] * 0.8))
        self.help_window.setReadOnly(True)
        self.help_window.setWindowModality(QtCore.Qt.WindowModality.WindowModal)
        self.help_window.setWindowFlags(QtCore.Qt.WindowType.Window)
        self.help_window.setMarkdown(readme_text)
        cursor = self.help_window.textCursor()
        self.help_window.selectAll()
        self.help_window.setFontPointSize(10)  # for some reason the default is quite small
        cursor.clearSelection()
        self.help_window.setTextCursor(cursor)
        self.help_window.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse | QtCore.Qt.TextInteractionFlag.TextSelectableByKeyboard | QtCore.Qt.TextInteractionFlag.LinksAccessibleByMouse | QtCore.Qt.TextInteractionFlag.LinksAccessibleByKeyboard)


        # settings window
        self.settings_window = SettingsWindow(self)

        # search area
        self.search_area = SearchWidget()
        self.search_area.hide()

        # top toolbar
        toolbar = QtWidgets.QToolBar(self)

        # parse and transform action
        action = QtGui.QAction(load_icon('go'), 'Parse and transform (F5)', self)
        action.setShortcut(QtGui.QKeySequence(QtCore.Qt.Key.Key_F5))
        action.triggered.connect(self.update.emit)
        toolbar.addAction(action)

        toolbar.addSeparator()

        # new action
        action = QtGui.QAction(load_icon('new'), 'New (Ctrl + N)', self)
        action.setShortcut(QtGui.QKeySequence('Ctrl+N'))
        action.triggered.connect(self.new_action)
        toolbar.addAction(action)

        # load action
        action = QtGui.QAction(load_icon('load'), 'Load (Ctrl + L)', self)
        action.setShortcut(QtGui.QKeySequence('Ctrl+L'))
        action.triggered.connect(self.load_action)
        toolbar.addAction(action)

        # save action
        action = QtGui.QAction(load_icon('save'), 'Save (Ctrl + S)', self)
        action.setShortcut(QtGui.QKeySequence('Ctrl+S'))
        action.triggered.connect(self.save_action)
        toolbar.addAction(action)

        # search action
        action = QtGui.QAction(load_icon('search'), 'Search (Ctrl + F)', self)
        action.setShortcut(QtGui.QKeySequence('Ctrl+F'))
        action.triggered.connect(self.search_action)
        toolbar.addAction(action)

        toolbar.addSeparator()

        # show settings action
        action = QtGui.QAction(load_icon('settings'), 'Settings', self)
        action.triggered.connect(self.settings_window.show)
        toolbar.addAction(action)

        # show help action
        action = QtGui.QAction(load_icon('help'), 'Help (F1)', self)
        action.setShortcut(QtGui.QKeySequence(QtCore.Qt.Key.Key_F1))
        action.triggered.connect(self.help_window.show)
        toolbar.addAction(action)

        # status bar
        self.statusbar = QtWidgets.QStatusBar()

        # wrap grammar, transformer and content boxes in single widget
        self.left_splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Vertical)
        self.left_splitter.addWidget(grammar_groupbox)
        self.left_splitter.addWidget(transformer_groupbox)
        self.left_splitter.addWidget(content_groupbox)
        sz = settings['window.splitter.left.size']
        if sz:
            self.left_splitter.setSizes(sz)

        # create QSplitter and add all three columns
        self.column_splitter = QtWidgets.QSplitter()
        self.column_splitter.addWidget(self.left_splitter)
        self.column_splitter.addWidget(parsed_groupbox)
        self.column_splitter.addWidget(transformed_groupbox)
        sz = settings['window.splitter.columns.size']
        if sz:
            self.column_splitter.setSizes(sz)

        # layout
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(toolbar)
        layout.addWidget(self.search_area)
        layout.addWidget(self.column_splitter, stretch=1)
        layout.addWidget(self.statusbar)

    def content(self) -> str:
        """
        Retrieves the content of the actual test content tab.
        """
        return self.contents[self.content_tabs.currentIndex()].toPlainText()

    def grammar(self) -> str:
        """
        Retrieves the content of the actual grammar tab.
        """
        return self.grammars[self.grammar_tabs.currentIndex()].toPlainText()

    def transformer(self) -> str:
        """
        Retrieves the content of the actual transformer tab.
        """
        return self.transformers[self.transformer_tabs.currentIndex()].toPlainText()

    def set_parsed(self, text: str) -> None:
        """
        Sets the content of the parsed output edit area to text.
        """
        self.parsed.setTextNoScroll(text)

    def set_parsed_error(self, text: str) -> None:
        """
        Sets the content of the parsed output edit area to text printed in red and scrolls up.
        """
        self.parsed.setPlainText('')
        self.parsed.appendHtml('<font color="red"><strong>{}</strong></font>'.format(text))
        # TODO better formatting to better show the position of the error?

    def set_transformed(self, text: str) -> None:
        """
        Sets the content of the transformed output area to text.
        """
        self.transformed.setTextNoScroll(text)

    def set_transformed_error(self, text: str) -> None:
        """
        Sets the content of the transformed output edit area to text printed in red and scrolls up.
        """
        self.transformed.setPlainText('')
        self.transformed.appendHtml('<font color="red"><strong>{}</strong></font>'.format(text))

    def show_message(self, text: str) -> None:
        """
        Shows temporarily a message in the status bar.
        """
        self.statusbar.showMessage(text, 2000)

    def new_action(self) -> None:
        """
        The new content button has been pressed. If the focus is in one of the text edits on the left, call their
        respective method to set new default content.
        """
        focus = self.focusWidget()
        if isinstance(focus, TextEdit):
            focus.new()
        else:
            self.show_message('Cannot set new content here.')

    def load_action(self) -> None:
        """
        The load content button has been pressed. If the focus is in one of the text edits on the left, call their
        respective method to load new content.
        """
        focus = self.focusWidget()
        if isinstance(focus, TextEdit):
            focus.load()
        else:
            self.show_message('Cannot load content here.')

    def save_action(self) -> None:
        """
        The load content button has been pressed. If the focus is in one of the text edits on the left, call their
        respective method to load new content.
        """
        focus = self.focusWidget()
        if isinstance(focus, (TextEdit, TextDisplay)):
            focus.save()
        else:
            self.show_message('Cannot save content here.')

    def search_action(self) -> None:
        """
        The search button has been pressed. If the search area is visible, stop the search and make it invisible.
        """
        if self.search_area.isVisible():
            # if the search area is visible, hide it again
            self.search_area.reset_and_hide()
        else:
            # if the search area is hidden, and the focus is on a certain window, show it and set the focus
            focus = self.focusWidget()
            if isinstance(focus, (TextEdit, TextDisplay)):
                self.search_area.start_search(focus)
                self.search_area.show()

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        """
        Before the main window (and with it the application) can be closed, we need to check for unsaved modifications
        of the grammar/transformer/test content as well as storing the settings in a file.
        """
        # check for modified files and ask if needed to save or just save depending on the preference
        if settings['options.edit.automatic_save_preference'] != 2:
            for edits, name in ((self.grammars, 'Grammar'), (self.transformers, 'Transformer'), (self.contents, 'Content')):
                for i in range(len(edits)):
                    edit = edits[i]
                    if edit.is_modified():
                        if settings['options.edit.automatic_save_preference'] == 1:
                            save = True
                        else:
                            answer = QtWidgets.QMessageBox.warning(self, 'Unsaved modification', '{} tab {} contains unsaved modifications. Save?'.format(name, i+1), QtWidgets.QMessageBox.StandardButton.Ok | QtWidgets.QMessageBox.StandardButton.Cancel)
                            save = answer == QtWidgets.QMessageBox.StandardButton.Ok
                        if save:
                            edit.save()

        # update settings
        settings['window.size.width'] = self.width()
        settings['window.size.height'] = self.height()
        settings['window.splitter.columns.size'] = self.column_splitter.sizes()
        settings['window.splitter.left.size'] = self.left_splitter.sizes()

        settings['grammar.files'] = [x.file for x in self.grammars]
        settings['transformer.files'] = [x.file for x in self.transformers]
        settings['content.files'] = [x.file for x in self.contents]

        settings['grammar.active_tab'] = self.grammar_tabs.currentIndex()
        settings['transformer.active_tab'] = self.transformer_tabs.currentIndex()
        settings['content.active_tab'] = self.content_tabs.currentIndex()

        # save setting
        text = json.dumps(settings, indent=1, sort_keys=True)
        common.write_text(settings_file, text)

        event.accept()


def update(main_window: MainWindow) -> None:
    """
    One complete Lark run.
    :param main_window: The main window to retrieve and set text.
    """
    # TODO time execution of parsing and transforming and display as message

    # first the parse
    grammar = main_window.grammar()
    content = main_window.content()
    try:
        options: dict[str, Any] = {
            'start': settings['options.lark.starting_rule'],
            'parser': lark_parsers[settings['options.lark.parser']],
            'maybe_placeholders': settings['options.lark.maybe_placeholders'],
            'propagate_positions': settings['options.lark.propagate_positions'],
            'debug': False
        }
        if options['parser'] == 'earley':
            # ambiguity is only supported by the Earley parser
            options['ambiguity'] = lark_ambiguities[settings['options.lark.ambiguity']]
        parser = Lark(grammar, **options)
        parsed_tree = parser.parse(content)
    except Exception as e:
        main_window.set_parsed_error('{}: {}'.format(type(e).__name__, e))
        # main_window.set_parsed_error(traceback.format_exc())
        main_window.show_message('Exception during parse')

        # no need to transform
        main_window.set_transformed('')
        return
    main_window.set_parsed(parsed_tree.pretty())

    # then transform
    transformer = main_window.transformer()
    try:
        # TODO make sure that the class is really called MyTransformer and maybe sanitize or other security checks
        exec(transformer, globals(), globals())
        transformed_object = MyTransformer().transform(parsed_tree)  # type: ignore[name-defined]  # MyTransformer is defined by the exec above
        if isinstance(transformed_object, (list, tuple)):
            main_window.set_transformed('\n'.join((str(x) for x in transformed_object)))
        elif isinstance(transformed_object, dict):
            main_window.set_transformed('\n'.join(('{}: {}'.format(k, v) for k, v in transformed_object.items())))
        else:
            main_window.set_transformed(str(transformed_object))
    except Exception as e:
        main_window.set_transformed_error('{}: {}'.format(type(e).__name__, e))
        # main_window.set_transformed_error(traceback.format_exc())
        main_window.show_message('Exception during transform')


def load_icon(name: str) -> QtGui.QIcon:
    """
    Loads an icon (as QIcon) from our resources place.
    :param name: Just the name part from the icon file.
    :return: The QIcon.
    """
    path = os.path.join(root_path, 'resources', 'icon_' + name + '.png')
    icon = QtGui.QIcon(path)
    return icon


def exception_hook(exc_type: type[BaseException], exc_value: BaseException, exc_traceback: TracebackType | None) -> None:
    """
    Use sys.__excepthook__, the standard hook.
    """
    sys.__excepthook__(exc_type, exc_value, exc_traceback)


if __name__ == '__main__':

    # fix Qt eating exceptions (see http://stackoverflow.com/q/14493081/1536976)
    sys.excepthook = exception_hook

    # root path is file path
    root_path = os.path.dirname(__file__)

    # read readme file (for the help window)
    readme_text = common.read_text(os.path.join(root_path, 'README.md'))

    # read settings
    settings_file = os.path.join(root_path, 'settings.json')
    settings = dict(default_settings)
    try:
        text = common.read_text(settings_file)
        stored_settings = json.loads(text)
        # we only take keys from the stored settings that are in default_settings (cleanup obsolete keys), keys missing
        # in the stored settings (e.g. new options) keep their default values
        settings.update({k: v for k, v in stored_settings.items() if k in default_settings})
    except:
        pass

    # create app
    app = QtWidgets.QApplication([])
    app.setWindowIcon(load_icon('app'))

    # fix settings
    # remove broken paths
    if not isinstance(settings['path.current'], str) or not os.path.isdir(settings['path.current']):
        settings['path.current'] = root_path
    # screen got smaller than last time, adapt
    screen_size = app.primaryScreen().size()
    if settings['window.size.width'] > screen_size.width() or settings['window.size.height'] > screen_size.height():
        settings['window.size.width'] = min(settings['window.size.width'], screen_size.width())
        settings['window.size.height'] = min(settings['window.size.height'], screen_size.height())
        settings['window.splitter.columns.size'] = None
        settings['window.splitter.left.size'] = None

    # show main window
    window = MainWindow()
    window.show()
    window.update.connect(partial(update, window))
    window.update.emit()

    # start Qt app execution
    sys.exit(app.exec())
