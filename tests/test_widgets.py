from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtTest import QTest

from lark_tester import app, common


Look = tuple[str, int, bool]  # foreground color name, font weight, italic


def look(fmt: QtGui.QTextCharFormat) -> Look:
    return fmt.foreground().color().name(), int(fmt.fontWeight()), fmt.fontItalic()


def looks_by_position(highlighter_cls: type[QtGui.QSyntaxHighlighter], text: str) -> list[Look | None]:
    """Highlight a text and return the look of every character (None if unformatted)."""
    document = QtGui.QTextDocument()
    document.setPlainText(text)
    highlighter = highlighter_cls(document)
    highlighter.rehighlight()
    result: list[Look | None] = [None] * len(text)
    block = document.begin()
    while block.isValid():
        layout = block.layout()
        assert layout is not None
        for r in layout.formats():  # later ranges override earlier ones, like in Qt
            for i in range(r.start, r.start + r.length):
                result[block.position() + i] = look(r.format)
        block = block.next()
    return result


def assert_styles(highlighter_cls: Any, text: str, expected: list[tuple[str, str | None]]) -> None:
    """Check the style (None if unformatted) of consecutive, completely and uniformly formatted parts of the text."""
    looks = looks_by_position(highlighter_cls, text)
    position = 0
    for part, style in expected:
        position = text.index(part, position)
        wanted = look(highlighter_cls.styles[style]) if style else None
        assert looks[position:position + len(part)] == [wanted] * len(part), part
        position += len(part)


def test_write_text_overwrites_and_keeps_non_ascii(tmp_path: Path) -> None:
    file = tmp_path / 'out.txt'
    common.write_text(file, 'a long first version\n')
    common.write_text(file, 'Größe: 5 µm\n')

    assert common.read_text(file) == 'Größe: 5 µm\n'


def test_python_highlighter_marks_keyword_string_and_comment(qapp: QtWidgets.QApplication) -> None:
    text = 'return "x"  # note'
    looks = looks_by_position(common.PythonHighlighter, text)
    styles = common.PythonHighlighter.styles

    assert looks[text.index('return')] == look(styles['keyword'])
    assert looks[text.index('"x"')] == look(styles['string'])
    assert looks[text.index('# note')] == look(styles['comment'])
    assert looks[text.index('  #')] is None


def test_lark_highlighter_marks_statement_string_and_comment(qapp: QtWidgets.QApplication) -> None:
    text = '%import "x" // note'
    looks = looks_by_position(app.LarkHighlighter, text)
    styles = app.LarkHighlighter.styles

    assert looks[0] == look(styles['statement'])
    assert looks[text.index('"x"')] == look(styles['string'])
    assert looks[text.index('//')] == look(styles['comment'])
    assert looks[text.index(' "x"')] is None


@pytest.mark.parametrize('text, expected', [
    ('?pair.2: WORD+ "a"i -> foo', [
        ('?', 'operator'), ('pair', 'rule'), ('2', 'number'), (':', 'operator'), ('WORD', 'terminal'),
        ('+', 'operator'), ('"a"i', 'string'), ('->', 'operator'), ('foo', 'rule')]),
    ('_A1: /[^"]+/i | "b" // c', [
        ('_A1', 'terminal'), ('/[^"]+/i', 'regexp'), ('|', 'operator'), ('"b"', 'string'), ('// c', 'comment')]),
    (r'U: /x:\/\/y#/ "\\" "//"', [(r'/x:\/\/y#/', 'regexp'), (r'"\\"', 'string'), ('"//"', 'string')]),
    ('a: B # "x" /y/', [('B', 'terminal'), ('# "x" /y/', 'comment')]),
    ('a: "open\nb: "ok"', [('"', None), ('open', 'rule'), ('b', 'rule'), ('"ok"', 'string')]),
    ('%ignore WS\n%other Mixed', [('%ignore', 'statement'), ('WS', 'terminal'), ('%', None), ('Mixed', None)]),
])
def test_lark_highlighter_tokens(
    qapp: QtWidgets.QApplication, text: str, expected: list[tuple[str, str | None]]
) -> None:
    assert_styles(app.LarkHighlighter, text, expected)


