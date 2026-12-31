from __future__ import annotations

import json
from collections.abc import Iterator
from functools import partial
from pathlib import Path
from typing import Any
from unittest.mock import patch

import lark
import pytest
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtTest import QSignalSpy, QTest

from lark_tester import MainWindow, app


def test_position_follows_focus_and_tabs_without_hiding_messages(
    qapp: QtWidgets.QApplication, isolated_app_globals: Path
) -> None:
    window = MainWindow()
    window.show()
    qapp.processEvents()
    editor = window.grammars[0]
    editor.setFocus()
    assert window.position_button.text() == 'Line 1, Column 1'
    editor.insertPlainText('start: "a"\nabc')
    assert window.position_button.text() == 'Line 2, Column 4'

    window.show_message('Exception during parse')
    window.set_parsed(lark.Tree('output', []))
    assert window.position_button.isVisible()
    assert window.position_button.text() == 'Line 2, Column 4'
    window.grammar_tabs.setCurrentIndex(1)
    assert window.position_button.text() == 'Line 1, Column 1'
    window.parsed.setFocus()
    window.parsed.moveCursor(QtGui.QTextCursor.MoveOperation.End)
    assert window.position_button.text() == 'Line 2, Column 1'
    assert window.statusbar.currentMessage() == 'Exception during parse'
    window.deleteLater()


