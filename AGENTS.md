# AGENTS.md

Instructions for coding agents working on this repository.

## Project

Lark tester: a small PySide6 (Qt 6) desktop editor for developing and testing [Lark](https://github.com/lark-parser/lark)
grammars and transformers. User documentation is in `README.md` (also shown as the in-app help window, so keep it
readable as plain Markdown).

## Layout

- `lark_tester.py` – the application: settings handling, text edits/displays, search, settings and main window, the
  parse/transform run (`update()`) and the `__main__` start-up code.
- `common.py` – generic helpers not specific to Lark (text file I/O, `CodeEditor` with line numbers, Python syntax
  highlighter).
- `resources/` – icons (`icon_<name>.png`, loaded via `load_icon(name)`) and their license info.
- `examples/` – a JSON grammar, transformer and test content, plus the README screenshot.
- `settings.json` – created at runtime next to the script, user-specific and git-ignored. Never commit it.

## Setup and running

- Python **3.11+**, Lark 1.x (`lark` on PyPI, not the old `lark-parser`), PySide6 >= 6.5; see `pyproject.toml`.
- Install: `pip install -e .` in the project folder. Run: `python lark_tester.py` (resources and `README.md` are
  loaded relative to the script, so the project is run from its folder, not as an installed package).
- There is no test suite. To verify changes:
  - type check: `mypy --python-version 3.11 --ignore-missing-imports common.py lark_tester.py` (should pass cleanly)
  - headless smoke test: set `QT_QPA_PLATFORM=offscreen`, import `lark_tester`, set the module globals `root_path`,
    `readme_text`, `settings_file` and `settings` (a copy of `default_settings`), create `MainWindow`, load the files
    from `examples/` into the first tabs and call `update(window)`. Don't close the window in such a test, `closeEvent`
    writes `settings.json`.

## Conventions

- Fully type-hinted code; keep new code annotated. Both modules use `from __future__ import annotations`.
  Use built-in generics and `X | None` (no `typing.List`/`Optional`). Use `# type: ignore[code]` with a short reason
  only for PySide6 stub gaps or deliberate shadowing (e.g. `MainWindow.update` signal).
- PySide6: use fully qualified enums (`QtCore.Qt.Key.Key_F5`, `QtWidgets.QMessageBox.StandardButton.Ok`). Qt-style
  camelCase is used for Qt overrides and the Qt-flavoured helpers in `common.py`; elsewhere use snake_case.
- Settings: every key must have a default in `default_settings`. Stored keys not in the defaults are dropped at
  start-up, missing ones fall back to the default. Invalid stored values are fixed in the `__main__` block.
- The settings are a module-level global `settings` that is only assigned in `__main__`; classes read it at runtime.
- The transformer text is `exec`-uted into the module globals and must define `MyTransformer`; `Transformer`,
  `Discard` and `v_args` are imported in `lark_tester.py` for that purpose and must stay even though they look unused.
- Keep the dependency set minimal (only `lark` and `PySide6`).
