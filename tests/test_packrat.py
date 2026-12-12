import unittest
from unittest.mock import patch

from englishscript import EnglishError, compile_source
from englishscript import _grammar


class PackratGrammarTests(unittest.TestCase):
    def run_source(self, source):
        output = []
        compile_source(source).run(out=output.append)
        return output

    def test_recursive_shared_prefix_grammar_memoizes_calls(self):
        source = '''A grammar for list matches:
  An expression is a number followed by "," followed by an expression or a number.
  A number is one or more digits.
Let the tree be the parse of "1,2,3,4,5,6" with list.
Say the tree's symbol.
'''
        output, program = [], compile_source(source)
        program.run(out=output.append)
        grammar = program.compiler.grammars[program.compiler.main]["list"]
        self.assertEqual(output, ["expression"])
        self.assertGreater(grammar.last_memo_hits, 0)
        self.assertLessEqual(grammar.last_steps, _grammar.MAX_PARSE_STEPS)

    def test_ambiguous_split_reports_first_rule_choice_and_character(self):
        source = '''A grammar for split words matches:
  A pair is one or more letters followed by one or more letters.
Let the tree be the parse of "ABC" with split words.
Say the tree's symbol.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source).run(out=lambda _: None)
        message = caught.exception.message
        self.assertIn('more than one parse', message)
        self.assertIn('inside rule "pair"', message)
        self.assertIn("consumes 'A' and 'AB'", message)
        self.assertIn('at character 1', message)

    def test_adversarial_common_prefixes_stop_at_work_budget(self):
        source = '''A grammar for crowded matches:
  A phrase is one or more letters followed by one or more letters followed by one or more letters or one or more letters followed by one or more letters followed by one or more letters.
Let the tree be the parse of "ABCDEFGHIJKL" with crowded.
Say the tree's symbol.
'''
        with patch.object(_grammar, "MAX_PARSE_STEPS", 120):
            with self.assertRaises(EnglishError) as caught:
                compile_source(source).run(out=lambda _: None)
        self.assertEqual(caught.exception.key, "pattern_use")
        self.assertIn("parsing work", caught.exception.message)

    def test_memo_table_has_an_explicit_fixed_limit(self):
        source = '''A grammar for sequence matches:
  An expression is one or more digits followed by "," followed by an expression or one or more digits.
Let the tree be the parse of "1,2,3,4,5" with sequence.
Say the tree's symbol.
'''
        with patch.object(_grammar, "MAX_MEMO_ENTRIES", 1):
            with self.assertRaises(EnglishError) as caught:
                compile_source(source).run(out=lambda _: None)
        self.assertEqual(caught.exception.key, "pattern_use")
        self.assertIn("memoized parsing space", caught.exception.message)

    def test_unproductive_left_recursion_is_rejected_before_execution(self):
        source = '''A grammar for invalid matches:
  An expression is an expression followed by "+".
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "pattern_use")
        self.assertIn("Left recursion", caught.exception.message)

    def test_unmatched_suffix_is_not_accepted_as_a_prefix_parse(self):
        source = '''A grammar for number matches:
  A value is one or more digits.
Let the tree be the parse of "42x" with number.
Say the tree's symbol.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source).run(out=lambda _: None)
        self.assertEqual(caught.exception.key, "pattern_use")
        self.assertIn("does not match", caught.exception.message)


if __name__ == "__main__":
    unittest.main()
