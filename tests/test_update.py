from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from lark import Token, Tree

from conftest import StubWindow
from lark_tester import app

Factory = Callable[..., StubWindow]

AMBIGUOUS_GRAMMAR = 'start: a | b\na: "x"\nb: "x"'


def test_json_example_parses_and_transforms(settings: dict[str, Any], make_window: Factory, examples: dict[str, str]) -> None:
    window = make_window(examples['grammar'], examples['content'], examples['transformer'])

    app.update(window)

    assert window.parsed
    assert window.transformed == "key: ['item0', 'item1', 3.14]"
    assert not window.parsed_error
    assert not window.transformed_error
    assert not window.messages


def test_explicit_ambiguity_with_earley(settings: dict[str, Any], make_window: Factory) -> None:
    settings['options.lark.parser'] = app.lark_parsers.index('earley')
    settings['options.lark.ambiguity'] = app.lark_ambiguities.index('explicit')
    window = make_window(AMBIGUOUS_GRAMMAR, 'x', 'class MyTransformer(Transformer):\n    pass\n')

    app.update(window)

    assert '_ambig' in window.parsed

    settings['options.lark.ambiguity'] = app.lark_ambiguities.index('resolve')
    window = make_window(AMBIGUOUS_GRAMMAR, 'x', 'class MyTransformer(Transformer):\n    pass\n')

    app.update(window)

    assert '_ambig' not in window.parsed


@pytest.mark.parametrize('lexer', ['auto', 'basic', 'contextual'])
def test_lalr_with_compatible_lexers(settings: dict[str, Any], make_window: Factory, lexer: str) -> None:
    settings['options.lark.parser'] = app.lark_parsers.index('lalr')
    settings['options.lark.lexer'] = app.lark_lexers.index(lexer)
    window = make_window('start: "a" "b"', 'ab', 'class MyTransformer(Transformer):\n    pass\n')

    app.update(window)

    assert not window.parsed_error, window.parsed_error
    assert window.parsed


@pytest.mark.parametrize('lexer', ['auto', 'basic', 'dynamic', 'dynamic_complete'])
def test_earley_with_compatible_lexers(settings: dict[str, Any], make_window: Factory, lexer: str) -> None:
    settings['options.lark.parser'] = app.lark_parsers.index('earley')
    settings['options.lark.lexer'] = app.lark_lexers.index(lexer)
    window = make_window('start: "a" "b"', 'ab', 'class MyTransformer(Transformer):\n    pass\n')

    app.update(window)

    assert not window.parsed_error, window.parsed_error
    assert window.parsed


def test_contextual_lexer_with_earley_is_a_parse_error(settings: dict[str, Any], make_window: Factory) -> None:
    settings['options.lark.parser'] = app.lark_parsers.index('earley')
    settings['options.lark.lexer'] = app.lark_lexers.index('contextual')
    window = make_window('start: "a"', 'a', '')

    app.update(window)

    assert window.parsed_error
    assert window.messages == ['Exception during parse']


def test_starting_rule_is_honored(settings: dict[str, Any], make_window: Factory) -> None:
    grammar = 'start: "a"\nother: "b"'
    transformer = 'class MyTransformer(Transformer):\n    pass\n'

    window = make_window(grammar, 'b', transformer)
    app.update(window)
    assert window.parsed_error

    settings['options.lark.starting_rule'] = 'other'
    window = make_window(grammar, 'b', transformer)
    app.update(window)
    assert not window.parsed_error
    assert window.parsed.startswith('other')


def test_maybe_placeholders_option(settings: dict[str, Any], make_window: Factory) -> None:
    grammar = 'start: "a" [B]\nB: "b"'
    transformer = 'class MyTransformer(Transformer):\n    def start(self, items):\n        return items\n'

    settings['options.lark.maybe_placeholders'] = True
    window = make_window(grammar, 'a', transformer)
    app.update(window)
    assert window.transformed == 'None'

    settings['options.lark.maybe_placeholders'] = False
    window = make_window(grammar, 'a', transformer)
    app.update(window)
    assert window.transformed == ''
    assert not window.transformed_error


