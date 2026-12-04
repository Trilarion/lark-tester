from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6 import QtWidgets

from conftest import StubWindow
from lark_tester import MainWindow, app, update
from lark_tester.common import read_text, write_text


def test_read_write_text_round_trip(tmp_path: Path) -> None:
    file = tmp_path / 'content.txt'
    write_text(file, 'Lark grammar\n')

    assert read_text(file) == 'Lark grammar\n'


def test_read_text_falls_back_to_cp1252_for_invalid_utf8(tmp_path: Path) -> None:
    file = tmp_path / 'content.txt'
    file.write_bytes(b'gr\xfcn')

    assert read_text(file) == 'grün'


def test_read_text_strips_bom(tmp_path: Path) -> None:
    file = tmp_path / 'content.txt'
    file.write_bytes(b'\xef\xbb\xbfstart: "a"')

    assert read_text(file) == 'start: "a"'


def test_load_icon_from_package_resources(qapp: QtWidgets.QApplication) -> None:
    assert not app.load_icon('app').isNull()


def test_application_symbols_are_importable_from_package() -> None:
    assert MainWindow is app.MainWindow
    assert update is app.update


def test_update_parses_and_transforms(settings: dict[str, Any], make_window: Callable[..., StubWindow]) -> None:
    window = make_window(
        'start: NUMBER\n%import common.NUMBER',
        '42',
        'class MyTransformer(Transformer):\n'
        '    def start(self, items):\n'
        '        return int(items[0])\n',
    )

    app.update(window)

    assert window.parsed.startswith('start')
    assert window.transformed == '42'
    assert not window.parsed_error
    assert not window.transformed_error


def test_update_clears_transform_output_when_parsing_fails(settings: dict[str, Any], make_window: Callable[..., StubWindow]) -> None:
    window = make_window('start: "yes"', 'no', 'not valid Python')

    app.update(window)

    assert window.parsed_error.startswith('UnexpectedCharacters:')
    assert window.transformed == ''
    assert window.messages == ['Exception during parse']
