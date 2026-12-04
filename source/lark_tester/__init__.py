"""Public application API for Lark Tester."""

from importlib import import_module
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from . import app as app
    from . import common as common
    from .app import (
        LarkHighlighter,
        MainWindow,
        SearchWidget,
        SettingsWindow,
        TabWidget,
        TextDisplay,
        TextEdit,
        default_settings,
        load_icon,
        update,
    )

__all__ = [
    'LarkHighlighter',
    'MainWindow',
    'SearchWidget',
    'SettingsWindow',
    'TabWidget',
    'TextDisplay',
    'TextEdit',
    'app',
    'common',
    'default_settings',
    'load_icon',
    'update',
]

_APP_EXPORTS = frozenset(__all__) - {'app', 'common'}


def __getattr__(name: str) -> Any:
    if name in {'app', 'common'}:
        return import_module(f'.{name}', __name__)
    if name in _APP_EXPORTS:
        return getattr(import_module('.app', __name__), name)
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')