def test_propagate_positions_option(settings: dict[str, Any], make_window: Factory) -> None:
    transformer = 'class MyTransformer(Transformer):\n    def start(self, items):\n        return getattr(self, "x", None)\n'
    # the transformer cannot see meta without v_args(tree=True), so use it
    transformer = (
        'class MyTransformer(Transformer):\n'
        '    @v_args(tree=True)\n'
        '    def start(self, tree):\n'
        '        return tree.meta.empty\n'
    )
    settings['options.lark.propagate_positions'] = False
    window = make_window('start: "a"', 'a', transformer)
    app.update(window)
    assert window.transformed == 'True'

    settings['options.lark.propagate_positions'] = True
    window = make_window('start: "a"', 'a', transformer)
    app.update(window)
    assert window.transformed == 'False'


@pytest.mark.parametrize(
    ('returned', 'expected'),
    [
        ('[1, 2, 3]', '1\n2\n3'),
        ('(1, 2)', '1\n2'),
        ('{"a": 1, "b": 2}', 'a: 1\nb: 2'),
        ('42', '42'),
        ('None', 'None'),
    ],
)
def test_transform_result_formatting(settings: dict[str, Any], make_window: Factory, returned: str, expected: str) -> None:
    transformer = f'class MyTransformer(Transformer):\n    def start(self, items):\n        return {returned}\n'
    window = make_window('start: "a"', 'a', transformer)

    app.update(window)

    assert window.transformed == expected


@pytest.mark.parametrize(
    ('transformer', 'error_prefix'),
    [
        ('def (', 'SyntaxError:'),
        ('x = 1', 'NameError:'),  # MyTransformer is never defined
        ('class MyTransformer(Transformer):\n    def start(self, items):\n        raise ValueError("boom")\n', 'VisitError:'),
    ],
)
def test_transform_errors_keep_parse_output(
    settings: dict[str, Any], make_window: Factory, transformer: str, error_prefix: str
) -> None:
    # make sure a MyTransformer left over from an earlier exec cannot hide a missing definition
    app.__dict__.pop('MyTransformer', None)
    window = make_window('start: "a"', 'a', transformer)

    app.update(window)

    assert window.parsed.startswith('start')
    assert not window.parsed_error
    assert window.transformed_error.startswith(error_prefix)
    assert window.messages == ['Exception during transform']


@pytest.mark.parametrize(
    ('grammar', 'content', 'error_name'),
    [
        ('start: "a"', 'b', 'UnexpectedCharacters'),
        ('start: "a" "b"', 'a', 'UnexpectedEOF'),
        ('start: "a"', 'aa', 'UnexpectedCharacters'),
        ('start: undefined_rule', 'a', 'GrammarError'),
        ('start "a"', 'a', 'GrammarError'),
    ],
)
def test_parse_errors_name_the_exception(
    settings: dict[str, Any], make_window: Factory, grammar: str, content: str, error_name: str
) -> None:
    window = make_window(grammar, content, '')

    app.update(window)

    assert window.parsed_error.startswith(error_name + ':')
    assert window.parsed == ''
    assert window.transformed == ''
    assert window.messages == ['Exception during parse']


def test_transformer_namespace_is_isolated(settings: dict[str, Any], make_window: Factory) -> None:
    good = 'class MyTransformer(Transformer):\n    pass\n'
    app.update(make_window('start: "a"', 'a', good))

    # a later run without MyTransformer must not reuse the earlier class
    window = make_window('start: "a"', 'a', 'settings = None\n')
    app.update(window)

    assert window.transformed_error.startswith('NameError:')
    assert not hasattr(app, 'MyTransformer')
    assert app.settings is settings  # transformer code cannot clobber application globals


PASSING_TRANSFORMER = 'class MyTransformer(Transformer):\n    start = lambda self, _: "done"\n'


def test_failed_automatic_parse_keeps_output_until_success(settings: dict[str, Any], make_window: Factory) -> None:
    window = make_window('start: "a"', 'a', PASSING_TRANSFORMER)
    app.update(window)
    parsed = window.parsed

    window.content_text = 'b'
    app.update(window, automatic=True)

    assert window.outdated == 'UnexpectedCharacters'
    assert (window.parsed, window.transformed) == (parsed, 'done')
    assert not window.parsed_error
    assert not window.messages

    window.content_text = 'a'
    app.update(window, automatic=True)

    assert not window.outdated


