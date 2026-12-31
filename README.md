# Lark parser tester

A small Editor written in PySide6 (Qt 6) for rapid development and testing of [Lark parser](https://github.com/lark-parser/lark)
grammars and transformers. It can be found at https://github.com/Trilarion/lark-tester.

## Features

- Editors for Lark grammars, transformers and test content with syntax highlighting, line numbers,
  search and load/save.
- Parses the test content and transforms it using the grammar and transformer, showing the parse
  tree and the transformed output.
- Fast edit-and-rerun cycles for grammar, transformer and test content.

![Screenshot](/examples/json_screenshot.png)

For a description of how the project is structured and how it works, see the
[project overview](documentation/overview.md).

## User guide

### Getting started

Requires Python 3.11+, Lark 1.x (the `lark` package, not `lark-parser`) and PySide6 6.8+. Install with
`pip install -e .` in the project folder and start with `python -m lark_tester.app`. The Lark
version is shown in the window title. Parser, lexer and other Lark options are in the settings
window; see the [project overview](documentation/overview.md) for details, the project layout and
development notes.

### Typical usage

- Put simple test content in a test content tab and write a simple grammar (ignore the transformer
  at first).
- Fix grammar errors, inspect the parse tree and iterate on grammar and test content. Several tabs
  make it easy to switch between variants.
- For an advanced grammar, add a transformer and iterate on the transformed result.

The transformer must define a class `MyTransformer(Transformer)`; `Lark`, `Transformer`, `Discard`
and `v_args` are available without import. The transformer text is executed as Python code, so only
use transformers you trust.

A grammar can import from other grammar files with a relative import like `%import .tokens.NAME`. It is
resolved from the folder of the grammar file, so load the grammar from a file or save it first.

### Finding an error position

If Lark or Python tells where an error is, the line gets a red background in the grammar, transformer
or test content and the status bar shows a link like "Error in test content: line 2, column 1". Click
it or press F8 to go there. The mark disappears when you edit that text or start another run. Some
errors have no position, for example undefined rules, conflicts and errors in an imported grammar.

For an error in a method of the transformer, the message names the line and the lines it was called from.

The status bar shows the cursor's line and column in the active editor or output. Both start at 1.
Click the position or press Ctrl+G and enter `12:5` to jump to line 12, column 5. Enter just `12`
to go to the start of that line. Wrapped lines keep their original line and column numbers. The collapsible parse tree has no text cursor, so it shows "Tree view" instead.

### Printed output and run times

Text that the transformer prints with `print()` appears in the area *Printed output* below the
transformed result, not in the console. The area is only visible if something was printed. Text printed
before an error is shown too, very long output is cut.

The status bar shows how long it took to compile the grammar, to parse and to transform. If a stage
fails, only the completed ones are shown.

### Unsaved changes

A star after the number of a tab (`1*`) marks unsaved changes. To create a variant of a file, save it
under a new name with Ctrl+Shift+S; the tab then belongs to the new file.

### Keyboard shortcuts

- F1 : Shows help window
- F5 : Executes a parse and transform the content with Lark run
- F8 : Goes to the marked error
- Ctrl+F : Toggles search area, starts with the selected text
- Enter / Shift+Enter in the search area, F3 / Shift+F3 anywhere : Next/previous match, continues at
  the other end
- Ctrl+G goes to a line or `line:column` in the active text pane
- Ctrl+L : Loads from file in actual tab window
- Ctrl+N : Creates new/empty content in actual tab window
- Ctrl+S : Saves actual tab window content to file
- Ctrl+Shift+S : Saves actual tab window content under a new name (also in the menu next to the save button)
- Ctrl+(1,2,..) : Selects a specific tab in the grammar/transformer/content areas
- Tab / Shift+Tab : Indents/unindents the selected lines in the grammar and transformer areas

Within a editable text window undo (Ctrl+Z), redo (Ctrl+Y), cut (Ctrl+X), copy (Ctrl+C), paste (Ctrl+V),
select all (Ctrl+A) are available. In the grammar and transformer areas Enter keeps the indentation of
the current line.

### Settings

**Color scheme** in the settings selects a light or dark window, or the scheme the system uses at
start-up. A change takes effect after a restart.

Settings are stored in *settings.json* in the project root; delete it to return to the defaults.
Saved tabs are reloaded at the next start, and some edit settings only take effect after a restart.
If a file is missing at the start, its tab stays empty and the status bar names the file. It is tried
again at the next start unless you use New, Load or Save in that tab.

Enable **Collapsible parse tree** in the Lark settings and press F5 to browse rules and tokens.
Expand a rule to inspect its children. Ctrl+S in the tree saves the full indented text, even when
branches are collapsed. Clear the setting and press F5 to return to the searchable text view.

Select a node in the tree to highlight its text in the test content. Press Enter or double-click a
token to go there. The text of a rule is only exact if **Propagate positions** is enabled; otherwise it
is derived from the tokens in the tree and can miss, for example, brackets.

The text view colors rule names, token values and missing optional values (`None`) differently. Clear
**Highlight parse output** in the Lark settings and press F5 to show it in plain text.

**Transformed output** in the Lark settings selects the format of the transformer result. *Simple*
prints one line per item of a list or dictionary. *Python structure* indents nested results and shows
quotes and brackets, so that for example `'1'` and `1` can be told apart. A result that is a single
string is always shown as plain text.

Enable **Parse automatically after changes** in the Lark settings to run shortly after you stop
editing the grammar or test content, after switching their tabs or after changing Lark settings. If parsing fails, the previous
output stays and the status bar shows "Output outdated"; press F5 to see the full error. Changes of
the transformer are never executed automatically: press F5 to apply them. Until then, automatic runs
use the transformer of the last F5 run (or of the start-up run).

## Contribution

Contributions are welcome: create an [issue](https://github.com/Trilarion/lark-tester/issues) or a pull
request. Tests run with `pytest` after `pip install -e ".[test]"`.

## License

See [license](LICENSE) file.

Icons from [Lucide](https://lucide.dev) (ISC and MIT License), see
[Artwork and Licenses](documentation/artwork.md).