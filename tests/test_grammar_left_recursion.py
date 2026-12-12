import unittest
from unittest.mock import patch

from englishscript import EnglishError, compile_source


class DirectLeftRecursionTests(unittest.TestCase):
    def test_direct_left_recursive_sequence_builds_a_left_nested_tree(self):
        source = '''A grammar for sum matches:
  An expression is an expression followed by "+" followed by a number or a number.
  A number is one or more digits.
Let the tree be the parse of "1+2+3" with sum.
Say the tree's symbol.
Say the tree's text.
'''
        output = []
        program = compile_source(source)
        program.run(out=output.append)
        self.assertEqual(output[:2], ["expression", "1+2+3"])
        grammar = program.compiler.grammars[program.compiler.main]["sum"]
        self.assertGreater(grammar.last_memo_hits, 0)

    def test_direct_left_recursion_preserves_ambiguity(self):
        source = '''A grammar for ambiguous matches:
  A sequence is a sequence followed by one or more letters or one or more letters.
Let the tree be the parse of "abc" with ambiguous.
Say the tree's symbol.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source).run(out=lambda _: None)
        self.assertIn("more than one parse", caught.exception.message)

    def test_unproductive_direct_cycle_has_a_specific_diagnostic(self):
        source = '''A grammar for invalid matches:
  An expression is an expression followed by "+".
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("direct left-recursive cycle", caught.exception.message)
        self.assertIn("no base production", caught.exception.message)

    def test_indirect_left_recursion_stays_rejected(self):
        source = '''A grammar for invalid matches:
  An expression is a term followed by "+".
  A term is an expression followed by a number.
  A number is one or more digits.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("Left recursion", caught.exception.message)

    def test_seed_growth_respects_result_limit(self):
        source = '''A grammar for sequence matches:
  An expression is an expression followed by "+" followed by a number or a number.
  A number is one or more digits.
Let the tree be the parse of "1+2+3" with sequence.
Say the tree's symbol.
'''
        with patch("englishscript._grammar.MAX_PARSE_RESULTS", 1):
            with self.assertRaises(EnglishError) as caught:
                compile_source(source).run(out=lambda _: None)
        self.assertIn("too many possible parses", caught.exception.message)


if __name__ == "__main__":
    unittest.main()