def test_requested_run_shows_the_error_of_a_failed_automatic_run(settings: dict[str, Any], make_window: Factory) -> None:
    window = make_window('start: "a"', 'b', PASSING_TRANSFORMER)
    app.update(window, automatic=True)
    assert window.outdated

    app.update(window)

    assert not window.outdated
    assert window.parsed_error.startswith('UnexpectedCharacters')


def test_automatic_run_shows_transform_error(settings: dict[str, Any], make_window: Factory) -> None:
    window = make_window('start: "a"', 'a', '')

    app.update(window, automatic=True)

    assert window.parsed
    assert window.transformed_error.startswith('NameError')
    assert not window.outdated


@pytest.mark.parametrize(
    ('result', 'expected'),
    [
        (['1', 1, None], "['1', 1, None]"),
        ([], '[]'),
        ((1,), '(1,)'),
        ({'z': ['x' * 40], 'a': ['y' * 40]}, "{'z': ['" + 'x' * 40 + "'],\n 'a': ['" + 'y' * 40 + "']}"),
        ('line 1\nline 2', 'line 1\nline 2'),
        (Token('WORD', 'hi'), 'hi'),
        ([Token('WORD', 'hi')], "[Token('WORD', 'hi')]"),
        (Tree('start', [Tree('pair', [Token('WORD', 'hi')])]), 'start\n  pair\thi\n'),
        (42, '42'),
    ],
)
def test_python_structure_format(result: object, expected: str) -> None:
    assert app.format_transformed(result, structured=True) == expected


def test_transformed_format_option(settings: dict[str, Any], make_window: Factory) -> None:
    window = make_window('start: "a"', 'a', 'class MyTransformer(Transformer):\n    start = lambda self, _: ["1", 1]\n')

    app.update(window)
    assert window.transformed == '1\n1'

    settings['options.lark.transformed_format'] = 1
    app.update(window)
    assert window.transformed == "['1', 1]"


@pytest.mark.parametrize('transformed_format', [0, 1])
def test_failing_repr_is_a_transform_error(
    settings: dict[str, Any], make_window: Factory, transformed_format: int
) -> None:
    settings['options.lark.transformed_format'] = transformed_format
    transformer = (
        'class Broken:\n    def __repr__(self):\n        raise ValueError("boom")\n'
        'class MyTransformer(Transformer):\n    start = lambda self, _: Broken()\n'
    )
    window = make_window('start: "a"', 'a', transformer)

    app.update(window)

    assert window.transformed_error == 'ValueError: boom\n\nValueError in line 3 (__repr__)'


def test_exit_in_transformer_is_a_transform_error(settings: dict[str, Any], make_window: Factory) -> None:
    window = make_window('start: "a"', 'a', 'import sys\nsys.exit(3)')

    app.update(window)

    assert window.parsed
    assert window.transformed_error == 'SystemExit: 3\n\nSystemExit in line 2'


def test_relative_import_is_resolved_from_the_grammar_file(
    settings: dict[str, Any], make_window: Factory, tmp_path: Path
) -> None:
    (tmp_path / 'tokens.lark').write_text('FOO: "foo"', encoding='utf-8')
    window = make_window('start: FOO\n%import .tokens.FOO', 'foo')

    app.update(window)
    assert window.parsed_error.startswith('FileNotFoundError')  # not saved yet

    window.parsed_error = ''
    window.grammar_path = str(tmp_path / 'main.lark')
    app.update(window)
    assert not window.parsed_error
    assert 'foo' in window.parsed


AB_GRAMMAR = 'start: "a" "bb"\n%ignore /[ \\n]/'


