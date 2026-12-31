"""
  Lark (version 1.x) grammar tester with a convenient GUI based on PySide6 (Qt 6).
  For more information, see README.md.
"""

from __future__ import annotations

import sys
import os
import contextlib
import html
import io
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
import json
import pprint
import re
from types import TracebackType
from typing import Any, Literal, Protocol, TypeAlias
import lark
from lark import Lark, Transformer, Discard, v_args  # Transformer, Discard, v_args might be used in the Transformer
from PySide6 import QtWidgets, QtCore, QtGui
from lark_tester import common

# constants
lark_parsers = ('lalr', 'earley')
lark_parser_names = ('LALR(1)', 'Earley')
lark_lexers = ('auto', 'basic', 'contextual', 'dynamic', 'dynamic_complete')
lark_lexer_names = ('Auto (contextual for LALR, dynamic for Earley)', 'Basic (LALR, Earley)', 'Contextual (LALR only)',
                    'Dynamic (Earley only)', 'Dynamic complete (Earley only)')
lark_ambiguities = ('resolve', 'explicit')  # only used by the Earley parser
lark_ambiguity_names = ('Resolve (choose one derivation)', 'Explicit (show all derivations as _ambig nodes)')
transformed_format_names = ('Simple (one line per item)', 'Python structure (indented)')
maximal_printed_length = 100_000  # characters, longer output of the transformer is cut
transformed_width = 80  # line width of the Python structure format
color_schemes = (None, QtCore.Qt.ColorScheme.Light, QtCore.Qt.ColorScheme.Dark)  # None: scheme of the system
color_scheme_names = ('System', 'Light', 'Dark')
icon_sizes = (16, 24, 32, 48, 64, 128)
minimal_window_size = (1200, 800)
number_tabs = 4
automatic_update_delay = 700  # ms without further changes before an automatic run
automatic_save_preferences = ['Ask for every open file', 'Always save', 'Never save']

error_color = 'red'
error_color_dark = '#ff7b72'

#: modes of the read-only output displays
DisplayMode: TypeAlias = Literal['parsed', 'transformed', 'printed']
#: modes of the editable text edits
EditMode: TypeAlias = Literal['grammar', 'transformer', 'content']

edit_names: dict[EditMode, str] = {'grammar': 'grammar', 'transformer': 'transformer', 'content': 'test content'}
transformer_file_name = '<transformer>'  # stands for the transformer text in tracebacks

