from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

from PySide6 import QtWidgets

from lark_tester import MainWindow, app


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