@pytest.mark.parametrize('parser', app.lark_parsers)
@pytest.mark.parametrize(('content', 'line', 'column'), [
    ('a\n  c', 2, 3),
    ('a\n  a', 2, 3),
    ('a\n\n', 3, 1),  # unexpected end: the end of the content, not the last token
    ('a', 1, 2),
    ('', 1, 1),
])
def test_content_error_position(
    settings: dict[str, Any], make_window: Factory, parser: str, content: str, line: int, column: int
) -> None:
    settings['options.lark.parser'] = app.lark_parsers.index(parser)
    window = make_window(AB_GRAMMAR, content)

    app.update(window)

    assert window.parsed_error
    assert window.error_position == app.ErrorPosition('content', line, column)


@pytest.mark.parametrize(('grammar', 'expected'), [
    ('start: "a"\n  $', app.ErrorPosition('grammar', 2, 3)),  # only the cause of the GrammarError has a position
    ('start: "a"\nfoo bar', app.ErrorPosition('grammar', 2, 5, 3)),
    ('start: ("a"', app.ErrorPosition('grammar', 1, 12, 0)),
    ('start: foo', None),
    ('start: "a"\nstart: "b"', None),
    ('start: /(/', None),
    ('', None),
])
def test_grammar_error_position(
    settings: dict[str, Any], make_window: Factory, grammar: str, expected: app.ErrorPosition | None
) -> None:
    window = make_window(grammar, 'a')

    app.update(window)

    assert window.parsed_error
    assert window.error_position == expected


@pytest.mark.parametrize('imported', ['FOO: "foo"\nx y', 'FOO: "foo"\n  $'])
def test_error_in_imported_grammar_has_no_position(
    settings: dict[str, Any], make_window: Factory, tmp_path: Path, imported: str
) -> None:
    (tmp_path / 'tokens.lark').write_text(imported, encoding='utf-8')
    window = make_window('start: FOO\n%import .tokens.FOO', 'foo')
    window.grammar_path = str(tmp_path / 'main.lark')

    app.update(window)

    assert window.parsed_error
    assert window.error_position is None


@pytest.mark.parametrize(('body', 'message', 'expected'), [
    ('    def start(self, c):\n        return self.h(c)\n    def h(self, c):\n        return c[5]',
     'VisitError: Error trying to process rule "start":\n\nlist index out of range\n\n'
     'IndexError in line 5 (h), called from line 3 (start)', app.ErrorPosition('transformer', 5)),
    ('    x = y', "NameError: name 'y' is not defined\n\nNameError in line 2 (MyTransformer), called from line 1",
     app.ErrorPosition('transformer', 2)),
    ('    def start(self)\n        pass', "SyntaxError: expected ':' (<transformer>, line 2)",
     app.ErrorPosition('transformer', 2, 20)),
    ('    def start(self):\n        pass', None, None),  # wrong signature, raised by Lark's call
])
def test_transformer_error_position(
    settings: dict[str, Any], make_window: Factory, body: str, message: str | None, expected: app.ErrorPosition | None
) -> None:
    window = make_window('start: "a"', 'a', 'class MyTransformer(Transformer):\n' + body)

    app.update(window)

    assert window.transformed_error
    assert message is None or window.transformed_error == message
    assert window.error_position == expected


def test_endless_recursion_message_is_short(settings: dict[str, Any], make_window: Factory) -> None:
    transformer = 'class MyTransformer(Transformer):\n    def start(self, c):\n        return self.start(c)'
    window = make_window('start: "a"', 'a', transformer)

    app.update(window)

    assert window.transformed_error.count('called from') == 3
    assert window.transformed_error.endswith(', called from ...')


@pytest.mark.parametrize(('grammar', 'content', 'transformer', 'stages'), [
    ('start: "a"', 'a', PASSING_TRANSFORMER, ['compile', 'parse', 'transform']),
    ('start: "a"', 'a', 'x = y', ['compile', 'parse']),
    ('start: "a"', 'b', PASSING_TRANSFORMER, ['compile']),
    ('start: foo', 'a', PASSING_TRANSFORMER, []),
])
def test_times_of_completed_stages(
    settings: dict[str, Any], make_window: Factory, grammar: str, content: str, transformer: str, stages: list[str]
) -> None:
    window = make_window(grammar, content, transformer)
    window.times = [('old', 1.0)]

    app.update(window)

    assert [name for name, _ in window.times] == stages
    assert all(seconds > 0 for _, seconds in window.times)


