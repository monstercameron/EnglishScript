import unittest

from englishscript import _policy_syntax, compile_source
from englishscript.compiler import Expr


class DerivedOriginsTests(unittest.TestCase):
    def test_arithmetic_keeps_the_least_trusted_input_origin(self):
        source = '''EnglishScript 1.34.
Let confirmed be 8.
Confirm confirmed with the user.
Let words be "about seven".
Interpret words as a number using a model and let inferred be the result.
If inferred is not nothing:
  Let total be confirmed + inferred.
  If total was inferred:
    Say "inferred".
  If total was derived:
    Say "incorrectly only rule-derived".
'''
        output = []
        compile_source(source).run(
            output.append,
            model=lambda *_: "7",
            ask=lambda *_: "yes",
            testing=True,
        )
        self.assertEqual(output, ["inferred"])

    def test_derived_arithmetic_preserves_opinion_integrity(self):
        opinion = Expr("number", lambda _env: 2)
        opinion.integrity = "opinion"
        opinion.integrity_from = "a recognized estimate"
        verified = Expr("number", lambda _env: 3)
        result = Expr("number", lambda _env: 5)

        self.assertIs(_policy_syntax.propagate_integrity(result, opinion, verified), result)
        self.assertEqual(result.integrity, "opinion")
        self.assertEqual(result.integrity_from, "a recognized estimate")


if __name__ == "__main__":
    unittest.main()