@pytest.mark.parametrize('text, expected', [
    ('async with a as b: await c', [
        ('async', 'keyword'), ('with', 'keyword'), ('as', 'keyword'), ('await', 'keyword')]),
    ('nonlocal x; print(x)', [('nonlocal', 'keyword'), ('print', None)]),
    ('# it is """ here\nx', [('# it is """ here', 'comment'), ('x', None)]),
    ('y = "\'\'\'"\nx', [('"\'\'\'"', 'string'), ('x', None)]),
    ('"""a # \'\'\'\n\nif "b" \\""" c\nd""" if # e\nx', [
        ('"""a # \'\'\'', 'string2'), ('if "b" \\""" c', 'string2'), ('d"""', 'string2'), ('if', 'keyword'),
        ('# e', 'comment'), ('x', None)]),
    ("\'\'\'a\'\'\' if \'\'\'b\n\"\"\"\'\'\'\nx", [
        ("\'\'\'a\'\'\'", 'string2'), ('if', 'keyword'), ("\'\'\'b", 'string2'), ("\"\"\"\'\'\'", 'string2'),
        ('x', None)]),
    ('"" + ""\nx', [('""', 'string'), ('""', 'string'), ('x', None)]),
])
def test_python_highlighter_keywords_and_strings(
    qapp: QtWidgets.QApplication, text: str, expected: list[tuple[str, str | None]]
) -> None:
    assert_styles(common.PythonHighlighter, text, expected)


def test_line_number_area_width_grows_with_digits(qapp: QtWidgets.QApplication) -> None:
    editor = common.CodeEditor(True)
    widths = []
    for lines in (1, 9, 10, 100, 1000):
        editor.setPlainText('\n'.join(['x'] * lines))
        widths.append(editor.lineNumberAreaWidth())

    assert widths[0] == widths[1] < widths[2] < widths[3] < widths[4]
    assert common.CodeEditor(False).lineNumberAreaWidth() == 0


def test_position_uses_logical_lines_and_preserves_selection(qapp: QtWidgets.QApplication) -> None:
    editor = common.CodeEditor(False)
    editor.resize(120, 100)
    line = 'word ' * 40 + 'end'
    editor.setPlainText(f'first\n{line}')
    editor.show()
    qapp.processEvents()
    editor.moveCursor(QtGui.QTextCursor.MoveOperation.End, QtGui.QTextCursor.MoveMode.KeepAnchor)
    layout = editor.document().lastBlock().layout()
    assert layout is not None and layout.lineCount() > 1
    assert editor.cursorLineColumn() == (2, len(line) + 1)
    assert editor.textCursor().hasSelection()
    assert editor.goToLineColumn(2, len(line) + 1)
    assert editor.textCursor().atEnd() and not editor.textCursor().hasSelection()
    editor.deleteLater()


def test_default_settings_are_consistent() -> None:
    defaults = app.default_settings
    for key, values, names in (
        ('options.lark.parser', app.lark_parsers, app.lark_parser_names),
        ('options.lark.lexer', app.lark_lexers, app.lark_lexer_names),
        ('options.lark.ambiguity', app.lark_ambiguities, app.lark_ambiguity_names),
    ):
        assert len(values) == len(names), key
        assert 0 <= defaults[key] < len(values), key
    assert 0 <= defaults['options.edit.automatic_save_preference'] < len(app.automatic_save_preferences)
    for name in ('grammar', 'transformer', 'content'):
        assert len(defaults[f'{name}.files']) == app.number_tabs
        assert 0 <= defaults[f'{name}.active_tab'] < app.number_tabs
    # the defaults must be JSON-serializable, they end up in settings.json
    import json
    json.dumps(defaults)