@pytest.mark.parametrize(('seconds', 'expected'), [
    (0.00004, '0.0 ms'), (0.0025, '2.5 ms'), (0.0171, '17 ms'), (0.5, '500 ms'), (1.25, '1.2 s'), (61, '61.0 s'),
])
def test_format_duration(seconds: float, expected: str) -> None:
    assert app.format_duration(seconds) == expected


PRINTING_TRANSFORMER = '''import sys
print('loaded')
class MyTransformer(Transformer):
    def start(self, items):
        print('start')
        print('problem', file=sys.stderr)
        return {}
'''


def test_printed_output_is_captured(
    settings: dict[str, Any], make_window: Factory, capsys: pytest.CaptureFixture[str]
) -> None:
    window = make_window('start: "a"', 'a', PRINTING_TRANSFORMER.format('"done"'))
    app.update(window)
    assert window.transformed == 'done'
    assert window.printed == 'loaded\nstart\nproblem\n'

    # the output before an error is kept
    window.transformer_text = PRINTING_TRANSFORMER.format('1/0')
    app.update(window)
    assert window.transformed_error
    assert window.printed == 'loaded\nstart\nproblem\n'
    assert capsys.readouterr() == ('', '')

    print('visible again')
    assert capsys.readouterr().out == 'visible again\n'


def test_failed_parse_clears_printed_output_only_if_requested(settings: dict[str, Any], make_window: Factory) -> None:
    window = make_window('start: "a"', 'a', PRINTING_TRANSFORMER.format('"done"'))
    app.update(window)
    printed, times = window.printed, window.times

    window.content_text = 'b'
    app.update(window, automatic=True)
    assert (window.printed, window.times) == (printed, times)

    app.update(window)
    assert window.printed == ''
    assert len(window.times) == 1


def test_long_printed_output_is_cut(settings: dict[str, Any], make_window: Factory) -> None:
    window = make_window('start: "a"', 'a', f'print("x" * 200_000)\n{PASSING_TRANSFORMER}')

    app.update(window)

    text, _, note = window.printed.partition('\n')
    assert text == 'x' * app.maximal_printed_length
    assert note == '... (cut, 200001 characters in total)'


def node_texts(tree: Tree[Any], text: str) -> list[tuple[str, str | None]]:
    """Name and source text of all rows of the collapsible tree."""
    result: list[tuple[str, str | None]] = []

    def visit(item: Any) -> None:
        source = item.data(app.source_role)
        result.append((item.text(), text[source[0]:source[1]] if source else None))
        for row in range(item.rowCount()):
            visit(item.child(row))

    visit(app._tree_item(tree))
    return result


@pytest.mark.parametrize('parser', app.lark_parsers)
@pytest.mark.parametrize('exact', [True, False])
def test_source_of_tree_nodes(parser: str, exact: bool) -> None:
    grammar = r'''
start: item+ empty
item: "[" [NAME] pair* "]"
pair: NAME "=" NAME
empty:
NAME: /[^\s=\[\]]+/
%ignore /\s+/'''
    text = '[]\n[ \U0001f600 b=c ]'
    parsed = app.Lark(grammar, parser=parser, propagate_positions=exact).parse(text)  # type: ignore[arg-type]

    assert node_texts(parsed, text) == [
        ('start', text if exact else '\U0001f600 b=c'),
        ('item', '[]' if exact else None),
        ('None', None),
        ('item', '[ \U0001f600 b=c ]' if exact else '\U0001f600 b=c'),
        ("NAME: '\U0001f600'", '\U0001f600'),
        ('pair', 'b=c'),
        ("NAME: 'b'", 'b'),
        ("NAME: 'c'", 'c'),
        ('empty', None),
    ]


def test_source_of_ambiguous_node() -> None:
    parser = app.Lark('start: a | b\na: "x" C\nb: "x" C\nC: "y"', ambiguity='explicit', propagate_positions=True)

    texts = node_texts(parser.parse('xy'), 'xy')

    assert texts[0] == ('_ambig', 'xy')
    assert texts.count(("C: 'y'", 'y')) == 2
