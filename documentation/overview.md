# Project Overview

Lark tester is a small desktop editor, written with PySide6 (Qt 6), for developing and testing
[Lark](https://github.com/lark-parser/lark) grammars and transformers. You edit a grammar, some
test content and optionally a transformer side by side, press F5 and immediately see the parse
tree and the transformed result. For installation, usage and keyboard shortcuts see the
[README](../README.md).

## How it works

A single run (the `update()` function in [app.py](../source/lark_tester/app.py)) has two stages:

1. **Parse.** The active grammar tab is compiled with `Lark(...)` using the options from the
   settings (parser, lexer, ambiguity, starting rule, `maybe_placeholders`,
   `propagate_positions`). Relative imports are resolved from the folder of the grammar file. The
   active test content tab is parsed and the tree is shown with `Tree.pretty()` by default. The optional collapsible view displays the same result in a
   `QTreeView` with rule names, token types and values, and `None` placeholders. Its items contain the
   range of the node in the test content, which is marked when a node is selected. Parse errors
   appear in red in the text view and skip the transform stage. Creating the parser and parsing are
   separate steps, so an error belongs either to the grammar or to the test content.
2. **Transform.** The active transformer text is executed with `exec` in a fresh namespace that is
   seeded with `Lark`, `Transformer`, `Discard` and `v_args`. It must define a class
   `MyTransformer`, which is applied to the parse tree. Lists, tuples and dicts are shown one
   entry per line, anything else via `str()`. Errors are shown in the transformed output, with the
   lines of the transformer taken from the traceback. Standard output and standard error are
   redirected during this stage and shown in an area of their own.

The run times of the completed stages are shown in the status bar.

`lark_error_position()` and `transformer_error()` determine the position of an error (if known). The
main window marks it in the editor and links to it in the status bar.

Because the transformer text is executed as Python code, only run transformers you trust.

## Source layout

- [source/lark_tester/app.py](../source/lark_tester/app.py) contains the application:
  - the settings (`default_settings`, `sanitize_settings()`),
  - the text widgets (`TextEdit` for editable tabs, `TextDisplay` for the read-only outputs,
    `TabWidget`),
  - `LarkHighlighter` for grammar syntax highlighting and `ParseHighlighter` for the parse output,
    which takes its styles from the parse tree,
  - `SearchWidget` (Ctrl+F),
  - `SettingsWindow` and `MainWindow`,
  - `update()` and the `__main__` start-up code.
- [source/lark_tester/common.py](../source/lark_tester/common.py) holds helpers that are not
  specific to Lark: text file reading and writing, `CodeEditor` with line numbers and
  `PythonHighlighter`.
- [source/lark_tester/resources/](../source/lark_tester/resources/) contains the icons,
  see [Artwork and Licenses](artwork.md).
- [examples/](../examples/) has a JSON grammar, transformer and test content, which are also used
  for the README screenshot.
- [tests/](../tests/) contains the pytest tests for helpers, widgets, the main window and the
  parse/transform run.
- [documentation/](.) contains this overview and the [style guide](style.md).

## Lark options

The settings window (Lark group) offers:

- the parser (LALR(1) or Earley),
- the lexer (auto, basic, contextual, dynamic, dynamic complete), which must fit the parser:
  contextual only works with LALR(1), dynamic only with Earley,
- the ambiguity handling (Earley only),
- the starting rule,
- `maybe_placeholders` (Lark 1.x default: on, an unmatched optional `[...]` yields `None`),
- `propagate_positions`,
- the display of the parse tree: collapsible view, highlighting of the text view.

## Main window

The window is split into columns. The editable areas are the grammar, transformer and test content
tabs (four tabs each, selectable with Ctrl+1 to Ctrl+4). Next to them are the read-only parsed and
transformed outputs (with the printed output of the transformer below, if any), plus a message line. Each editable tab can be loaded from and saved to a
file. A star marks tabs with unsaved changes, which are handled according to the save preference in
the settings when closing.

## Settings

Settings are kept in the module-level dictionary `settings` and persisted as `settings.json` in
the project root on close. This file is user-specific and git-ignored. Every key needs an entry in
`default_settings`. At start-up unknown keys are dropped, missing ones fall back to the default
and invalid values are repaired by `sanitize_settings()`. Besides the options, the file stores
window and splitter sizes, the last used directory and the files loaded in each tab, which are
reopened at the next start. The path of a file that is not available then is kept until its tab gets
another content.

## Development

- Python 3.11 or newer, with Lark 1.x and PySide6 6.8 or newer; runtime dependencies are kept
  minimal and test tools live in the optional `test` group in
  [pyproject.toml](../pyproject.toml).
- Install with `pip install -e ".[test]"`, run the tests with `pytest` and start the application
  with `python -m lark_tester.app`.
- The code is fully type-hinted and checked with mypy; see the [style guide](style.md) and
  [AGENTS.md](../AGENTS.md) for conventions.
