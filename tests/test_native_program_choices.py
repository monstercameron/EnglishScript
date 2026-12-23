from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from englishscript import compile_source
from englishscript.native.c_program import build_c_program, emit_c_program
from englishscript.native.ir import UnsupportedSemanticsError


class ChoicesNativeTests(unittest.TestCase):
    def compare(self, source):
        with tempfile.TemporaryDirectory(prefix="es-choices-") as folder:
            script = Path(folder) / "program.english"
            binary = Path(folder) / "program"
            script.write_text(source, encoding="utf-8")
            program = compile_source(source, name=str(script))
            build_c_program(program, binary, source_name=str(script), optimize="O1")
            expected = subprocess.run(
                [sys.executable, "-m", "englishscript", str(script)],
                capture_output=True,
                check=False,
                timeout=30,
            )
            actual = subprocess.run(
                [str(binary)],
                capture_output=True,
                check=False,
                timeout=30,
            )
            self.assertEqual(
                (actual.returncode, actual.stdout, actual.stderr),
                (expected.returncode, expected.stdout, expected.stderr),
            )
            return actual

    def test_choices_make_read_match_and_say(self):
        source = (
            'A state is one of:\n'
            '  idle.\n'
            '  loaded with some entries (list of text) and a note (text).\n'
            '  failed with a reason (text) and a detail (text, if any).\n'
            'Let s1 (state) be idle.\n'
            'Let s2 (state) be loaded whose entries are a list of "p" and "q" and whose note is "ok".\n'
            'Let s3 (state) be failed whose reason is "oops".\n'
            'Let s4 (state) be failed whose reason is "oops" and whose detail is "disk".\n'
            'Say s1.\n'
            'Say s2.\n'
            'Say s3.\n'
            'Say s4.\n'
            'Depending on s2:\n'
            '  For idle:\n'
            '    Say "idle-branch".\n'
            '  For loaded:\n'
            '    Let joined be s2\'s entries joined with ",".\n'
            '    Say "loaded:{joined}:{s2\'s note}".\n'
            '  For failed:\n'
            '    Say "failed:{s2\'s reason}".\n'
            'If s3 is one of loaded or failed:\n'
            '  Say "in-ok".\n'
            'If s3 is failed:\n'
            '  Say "tag-match".\n'
            'If s3 is not idle:\n'
            '  Say "not-idle".\n'
            'If s3 is not (failed whose reason is "other"):\n'
            '  Say "payload-diff".\n'
            'If s3 is (failed whose reason is "oops"):\n'
            '  Say "payload-same".\n'
        )
        self.compare(source)

    def test_choice_map_keys_and_equality(self):
        source = (
            'A result of any value type is one of:\n'
            '  success with a value of that type.\n'
            '  failure with a reason (text).\n'
            'Let k1 (result of text) be success whose value is "a".\n'
            'Let k2 (result of text) be success whose value is "b".\n'
            'Let k3 (result of text) be success whose value is "a".\n'
            'Let m be an empty map from result of text to number.\n'
            'Set the entry for k1 in m to 7.\n'
            'Set the entry for k2 in m to 11.\n'
            'Say the entry for k3 in m or else 0.\n'
            'Say (the values of m) joined with ",".\n'
            'For each key in the keys of m:\n'
            '  Say "k={key}".\n'
        )
        self.compare(source)

    def test_recursive_choice_and_inline_conditions(self):
        source = (
            'An expression is one of:\n'
            '  literal with a value (number).\n'
            '  negation with an inner (expression).\n'
            '  addition with a left (expression) and a right (expression).\n'
            'To work out the evaluation (number) of an expr (expression):\n'
            '  Depending on the expr:\n'
            '    For literal:\n'
            '      The answer is the expr\'s value.\n'
            '    For negation:\n'
            '      The answer is 0 - (the evaluation of (the expr\'s inner)).\n'
            '    For addition:\n'
            '      The answer is (the evaluation of (the expr\'s left)) + (the evaluation of (the expr\'s right)).\n'
            'Let one (expression) be literal whose value is 4.\n'
            'Let neg (expression) be negation whose inner is one.\n'
            'Let sum (expression) be addition whose left is neg and whose right is (literal whose value is 9).\n'
            'Say the evaluation of sum.\n'
            'Say sum.\n'
            'Let pick be sum\'s left if sum is addition, otherwise sum.\n'
            'Say the evaluation of pick.\n'
        )
        self.compare(source)

    def test_choice_show_nested_containers(self):
        source = (
            'A box is one of:\n'
            '  empty.\n'
            '  full with a flag (yes or no), some words (list of text), some labels (set of text), and a table (map from text to number).\n'
            'Let words be a list of "a", "b\'c", and "d".\n'
            'Let tags be a set of "x" and "y".\n'
            'Let tbl be an empty map from text to number.\n'
            'Set the entry for "k" in tbl to 3.\n'
            'Let b (box) be full whose flag is yes and whose words are words and whose labels are tags and whose table is tbl.\n'
            'Say b.\n'
        )
        self.compare(source)

    def test_choice_equality_with_optional_empty_and_different_payloads(self):
        source = (
            'A packet is one of:\n'
            '  ping.\n'
            '  data with a count (number).\n'
            'Let d1 (packet) be data whose count is 1.\n'
            'Let d2 (packet) be data whose count is 2.\n'
            'Let p (packet) be ping.\n'
            'If d1 is d2:\n'
            '  Say "bad-eq".\n'
            'Otherwise:\n'
            '  Say "diff-payload".\n'
            'If d1 is data:\n'
            '  Say "tag-eq".\n'
            'If p is ping:\n'
            '  Say "zero-eq".\n'
            'If p is not data:\n'
            '  Say "zero-neq".\n'
            'Let xs be a list of d1 and p.\n'
            'If d2 is in xs:\n'
            '  Say "bad-in".\n'
            'Otherwise:\n'
            '  Say "not-in".\n'
            'If d1 is in xs:\n'
            '  Say "in-yes".\n'
        )
        self.compare(source)

    def test_known_unknown_and_disputed(self):
        source = (
            'Let debt (known yes or no) be unknown.\n'
            'Let other (known yes or no) be disputed.\n'
            'If debt is unknown:\n'
            '  Say "u".\n'
            'If other is disputed:\n'
            '  Say "d".\n'
            'If debt is current:\n'
            '  Say "bad-c".\n'
            'If debt is stale:\n'
            '  Say "bad-s".\n'
            'If debt is not disputed:\n'
            '  Say "nd".\n'
            'If As far as we know, debt is no:\n'
            '  Say "assumed".\n'
            'If As far as we know, other is no:\n'
            '  Say "bad-disputed-assumed".\n'
        )
        self.compare(source)
        self.compare(
            'Let debt (known yes or no) be unknown.\n'
            'In every case, As far as we know, debt is no.\n'
        )

    def test_known_with_clock_is_refused(self):
        program = compile_source('Let debt be known no from "credit report" for 1 day.\n', name="timed-known.english")
        with self.assertRaises(UnsupportedSemanticsError):
            emit_c_program(program, "timed-known.english")

    def test_map_keys_values_and_each_loop(self):
        source = (
            'Let scores be an empty map from text to number.\n'
            'Say (the keys of scores) joined with ",".\n'
            'Say (the values of scores) joined with ",".\n'
            'Set the entry for "Alice" in scores to 10.\n'
            'Set the entry for "Bob" in scores to 25.\n'
            'Set the entry for "Alice" in scores to 15.\n'
            'Say (the keys of scores) joined with ",".\n'
            'Say (the values of scores) joined with ",".\n'
            'For each player in the keys of scores:\n'
            '  Say "{player}={the entry for player in scores or else 0}".\n'
            'For each amount in the values of scores:\n'
            '  Say "val={amount}".\n'
        )
        self.compare(source)

    def test_character_code_unicode_and_errors(self):
        source = (
            'Say the character code of "A".\n'
            'Say the character code of "é".\n'
            'Say the character code of "日".\n'
            'Say the character code of "😀".\n'
            'Try:\n'
            '  Say the character code of "".\n'
            'If that fails:\n'
            '  Say "empty:{the problem}".\n'
            'Try:\n'
            '  Say the character code of "ab".\n'
            'If that fails:\n'
            '  Say "multi:{the problem}".\n'
        )
        self.compare(source)


if __name__ == "__main__":
    unittest.main()