def test_text_edit_load_save_round_trip(qapp: QtWidgets.QApplication, settings: dict[str, Any], tmp_path: Path) -> None:
    tooltips: list[str | None] = []
    edit = app.TextEdit('grammar', tooltips.append)
    source = tmp_path / 'g.lark'
    source.write_text('start:\t"a"\n', encoding='utf-8')

    edit.load(str(source))

    assert edit.toPlainText() == 'start:    "a"\n'  # tab replaced by 4 spaces
    assert edit.file == str(source)
    assert tooltips == [str(source)]
    assert settings['path.current'] == str(tmp_path)
    assert not edit.is_modified()

    edit.setPlainText('start: "b"\n')
    assert edit.is_modified()
    edit.save()

    assert source.read_text(encoding='utf-8') == 'start: "b"\n'
    assert not edit.is_modified()

    edit.new()
    assert edit.file is None
    assert tooltips[-1] is None
    assert edit.toPlainText().startswith('// grammar')


@pytest.mark.parametrize('replace', [True, False])
def test_text_edit_is_not_modified_after_loading_file_with_tabs(
    qapp: QtWidgets.QApplication, settings: dict[str, Any], tmp_path: Path, replace: bool
) -> None:
    # regression: with tab replacement on, the loaded file used to count as modified right away
    settings['options.edit.tabs.replace'] = replace
    source = tmp_path / 'g.lark'
    source.write_text('a\tb\n\tc', encoding='utf-8')
    edit = app.TextEdit('grammar', lambda _: None)

    edit.load(str(source))

    assert not edit.is_modified()
    edit.insertPlainText('x')
    assert edit.is_modified()