def test_position_in_tree_view(
    qapp: QtWidgets.QApplication, isolated_app_globals: Path, settings: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    settings['options.lark.tree_view'] = True
    window = MainWindow()
    window.show()
    qapp.processEvents()
    window.grammars[0].setPlainText('start: "a"')
    window.contents[0].setPlainText('a')
    window.transformers[0].setPlainText('class MyTransformer(Transformer):\n    pass')
    app.update(window)
    assert window.parsed_stack.currentWidget() is window.parsed_tree

    window.contents[0].setFocus()
    assert window.position_button.text() == 'Line 1, Column 1'
    window.parsed_tree.setFocus()
    assert window.position_button.text() == 'Tree view'
    asked: list[bool] = []
    monkeypatch.setattr(QtWidgets.QInputDialog, 'getText', lambda *a, **kw: asked.append(True) or ('1', True))
    window.go_to_position()
    assert not asked
    assert window.statusbar.currentMessage() == 'The tree view has no line and column.'

    # switching a tab while the tree has the focus keeps the tree view display
    for tabs in (window.grammar_tabs, window.content_tabs, window.transformer_tabs):
        tabs.setCurrentIndex(1)
        assert window.position_button.text() == 'Tree view'
        tabs.setCurrentIndex(0)
        assert window.position_button.text() == 'Tree view'
        bar = tabs.tabBar()
        QTest.mouseClick(bar, QtCore.Qt.MouseButton.LeftButton, pos=bar.tabRect(1).center())
        assert tabs.currentIndex() == 1
        assert window.position_button.text() == 'Tree view'
        tabs.setCurrentIndex(0)

    # switching back to the text view picks up the output text edit again
    window.settings_window.show_tree_view.setChecked(False)
    window.settings_window.close()
    app.update(window)
    qapp.processEvents()
    assert window.position_button.text() != 'Tree view'
    window.contents[0].setFocus()
    assert window.position_button.text() == 'Line 1, Column 1'
    window.deleteLater()


def test_go_to_lark_column_after_non_bmp_character(
    qapp: QtWidgets.QApplication, isolated_app_globals: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    window = MainWindow()
    window.show()
    qapp.processEvents()
    editor = window.contents[0]
    editor.setFocus()
    editor.setPlainText('first\n🎻x!')
    window.grammars[0].setPlainText(r'start: "first" "\n" "🎻" "x" "."')
    app.update(window)
    assert 'line 2 col 3' in window.parsed.toPlainText()

    monkeypatch.setattr(QtWidgets.QInputDialog, 'getText', lambda *a, **kw: ('2:3', True))
    QTest.keyClick(editor, QtCore.Qt.Key.Key_G, QtCore.Qt.KeyboardModifier.ControlModifier)
    assert window.position_button.text() == 'Line 2, Column 3'
    assert editor.document().characterAt(editor.textCursor().position()) == '!'
    assert editor.hasFocus()
    window.deleteLater()


def test_go_to_line_and_invalid_or_cancelled_position(
    qapp: QtWidgets.QApplication, isolated_app_globals: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    window = MainWindow()
    window.show()
    qapp.processEvents()
    editor = window.transformers[0]
    editor.setFocus()
    editor.setPlainText('first\nsecond')
    answer = ('2', True)
    monkeypatch.setattr(QtWidgets.QInputDialog, 'getText', lambda *a, **kw: answer)
    window.position_button.click()
    assert editor.textCursor().position() == 6
    for answer in [('1:2', False), ('0', True), ('3', True), ('1:7', True), ('bad', True)]:
        window.position_button.click()
        assert editor.textCursor().position() == 6
    window.deleteLater()


def test_main_window_runs_json_example(
    qapp: QtWidgets.QApplication, isolated_app_globals: Path, examples: dict[str, str]
) -> None:
    window = MainWindow()
    window.grammars[0].setPlainText(examples['grammar'])
    window.contents[0].setPlainText(examples['content'])
    window.transformers[0].setPlainText(examples['transformer'])

    app.update(window)

    assert window.parsed.toPlainText().startswith('object')
    assert window.transformed.toPlainText() == "key: ['item0', 'item1', 3.14]"

    # an error replaces the parse output and clears the transformed output
    window.contents[0].setPlainText('{"key": ')
    app.update(window)

    assert window.parsed.toPlainText().startswith('UnexpectedEOF')
    assert window.transformed.toPlainText() == ''

    window.deleteLater()


def test_tree_view_follows_parse_results_and_settings(
    qapp: QtWidgets.QApplication, isolated_app_globals: Path, settings: dict[str, Any]
) -> None:
    window = MainWindow()
    window.grammars[0].setPlainText('start: pair\npair: WORD [NUMBER]\n%import common.WORD\n%import common.NUMBER')
    window.contents[0].setPlainText('hello')
    window.transformers[0].setPlainText('class MyTransformer(Transformer):\n    pass')
    app.update(window)
    assert window.parsed_stack.currentWidget() is window.parsed
    text = window.parsed.toPlainText()

    window.settings_window.show_tree_view.setChecked(True)
    window.settings_window.close()
    app.update(window)
    assert window.parsed_stack.currentWidget() is window.parsed_tree
    assert window.parsed.toPlainText() == text
    model = window.parsed_tree.model()
    root = model.index(0, 0)
    assert root.data() == 'start'
    assert window.parsed_tree.isExpanded(root)
    pair = model.index(0, 0, root)
    assert pair.data() == 'pair'
    assert model.index(0, 0, pair).data() == "WORD: 'hello'"
    assert model.index(1, 0, pair).data() == 'None'

    window.contents[0].setPlainText('!')
    app.update(window)
    assert window.parsed_stack.currentWidget() is window.parsed
    assert 'Unexpected' in window.parsed.toPlainText()
    assert model.rowCount() == 0

    window.contents[0].setPlainText('new42')
    app.update(window)
    assert window.parsed_stack.currentWidget() is window.parsed_tree
    pair = model.index(0, 0, model.index(0, 0))
    assert model.index(1, 0, pair).data() == "NUMBER: '42'"

    settings['options.lark.tree_view'] = False
    app.update(window)
    assert window.parsed_stack.currentWidget() is window.parsed
    assert model.rowCount() == 0
    window.deleteLater()


def parsed_colors(window: MainWindow) -> list[list[tuple[str, str]]]:
    """The highlighted parts of every line in the parsed output with the names of their styles."""
    names = {fmt.foreground().color().name(): name for name, fmt in app.ParseHighlighter.styles.items()}
    result = []
    block = window.parsed.document().begin()
    while block.isValid():
        layout = block.layout()
        assert layout is not None
        result.append([(block.text()[r.start:r.start + r.length].strip(), names[r.format.foreground().color().name()])
                       for r in layout.formats()])
        block = block.next()
    return result


def test_parse_output_is_highlighted_from_the_tree(
    qapp: QtWidgets.QApplication, isolated_app_globals: Path, settings: dict[str, Any]
) -> None:
    window = MainWindow()
    tree = lark.Tree('start', [
        lark.Tree('pair', [lark.Token('W', 'pair'), lark.Tree('pair', []), None]),
        lark.Tree('one', [lark.Token('W', '\N{VIOLIN}a\nb')]),
        lark.Tree('one', [None]),
        lark.Token('W', 'c\n\nd'),
    ])
    window.set_parsed(tree)
    text = window.parsed.toPlainText()
    assert text == tree.pretty()
    colors = parsed_colors(window)
    assert colors == [
        [('start', 'rule')], [('pair', 'rule')], [('pair', 'value')], [('pair', 'rule')], [('None', 'none')],
        [('one', 'rule'), ('\N{VIOLIN}a', 'value')], [('b', 'value')], [('one', 'rule'), ('None', 'none')],
        [('c', 'value')], [], [('d', 'value')], []]

    # search results are shown in addition
    window.search_area.start_search(window.parsed)
    window.search_area.edit.setText('pair')
    assert len(window.parsed.extraSelections()) == 3
    assert parsed_colors(window) == colors
    window.search_area.reset_and_hide()

    # errors stay red, afterwards the highlighting is back
    window.set_parsed_error('start: failed')
    assert not any(parsed_colors(window))
    cursor = window.parsed.document().find('failed')
    assert cursor.charFormat().foreground().color().name() == '#ff0000'
    window.set_parsed(tree)
    assert parsed_colors(window) == colors

    settings['options.lark.highlight_output'] = False
    window.set_parsed(tree)
    assert not any(parsed_colors(window))
    assert window.parsed.toPlainText() == text
    window.deleteLater()


def test_highlighting_after_an_error_leaves_no_red_text(
    qapp: QtWidgets.QApplication, isolated_app_globals: Path, settings: dict[str, Any]
) -> None:
    settings['options.lark.highlight_output'] = False
    window = MainWindow()
    window.set_parsed_error('failed')
    window.set_parsed(lark.Tree('start', []))
    cursor = window.parsed.document().find('start')
    assert cursor.charFormat().foreground().color().name() != '#ff0000'
    window.deleteLater()


def test_highlighted_lines_match_pretty_for_example(examples: dict[str, str]) -> None:
    tree = lark.Lark(examples['grammar']).parse(examples['content'])
    lines = tree.pretty().splitlines()
    styles = app._pretty_styles(tree)
    assert len(styles) == len(lines)
    rules = {str(t.data) for t in tree.iter_subtrees()}
    for line, (length, _) in zip(lines, styles):
        assert length == 0 or line[:length].strip() in rules


def test_save_collapsed_tree_as_text(
    qapp: QtWidgets.QApplication, isolated_app_globals: Path, settings: dict[str, Any], examples: dict[str, str]
) -> None:
    settings['options.lark.tree_view'] = True
    window = MainWindow()
    window.grammars[0].setPlainText(examples['grammar'])
    window.contents[0].setPlainText(examples['content'])
    window.transformers[0].setPlainText(examples['transformer'])
    app.update(window)
    assert window.transformed.toPlainText() == "key: ['item0', 'item1', 3.14]"

    window.parsed_tree.collapseAll()
    window.parsed_tree.setFocus()
    output = isolated_app_globals / 'tree.txt'
    with patch.object(QtWidgets.QFileDialog, 'getSaveFileName', return_value=(str(output), '')):
        window.save_action()
    saved = output.read_text(encoding='utf-8')
    assert saved == window.parsed.toPlainText()
    assert '3.14' in saved
    window.deleteLater()


def test_close_event_writes_settings_to_isolated_file(
    qapp: QtWidgets.QApplication, isolated_app_globals: Path, settings: dict[str, Any]
) -> None:
    settings['options.edit.automatic_save_preference'] = 2  # never save, never ask
    settings_path = isolated_app_globals / 'settings.json'
    assert not settings_path.exists()

    window = MainWindow()
    window.grammar_tabs.setCurrentIndex(2)
    window.content_tabs.setCurrentIndex(1)
    window.resize(1300, 850)
    assert window.close()

    stored = json.loads(settings_path.read_text(encoding='utf-8'))
    assert set(stored) == set(app.default_settings)
    assert stored['grammar.active_tab'] == 2
    assert stored['content.active_tab'] == 1
    assert stored['window.size.width'] == window.width()
    assert stored['window.size.height'] == window.height()
    assert stored['grammar.files'] == [None] * app.number_tabs
    assert len(stored['window.splitter.columns.size']) == window.column_splitter.count()
    window.deleteLater()


def test_close_event_does_not_touch_project_settings_file(
    qapp: QtWidgets.QApplication, isolated_app_globals: Path, settings: dict[str, Any]
) -> None:
    project_settings = Path(__file__).resolve().parent.parent / 'settings.json'
    before = project_settings.read_bytes() if project_settings.exists() else None
    settings['options.edit.automatic_save_preference'] = 2

    window = MainWindow()
    window.close()

    after = project_settings.read_bytes() if project_settings.exists() else None
    assert after == before
    window.deleteLater()


@pytest.fixture
def automatic_window(
    qapp: QtWidgets.QApplication, isolated_app_globals: Path, settings: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[MainWindow, list[bool]]]:
    """A window with a short delay, connected like in `__main__`, after a requested run; records the automatic runs."""
    monkeypatch.setattr(app, 'automatic_update_delay', 50)
    settings['options.lark.automatic_update'] = True
    window = MainWindow()
    window.grammars[0].setPlainText('start: "a"+')
    window.contents[0].setPlainText('a')
    window.transformers[0].setPlainText('class MyTransformer(Transformer):\n    start = lambda self, _: "old"')
    runs: list[bool] = []
    window.update.connect(partial(app.update, window))
    window.automatic_update.connect(partial(app.update, window, automatic=True))
    window.automatic_update.connect(lambda: runs.append(True))
    window.update.emit()
    yield window, runs
    window.automatic_update_timer.stop()
    window.deleteLater()


def wait_for_timer(window: MainWindow) -> None:
    """Waits until the pending timer has fired. A fixed waiting time could be over before that on a busy computer."""
    timer = window.automatic_update_timer
    assert timer.isActive()
    spy = QSignalSpy(timer.timeout)
    assert spy.wait(5000)
    assert not timer.isActive()  # no further run is pending


def test_no_automatic_run_if_disabled(
    automatic_window: tuple[MainWindow, list[bool]], settings: dict[str, Any]
) -> None:
    window, runs = automatic_window

    # disabled while a run is pending
    window.contents[0].setPlainText('aa')
    settings['options.lark.automatic_update'] = False
    wait_for_timer(window)
    assert not runs

    # disabled before the change
    window.contents[0].setPlainText('a')
    assert not window.automatic_update_timer.isActive()


def test_quick_changes_cause_one_automatic_run(automatic_window: tuple[MainWindow, list[bool]]) -> None:
    window, runs = automatic_window

    window.contents[0].setPlainText('b')
    window.grammars[0].setPlainText('start: "b"')
    window.contents[0].setPlainText('bb')
    wait_for_timer(window)

    assert len(runs) == 1
    assert window.note_label.text() == 'Output outdated: UnexpectedCharacters'
    assert window.parsed.toPlainText().startswith('start')

    window.contents[0].setPlainText('b')
    wait_for_timer(window)

    assert len(runs) == 2
    assert window.note_label.text() == ''


def test_switching_tabs_causes_automatic_run(automatic_window: tuple[MainWindow, list[bool]]) -> None:
    window, runs = automatic_window

    window.content_tabs.setCurrentIndex(1)
    wait_for_timer(window)
    window.grammar_tabs.setCurrentIndex(1)
    wait_for_timer(window)

    assert len(runs) == 2


def test_changed_transformer_is_only_executed_on_request(automatic_window: tuple[MainWindow, list[bool]]) -> None:
    window, runs = automatic_window
    applied = window.transformers[0].toPlainText()

    window.transformers[0].setPlainText(applied.replace('old', 'new'))
    assert not window.automatic_update_timer.isActive()
    assert window.note_label.text() == 'Transformer changed, press F5 to apply'

    window.contents[0].setPlainText('aa')
    wait_for_timer(window)
    assert len(runs) == 1
    assert window.transformed.toPlainText() == 'old'
    assert window.note_label.text() == 'Transformer changed, press F5 to apply'

    window.update.emit()
    assert window.transformed.toPlainText() == 'new'
    assert window.note_label.text() == ''


def test_requested_run_and_closing_cancel_pending_automatic_run(
    automatic_window: tuple[MainWindow, list[bool]], settings: dict[str, Any]
) -> None:
    window, runs = automatic_window

    window.contents[0].setPlainText('aa')
    assert window.automatic_update_timer.isActive()
    window.update.emit()
    assert not window.automatic_update_timer.isActive()

    settings['options.edit.automatic_save_preference'] = 2  # don't ask
    window.contents[0].setPlainText('a')
    window.close()
    assert not window.automatic_update_timer.isActive()
    QTest.qWait(200)
    assert not runs


def test_unavailable_files_are_reported_and_kept(
    qapp: QtWidgets.QApplication, isolated_app_globals: Path, settings: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    settings['options.edit.automatic_save_preference'] = 2
    missing = str(isolated_app_globals / 'missing.lark')
    replaced = str(isolated_app_globals / 'replaced.lark')
    unreadable = isolated_app_globals / 'unreadable.txt'
    unreadable.write_text('x', encoding='utf-8')
    settings['grammar.files'] = [missing, replaced, None, None]
    settings['content.files'] = [str(unreadable), None, None, None]

    read = app.common.read_text_and_newline

    def fail_if_unreadable(file: str) -> tuple[str, str | None]:
        if file == str(unreadable):
            raise PermissionError(file)
        return read(file)

    monkeypatch.setattr(app.common, 'read_text_and_newline', fail_if_unreadable)
    window = MainWindow()
    window.show_unavailable_files()

    assert window.statusbar.currentMessage() == 'Could not load: missing.lark, replaced.lark, unreadable.txt'
    assert window.grammar_tabs.tabToolTip(0) == f'File not found: {missing}'
    assert window.content_tabs.tabToolTip(0) == f'Could not read file: {unreadable}'
    assert window.grammar_file() is None

    window.grammars[1].new()
    assert window.close()
    stored = json.loads((isolated_app_globals / 'settings.json').read_text(encoding='utf-8'))
    assert stored['grammar.files'] == [missing, None, None, None]
    assert stored['content.files'] == [str(unreadable), None, None, None]
    window.deleteLater()


def test_modified_tabs_are_marked(
    qapp: QtWidgets.QApplication, isolated_app_globals: Path, settings: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    file = isolated_app_globals / 'a.lark'
    file.write_text('start: "a"', encoding='utf-8')
    settings['grammar.files'] = [str(file), None, None, None]
    window = MainWindow()
    tabs, edit = window.grammar_tabs, window.grammars[0]
    assert tabs.tabText(0) == '1'

    edit.insertPlainText('x')
    assert tabs.tabText(0) == '1*'
    assert tabs.tabText(1) == '2'
    edit.undo()
    assert tabs.tabText(0) == '1'

    edit.insertPlainText('x')
    assert edit.save()
    assert tabs.tabText(0) == '1'

    edit.insertPlainText('x')
    monkeypatch.setattr(edit, 'confirm_discard', lambda: True)
    edit.new()
    assert tabs.tabText(0) == '1'
    window.transformers[3].new()
    assert window.transformer_tabs.tabText(3) == '4'
    window.deleteLater()


def test_save_as_and_search_shortcuts(
    qapp: QtWidgets.QApplication, isolated_app_globals: Path, settings: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    window = MainWindow()
    window.show()
    window.activateWindow()
    assert QTest.qWaitForWindowActive(window)  # shortcuts only work in the active window
    edit = window.contents[0]
    edit.setPlainText('ab ab')
    edit.setFocus()
    saved: list[bool] = []
    monkeypatch.setattr(edit, 'save', lambda ask_name=False: saved.append(ask_name))
    control, shift = QtCore.Qt.KeyboardModifier.ControlModifier, QtCore.Qt.KeyboardModifier.ShiftModifier

    QTest.keyClick(edit, QtCore.Qt.Key.Key_S, control)
    QTest.keyClick(edit, QtCore.Qt.Key.Key_S, control | shift)
    assert saved == [False, True]

    QTest.mouseClick(window.save_menu_button, QtCore.Qt.MouseButton.LeftButton)
    assert window.save_menu.isVisible()
    window.save_menu.actions()[0].trigger()
    window.save_menu.close()
    assert saved == [False, True, True]  # the editor still has the focus

    QTest.keyClick(edit, QtCore.Qt.Key.Key_F3)  # the search is not open
    assert edit.textCursor().position() == 0
    QTest.keyClick(edit, QtCore.Qt.Key.Key_F, control)
    window.search_area.edit.setText('ab')
    edit.setFocus()
    QTest.keyClick(edit, QtCore.Qt.Key.Key_F3)
    QTest.keyClick(edit, QtCore.Qt.Key.Key_F3)
    assert edit.textCursor().position() == 5
    QTest.keyClick(edit, QtCore.Qt.Key.Key_F3, shift)
    assert edit.textCursor().position() == 2
    window.hide()
    window.deleteLater()


def test_changed_lark_options_cause_automatic_run(
    automatic_window: tuple[MainWindow, list[bool]], settings: dict[str, Any]
) -> None:
    window, runs = automatic_window
    dialog = window.settings_window

    # nothing changed, or no Lark option
    dialog.close()
    dialog.edit_number_spaces.setValue(2)
    dialog.close()
    assert not window.automatic_update_timer.isActive()

    dialog.lark_start_rule_edit.setText('other')
    dialog.close()
    wait_for_timer(window)
    assert len(runs) == 1
    assert window.note_label.text().startswith('Output outdated')

    # not if disabled, but when enabling it
    dialog.automatic_update.setChecked(False)
    dialog.lark_start_rule_edit.setText('start')
    dialog.close()
    assert not window.automatic_update_timer.isActive()
    dialog.automatic_update.setChecked(True)
    dialog.close()
    wait_for_timer(window)
    assert len(runs) == 2
    assert window.note_label.text() == ''


def test_go_to_content_error(automatic_window: tuple[MainWindow, list[bool]]) -> None:
    window, _ = automatic_window
    window.show()
    window.activateWindow()
    assert QTest.qWaitForWindowActive(window)
    edit = window.contents[0]
    window.go_to_error()
    assert window.statusbar.currentMessage() == 'There is no error with a known position.'

    edit.setPlainText('aab')
    window.update.emit()
    assert edit.hasErrorMark()
    assert 'Error in test content: line 1, column 3' in window.error_label.text()
    assert edit.textCursor().position() == 0  # does not move by itself

    window.content_tabs.setCurrentIndex(1)
    window.grammars[0].setFocus()
    QTest.keyClick(window.grammars[0], QtCore.Qt.Key.Key_F8)
    assert window.content_tabs.currentIndex() == 0
    assert edit.textCursor().position() == 2
    assert edit.hasFocus()

    edit.setPlainText('aa')
    assert not edit.hasErrorMark()
    assert window.error_label.text() == ''

    # an automatic run marks the error too, the next successful run removes the mark
    edit.setPlainText('ab')
    wait_for_timer(window)
    assert edit.hasErrorMark()
    window.grammars[0].setPlainText('start: "ab"')
    assert edit.hasErrorMark()
    wait_for_timer(window)
    assert not edit.hasErrorMark()
    assert window.error_label.text() == ''
    window.hide()


def test_transformer_error_is_only_marked_in_the_executed_text(
    automatic_window: tuple[MainWindow, list[bool]]
) -> None:
    window, _ = automatic_window
    edit = window.transformers[0]
    edit.setPlainText('class MyTransformer(Transformer):\n    start = lambda self, _: 1/0')

    window.update.emit()
    assert edit.hasErrorMark()
    assert '>Error in transformer: line 2<' in window.error_label.text()
    window.error_label.linkActivated.emit('#')
    assert edit.cursorLineColumn() == (2, 1)

    edit.setPlainText('# changed\n' + edit.toPlainText())
    window.contents[0].setPlainText('aa')
    wait_for_timer(window)
    assert 'ZeroDivisionError in line 2' in window.transformed.toPlainText()
    assert not edit.hasErrorMark()
    assert window.error_label.text() == ''


def test_printed_output_area(
    automatic_window: tuple[MainWindow, list[bool]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    window, _ = automatic_window
    window.show()
    window.activateWindow()
    assert QTest.qWaitForWindowActive(window)
    assert not window.printed_groupbox.isVisible()
    assert window.times_label.text().startswith('Compile ')
    assert ', parse ' in window.times_label.text() and ', transform ' in window.times_label.text()

    silent = window.transformers[0].toPlainText()
    window.transformers[0].setPlainText('print("hello")\n' + silent)
    window.update.emit()
    assert window.printed_groupbox.isVisible()
    assert window.printed.toPlainText() == 'hello\n'
    assert window.transformed.toPlainText() == 'old'

    # search and save like in the other outputs
    window.printed.setFocus()
    window.search_action()
    window.search_area.edit.setText('ell')
    assert window.search_area.count_label.text() == '1 match'
    window.printed.setFocus()
    target = tmp_path / 'printed.txt'
    monkeypatch.setattr(QtWidgets.QFileDialog, 'getSaveFileName', lambda *a, **k: (str(target), ''))
    window.save_action()
    assert target.read_text(encoding='utf-8') == 'hello\n'

    # a failed automatic run keeps it
    window.contents[0].setPlainText('b')
    wait_for_timer(window)
    assert window.printed_groupbox.isVisible()

    # hiding it ends the search in it
    window.contents[0].setPlainText('a')
    window.transformers[0].setPlainText(silent)
    window.update.emit()
    assert not window.printed_groupbox.isVisible()
    assert not window.search_area.isVisible()
    assert window._position_editor is not window.printed
    window.hide()


def test_tree_nodes_show_their_source(
    automatic_window: tuple[MainWindow, list[bool]], settings: dict[str, Any]
) -> None:
    window, runs = automatic_window
    settings['options.lark.tree_view'] = True
    window.show()
    window.activateWindow()
    assert QTest.qWaitForWindowActive(window)
    edit, tree = window.contents[0], window.parsed_tree
    window.grammars[0].setPlainText('start: item+\nitem: NAME [NUMBER]\nNAME: /[a-z]+/\nNUMBER: /\\d+/\n%ignore /\\s+/')
    edit.setPlainText('foo\nbar')
    window.update.emit()

    def marked() -> list[str]:
        return [x.cursor.selectedText() for x in edit.source_selections]  # type: ignore[attr-defined]

    def click(index: QtCore.QModelIndex, double: bool = False) -> None:
        tree.scrollTo(index)
        position = tree.visualRect(index).center()
        QTest.mouseClick(tree.viewport(), QtCore.Qt.MouseButton.LeftButton, pos=position)
        if double:
            QTest.mouseDClick(tree.viewport(), QtCore.Qt.MouseButton.LeftButton, pos=position)

    tree.setFocus()
    assert not marked()  # only the focus is not sufficient

    root = window.parsed_model.index(0, 0)
    item = window.parsed_model.index(1, 0, root)
    tree.expandAll()
    click(item)
    assert marked() == ['bar']
    assert edit.cursorLineColumn() == (2, 1)
    assert tree.hasFocus()
    QTest.keyClick(tree, QtCore.Qt.Key.Key_Up)  # the None of the first item
    assert not marked()
    assert window.statusbar.currentMessage() == 'The position of this node is unknown.'
    QTest.keyClick(tree, QtCore.Qt.Key.Key_Up)
    assert marked() == ['foo']

    # from another tab, without causing an automatic run
    window.content_tabs.setCurrentIndex(1)
    window.automatic_update_timer.stop()
    click(item)
    assert window.content_tabs.currentIndex() == 0
    assert marked() == ['bar']
    assert not window.automatic_update_timer.isActive()

    # go there with Enter or a double click on a token, a double click on a rule only collapses it
    QTest.keyClick(tree, QtCore.Qt.Key.Key_Return)
    assert edit.hasFocus()
    assert edit.textCursor().selectedText() == 'bar'
    click(item, double=True)
    assert tree.hasFocus()
    assert not tree.isExpanded(item)
    tree.expandAll()
    click(window.parsed_model.index(0, 0, window.parsed_model.index(0, 0, root)), double=True)
    assert edit.hasFocus()
    assert edit.textCursor().selectedText() == 'foo'

    # changed content
    edit.setPlainText('foo\nbar baz')
    window.automatic_update_timer.stop()
    assert not marked()
    click(item)
    assert not marked()
    assert window.statusbar.currentMessage().startswith('The test content has changed')

    window.update.emit()
    click(window.parsed_model.index(0, 0))
    assert edit.source_selections
    window.update.emit()
    assert not marked()
    assert not runs
    window.hide()
