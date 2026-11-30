# taken from https://github.com/lark-parser/lark/blob/master/examples/json_parser.py
# Lark 1.x: with maybe_placeholders=True (the default), an empty optional [...] yields None,
# therefore array and object filter out None entries.

class MyTransformer(Transformer):
    @v_args(inline=True)
    def string(self, s):
        return s[1:-1].replace('\\"', '"')

    def array(self, items):
        return [item for item in items if item is not None]

    def object(self, items):
        return dict(item for item in items if item is not None)

    pair = tuple
    number = v_args(inline=True)(float)

    null = lambda self, _: None
    true = lambda self, _: True
    false = lambda self, _: False