def test_text_edit_load_ignores_missing_file_and_cancelled_dialog(
    qapp: QtWidgets.QApplication, settings: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    edit = app.TextEdit('content', lambda _: None)
    edit.setPlainText('keep me')
    monkeypatch.setattr(QtWidgets.QFileDialog, 'getOpenFileName', lambda *a, **k: ('', ''))

    edit.load(str(tmp_path / 'missing.txt'))
    edit.load()

    assert edit.toPlainText() == 'keep me'
    assert edit.file is None


@pytest.mark.parametrize(('mode', 'replace', 'expected'), [
    ('grammar', True, '    '),
    ('transformer', True, '    '),
    ('content', True, '\t'),   # content keeps real tabs
    ('grammar', False, '\t'),
])
def test_tab_key_replacement(
    qapp: QtWidgets.QApplication, settings: dict[str, Any], mode: str, replace: bool, expected: str
) -> None:
    settings['options.edit.tabs.replace'] = replace
    edit = app.TextEdit(mode, lambda _: None)  # type: ignore[arg-type]  # mode comes from parametrize

    QTest.keyClick(edit, QtCore.Qt.Key.Key_Tab)

    assert edit.toPlainText() == expected


def test_tab_widget_selects_tab_with_ctrl_digit(qapp: QtWidgets.QApplication) -> None:
    tabs = app.TabWidget()
    for i in range(3):
        tabs.addTab(QtWidgets.QWidget(), str(i))

    QTest.keyClick(tabs, QtCore.Qt.Key.Key_3, QtCore.Qt.KeyboardModifier.ControlModifier)
    assert tabs.currentIndex() == 2
    QTest.keyClick(tabs, QtCore.Qt.Key.Key_1, QtCore.Qt.KeyboardModifier.ControlModifier)
    assert tabs.currentIndex() == 0
    # a digit beyond the tab count is ignored
    QTest.keyClick(tabs, QtCore.Qt.Key.Key_4, QtCore.Qt.KeyboardModifier.ControlModifier)
    assert tabs.currentIndex() == 0


def test_search_widget_highlights_and_navigates(qapp: QtWidgets.QApplication, settings: dict[str, Any]) -> None:
    target = app.TextEdit('content', lambda _: None)
    target.setPlainText('ab ab ab')
    search = app.SearchWidget()
    search.start_search(target)

    search.edit.setText('ab')
    assert len(search.all_extra_selections) == 3
    assert len(target.extraSelections()) == 3
    assert search.button_next.isEnabled()
    assert search.button_previous.isEnabled()
    assert search.count_label.text() == '3 matches'

    visited = []
    for _ in range(4):
        QTest.keyClick(search.edit, QtCore.Qt.Key.Key_Return)
        visited.append((target.textCursor().position(), search.count_label.text()))
    assert visited == [(2, '1 of 3'), (5, '2 of 3'), (8, '3 of 3'), (2, '1 of 3')]  # wraps around

    visited = []
    for _ in range(2):
        QTest.keyClick(search.edit, QtCore.Qt.Key.Key_Return, QtCore.Qt.KeyboardModifier.ShiftModifier)
        visited.append((target.textCursor().position(), search.count_label.text()))
    assert visited == [(8, '3 of 3'), (5, '2 of 3')]

    # continues from the cursor after it has been moved
    target.moveCursor(QtGui.QTextCursor.MoveOperation.Start)
    search.next_action()
    assert search.count_label.text() == '1 of 3'

    search.edit.setText('x')
    assert search.count_label.text() == 'No matches'
    assert not search.button_next.isEnabled()
    assert not search.button_previous.isEnabled()

    search.reset_and_hide()
    assert search.edit.text() == ''
    assert search.count_label.text() == ''
    assert not target.extraSelections()


@pytest.mark.parametrize(('start', 'end', 'expected'), [(0, 2, 'ab'), (0, 5, ''), (1, 1, '')])
def test_search_starts_with_selected_text(
    qapp: QtWidgets.QApplication, settings: dict[str, Any], start: int, end: int, expected: str
) -> None:
    target = app.TextEdit('content', lambda _: None)
    target.setPlainText('ab\nab')
    select(target, start, end)
    search = app.SearchWidget()

    search.start_search(target)

    assert search.edit.text() == expected
    assert search.count_label.text() == ('2 matches' if expected else '')


def test_settings_window_close_stores_values(qapp: QtWidgets.QApplication, settings: dict[str, Any]) -> None:
    parent = QtWidgets.QWidget()
    window = app.SettingsWindow(parent)
    window.lark_parser_combobox.setCurrentIndex(0)
    window.lark_lexer_combobox.setCurrentIndex(2)
    window.lark_start_rule_edit.setText('')  # empty rule must not overwrite the stored one
    window.lark_propagate_positions.setChecked(True)
    window.highlight_output.setChecked(False)
    window.transformed_format_combobox.setCurrentIndex(1)
    window.automatic_update.setChecked(True)
    window.edit_number_spaces.setValue(2)
    window.edit_automatic_save.setCurrentIndex(1)
    window.color_scheme_combobox.setCurrentIndex(2)

    window.close()

    assert settings['options.lark.parser'] == 0
    assert settings['options.lark.lexer'] == 2
    assert settings['options.lark.starting_rule'] == 'start'
    assert settings['options.lark.propagate_positions'] is True
    assert settings['options.lark.highlight_output'] is False
    assert settings['options.lark.transformed_format'] == 1
    assert settings['options.lark.automatic_update'] is True
    assert settings['options.edit.tabs.replacement_spaces'] == 2
    assert settings['options.edit.automatic_save_preference'] == 1
    assert settings['options.window.color_scheme'] == 2


def test_error_html_is_escaped(qapp: QtWidgets.QApplication) -> None:
    html_text = app.MainWindow.error_html("No terminal matches '<' & so on")

    assert '&lt;' in html_text and '&amp;' in html_text and "<' " not in html_text


def test_sanitize_settings_fixes_invalid_values(tmp_path: Path) -> None:
    broken = dict(app.default_settings)
    broken.update({
        'options.lark.parser': 99, 'options.edit.automatic_save_preference': -1, 'options.edit.tabs.replacement_spaces': 0,
        'options.lark.starting_rule': '', 'options.edit.wrap_lines': 'yes', 'content.files': ['a.txt'],
        'grammar.files': 'oops', 'window.splitter.left.size': 'x', 'grammar.active_tab': 17, 'path.current': 5,
        'options.lark.transformed_format': 2, 'options.window.color_scheme': 3,
    })

    app.sanitize_settings(broken, str(tmp_path))

    assert broken['options.lark.parser'] == app.default_settings['options.lark.parser']
    assert broken['options.edit.automatic_save_preference'] == 0
    assert broken['options.lark.transformed_format'] == 0
    assert broken['options.window.color_scheme'] == 0
    assert broken['options.edit.tabs.replacement_spaces'] == 4
    assert broken['options.lark.starting_rule'] == 'start'
    assert broken['options.edit.wrap_lines'] is True
    assert broken['content.files'] == ['a.txt'] + [None] * (app.number_tabs - 1)
    assert broken['grammar.files'] == [None] * app.number_tabs
    assert broken['window.splitter.left.size'] is None
    assert broken['grammar.active_tab'] == 0
    assert broken['path.current'] == str(tmp_path)


def test_new_asks_before_discarding_modifications(
    qapp: QtWidgets.QApplication, settings: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    edit = app.TextEdit('content', lambda _: None)
    edit.setPlainText('precious')
    answer = QtWidgets.QMessageBox.StandardButton.Cancel
    monkeypatch.setattr(QtWidgets.QMessageBox, 'question', lambda *a, **k: answer)

    edit.new()
    assert edit.toPlainText() == 'precious'

    answer = QtWidgets.QMessageBox.StandardButton.Discard
    edit.new()
    assert edit.toPlainText() == ''


def test_close_is_aborted_on_cancel(
    qapp: QtWidgets.QApplication, isolated_app_globals: Path, settings: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    window = app.MainWindow()
    window.grammars[0].setPlainText('changed')
    monkeypatch.setattr(QtWidgets.QMessageBox, 'warning', lambda *a, **k: QtWidgets.QMessageBox.StandardButton.Cancel)

    assert not window.close()
    assert not (isolated_app_globals / 'settings.json').exists()
    window.grammars[0].setPlainText('')
    window.deleteLater()


@pytest.mark.parametrize(('data', 'expected'), [
    (b'a\nb\n', b'a\nb\nc'),
    (b'a\r\nb\r\n', b'a\r\nb\r\nc'),
    (b'a\r\nb\r\nc\n', b'a\r\nb\r\nc\r\nc'),  # mixed: the most frequent one is used
])
def test_text_edit_keeps_line_endings(
    qapp: QtWidgets.QApplication, settings: dict[str, Any], tmp_path: Path, data: bytes, expected: bytes
) -> None:
    source = tmp_path / 'g.lark'
    source.write_bytes(data)
    edit = app.TextEdit('grammar', lambda _: None)
    edit.load(str(source))
    edit.moveCursor(QtGui.QTextCursor.MoveOperation.End)
    edit.insertPlainText('c')

    assert edit.save()

    assert source.read_bytes() == expected
    edit.new()
    assert edit.newline is None


def select(edit: app.TextEdit, start: int, end: int) -> None:
    cursor = edit.textCursor()
    cursor.setPosition(start)
    cursor.setPosition(end, QtGui.QTextCursor.MoveMode.KeepAnchor)
    edit.setTextCursor(cursor)


@pytest.mark.parametrize(('replace', 'level'), [(True, '    '), (False, '\t')])
def test_indent_and_unindent_selected_lines(
    qapp: QtWidgets.QApplication, settings: dict[str, Any], replace: bool, level: str
) -> None:
    settings['options.edit.tabs.replace'] = replace
    edit = app.TextEdit('transformer', lambda _: None)
    text = 'one\n\ntwo\nthree'
    edit.setPlainText(text)
    select(edit, 1, text.index('three'))  # ends at the start of the last line, which is not included

    QTest.keyClick(edit, QtCore.Qt.Key.Key_Tab)
    indented = f'{level}one\n\n{level}two\nthree'
    assert edit.toPlainText() == indented

    edit.undo()  # a single step
    assert edit.toPlainText() == text
    edit.redo()
    select(edit, 0, indented.index('three'))
    QTest.keyClick(edit, QtCore.Qt.Key.Key_Backtab, QtCore.Qt.KeyboardModifier.ShiftModifier)
    assert edit.toPlainText() == text
    edit.undo()
    assert edit.toPlainText() == indented


def test_unindent_current_line_partially(qapp: QtWidgets.QApplication, settings: dict[str, Any]) -> None:
    edit = app.TextEdit('grammar', lambda _: None)
    edit.setPlainText('  one\n  two')

    QTest.keyClick(edit, QtCore.Qt.Key.Key_Backtab, QtCore.Qt.KeyboardModifier.ShiftModifier)

    assert edit.toPlainText() == 'one\n  two'


@pytest.mark.parametrize(('mode', 'text', 'position', 'expected'), [
    ('transformer', '    x', 5, '    x\n    '),
    ('grammar', '\t x', 3, '\t x\n\t '),
    ('grammar', '    x', 2, '  \n    x'),  # only the indentation in front of the cursor
    ('content', '    x', 5, '    x\n'),
])
def test_enter_keeps_indentation(
    qapp: QtWidgets.QApplication, settings: dict[str, Any], mode: str, text: str, position: int, expected: str
) -> None:
    edit = app.TextEdit(mode, lambda _: None)  # type: ignore[arg-type]  # mode comes from parametrize
    edit.setPlainText(text)
    select(edit, position, position)

    QTest.keyClick(edit, QtCore.Qt.Key.Key_Return)

    assert edit.toPlainText() == expected
    edit.undo()
    assert edit.toPlainText() == text


def test_save_with_another_name(
    qapp: QtWidgets.QApplication, settings: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / 'a.lark'
    source.write_bytes(b'a\n')
    other = tmp_path / 'b.lark'
    edit = app.TextEdit('grammar', lambda _: None)
    edit.load(str(source))
    edit.insertPlainText('x')
    suggested: list[str] = []
    answers = ['', str(other)]

    def get_name(_parent: object, _title: str, path: str, _filter: str) -> tuple[str, str]:
        suggested.append(path)
        return answers.pop(0), ''

    monkeypatch.setattr(QtWidgets.QFileDialog, 'getSaveFileName', get_name)

    assert not edit.save(ask_name=True)  # cancelled
    assert edit.file == str(source)
    assert edit.is_modified()

    assert edit.save(ask_name=True)
    assert edit.file == str(other)
    assert not edit.is_modified()
    assert suggested == [str(source)] * 2
    assert source.read_bytes() == b'a\n'
    assert other.read_bytes() == b'xa\n'


def test_error_mark_and_search_results_are_independent(qapp: QtWidgets.QApplication, settings: dict[str, Any]) -> None:
    edit = app.TextEdit('content', lambda _: None)
    edit.setPlainText('ab\n\U0001f600 ab')
    search = app.SearchWidget()
    search.start_search(edit)
    search.edit.setText('ab')

    edit.markError(2, 3, 2)
    marked = [x.cursor.selectedText() for x in edit.error_selections]  # type: ignore[attr-defined]
    assert marked == ['\U0001f600 ab', 'ab']  # the line and the characters
    assert len(edit.extraSelections()) == 4

    search.edit.setText('')
    assert len(edit.extraSelections()) == 2
    search.edit.setText('ab')

    edit.document().markContentsDirty(0, 1)  # like changed highlighting
    assert edit.hasErrorMark()
    edit.insertPlainText('x')
    assert not edit.hasErrorMark()
    assert len(edit.extraSelections()) == 2

    edit.markError(9, 1, 1)
    assert not edit.hasErrorMark()


def test_source_mark(qapp: QtWidgets.QApplication, settings: dict[str, Any]) -> None:
    edit = app.TextEdit('content', lambda _: None)
    edit.setPlainText('\U0001f600\nab ab')
    search = app.SearchWidget()
    search.start_search(edit)
    search.edit.setText('ab')
    edit.markError(2, 1, 1)

    edit.markSource(2, 4)
    edit.markSource(5, 7)  # replaces the other one
    marked = [x.cursor.selectedText() for x in edit.source_selections]  # type: ignore[attr-defined]
    assert marked == ['ab']
    assert edit.cursorLineColumn() == (2, 4)
    assert not edit.textCursor().hasSelection()
    assert len(edit.extraSelections()) == 1 + 2 + 2

    edit.removeSourceMark()
    assert edit.hasErrorMark()
    assert len(edit.extraSelections()) == 4
    edit.markSource(2, 4)
    edit.insertPlainText('x')
    assert not edit.source_selections
