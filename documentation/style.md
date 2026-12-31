# Code and Documentation Style

This guide collects the code, documentation and development conventions used in this repository.
See [AGENTS.md](../AGENTS.md) for conventions specific to the application's design.

## Documentation

- Use descriptive headings to organize documents and keep paragraphs concise.
- Wrap prose at 100 characters where practical. Keep code, URLs and other unbreakable tokens intact.
- Do not use Markdown tables or fixed-width diagrams. Present information in prose or lists instead.
- Mermaid diagrams are allowed when nearby prose explains the relationships or flow they show.
- Use fenced code blocks with a language identifier for commands and code.
- Use relative links for files and directories within the repository.

## Visual design

- Record the source and license of every piece of artwork in [Artwork and Licenses](artwork.md).

## Python

### General conventions

- Support Python 3.11+ and use type hints everywhere, with built-in generics and `X | None`.
- Use `PascalCase` for classes and `snake_case` for functions, variables and module-level constants.
  Qt overrides and the Qt-flavored helpers in `common.py` use Qt's `camelCase`. Prefix private or
  internal names with `_`.
- Use UTF-8 source files. Do not add shebangs or encoding declarations.
- Do not write to the console with `print()`; show messages in the window.
- Keep modules importable without side effects, and avoid import cycles between modules.
- Keep helpers that are not specific to Lark in `common.py`.

### Imports and dependencies

- Organize imports in standard-library, third-party and local groups.
- Start modules with `from __future__ import annotations`.
- For PySide6, import the modules `QtCore`, `QtGui` and `QtWidgets` from the package and qualify their
  members (for example, `QtWidgets.QWidget` and `QtCore.Signal`).
- Prefer absolute imports for clarity.
- Keep runtime dependencies minimal (only `lark` and `PySide6`) and test tools in the optional `test`
  group. Dependencies are declared in `pyproject.toml`.

### Strings, docstrings and comments

- Use single quotes for strings and f-strings. Use triple double quotes (`"""`) for docstrings.
- In `source`, put the opening and closing docstring delimiters on their own lines.
- Start every module in `source` with a docstring describing its purpose. Do not include author or
  maintainer information.
- Give classes, functions and methods a docstring describing their purpose and notable assumptions or
  side effects. Describe parameters and return values with `:param name:` and `:return:` where they
  are not obvious.
- Explain non-obvious logic and decisions in comments with enough detail to clarify them; avoid
  comments that merely restate code or narrate routine steps.
- Start inline comments with a lowercase letter unless the first word is a proper noun or acronym.
  Use American English spelling and wording in comments, docstrings and identifiers.
- Do not use repeated-symbol separator lines or enumerated step comments. Add `# TODO` comments for
  known limitations or future improvements.

## Project organization and quality

- Keep example grammars, transformers and test content in `examples/`.
- Keep tests in `tests/`, in files named `test_*.py` with functions named `test_*`; shared fixtures
  live in `tests/conftest.py`.
- pytest is configured in `[tool.pytest.ini_options]` in `pyproject.toml` (with `source` on the import
  path). Run the tests from the project root with `pytest`.
- Check the types in `source` with mypy; the command is in [AGENTS.md](../AGENTS.md).

## Example file structure

```python
"""
Brief description of module purpose and key functionality.
"""

from __future__ import annotations

from PySide6 import QtWidgets

from lark_tester import common


class MyWidget(QtWidgets.QWidget):
    """
    Describe the class purpose and key assumptions.
    """

    def __init__(self, name: str) -> None:
        """
        Initializes the widget.
        """
        super().__init__()
        self.name = name

    def load(self, file: str) -> bool:
        """
        Describe what this method does.
        :param file: The file to load.
        :return: True if the file was loaded.
        """
        return bool(common.read_text(file))
```
