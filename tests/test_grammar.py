import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from englishscript import EnglishError, compile_source, prove_source
from englishscript import _grammar
from englishscript.runtime import RecordValue


class GrammarTests(unittest.TestCase):
    def run_source(self, source):
        output = []
        program = compile_source(source)
        program.run(out=output.append)
        return output, program

    def test_ordinary_workout_named_the_parse_of_still_resolves(self):
        source = '''To work out the parse (text) of a word (text):
  The answer is word.
Let parsed be the parse of "hello".
Say parsed.
'''
        output, _ = self.run_source(source)
        self.assertEqual(output, ["hello"])

    def test_grammar_parse_value_fits_its_generated_record_type(self):
        source = '''A grammar for arithmetic matches:
  An expression is a number followed by "+" followed by a number.
  A number is one or more digits.
A calculation has a tree (arithmetic parse tree).
There is a calculation called Sample whose tree is the parse of "12+3" with arithmetic.
Say Sample's tree's symbol.
'''
        output, _ = self.run_source(source)
        self.assertEqual(output, ["expression"])

    def test_public_grammar_builds_a_typed_record_tree(self):
        source = '''A grammar for arithmetic matches:
  An expression is a number followed by "+" followed by a number.
  A number is one or more digits.
Let the tree be the parse of "12+3" with arithmetic.
Say the tree's symbol.
Say the tree's alternative.
Say the tree's text.
For each part in the tree's parts:
  Say the part's symbol.
'''
        output = []
        program = compile_source(source)
        world = program.run(out=output.append)
        self.assertEqual(output, ["expression", "1", "12+3", "number", "literal", "number"])
        grammar = program.compiler.grammars[program.compiler.main]["arithmetic"]
        tree = world.globals.vars["tree"]
        self.assertIsInstance(tree, RecordValue)
        self.assertEqual(tree.kind, grammar.value_kind)
        self.assertEqual(tree.field("symbol"), "expression")

    def test_right_recursive_grammar_parses_compositionally(self):
        source = '''A grammar for sequence matches:
  An expression is a number followed by "," followed by an expression or a number.
  A number is one or more digits.
Let the tree be the parse of "1,2,3" with sequence.
Say the tree's symbol.
For each part in the tree's parts:
  Say the part's symbol.
'''
        output, _ = self.run_source(source)
        self.assertEqual(output, ["expression", "number", "literal", "expression"])

    def test_primitive_runs_leave_suffixes_available(self):
        source = '''A grammar for trailing zero matches:
  A token is one or more digits followed by "0".
Let the tree be the parse of "10" with trailing zero.
For each part in the tree's parts:
  Say the part's text.
'''
        output, _ = self.run_source(source)
        self.assertEqual(output, ["1", "0"])

    def test_primitive_run_splits_can_be_ambiguous(self):
        source = '''A grammar for split letters matches:
  A pair is one or more letters followed by one or more letters.
Let the tree be the parse of "ABC" with split letters.
Say the tree's symbol.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source).run(out=lambda _: None)
        self.assertEqual(caught.exception.key, "pattern_use")
        self.assertIn("more than one parse", caught.exception.message)

    def test_repeated_rule_calls_are_memoized(self):
        source = '''A grammar for pairs matches:
  A pair is a number followed by "," followed by a number or a number followed by ";" followed by a number.
  A number is one or more digits.