# default settings
default_settings: dict[str, Any] = {
    'options.edit.tabs.replace': True,
    'options.edit.tabs.replacement_spaces': 4,
    'options.edit.wrap_lines': True,
    'options.edit.show_line_numbers': True,
    'options.edit.automatic_save_preference': 0,
    'options.lark.parser': 1,  # Earley, Lark's own default
    'options.lark.lexer': 0,
    'options.lark.starting_rule': 'start',
    'options.lark.ambiguity': 0,
    'options.lark.maybe_placeholders': True,
    'options.lark.propagate_positions': False,
    'options.lark.tree_view': False,
    'options.lark.highlight_output': True,
    'options.lark.transformed_format': 0,
    'options.lark.automatic_update': False,
    'options.window.color_scheme': 0,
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
    The mode is one of ('parsed', 'transformed', 'printed').
    """

    def __init__(self, mode: DisplayMode) -> None:
        """
        Initializes the widget. Sets the mode.
        """
        super().__init__(settings['options.edit.show_line_numbers'])
        if mode not in ('parsed', 'transformed', 'printed'):
            raise RuntimeError('unknown mode')
        self.mode = mode

    def save(self) -> bool:
        """
        Saves the content to file.
        :return: True if the content was saved, False if cancelled or writing failed.
        """
        # show file save dialog
        file, _ = QtWidgets.QFileDialog.getSaveFileName(self, 'Save {} to file'.format(self.mode), settings['path.current'], "All files (*.*)")

        #  if the open save dialog was canceled or no file is given, do nothing
        if not file:
            return False

        # we should save
        settings['path.current'] = os.path.dirname(file)
        try:
            common.write_text(file, self.toPlainText())
        except OSError as e:
            QtWidgets.QMessageBox.warning(self, 'Save failed', 'Could not save {}: {}'.format(file, e))
            return False
        return True


class TextEdit(common.CodeEditor):
    """
    A code editor that can load and store text from and to file.
    The mode is one of ('grammar', 'transformer', 'content') and influences the file filter.
    """

    #: signal, there are unsaved modifications (True) or not anymore (False)
    modified_changed = QtCore.Signal(bool)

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
        self.newline: str | None = None  # line ending of the file, None for the default of the system
        self.unavailable_file: str | None = None  # file of the last session that could not be loaded
        self.read_content = ''
        self._last_modified = False  # last emitted state
        self.textChanged.connect(self._check_modified)
        if self.mode == 'grammar':
            self.file_filter = "Lark grammar (*.lark);;All files (*.*)"
        elif self.mode == 'transformer':
            self.file_filter = "Python file (*.py);;All files (*.*)"
        else:
            self.file_filter = "All files (*.*)"

    def keyPressEvent(self, e: QtGui.QKeyEvent) -> None:
        """
        Handles the indentation (for 'grammar' and 'transformer' mode only): Tab indents the selected lines or inserts
        a tab (or spaces, if desired), Shift+Tab unindents and Enter keeps the indentation of the current line.
        """
        if self.mode in ('grammar', 'transformer'):
            # the Enter key of the number pad has the keypad modifier
            modifiers = e.modifiers() & ~QtCore.Qt.KeyboardModifier.KeypadModifier
            plain = modifiers == QtCore.Qt.KeyboardModifier.NoModifier
            if e.key() == QtCore.Qt.Key.Key_Tab and plain:
                if self.textCursor().hasSelection():
                    self.indent_lines()
                else:
                    self.insertPlainText(self.indentation())
                return
            if e.key() == QtCore.Qt.Key.Key_Backtab and modifiers == QtCore.Qt.KeyboardModifier.ShiftModifier:
                self.unindent_lines()
                return
            if e.key() in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter) and plain:
                self.insert_line_break()
                return
        super().keyPressEvent(e)

    @staticmethod
    def indentation() -> str:
        """
        :return: The text of one indentation level.
        """
        if settings['options.edit.tabs.replace']:
            return ' ' * settings['options.edit.tabs.replacement_spaces']
        return '\t'

    def selected_blocks(self) -> list[QtGui.QTextBlock]:
        """
        :return: The lines touched by the selection or the line of the cursor. A last line of which nothing is selected
                 (the selection ends at its start) does not count.
        """
        cursor = self.textCursor()
        block = self.document().findBlock(cursor.selectionStart())
        blocks = [block]
        while block.next().isValid() and block.next().position() < cursor.selectionEnd():
            block = block.next()
            blocks.append(block)
        return blocks

    def indent_lines(self) -> None:
        """
        Indents the selected lines (except empty ones) by one level, as a single undo step.
        """
        cursor = QtGui.QTextCursor(self.document())
        cursor.beginEditBlock()
        for block in self.selected_blocks():
            if block.text():
                cursor.setPosition(block.position())
                cursor.insertText(self.indentation())
        cursor.endEditBlock()

    def unindent_lines(self) -> None:
        """
        Removes one level (a tab or up to the number of replacement spaces) from the selected lines or the current
        line, as a single undo step.
        """
        level = re.compile(r'\t| {1,%d}' % settings['options.edit.tabs.replacement_spaces'])
        cursor = QtGui.QTextCursor(self.document())
        cursor.beginEditBlock()
        for block in self.selected_blocks():
            match = level.match(block.text())
            if match:
                cursor.setPosition(block.position())
                cursor.setPosition(block.position() + match.end(), QtGui.QTextCursor.MoveMode.KeepAnchor)
                cursor.removeSelectedText()
        cursor.endEditBlock()

    def insert_line_break(self) -> None:
        """
        Starts a new line with the same indentation as the current one (only the part in front of the cursor).
        """
        cursor = self.textCursor()
        start = cursor.selectionStart()
        block = self.document().findBlock(start)
        before = block.text()[:start - block.position()]
        cursor.insertText('\n' + before[:len(before) - len(before.lstrip(' \t'))])
        self.setTextCursor(cursor)
        self.ensureCursorVisible()

    def confirm_discard(self) -> bool:
        """
        Asks whether unsaved modifications may be thrown away. Does not ask if there are none.
        :return: True if it is ok to replace the content.
        """
        if not self.is_modified():
            return True
        answer = QtWidgets.QMessageBox.question(
            self, 'Unsaved modification', 'The current content contains unsaved modifications. Discard them?',
            QtWidgets.QMessageBox.StandardButton.Discard | QtWidgets.QMessageBox.StandardButton.Cancel)
        return answer == QtWidgets.QMessageBox.StandardButton.Discard

    def new(self) -> None:
        """
        Sets a new default text depending on the mode (after confirming to discard unsaved modifications).
        """
        if not self.confirm_discard():
            return
        if self.mode == 'transformer':
            content = '# transformer\n\nclass MyTransformer(Transformer):\n    null = lambda self, _: None\n    true = lambda self, _: True\n    false = lambda self, _: False\n'
        elif self.mode == 'grammar':
            content = '// grammar\n\nstart:'
        else:
            content = ''
        self.read_content = content
        self.setPlainText(content)
        self.file = None
        self.newline = None
        self.unavailable_file = None
        self.tooltip_changer(self.file)

    def load(self, file: str | None = None) -> None:
        """
        Loads content from a file.
        :param file: If given, the file (of the last session) that content should be loaded from. If that is not
                     possible, it is remembered as unavailable.
        """
        restore = bool(file)
        if file:
            # check if file is existing, if not only remember it
            if not os.path.isfile(file):
                self.set_unavailable(file, 'File not found')
                return
        else:
            # no file specified, show file open dialog
            file, _ = QtWidgets.QFileDialog.getOpenFileName(self, 'Open File', settings['path.current'], self.file_filter)
            #  if the open file dialog was canceled, do nothing
            if not file:
                return

        # file exists, we should load it (unless that would silently discard modifications)
        settings['path.current'] = os.path.dirname(file)
        if not self.confirm_discard():
            return
        try:
            content, newline = common.read_text_and_newline(file)
        except OSError as e:
            if restore:
                self.set_unavailable(file, 'Could not read file')
                return
            QtWidgets.QMessageBox.warning(self, 'Load failed', 'Could not read {}: {}'.format(file, e))
            return
        self.file = file
        self.newline = newline
        self.unavailable_file = None
        self.tooltip_changer(self.file)

        # replace tabs if desired and set as content; the replaced text is the reference for is_modified()
        if settings['options.edit.tabs.replace']:
            content = content.replace('\t', ' ' * settings['options.edit.tabs.replacement_spaces'])
        self.read_content = content
        self.setPlainText(content)

    def set_unavailable(self, file: str, reason: str) -> None:
        """
        Remembers a file that could not be loaded, so that it is tried again at the next start (see stored_file()).
        """
        self.unavailable_file = file
        self.tooltip_changer('{}: {}'.format(reason, file))

    def stored_file(self) -> str | None:
        """
        :return: The file to load at the next start. An unavailable one is kept until the tab gets another content by
                 new, load or save.
        """
        return self.file or self.unavailable_file

    def save(self, ask_name: bool = False) -> bool:
        """
        Saves the content to file (either specified before or asks for a name.).
        :param ask_name: Always ask for a name. The new file becomes the file of this edit.
        :return: True if the content was saved, False if cancelled or writing failed.
        """
        if self.file and not ask_name:
            file = self.file
        else:
            # show file save dialog
            file, _ = QtWidgets.QFileDialog.getSaveFileName(self, 'Save File', self.file or settings['path.current'], self.file_filter)

        #  if the open save dialog was canceled or no file is given, do nothing
        if not file:
            return False

        # we should save
        settings['path.current'] = os.path.dirname(file)
        content = self.toPlainText()
        try:
            common.write_text(file, content, self.newline)
        except OSError as e:
            QtWidgets.QMessageBox.warning(self, 'Save failed', 'Could not save {}: {}'.format(file, e))
            return False
        self.file = file
        self.unavailable_file = None
        self.tooltip_changer(self.file)
        self.read_content = content
        self._check_modified()
        return True

    def is_modified(self) -> bool:
        """
        :return: True if the content has been modified since the last load/save operation.
        """
        return self.read_content != self.toPlainText()

    def _check_modified(self) -> None:
        """
        Emits modified_changed if the state is not the last emitted one.
        """
        modified = self.is_modified()
        if modified != self._last_modified:
            self._last_modified = modified
            self.modified_changed.emit(modified)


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

    #: signal, the settings have been updated (when the window is closed)
    changed = QtCore.Signal()

    #: signal, at least one of the Lark options has another value (emitted after changed)
    lark_changed = QtCore.Signal()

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

        self.lark_lexer_combobox = QtWidgets.QComboBox(self)
        self.lark_lexer_combobox.addItems(lark_lexer_names)
        self.lark_lexer_combobox.setCurrentIndex(settings['options.lark.lexer'])
        self.lark_lexer_combobox.setToolTip('Lexer must fit the parser, otherwise Lark reports an error.')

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
        self.lark_propagate_positions.setToolTip('If checked, tree nodes get line/column information (tree.meta). '
                                                 'Then the collapsible tree also knows the exact text of a rule.')

        self.show_tree_view = QtWidgets.QCheckBox()
        self.show_tree_view.setChecked(settings['options.lark.tree_view'])
        self.show_tree_view.setToolTip('Show collapsible rules and tokens on the next parse.')

        self.highlight_output = QtWidgets.QCheckBox()
        self.highlight_output.setChecked(settings['options.lark.highlight_output'])
        self.highlight_output.setToolTip('Color rules and tokens in the text view on the next parse.')

        self.transformed_format_combobox = QtWidgets.QComboBox(self)
        self.transformed_format_combobox.addItems(transformed_format_names)
        self.transformed_format_combobox.setCurrentIndex(settings['options.lark.transformed_format'])
        self.transformed_format_combobox.setToolTip('Format of the transformed output on the next run.')

        self.automatic_update = QtWidgets.QCheckBox()
        self.automatic_update.setChecked(settings['options.lark.automatic_update'])
        self.automatic_update.setToolTip('Run shortly after changes of the grammar, test content or Lark settings. '
                                         'Changes of the transformer still need F5.')

        l = QtWidgets.QFormLayout(lark_groupbox)
        l.addRow('Parser', self.lark_parser_combobox)
        l.addRow('Lexer', self.lark_lexer_combobox)
        l.addRow('Ambiguity (Earley)', self.lark_ambiguity_combobox)
        l.addRow('Starting rule', self.lark_start_rule_edit)
        l.addRow('Maybe placeholders', self.lark_maybe_placeholders)
        l.addRow('Propagate positions', self.lark_propagate_positions)
        l.addRow('Collapsible parse tree', self.show_tree_view)
        l.addRow('Highlight parse output', self.highlight_output)
        l.addRow('Transformed output', self.transformed_format_combobox)
        l.addRow('Parse automatically after changes', self.automatic_update)

        # edits group box
        edits_groupbox = QtWidgets.QGroupBox('Edit')

        self.edit_replace_tabs = QtWidgets.QCheckBox()
        self.edit_replace_tabs.setChecked(settings['options.edit.tabs.replace'])
        self.edit_number_spaces = QtWidgets.QSpinBox()
        self.edit_number_spaces.setRange(1, 20)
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

        # window group box
        window_groupbox = QtWidgets.QGroupBox('Window')

        self.color_scheme_combobox = QtWidgets.QComboBox()
        self.color_scheme_combobox.addItems(color_scheme_names)
        self.color_scheme_combobox.setCurrentIndex(settings['options.window.color_scheme'])

        l = QtWidgets.QFormLayout(window_groupbox)
        l.addRow('Color scheme', self.color_scheme_combobox)

        # put all the group boxes in one layout
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(lark_groupbox)
        layout.addWidget(edits_groupbox)
        layout.addWidget(window_groupbox)
        layout.addWidget(QtWidgets.QLabel(
            'The color scheme and the edit options (except "Automatic save on exit") apply after a restart.'))
        layout.addStretch()

    def closeEvent(self, a0: QtGui.QCloseEvent) -> None:
        """
        Need to save the state of the dialog in the settings when closed.
        """

        previous = dict(settings)

        # update settings
        settings['options.lark.parser'] = self.lark_parser_combobox.currentIndex()
        settings['options.lark.lexer'] = self.lark_lexer_combobox.currentIndex()
        starting_rule = self.lark_start_rule_edit.text()
        if starting_rule:
            settings['options.lark.starting_rule'] = starting_rule
        settings['options.lark.ambiguity'] = self.lark_ambiguity_combobox.currentIndex()
        settings['options.lark.maybe_placeholders'] = self.lark_maybe_placeholders.isChecked()
        settings['options.lark.propagate_positions'] = self.lark_propagate_positions.isChecked()
        settings['options.lark.tree_view'] = self.show_tree_view.isChecked()
        settings['options.lark.highlight_output'] = self.highlight_output.isChecked()
        settings['options.lark.transformed_format'] = self.transformed_format_combobox.currentIndex()
        settings['options.lark.automatic_update'] = self.automatic_update.isChecked()
        settings['options.edit.tabs.replace'] = self.edit_replace_tabs.isChecked()
        settings['options.edit.tabs.replacement_spaces'] = self.edit_number_spaces.value()
        settings['options.edit.wrap_lines'] = self.edit_wrap_lines.isChecked()
        settings['options.edit.show_line_numbers'] = self.edit_show_line_numbers.isChecked()
        settings['options.edit.automatic_save_preference'] = self.edit_automatic_save.currentIndex()
        settings['options.window.color_scheme'] = self.color_scheme_combobox.currentIndex()
        self.changed.emit()
        if any(settings[key] != previous[key] for key in settings if key.startswith('options.lark.')):
            self.lark_changed.emit()


class LarkHighlighter(QtGui.QSyntaxHighlighter):
    """
    Highlighter for the Lark grammar. Doesn't use Lark itself, because a grammar is mostly incomplete while typing.
    Instead, all tokens (modelled on the terminals in lark.load_grammar) are matched in a single pass, so that e.g.
    quotes inside a regular expression do not start a string.
    """

    styles: dict[str, QtGui.QTextCharFormat] = {
        'statement': common.createTextCharFormat('mediumblue', style='bold'),
        'comment': common.createTextCharFormat('darkgray', style='italic'),
        'string': common.createTextCharFormat('darkcyan', style='bold'),
        'regexp': common.createTextCharFormat('darkgreen'),
        'rule': common.createTextCharFormat('darkmagenta'),
        'terminal': common.createTextCharFormat('saddlebrown'),
        'number': common.createTextCharFormat('mediumblue'),
        'operator': common.createTextCharFormat('dimgray', style='bold')
    }

    # the same on a dark background
    dark_styles: dict[str, QtGui.QTextCharFormat] = {
        'statement': common.createTextCharFormat('#6cb6ff', style='bold'),
        'comment': common.createTextCharFormat('#a0a0a0', style='italic'),
        'string': common.createTextCharFormat('#4ec9b0', style='bold'),
        'regexp': common.createTextCharFormat('#8fce7a'),
        'rule': common.createTextCharFormat('#e08ee0'),
        'terminal': common.createTextCharFormat('#e0a878'),
        'number': common.createTextCharFormat('#6cb6ff'),
        'operator': common.createTextCharFormat('#c0c0c0', style='bold')
    }

    # the names are keys of styles, the leftmost match wins and at the same position the first one in this list
    tokens: tuple[tuple[str, str], ...] = (
        ('comment', r'(?://|#).*'),
        ('string', r'"(?:\\.|[^"\\])*+"i?'),
        ('regexp', r'/(?!/)(?:\\.|[^/\\])*+/[imslux]*'),
        ('statement', r'%(?:ignore|import|declare|override|extend)\b'),
        ('terminal', r'\b_?[A-Z][_A-Z0-9]*\b'),
        ('rule', r'\b_?[a-z][_a-z0-9]*\b'),
        ('number', r'[+-]?\b\d+\b'),
        ('operator', r'->|\.\.|[|:*+?!~]')
    )

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """
        Selects the styles and combines the tokens to a single regular expression.
        """
        super().__init__(*args, **kwargs)
        if common.is_dark():
            self.styles = self.dark_styles
        self.regex = QtCore.QRegularExpression('|'.join(f'(?<{name}>{pattern})' for name, pattern in self.tokens))

    def highlightBlock(self, text: str) -> None:
        """
        Highlights a block.
        """
        matches = self.regex.globalMatch(text)
        while matches.hasNext():
            match = matches.next()
            # every token is a capture group of its own without inner groups, so the last one is the one that matched
            name = self.tokens[match.lastCapturedIndex() - 1][0]
            self.setFormat(match.capturedStart(), match.capturedLength(), self.styles[name])


def _pretty_styles(tree: lark.Tree[Any], level: int = 0) -> list[tuple[int, str]]:
    """
    Describes the lines of tree.pretty(), which has the same structure: the length of the leading part with the rule name
    (0 if there is none) and the style of the remaining line. The text alone is ambiguous, tokens can look like rules.
    """
    def value_lines(child: object) -> list[tuple[int, str]]:
        style = 'none' if child is None else 'value'
        return [(0, style)] * (str(child).count('\n') + 1)

    rule_length = 2 * level + len(str(tree.data))
    if len(tree.children) == 1 and not isinstance(tree.children[0], lark.Tree):
        # a single value is on the same line as the rule
        first, *others = value_lines(tree.children[0])
        return [(rule_length, first[1]), *others]
    lines = [(rule_length, 'value')]
    for child in tree.children:
        lines.extend(_pretty_styles(child, level + 1) if isinstance(child, lark.Tree) else value_lines(child))
    return lines


class ParseHighlighter(QtGui.QSyntaxHighlighter):
    """
    Highlighter for the parsed output. The styles of the lines come from the parse tree, set them before the text.
    """

    styles: dict[str, QtGui.QTextCharFormat] = {
        'rule': LarkHighlighter.styles['rule'],
        'value': LarkHighlighter.styles['string'],
        'none': LarkHighlighter.styles['comment']
    }

    # the same on a dark background
    dark_styles: dict[str, QtGui.QTextCharFormat] = {
        'rule': LarkHighlighter.dark_styles['rule'],
        'value': LarkHighlighter.dark_styles['string'],
        'none': LarkHighlighter.dark_styles['comment']
    }

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """
        Selects the styles, starts without any highlighting.
        """
        super().__init__(*args, **kwargs)
        if common.is_dark():
            self.styles = self.dark_styles
        self.lines: list[tuple[int, str]] = []  # see _pretty_styles()

    def highlightBlock(self, text: str) -> None:
        """
        Highlights a block.
        """
        block = self.currentBlock()
        if block.blockNumber() < len(self.lines):
            rule_length, style = self.lines[block.blockNumber()]
            self.setFormat(0, rule_length, self.styles['rule'])
            self.setFormat(rule_length, block.length() - rule_length, self.styles[style])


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

        # position and number of matches
        self.count_label = QtWidgets.QLabel('')

        # internal parameters
        self.target: TextEdit | TextDisplay | None = None
        self.current: int | None = None  # index of the current match in all_extra_selections
        self.all_extra_selections: list[QtWidgets.QTextEdit.ExtraSelection] = []
        self.current_extra_selection: list[QtWidgets.QTextEdit.ExtraSelection] = []

        # layout window
        layout = QtWidgets.QHBoxLayout(self)
        layout.addWidget(self.label)
        layout.addWidget(self.edit)
        layout.addWidget(self.button_previous)
        layout.addWidget(self.button_next)
        layout.addWidget(self.count_label)
        layout.addStretch()

        # formats for highlighting all search results and the next search result
        if common.is_dark():
            self.fmt_all = common.createTextCharFormat('white', '#6b5900')
            self.fmt_current = common.createTextCharFormat('black', '#6cb6ff')
        else:
            self.fmt_all = common.createTextCharFormat(background_color=QtCore.Qt.GlobalColor.yellow)
            self.fmt_current = common.createTextCharFormat(QtCore.Qt.GlobalColor.white, QtCore.Qt.GlobalColor.blue)

    def start_search(self, target: TextEdit | TextDisplay) -> None:
        """
        Initializes itself with a new target. Text selected there (within a single line) is the initial search text.
        :param target: A derivative of QPlainTextEdit/QTextEdit
        """
        # update target and connect
        self.target = target
        self.target.textChanged.connect(self.update_search)
        # update display
        self.label.setText('Search in ({})'.format(target.mode))
        selected_text = target.textCursor().selectedText()
        self.edit.setText('' if '\u2029' in selected_text else selected_text)  # Qt's paragraph separator
        self.edit.selectAll()
        self.edit.setFocus()
        self.update()

    def update_search(self) -> None:
        """
        The search text has changed. Update the selections.
        """
        if self.target is None:
            return
        search_text = self.edit.text()

        self.current = None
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
        Goes to the next or previous match, continues at the other end if there is none.
        :param mode: 'forward' or 'backward'
        """
        if self.target is None or not self.all_extra_selections:
            return
        matches: list[QtGui.QTextCursor] = [x.cursor for x in self.all_extra_selections]  # type: ignore[attr-defined]
        cursor = self.target.textCursor()

        if self.current is not None and cursor.position() == matches[self.current].selectionEnd():
            index = self.current + (1 if mode == 'forward' else -1)
        elif mode == 'forward':
            # first match behind the cursor
            index = sum(x.selectionStart() < cursor.selectionEnd() for x in matches)
        else:
            # last match in front of the cursor
            index = sum(x.selectionEnd() <= cursor.selectionStart() for x in matches) - 1
        self.current = index % len(matches)

        extra_selection = QtWidgets.QTextEdit.ExtraSelection()
        extra_selection.cursor = matches[self.current]  # type: ignore[attr-defined]  # missing in the PySide6 stubs
        extra_selection.format = self.fmt_current  # type: ignore[attr-defined]
        self.current_extra_selection = [extra_selection]

        # the cursor moves to the end of the match without selecting it, which would hide the highlighting
        cursor.setPosition(matches[self.current].selectionEnd())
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
        Sets the updated selections on the target, shows the number of matches and enables the previous/next buttons if
        there are any.
        """
        if self.target is None:
            return
        self.target.setSearchSelections(self.all_extra_selections + self.current_extra_selection)

        count = len(self.all_extra_selections)
        self.button_previous.setEnabled(count > 0)
        self.button_next.setEnabled(count > 0)
        if not self.edit.text():
            self.count_label.setText('')
        elif count == 0:
            self.count_label.setText('No matches')
        elif self.current is None:
            self.count_label.setText('1 match' if count == 1 else f'{count} matches')
        else:
            self.count_label.setText(f'{self.current + 1} of {count}')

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
        Whenever the escape key is pressed, we want to hide the search widget and abandon the search. Enter and
        Shift+Enter go to the next and previous match.
        """
        if e.key() == QtCore.Qt.Key.Key_Escape:
            self.reset_and_hide()
        elif e.key() in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter):
            backward = bool(e.modifiers() & QtCore.Qt.KeyboardModifier.ShiftModifier)
            self.update_current('backward' if backward else 'forward')
        else:
            super().keyPressEvent(e)


