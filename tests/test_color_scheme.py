"""Tests for the light and dark colors and the icons."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from unittest.mock import Mock

import pytest
from PySide6 import QtCore, QtGui, QtWidgets

from lark_tester import app, common

HIGHLIGHTERS = (common.PythonHighlighter, app.LarkHighlighter, app.ParseHighlighter)
DARK_BASE = '#2d2d2d'  # background of text edits in the dark scheme of Windows 11
ICON_NAMES = ('app', 'go', 'help', 'load', 'new', 'save', 'search', 'settings')


@pytest.fixture
def dark_palette(qapp: QtWidgets.QApplication) -> Iterator[None]:
    """A dark application palette, the offscreen platform has no color schemes."""
    original = qapp.palette()
    palette = QtGui.QPalette(original)
    palette.setColor(QtGui.QPalette.ColorRole.Window, QtGui.QColor('#1e1e1e'))
    palette.setColor(QtGui.QPalette.ColorRole.WindowText, QtGui.QColor('#ffffff'))
    qapp.setPalette(palette)
    yield
    qapp.setPalette(original)


def contrast(first: QtGui.QColor, second: QtGui.QColor) -> float:
    """Contrast ratio as defined by WCAG 2."""
    def luminance(color: QtGui.QColor) -> float:
        parts = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4
                 for x in (color.redF(), color.greenF(), color.blueF())]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]

    darker, lighter = sorted((luminance(first), luminance(second)))
    return (lighter + 0.05) / (darker + 0.05)


@pytest.mark.parametrize('highlighter', HIGHLIGHTERS)
def test_dark_styles_are_complete_and_readable(highlighter: Any) -> None:
    assert highlighter.dark_styles.keys() == highlighter.styles.keys()
    for name, fmt in highlighter.dark_styles.items():
        assert contrast(fmt.foreground().color(), QtGui.QColor(DARK_BASE)) >= 4.5, name


def test_dark_error_and_search_colors_are_readable(dark_palette: None) -> None:
    assert contrast(QtGui.QColor(app.error_color_dark), QtGui.QColor(DARK_BASE)) >= 4.5
    assert app.error_color_dark in app.MainWindow.error_html('x')
    search = app.SearchWidget()
    for fmt in (search.fmt_all, search.fmt_current):
        assert contrast(fmt.foreground().color(), fmt.background().color()) >= 4.5


@pytest.mark.parametrize('highlighter', HIGHLIGHTERS)
def test_highlighter_uses_light_styles(qapp: QtWidgets.QApplication, highlighter: Any) -> None:
    assert highlighter(QtGui.QTextDocument()).styles is highlighter.styles


@pytest.mark.parametrize('highlighter', HIGHLIGHTERS)
def test_highlighter_uses_dark_styles(dark_palette: None, highlighter: Any) -> None:
    assert highlighter(QtGui.QTextDocument()).styles is highlighter.dark_styles


def opaque_colors(icon: QtGui.QIcon) -> set[str]:
    image = icon.pixmap(64).toImage()
    pixels = [image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height())]
    return {color.name() for color in pixels if color.alpha() == 255}


@pytest.mark.parametrize('name', ICON_NAMES)
def test_icon_has_all_sizes(qapp: QtWidgets.QApplication, name: str) -> None:
    sizes = {size.toTuple() for size in app.load_icon(name).availableSizes()}

    assert sizes == {(size, size) for size in app.icon_sizes}


@pytest.mark.parametrize('name', [name for name in ICON_NAMES if name != 'app'])
def test_icon_has_text_color(dark_palette: None, name: str) -> None:
    assert opaque_colors(app.load_icon(name)) == {'#ffffff'}


@pytest.mark.parametrize(
    ('setting', 'system', 'expected'),
    [
        (0, QtCore.Qt.ColorScheme.Dark, QtCore.Qt.ColorScheme.Dark),
        (0, QtCore.Qt.ColorScheme.Light, QtCore.Qt.ColorScheme.Light),
        (0, QtCore.Qt.ColorScheme.Unknown, None),
        (1, QtCore.Qt.ColorScheme.Dark, QtCore.Qt.ColorScheme.Light),
        (2, QtCore.Qt.ColorScheme.Light, QtCore.Qt.ColorScheme.Dark),
    ],
)
def test_apply_color_scheme(
    settings: dict[str, Any], monkeypatch: pytest.MonkeyPatch, setting: int, system: QtCore.Qt.ColorScheme,
    expected: QtCore.Qt.ColorScheme | None
) -> None:
    hints = Mock()
    hints.colorScheme.return_value = system
    monkeypatch.setattr(QtGui.QGuiApplication, 'styleHints', lambda: hints)
    settings['options.window.color_scheme'] = setting

    app.apply_color_scheme()

    if expected is None:
        hints.setColorScheme.assert_not_called()
    else:
        hints.setColorScheme.assert_called_once_with(expected)