Let the tree be the parse of "1;2" with pairs.
Say the tree's symbol.
'''
        output, program = self.run_source(source)
        self.assertEqual(output, ["pair"])
        self.assertGreater(program.compiler.grammars[program.compiler.main]["pairs"].last_memo_hits, 0)

    def test_left_recursion_is_rejected_at_definition(self):
        source = '''A grammar for invalid matches:
  An expression is an expression followed by "+" followed by a number.
  A number is one or more digits.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "pattern_use")
        self.assertIn("Left recursion", caught.exception.message)

    def test_indirect_left_recursion_is_rejected_at_definition(self):
        source = '''A grammar for invalid matches:
  An expression is a term followed by "+".
  A term is an expression followed by a number.
  A number is one or more digits.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "pattern_use")
        self.assertIn("Left recursion", caught.exception.message)

    def test_unknown_rule_is_rejected_at_definition(self):
        source = '''A grammar for invalid matches:
  An expression is an unknown term.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "pattern_use")
        self.assertIn("unknown rule", caught.exception.message)

    def test_namesake_start_rule_must_be_first(self):
        source = '''A grammar for expression matches:
  A number is one or more digits.
  An expression is a number followed by "+" followed by a number.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "pattern_use")
        self.assertIn("move it to the first production", caught.exception.message)

    def test_duplicate_rule_is_rejected_at_definition(self):
        source = '''A grammar for invalid matches:
  A number is one or more digits.
  A number is one or more letters.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "pattern_use")
        self.assertIn("more than once", caught.exception.message)

    def test_ambiguous_complete_parse_is_refused(self):
        source = '''A grammar for ambiguous matches:
  A word is one or more letters or one or more letters.
Let the tree be the parse of "abc" with ambiguous.
Say the tree's symbol.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source).run(out=lambda _: None)
        self.assertEqual(caught.exception.key, "pattern_use")
        self.assertIn("more than one parse", caught.exception.message)

    def test_unmatched_text_fails_closed(self):
        source = '''A grammar for digits matches:
  A number is one or more digits.
Let the tree be the parse of "abc" with digits.
Say the tree's symbol.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source).run(out=lambda _: None)
        self.assertEqual(caught.exception.key, "pattern_use")
        self.assertIn("does not match", caught.exception.message)

    def test_system_three_does_not_assume_a_parse_tree(self):
        source = '''A grammar for digits matches:
  A number is one or more digits.
Let the tree be the parse of "42" with digits.
In every case, the tree's symbol is "number".
'''
        results, _, _ = prove_source(source)
        self.assertNotEqual([result.status for result in results], ["holds"])

    def test_grammar_keywords_are_case_insensitive_and_comments_are_ignored(self):
        source = '''Use structured English.
A GRAMMAR for mixed MATCHES: # title comment
  AN expression IS one OR more letters FOLLOWED BY "0". # rule comment
Let the tree be the parse of "ABC0" with mixed.
Say the tree's symbol.
Say the parse of "ABC0" with mixed's symbol.
'''
        output, _ = self.run_source(source)
        self.assertEqual(output, ["expression", "expression"])

    def test_grammar_in_an_imported_private_chapter_is_not_in_scope(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "secret.english").write_text(
                'This chapter shares only helper.\nTo helper:\n  Say "ready".\n'
                'A grammar for secret matches:\n  A value is one or more digits.\n',
                encoding="utf-8",
            )
            source = ('Use structured English.\nUse the secret chapter.\n'
                      'Let the tree be the parse of "1" with secret.\n')
            with self.assertRaises(EnglishError) as caught:
                compile_source(source, folder=root, name="main.english")
        self.assertEqual(caught.exception.key, "unknown_property")

    def test_grammar_declaration_limits_are_checked_before_recursion(self):
        source = '''A grammar for too many matches:
  A first is a second.
  A second is one or more digits.
'''
        with patch.object(_grammar, "MAX_GRAMMAR_RULES", 1):
            with self.assertRaises(EnglishError) as caught:
                compile_source(source)
        self.assertEqual(caught.exception.key, "pattern_use")
        self.assertIn("at most 1 rules", caught.exception.message)

    def test_recursive_parse_stops_at_a_fixed_depth(self):
        source = '''A grammar for sequence matches:
  An expression is a number followed by "," followed by an expression or a number.
  A number is one or more digits.
Let the tree be the parse of "1,2,3,4,5" with sequence.
Say the tree's symbol.
'''
        with patch.object(_grammar, "MAX_RECURSION_DEPTH", 2):
            with self.assertRaises(EnglishError) as caught:
                compile_source(source).run(out=lambda _: None)
        self.assertEqual(caught.exception.key, "pattern_use")
        self.assertIn("recursion limit", caught.exception.message)

    def test_parse_work_stops_at_a_fixed_budget(self):
        source = '''A grammar for sequence matches:
  An expression is a number followed by "," followed by an expression or a number.
  A number is one or more digits.
Let the tree be the parse of "1,2,3,4" with sequence.
Say the tree's symbol.
'''
        with patch.object(_grammar, "MAX_PARSE_STEPS", 1):
            with self.assertRaises(EnglishError) as caught:
                compile_source(source).run(out=lambda _: None)
        self.assertEqual(caught.exception.key, "pattern_use")
        self.assertIn("parsing work", caught.exception.message)

    CODES = '''A grammar for part codes matches:
  A code is one or more letters followed by "-" followed by one or more digits.
'''

    def test_text_can_be_tested_against_a_grammar(self):
        source = self.CODES + '''Let entries be a list of "AB-12", "AB12" and "AB-".
For each entry in entries:
  If the entry matches the grammar for part codes:
    Say "yes".
  Otherwise if the entry does not match the grammar for part codes:
    Say "no".
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["yes", "no", "no"])

    def test_unknown_grammar_in_a_test_is_refused(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(self.CODES + 'If "A" matches the grammar for ships:\n  Say "yes".\n')
        self.assertIn("name a grammar that has already been defined", caught.exception.message)

    def test_a_work_limit_is_a_problem_and_not_a_mismatch(self):
        source = self.CODES + 'If "AB-12" matches the grammar for part codes:\n  Say "yes".\n'
        with patch("englishscript._grammar.MAX_PARSE_STEPS", 1), self.assertRaises(EnglishError) as caught:
            compile_source(source).run(out=lambda _: None)
        self.assertIn("too much parsing work", caught.exception.message)

    def test_a_model_reply_can_be_held_to_a_grammar(self):
        source = self.CODES + '''Ask the model "Which part?" and let the part label (text) be the reply where the part label matches the grammar for part codes.