#: item data role of the range (start and end position in the parsed text) of a node, None if unknown
source_role = QtCore.Qt.ItemDataRole.UserRole


def _source_range(positions: object) -> tuple[int, int] | None:
    """
    The range of a token or of the meta information of a rule, None if it has none or is empty.
    """
    start, end = getattr(positions, 'start_pos', None), getattr(positions, 'end_pos', None)
    return (start, end) if start is not None and end is not None and start < end else None


def _tree_item(node: lark.Tree[Any] | lark.Token | None) -> QtGui.QStandardItem:
    """
    Build a row for a rule and its children, a token or a missing optional value.
    """
    if isinstance(node, lark.Tree):
        item = QtGui.QStandardItem(str(node.data))
        ranges = []
        for child in node.children:
            child_item = _tree_item(child)
            item.appendRow(child_item)
            if child_item.data(source_role):
                ranges.append(child_item.data(source_role))
        # exact with propagate_positions, otherwise derived from the children (without filtered tokens)
        source_range = _source_range(node.meta)
        if source_range is None and ranges:
            source_range = min(x[0] for x in ranges), max(x[1] for x in ranges)
        item.setData(source_range, source_role)
        return item
    if isinstance(node, lark.Token):
        item = QtGui.QStandardItem(f'{node.type}: {str(node)!r}')
        item.setData(_source_range(node), source_role)
        return item
    return QtGui.QStandardItem('None')


