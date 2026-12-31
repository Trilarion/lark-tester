# AGENTS.md

Instructions for coding agents working on this repository.

## Project

Lark tester: a small PySide6 (Qt 6) desktop editor for developing and testing [Lark](https://github.com/lark-parser/lark)
grammars and transformers. User documentation is in `README.md` (also shown as the in-app help window, so keep it
readable as plain Markdown).

## Layout

- `source/lark_tester/app.py` – the application: settings handling, text edits/displays, search, settings and main window, the
  parse/transform run (`update()`) and the `__main__` start-up code.
- `source/lark_tester/common.py` – generic helpers not specific to Lark (text file I/O, `CodeEditor` with line numbers, Python syntax
  highlighter).
- `source/lark_tester/resources/` – icons (`icon_<name>.svg`, loaded and colored via `load_icon(name)`) and their license info,
  see `documentation/artwork.md`.
- `examples/` – a JSON grammar, transformer and test content, plus the README screenshot.
- `tests/` – pytest tests for helpers and application behavior.
- `settings.json` – created at runtime in the project root, user-specific and git-ignored. Never commit it.

## Setup and running

- Python **3.11+**, Lark 1.x (`lark` on PyPI, not the old `lark-parser`), PySide6 >= 6.8; see `pyproject.toml`.
- Install: `pip install -e .` in the project folder. Run: `python -m lark_tester.app` from the project folder.
  `README.md` and `settings.json` are in the project root; icons are loaded from `source/lark_tester/resources/`.
- In VS Code, use the **Lark Tester** launch configuration.
  Workspace settings also load `source/` from `.env` for direct Python-file execution.
- Tests: install with `pip install -e ".[test]"` and run `pytest` from the project root.
- Type check: `mypy --python-version 3.11 --ignore-missing-imports source/lark_tester/common.py source/lark_tester/app.py`
  (should pass cleanly).
- Headless GUI smoke test, if needed: set `QT_QPA_PLATFORM=offscreen`, import `lark_tester`, set the module globals
  `root_path`, `readme_text`, `settings_file` and `settings` (a copy of `default_settings`), create `MainWindow`, load
  the files from `examples/` into the first tabs and call `update(window)`. Don't close the window in such a test,
  `closeEvent` writes `settings.json`.

## Conventions

- Fully type-hinted code; keep new code annotated. `source/lark_tester/common.py` and `source/lark_tester/app.py` use
  `from __future__ import annotations`.
  Use built-in generics and `X | None` (no `typing.List`/`Optional`). Use `# type: ignore[code]` with a short reason
  only for PySide6 stub gaps or deliberate shadowing (e.g. `MainWindow.update` signal).
- PySide6: use fully qualified enums (`QtCore.Qt.Key.Key_F5`, `QtWidgets.QMessageBox.StandardButton.Ok`). Qt-style
  camelCase is used for Qt overrides and the Qt-flavoured helpers in `source/lark_tester/common.py`; elsewhere use snake_case.
- Settings: every key must have a default in `default_settings`. Stored keys not in the defaults are dropped at
  start-up, missing ones fall back to the default. Invalid stored values are fixed in the `__main__` block.
- The settings are a module-level global `settings` that is only assigned in `__main__`; classes read it at runtime.
- The transformer text is `exec`-uted in a fresh namespace dict on every run (not the module globals) and must define
  `MyTransformer`; `Transformer`, `Discard` and `v_args` are imported in `source/lark_tester/app.py` to be seeded into that
  namespace and must stay even though they look unused.
- Colors must be readable in both color schemes: use `common.is_dark()` and give highlighters `styles` and
  `dark_styles`. The color scheme is fixed at start-up by `apply_color_scheme()`.
- Stored settings are validated in `sanitize_settings()`; add a check there for every new key that needs one.
- Keep runtime dependencies minimal (only `lark` and `PySide6`); keep test tools in optional dependency groups.