Let the tree be the parse of the part label with part codes.
Say the tree's text.
'''
        replies = ["the part is AB-12", "AB-12"]
        complaints = []

        def model(question, state, shape, complaint):
            complaints.append(complaint)
            return replies.pop(0)

        output = []
        compile_source(source).run(out=output.append, model=model)
        self.assertEqual(output, ["AB-12"])
        self.assertIsNone(complaints[0])
        self.assertIn("one or more letters followed by", complaints[1])

    def test_a_reply_that_never_fits_the_grammar_is_a_problem(self):
        source = self.CODES + '''Try:
  Ask the model "Which part?" and let the part label (text) be the reply where the part label matches the grammar for part codes.
  Say the part label.
If that fails:
  Say "unread".
'''
        output = []
        compile_source(source).run(out=output.append, model=lambda *_: "sorry")
        self.assertEqual(output, ["unread"])

    def test_private_text_stays_private_through_a_grammar_test(self):
        source = self.CODES + '''A badge has a private serial (text).
There is a badge called First whose serial is "AB-12".
Let valid be whether First's serial matches the grammar for part codes.
Ask the model "Is this fine?" about valid and let the opinion (text) be the reply.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("private", caught.exception.message)

    def test_existing_looks_like_pattern_keeps_its_matcher(self):
        source = '''An order code looks like "#" and 6 digits called the figures (number).
A ticket has an order (order code).
There is a ticket called Parcel whose order is "#123456".
Say Parcel's order's figures + 1.
'''
        output, _ = self.run_source(source)
        self.assertEqual(output, ["123,457"])


if __name__ == "__main__":
    unittest.main()