class MainWindow(QtWidgets.QWidget):
    """
    The main window of the Lark tester.
    """

    #: signal, update button has been pressed
    update = QtCore.Signal()  # type: ignore[assignment]  # intentionally shadows QWidget.update

    #: signal, the grammar, test content or a Lark option has changed and an automatic run is due
    automatic_update = QtCore.Signal()

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """
        Sets up the graphics view, the toolbar and the tracker rectangle.
        """
        super().__init__(*args, **kwargs)

        # window size
        self.setMinimumSize(minimal_window_size[0], minimal_window_size[1])
        self.resize(settings['window.size.width'], settings['window.size.height'])
        self.setWindowTitle('Lark Tester (Lark {})'.format(lark.__version__))

        # editable tabs
        self._highlighters: list[QtGui.QSyntaxHighlighter] = []  # keeps them alive
        grammar_groupbox, self.grammar_tabs, self.grammars = self._create_tabs('grammar', 'Grammar', LarkHighlighter)
        transformer_groupbox, self.transformer_tabs, self.transformers = self._create_tabs(
            'transformer', 'Transformer', common.PythonHighlighter)
        content_groupbox, self.content_tabs, self.contents = self._create_tabs('content', 'Test content')

        # parsed tree output
        parsed_groupbox = QtWidgets.QGroupBox('Parsed Tree')
        self.parsed = TextDisplay('parsed')
        self.parsed.setReadOnly(True)
        self.parsed.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse | QtCore.Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self._set_up_editor(self.parsed)
        self.parsed_highlighter = ParseHighlighter(self.parsed.document())
        self.parsed_tree = QtWidgets.QTreeView()
        self.parsed_tree.setFont(self.parsed.font())
        self.parsed_tree.setHeaderHidden(True)
        self.parsed_tree.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.parsed_model = QtGui.QStandardItemModel(self.parsed_tree)
        self.parsed_tree.setModel(self.parsed_model)
        self.parsed_tree.header().setStretchLastSection(False)
        self.parsed_tree.header().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        # the current index is not sufficient, Qt also sets it when the tree gets the focus
        self.parsed_tree.selectionModel().selectionChanged.connect(self.show_node_source)
        self.parsed_tree.clicked.connect(self.show_node_source)  # also if it is selected already
        self.parsed_tree.doubleClicked.connect(self._node_double_clicked)
        self._parsed_content: tuple[TextEdit, str] | None = None  # test content the tree belongs to
        self._following_node = False  # True while a node changes the test content tab
        self.parsed_stack = QtWidgets.QStackedWidget()
        self.parsed_stack.addWidget(self.parsed)
        self.parsed_stack.addWidget(self.parsed_tree)
        l = QtWidgets.QVBoxLayout()
        l.addWidget(self.parsed_stack)
        parsed_groupbox.setLayout(l)

        # transformed output
        transformed_groupbox = QtWidgets.QGroupBox('Transformed')
        self.transformed = TextDisplay('transformed')
        self.transformed.setReadOnly(True)
        self.transformed.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse | QtCore.Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self._set_up_editor(self.transformed)
        l = QtWidgets.QVBoxLayout()
        l.addWidget(self.transformed)
        transformed_groupbox.setLayout(l)

        # output of print() in the transformer, only visible if there is any
        self.printed_groupbox = QtWidgets.QGroupBox('Printed output')
        self.printed = TextDisplay('printed')
        self.printed.setReadOnly(True)
        self.printed.setTextInteractionFlags(self.transformed.textInteractionFlags())
        self._set_up_editor(self.printed)
        l = QtWidgets.QVBoxLayout(self.printed_groupbox)
        l.addWidget(self.printed)
        self.printed_groupbox.hide()
        right_splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Vertical)
        right_splitter.addWidget(transformed_groupbox)
        right_splitter.addWidget(self.printed_groupbox)
        right_splitter.setStretchFactor(0, 2)
        right_splitter.setStretchFactor(1, 1)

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

        # save as action, in a menu next to the save button. The button for the menu has a text, because Qt draws the
        # arrow of a button with a menu always in black.
        self.save_menu_button = QtWidgets.QToolButton()
        self.save_menu_button.setText('\u25be')
        self.save_menu_button.setToolTip('More save options')
        self.save_menu_button.setAutoRaise(True)
        self.save_menu_button.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        toolbar.addWidget(self.save_menu_button)
        action = QtGui.QAction('Save as...', self)
        action.setShortcut(QtGui.QKeySequence('Ctrl+Shift+S'))
        action.triggered.connect(self.save_as_action)
        self.addAction(action)  # the shortcut does not work if the action is only in the menu
        self.save_menu = QtWidgets.QMenu(self)
        self.save_menu.addAction(action)
        self.save_menu_button.clicked.connect(self.show_save_menu)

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
        self.position_button = QtWidgets.QToolButton()
        self.position_button.setAutoRaise(True)
        self.position_button.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.position_button.setToolTip('Go to line and column (Ctrl+G)')
        self.position_button.clicked.connect(self.go_to_position)
        QtGui.QShortcut(QtGui.QKeySequence('Ctrl+G'), self).activated.connect(self.go_to_position)
        QtGui.QShortcut(QtGui.QKeySequence('F3'), self).activated.connect(self.search_next)
        QtGui.QShortcut(QtGui.QKeySequence('Shift+F3'), self).activated.connect(self.search_previous)
        QtGui.QShortcut(QtGui.QKeySequence('F8'), self).activated.connect(self.go_to_error)
        self.error_label = QtWidgets.QLabel()
        self.error_label.setToolTip('Go to the error (F8)')
        self.error_label.linkActivated.connect(self.go_to_error)
        self.statusbar.addPermanentWidget(self.error_label)
        self.note_label = QtWidgets.QLabel()
        self.statusbar.addPermanentWidget(self.note_label)
        self.times_label = QtWidgets.QLabel()
        self.times_label.setToolTip('Run times of the last run, without displaying the results')
        self.statusbar.addPermanentWidget(self.times_label)
        self.statusbar.addPermanentWidget(self.position_button)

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
        self.column_splitter.addWidget(right_splitter)
        sz = settings['window.splitter.columns.size']
        if sz:
            self.column_splitter.setSizes(sz)

        # layout
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(toolbar)
        layout.addWidget(self.search_area)
        layout.addWidget(self.column_splitter, stretch=1)
        layout.addWidget(self.statusbar)

        # the editor whose position is shown, None while the parse tree view has the focus (it has no text cursor)
        self._position_editor: common.CodeEditor | None = self.grammars[self.grammar_tabs.currentIndex()]
        for editor in self.findChildren(common.CodeEditor):
            editor.installEventFilter(self)
            editor.cursorPositionChanged.connect(self._update_position)
        self.parsed_tree.installEventFilter(self)
        self._update_position()

        # position of the error of the last run
        self._error: tuple[TextEdit, ErrorPosition] | None = None
        for edit in self.grammars + self.transformers + self.contents:
            edit.textChanged.connect(self._update_error)

        # automatic runs, every change restarts the timer
        self._applied_transformer = ''  # transformer text of the last requested (not automatic) run
        self._outdated_reason = ''
        self.automatic_update_timer = QtCore.QTimer(self)
        self.automatic_update_timer.setSingleShot(True)
        self.automatic_update_timer.setInterval(automatic_update_delay)
        self.automatic_update_timer.timeout.connect(self._automatic_update_due)
        for edit in self.grammars + self.contents:
            edit.textChanged.connect(self._schedule_automatic_update)
        for tabs in (self.grammar_tabs, self.content_tabs):
            tabs.currentChanged.connect(self._schedule_automatic_update)
        for edit in self.transformers:
            edit.textChanged.connect(self._update_note)
        self.transformer_tabs.currentChanged.connect(self._update_note)
        self.settings_window.changed.connect(self._update_note)
        self.settings_window.lark_changed.connect(self._schedule_automatic_update)

    @staticmethod
    def _set_up_editor(editor: common.CodeEditor) -> None:
        """
        Sets the font (fixed size), the tab width and the line wrapping.
        """
        font = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont)
        editor.setFont(font)
        editor.setTabStopDistance(4 * QtGui.QFontMetrics(font).horizontalAdvance(' '))
        if not settings['options.edit.wrap_lines']:
            editor.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)

    def _create_tabs(self, mode: EditMode, title: str, highlighter: type[QtGui.QSyntaxHighlighter] | None = None
                     ) -> tuple[QtWidgets.QGroupBox, TabWidget, list[TextEdit]]:
        """
        Creates a group box with the tabs of one mode and loads the files of the last session.
        """
        tabs = TabWidget()
        edits: list[TextEdit] = []
        for i, file in enumerate(settings[f'{mode}.files']):
            edit = TextEdit(mode, partial(tabs.setTabToolTip, i))
            self._set_up_editor(edit)
            tabs.addTab(edit, str(i + 1))
            edit.modified_changed.connect(partial(self._mark_modified, tabs, i))
            edits.append(edit)
            if highlighter:
                self._highlighters.append(highlighter(edit.document()))
            if file:
                edit.load(file)
        tabs.setCurrentIndex(settings[f'{mode}.active_tab'])
        groupbox = QtWidgets.QGroupBox(title)
        layout = QtWidgets.QVBoxLayout(groupbox)
        layout.addWidget(tabs)
        return groupbox, tabs, edits

    @staticmethod
    def _mark_modified(tabs: TabWidget, index: int, modified: bool) -> None:
        """
        Marks a tab with unsaved modifications by a star.
        """
        tabs.setTabText(index, f'{index + 1}*' if modified else str(index + 1))

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        """
        Track the last focused editor, or its replacement when switching tabs.
        """
        if watched is self.parsed_tree:
            if event.type() == QtCore.QEvent.Type.FocusIn:
                self._position_editor = None
                self._update_position()
            elif isinstance(event, QtGui.QKeyEvent) and event.type() == QtCore.QEvent.Type.KeyPress \
                    and event.key() in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter):
                self.go_to_node_source()
                return True
        elif isinstance(watched, common.CodeEditor) and (
            event.type() == QtCore.QEvent.Type.FocusIn
            or (event.type() == QtCore.QEvent.Type.Show
                and (self._position_editor.isHidden() if self._position_editor else self.parsed_tree.isHidden()))
        ):
            self._position_editor = watched
            self._update_position()
        return super().eventFilter(watched, event)

    def _update_position(self) -> None:
        """
        Keep the position visible alongside temporary status messages.
        """
        if self._position_editor is None:
            self.position_button.setText('Tree view')
            return
        line, column = self._position_editor.cursorLineColumn()
        self.position_button.setText(f'Line {line}, Column {column}')

    def _schedule_automatic_update(self, _index: int = 0) -> None:
        """
        The grammar, test content or a Lark option has changed, run after a short time without further changes (if enabled).
        """
        if settings['options.lark.automatic_update'] and not self._following_node:
            self.automatic_update_timer.start()

    def _automatic_update_due(self) -> None:
        """
        Requests the automatic run, unless the option has been disabled in the meantime.
        """
        if settings['options.lark.automatic_update']:
            self.automatic_update.emit()

    def _update_note(self, _index: int = 0) -> None:
        """
        Shows in the status bar why the output does not match the current input when using automatic runs.
        """
        notes = []
        if self._outdated_reason:
            notes.append(f'Output outdated: {self._outdated_reason}')
        if settings['options.lark.automatic_update'] and self.transformer() != self._applied_transformer:
            notes.append('Transformer changed, press F5 to apply')
        self.note_label.setText(' | '.join(notes))

    def prepare_run(self, automatic: bool) -> None:
        """
        A run starts. Only a requested run applies the current transformer text, an automatic one must not execute
        code that is possibly still being typed.
        """
        self.automatic_update_timer.stop()
        if self._error:
            self._error[0].removeErrorMark()
            self._update_error()
        for edit in self.contents:
            edit.removeSourceMark()
        if not automatic:
            self._applied_transformer = self.transformer()
            self.set_outdated('')

    def applied_transformer(self) -> str:
        """
        Retrieves the transformer text to execute, see prepare_run().
        """
        return self._applied_transformer

    def set_error_position(self, position: ErrorPosition) -> None:
        """
        Marks the error in the active tab and shows a link to it in the status bar. The cursor does not move.
        """
        edit = {
            'grammar': self.grammars[self.grammar_tabs.currentIndex()],
            'transformer': self.transformers[self.transformer_tabs.currentIndex()],
            'content': self.contents[self.content_tabs.currentIndex()]
        }[position.source]
        if position.source == 'transformer' and self.transformer() != self._applied_transformer:
            return  # not the executed text, the line may be another one
        edit.markError(position.line, position.column, position.length)
        self._error = (edit, position)
        self._update_error()

    def _update_error(self) -> None:
        """
        Forgets the error if its mark is gone (the text has been changed) and updates the link in the status bar.
        """
        if self._error and not self._error[0].hasErrorMark():
            self._error = None
        text = ''
        if self._error:
            position = self._error[1]
            text = f'<a href="#">Error in {edit_names[position.source]}: line {position.line}'
            text += '</a>' if position.column is None else f', column {position.column}</a>'
        self.error_label.setText(text)

    def go_to_error(self, _link: str = '') -> None:
        """
        Moves the cursor to the marked error, selects its tab before.
        """
        if self._error is None:
            self.show_message('There is no error with a known position.')
            return
        edit, position = self._error
        for tabs in (self.grammar_tabs, self.transformer_tabs, self.content_tabs):
            if tabs.indexOf(edit) != -1:
                tabs.setCurrentWidget(edit)
        edit.goToLineColumn(position.line, position.column or 1)

    def set_outdated(self, reason: str) -> None:
        """
        Marks the output as outdated, or as up to date if the reason is empty.
        """
        self._outdated_reason = reason
        self._update_note()

    def go_to_position(self) -> None:
        """
        Prompt for a line and optional column in the active editor or output.
        """
        editor = self._position_editor
        if editor is None:
            self.show_message('The tree view has no line and column.')
            return
        line, column = editor.cursorLineColumn()
        value, accepted = QtWidgets.QInputDialog.getText(
            self, 'Go to position', 'Line or line:column', text=f'{line}:{column}')
        if not accepted:
            return
        row, separator, col = value.partition(':')
        try:
            line = int(row)
            column = int(col) if separator else 1
        except ValueError:
            self.show_message('Enter a line or line:column.')
            return
        if not editor.goToLineColumn(line, column):
            self.show_message('Position outside the document.')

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

    def grammar_file(self) -> str | None:
        """
        Retrieves the file of the actual grammar tab, None if it has not been loaded from or saved to a file.
        """
        return self.grammars[self.grammar_tabs.currentIndex()].file

    def transformer(self) -> str:
        """
        Retrieves the content of the actual transformer tab.
        """
        return self.transformers[self.transformer_tabs.currentIndex()].toPlainText()

    def set_parsed(self, tree: lark.Tree[Any]) -> None:
        """
        Keep the plain text available for saving in either display mode.
        """
        highlight = settings['options.lark.highlight_output'] and not settings['options.lark.tree_view']
        self.parsed_highlighter.lines = _pretty_styles(tree) if highlight else []
        self.parsed.setTextNoScroll(tree.pretty())
        self.parsed_model.clear()
        self._parsed_content = (self.contents[self.content_tabs.currentIndex()], self.content())
        if settings['options.lark.tree_view']:
            self.parsed_model.appendRow(_tree_item(tree))
            self.parsed_tree.expandToDepth(1)
            self.parsed_stack.setCurrentWidget(self.parsed_tree)
        else:
            self.parsed_stack.setCurrentWidget(self.parsed)

    def show_node_source(self, *_: object) -> tuple[TextEdit, int, int] | None:
        """
        Marks the text of the selected tree node in the test content and selects the tab the tree belongs to. The focus
        stays in the tree.
        :return: The edit, start and end of the text, None if there is nothing to mark.
        """
        indexes = self.parsed_tree.selectedIndexes()
        if not indexes or self._parsed_content is None:
            return None
        edit, text = self._parsed_content
        edit.removeSourceMark()
        if edit.toPlainText() != text:
            self.show_message('The test content has changed, press F5 to update the tree.')
            return None
        source_range = indexes[0].data(source_role)
        if not source_range:
            self.show_message('The position of this node is unknown.')
            return None
        self._following_node = True  # an automatic run would replace the tree
        self.content_tabs.setCurrentWidget(edit)
        self._following_node = False
        start, end = source_range
        edit.markSource(start, end)
        return edit, start, end

    def go_to_node_source(self) -> None:
        """
        Selects the text of the selected tree node and moves the focus there.
        """
        source = self.show_node_source()
        if source:
            edit, start, end = source
            edit.setTextCursor(edit.textRange(start, end))
            edit.setFocus()

    def _node_double_clicked(self, index: QtCore.QModelIndex) -> None:
        """
        Goes to the text of a node without children, the others are expanded or collapsed by the tree.
        """
        if not self.parsed_model.hasChildren(index):
            self.go_to_node_source()

    @staticmethod
    def error_html(text: str) -> str:
        """
        Error text as HTML: escaped (error messages may contain <, > or &) and with whitespace/line breaks preserved.
        """
        color = error_color_dark if common.is_dark() else error_color
        return '<pre style="color: {}; font-weight: bold">{}</pre>'.format(color, html.escape(text))

    def set_parsed_error(self, text: str) -> None:
        """
        Sets the content of the parsed output edit area to text printed in red and scrolls up.
        """
        self.parsed_model.clear()
        self._parsed_content = None
        self.parsed_stack.setCurrentWidget(self.parsed)
        self.parsed_highlighter.lines = []  # keep the red color
        self.parsed.setPlainText('')
        self.parsed.appendHtml(self.error_html(text))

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
        self.transformed.appendHtml(self.error_html(text))

    def set_printed(self, text: str) -> None:
        """
        Sets the text printed by the transformer. The area is hidden if there is none.
        """
        self.printed.setTextNoScroll(text)
        if not text:
            # do not leave the search or the position display behind in a hidden area
            if self.search_area.isVisible() and self.search_area.target is self.printed:
                self.search_area.reset_and_hide()
            if self._position_editor is self.printed:
                self._position_editor = self.transformed
                self._update_position()
        self.printed_groupbox.setVisible(bool(text))

    def set_times(self, times: list[tuple[str, float]]) -> None:
        """
        Shows the run times (name and seconds) of the completed stages in the status bar.
        """
        self.times_label.setText(', '.join(f'{name} {format_duration(seconds)}' for name, seconds in times).capitalize())

    def show_message(self, text: str) -> None:
        """
        Shows temporarily a message in the status bar.
        """
        self.statusbar.showMessage(text, 2000)

    def show_unavailable_files(self) -> None:
        """
        Shows in the status bar which files of the last session could not be loaded (if any), long enough to be noticed
        after the start. The tooltips of the tabs contain the full paths.
        """
        files = [x.unavailable_file for x in self.grammars + self.transformers + self.contents if x.unavailable_file]
        if files:
            self.statusbar.showMessage('Could not load: ' + ', '.join(os.path.basename(x) for x in files), 10000)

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
        Save the focused editor or output, including the text version of the tree view.
        """
        focus = self.focusWidget()
        if focus is self.parsed_tree:
            self.parsed.save()
        elif isinstance(focus, (TextEdit, TextDisplay)):
            focus.save()
        else:
            self.show_message('Cannot save content here.')

    def show_save_menu(self) -> None:
        """
        Shows the menu below its button.
        """
        self.save_menu.popup(self.save_menu_button.mapToGlobal(self.save_menu_button.rect().bottomLeft()))

    def save_as_action(self) -> None:
        """
        Save the focused editor under a new name. The outputs have no file of their own, saving always asks for a name.
        """
        focus = self.focusWidget()
        if isinstance(focus, TextEdit):
            focus.save(ask_name=True)
        else:
            self.save_action()

    def search_next(self) -> None:
        """
        Goes to the next match, if the search area is visible.
        """
        if self.search_area.isVisible():
            self.search_area.next_action()

    def search_previous(self) -> None:
        """
        Goes to the previous match, if the search area is visible.
        """
        if self.search_area.isVisible():
            self.search_area.previous_action()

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
                            answer = QtWidgets.QMessageBox.StandardButton.Save
                        else:
                            answer = QtWidgets.QMessageBox.warning(
                                self, 'Unsaved modification', '{} tab {} contains unsaved modifications.'.format(name, i+1),
                                QtWidgets.QMessageBox.StandardButton.Save | QtWidgets.QMessageBox.StandardButton.Discard
                                | QtWidgets.QMessageBox.StandardButton.Cancel)
                        if answer == QtWidgets.QMessageBox.StandardButton.Cancel:
                            event.ignore()  # keep the application open
                            return
                        if answer == QtWidgets.QMessageBox.StandardButton.Save and not edit.save():
                            event.ignore()  # saving failed or was cancelled, don't lose the modifications
                            return

        # update settings
        settings['window.size.width'] = self.width()
        settings['window.size.height'] = self.height()
        settings['window.splitter.columns.size'] = self.column_splitter.sizes()
        settings['window.splitter.left.size'] = self.left_splitter.sizes()

        settings['grammar.files'] = [x.stored_file() for x in self.grammars]
        settings['transformer.files'] = [x.stored_file() for x in self.transformers]
        settings['content.files'] = [x.stored_file() for x in self.contents]

        settings['grammar.active_tab'] = self.grammar_tabs.currentIndex()
        settings['transformer.active_tab'] = self.transformer_tabs.currentIndex()
        settings['content.active_tab'] = self.content_tabs.currentIndex()

        # save setting
        text = json.dumps(settings, indent=1, sort_keys=True)
        try:
            common.write_text(settings_file, text)
        except OSError as e:
            QtWidgets.QMessageBox.warning(self, 'Settings not saved', 'Could not write {}: {}'.format(settings_file, e))

        self.automatic_update_timer.stop()
        event.accept()


class _UpdateWindow(Protocol):
    def prepare_run(self, automatic: bool) -> None: ...
    def grammar(self) -> str: ...
    def grammar_file(self) -> str | None: ...
    def content(self) -> str: ...
    def applied_transformer(self) -> str: ...
    def set_outdated(self, reason: str) -> None: ...
    def set_error_position(self, position: ErrorPosition) -> None: ...
    def set_parsed(self, tree: lark.Tree[Any]) -> None: ...
    def set_parsed_error(self, text: str) -> None: ...
    def set_transformed(self, text: str) -> None: ...
    def set_transformed_error(self, text: str) -> None: ...
    def set_printed(self, text: str) -> None: ...
    def set_times(self, times: list[tuple[str, float]]) -> None: ...
    def show_message(self, text: str) -> None: ...


@dataclass(frozen=True)
class ErrorPosition:
    """
    Position of an error in one of the edits. Line and column are one-based, the column is None if unknown.
    """
    source: EditMode
    line: int
    column: int | None = None
    length: int = 1  # number of affected characters


def _error_position(source: EditMode, text: str, line: int, column: int | None, length: int = 1) -> ErrorPosition:
    """
    Creates a position that is guaranteed to be inside the text.
    """
    lines = text.split('\n')
    line = min(max(line, 1), len(lines))
    if column is not None:
        column = min(max(column, 1), len(lines[line - 1]) + 1)
    return ErrorPosition(source, line, column, length)


def lark_error_position(error: BaseException, source: Literal['grammar', 'content'], text: str) -> ErrorPosition | None:
    """
    Position of an error raised by Lark, None if Lark does not tell it.
    :param source: 'grammar' if the error occurred when creating the parser, 'content' if it occurred when parsing.
    :param text: The grammar or the content.
    """
    if source == 'grammar' and any(frame.name == 'do_import' for frame in traceback.extract_tb(error.__traceback__)):
        return None  # the position belongs to an imported grammar file
    # a GrammarError has no position itself, but the error that caused it may have one
    for e in (error, error.__context__):
        if isinstance(e, lark.UnexpectedEOF) or isinstance(e, lark.UnexpectedToken) and e.token.type == '$END':
            # Lark reports no position or that of the last token
            last_line = text.rpartition('\n')[2]
            return _error_position(source, text, text.count('\n') + 1, len(last_line) + 1)
        if isinstance(e, lark.UnexpectedInput) and isinstance(e.line, int) and e.line > 0:
            # only the first line of a token
            length = len(e.token.partition('\n')[0]) if isinstance(e, lark.UnexpectedToken) else 1
            return _error_position(source, text, e.line, e.column, length)
    return None


def transformer_error(error: BaseException, text: str) -> tuple[str, ErrorPosition | None]:
    """
    Message for an error of the transform stage, including the lines of the transformer, and its position if known.
    :param text: The transformer.
    """
    message = '{}: {}'.format(type(error).__name__, error)
    while isinstance(error, lark.exceptions.VisitError):
        error = error.orig_exc  # raised in a method of the transformer
    if isinstance(error, SyntaxError) and error.filename == transformer_file_name and error.lineno:
        # the message already contains the line
        return message, _error_position('transformer', text, error.lineno, error.offset)

    # innermost call first
    frames = [x for x in reversed(traceback.extract_tb(error.__traceback__)) if x.filename == transformer_file_name and x.lineno]
    if not frames:
        return message, None
    calls = [f'line {x.lineno}' if x.name == '<module>' else f'line {x.lineno} ({x.name})' for x in frames]
    if len(calls) > 4:
        calls[3:] = ['...']  # e.g. an endless recursion
    message += '\n\n{} in {}'.format(type(error).__name__, ', called from '.join(calls))
    return message, _error_position('transformer', text, frames[0].lineno or 1, None)


def format_duration(seconds: float) -> str:
    """
    Text of a duration in milliseconds, from one second on in seconds.
    """
    if seconds >= 1:
        return f'{seconds:.1f} s'
    milliseconds = seconds * 1000
    return f'{milliseconds:.0f} ms' if milliseconds >= 10 else f'{milliseconds:.1f} ms'


def format_transformed(result: object, structured: bool) -> str:
    """
    Text of a transformer result, which can be any Python object.
    :param structured: True for an indented Python representation, in which e.g. '1' and 1 differ. A result that is a
                       string (or token) stays plain text and a tree is printed like the parsed tree.
    """
    if structured:
        if isinstance(result, str):
            return str(result)
        if isinstance(result, lark.Tree):
            return result.pretty()
        return pprint.pformat(result, width=transformed_width, sort_dicts=False)
    if isinstance(result, (list, tuple)):
        return '\n'.join(str(x) for x in result)
    if isinstance(result, dict):
        return '\n'.join('{}: {}'.format(k, v) for k, v in result.items())
    return str(result)


def update(main_window: _UpdateWindow, automatic: bool = False) -> None:
    """
    One complete Lark run.
    :param main_window: The main window to retrieve and set text.
    :param automatic: True if not requested by the user. Then a failed parse keeps the output and marks it as outdated.
    """
    main_window.prepare_run(automatic)

    # first the parse
    grammar = main_window.grammar()
    content = main_window.content()
    source: Literal['grammar', 'content'] = 'grammar'
    times: list[tuple[str, float]] = []  # name and duration of the completed stages
    try:
        options: dict[str, Any] = {
            'start': settings['options.lark.starting_rule'],
            'parser': lark_parsers[settings['options.lark.parser']],
            'lexer': lark_lexers[settings['options.lark.lexer']],
            'maybe_placeholders': settings['options.lark.maybe_placeholders'],
            'propagate_positions': settings['options.lark.propagate_positions'],
            'source_path': main_window.grammar_file(),  # relative imports are resolved from there
            'debug': False
        }
        if options['parser'] == 'earley':
            # ambiguity is only supported by the Earley parser
            options['ambiguity'] = lark_ambiguities[settings['options.lark.ambiguity']]
        start = time.perf_counter()
        parser = Lark(grammar, **options)
        times.append(('compile', time.perf_counter() - start))
        source = 'content'
        start = time.perf_counter()
        parsed_tree = parser.parse(content)
        times.append(('parse', time.perf_counter() - start))
    except Exception as e:
        position = lark_error_position(e, source, grammar if source == 'grammar' else content)
        if position:
            main_window.set_error_position(position)
        if automatic:
            main_window.set_outdated(type(e).__name__)
            return
        main_window.set_parsed_error('{}: {}'.format(type(e).__name__, e))
        # main_window.set_parsed_error(traceback.format_exc())
        main_window.show_message('Exception during parse')

        # no need to transform
        main_window.set_transformed('')
        main_window.set_printed('')
        main_window.set_times(times)
        return
    main_window.set_outdated('')
    main_window.set_parsed(parsed_tree)

    # then transform
    transformer = main_window.applied_transformer()
    printed = io.StringIO()
    try:
        # the code runs in its own namespace (fresh for every run), so it can neither clobber the application's globals
        # nor leave a MyTransformer behind that a later run would pick up
        # TODO maybe sanitize or other security checks
        namespace: dict[str, Any] = {'Lark': Lark, 'Transformer': Transformer, 'Discard': Discard, 'v_args': v_args}
        structured = settings['options.lark.transformed_format'] == 1
        with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(printed):
            start = time.perf_counter()
            exec(compile(transformer, transformer_file_name, 'exec'), namespace)
            if 'MyTransformer' not in namespace:
                raise NameError("the transformer code must define a class 'MyTransformer'")
            transformed_object = namespace['MyTransformer']().transform(parsed_tree)
            times.append(('transform', time.perf_counter() - start))
            transformed_text = format_transformed(transformed_object, structured)  # can call code of the transformer
        main_window.set_transformed(transformed_text)
    except (Exception, SystemExit) as e:  # sys.exit() in the transformer must not close the application
        message, position = transformer_error(e, transformer)
        main_window.set_transformed_error(message)
        if position:
            main_window.set_error_position(position)
        main_window.show_message('Exception during transform')
    printed_text = printed.getvalue()
    if len(printed_text) > maximal_printed_length:
        printed_text = printed_text[:maximal_printed_length] + '\n... (cut, {} characters in total)'.format(len(printed_text))
    main_window.set_printed(printed_text)
    main_window.set_times(times)


def load_icon(name: str) -> QtGui.QIcon:
    """
    Loads an icon (as QIcon) from our resources place. Parts without a color of their own get the text color.
    :param name: Just the name part from the icon file.
    :return: The QIcon.
    """
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'resources', 'icon_' + name + '.svg')
    color = QtGui.QGuiApplication.palette().windowText().color().name()
    svg = common.read_text(path).replace('currentColor', color)  # Qt would always draw currentColor in black
    icon = QtGui.QIcon()
    for size in icon_sizes:
        # the first width and height are those of the whole image
        sized_svg = re.sub(r'\b(width|height)="24"', rf'\1="{size}"', svg, count=2)
        pixmap = QtGui.QPixmap()
        pixmap.loadFromData(sized_svg.encode('utf-8'))
        icon.addPixmap(pixmap)
    return icon


def apply_color_scheme() -> None:
    """
    Applies the color scheme from the settings, must be called before any widget or icon is created. The scheme of the
    system is fixed too, because the highlighting and the icons would not follow a later change.
    """
    style_hints = QtGui.QGuiApplication.styleHints()
    scheme = color_schemes[settings['options.window.color_scheme']] or style_hints.colorScheme()
    if scheme != QtCore.Qt.ColorScheme.Unknown:
        style_hints.setColorScheme(scheme)


def sanitize_settings(settings: dict[str, Any], root_path: str) -> None:
    """
    Replaces invalid values (wrong type, out of range) in the settings by their defaults, in place.
    :param settings: The settings, containing all keys of default_settings.
    :param root_path: Used as the file dialog directory if the stored one is invalid.
    """

    def is_int(value: Any) -> bool:
        return isinstance(value, int) and not isinstance(value, bool)

    def reset(key: str) -> None:
        default = default_settings[key]
        settings[key] = list(default) if isinstance(default, list) else default

    # selection indices must be valid (e.g. the removed CYK parser or a changed list order)
    for key, count in (('options.lark.parser', len(lark_parsers)), ('options.lark.lexer', len(lark_lexers)),
                       ('options.lark.ambiguity', len(lark_ambiguities)),
                       ('options.lark.transformed_format', len(transformed_format_names)),
                       ('options.window.color_scheme', len(color_schemes)),
                       ('options.edit.automatic_save_preference', len(automatic_save_preferences))):
        if not is_int(settings[key]) or not 0 <= settings[key] < count:
            reset(key)
    for key in ('content.active_tab', 'grammar.active_tab', 'transformer.active_tab'):
        if not is_int(settings[key]) or not 0 <= settings[key] < number_tabs:
            reset(key)
    # booleans
    for key, default in default_settings.items():
        if isinstance(default, bool) and not isinstance(settings[key], bool):
            reset(key)
    # numbers
    if not is_int(settings['options.edit.tabs.replacement_spaces']) or not 1 <= settings['options.edit.tabs.replacement_spaces'] <= 20:
        reset('options.edit.tabs.replacement_spaces')
    for key in ('window.size.width', 'window.size.height'):
        if not is_int(settings[key]) or settings[key] <= 0:
            reset(key)
    # the starting rule must be a non-empty string
    if not isinstance(settings['options.lark.starting_rule'], str) or not settings['options.lark.starting_rule'].strip():
        reset('options.lark.starting_rule')
    # splitter sizes: None or a list of integers
    for key in ('window.splitter.columns.size', 'window.splitter.left.size'):
        sizes = settings[key]
        if sizes is not None and not (isinstance(sizes, list) and sizes and all(is_int(x) and x >= 0 for x in sizes)):
            reset(key)
    # file lists: one entry (path or None) per tab
    for key in ('content.files', 'grammar.files', 'transformer.files'):
        files = settings[key]
        if not isinstance(files, list):
            files = []
        files = [x if isinstance(x, str) and x else None for x in files[:number_tabs]]
        settings[key] = files + [None] * (number_tabs - len(files))
    # remove broken paths
    if not isinstance(settings['path.current'], str) or not os.path.isdir(settings['path.current']):
        settings['path.current'] = root_path


def exception_hook(exc_type: type[BaseException], exc_value: BaseException, exc_traceback: TracebackType | None) -> None:
    """
    Use sys.__excepthook__, the standard hook.
    """
    sys.__excepthook__(exc_type, exc_value, exc_traceback)


if __name__ == '__main__':

    # fix Qt eating exceptions (see http://stackoverflow.com/q/14493081/1536976)
    sys.excepthook = exception_hook

    # root path is the project directory, two levels above this source file
    root_path = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, os.pardir))

    # read readme file (for the help window), the application also works without it
    try:
        readme_text = common.read_text(os.path.join(root_path, 'README.md'))
    except OSError:
        readme_text = 'README.md not found.'

    # read settings
    settings_file = os.path.join(root_path, 'settings.json')
    settings = dict(default_settings)
    try:
        text = common.read_text(settings_file)
        stored_settings = json.loads(text)
        # we only take keys from the stored settings that are in default_settings (cleanup obsolete keys), keys missing
        # in the stored settings (e.g. new options) keep their default values
        if isinstance(stored_settings, dict):
            settings.update({k: v for k, v in stored_settings.items() if k in default_settings})
    except (OSError, ValueError):
        pass  # no or unreadable settings file, use the defaults

    # create app
    app = QtWidgets.QApplication([])

    # fix invalid stored values
    sanitize_settings(settings, root_path)

    apply_color_scheme()
    app.setWindowIcon(load_icon('app'))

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
    window.automatic_update.connect(partial(update, window, automatic=True))
    if window.grammar().strip():
        window.update.emit()
    else:
        # nothing to parse yet, only apply the loaded transformer for later automatic runs
        window.prepare_run(automatic=False)
    window.show_unavailable_files()  # after the first run, which may show a message too

    # start Qt app execution
    sys.exit(app.exec())
