"""Shared pytest fixtures for the Lark Tester tests."""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import lark
import pytest

# Must be set before any Qt platform plugin is loaded.
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6 import QtWidgets  # noqa: E402

from lark_tester import app  # noqa: E402

EXAMPLES_PATH = Path(__file__).resolve().parent.parent / 'examples'


class StubWindow:
    """Minimal stand-in for MainWindow that records what `update()` writes."""

    def __init__(self, grammar: str = '', content: str = '', transformer: str = '') -> None:
        self.grammar_text = grammar
        self.grammar_path: str | None = None
        self.content_text = content
        self.transformer_text = transformer
        self.parsed = ''
        self.parsed_error = ''
        self.transformed = ''
        self.transformed_error = ''
        self.messages: list[str] = []
        self.applied_transformer_text = ''
        self.outdated = ''
        self.error_position: app.ErrorPosition | None = None
        self.printed = ''
        self.times: list[tuple[str, float]] = []

    def prepare_run(self, automatic: bool) -> None:
        self.error_position = None
        if not automatic:
            self.applied_transformer_text = self.transformer_text
            self.outdated = ''

    def grammar(self) -> str:
        return self.grammar_text

    def grammar_file(self) -> str | None:
        return self.grammar_path

    def content(self) -> str:
        return self.content_text

    def applied_transformer(self) -> str:
        return self.applied_transformer_text

    def set_outdated(self, reason: str) -> None:
        self.outdated = reason

    def set_error_position(self, position: app.ErrorPosition) -> None:
        self.error_position = position

    def set_parsed(self, tree: lark.Tree[Any]) -> None:
        self.parsed = tree.pretty()

    def set_parsed_error(self, text: str) -> None:
        self.parsed_error = text

    def set_transformed(self, text: str) -> None:
        self.transformed = text

    def set_transformed_error(self, text: str) -> None:
        self.transformed_error = text

    def set_printed(self, text: str) -> None:
        self.printed = text

    def set_times(self, times: list[tuple[str, float]]) -> None:
        self.times = times

    def show_message(self, text: str) -> None:
        self.messages.append(text)


@pytest.fixture(scope='session')
def qapp() -> QtWidgets.QApplication:
    """Session-wide QApplication (offscreen)."""
    application = QtWidgets.QApplication.instance()
    if isinstance(application, QtWidgets.QApplication):
        return application
    if application is not None:
        raise RuntimeError('A non-GUI Qt application is already running.')
    return QtWidgets.QApplication([])


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """A fresh copy of the default settings installed as the module global `app.settings`.

    Mutate the returned dict to change options for a test; monkeypatch restores the module afterwards.
    """
    copy = dict(app.default_settings)
    monkeypatch.setattr(app, 'settings', copy, raising=False)
    return copy


@pytest.fixture
def make_window() -> Callable[..., StubWindow]:
    """Factory for `StubWindow(grammar, content, transformer)`."""
    return StubWindow


@pytest.fixture(scope='session')
def examples() -> dict[str, str]:
    """The JSON example files as text: keys `grammar`, `content`, `transformer`."""
    return {
        'grammar': (EXAMPLES_PATH / 'json_grammar.lark').read_text(encoding='utf-8'),
        'content': (EXAMPLES_PATH / 'json_test_content.json').read_text(encoding='utf-8'),
        'transformer': (EXAMPLES_PATH / 'json_transformer.py').read_text(encoding='utf-8'),
    }


@pytest.fixture
def isolated_app_globals(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, settings: dict[str, Any]
) -> Path:
    """Set the `__main__`-only globals so `MainWindow` can be created; settings.json goes to tmp_path."""
    root = Path(__file__).resolve().parent.parent
    monkeypatch.setattr(app, 'root_path', str(root), raising=False)
    monkeypatch.setattr(app, 'readme_text', (root / 'README.md').read_text(encoding='utf-8'), raising=False)
    monkeypatch.setattr(app, 'settings_file', str(tmp_path / 'settings.json'), raising=False)
    return tmp_path
