import unittest

from englishscript import EnglishError, compile_source, prove_source


class TestShortExits(unittest.TestCase):
    def run_source(self, source):
        output = []
        compile_source(source).run(output.append)
        return [str(value) for value in output]

    def test_prover_checks_both_conditional_and_default_answers(self):
        source = '''Use structured English.
To work out the magnitude (number) of a value (number):
  By the end, the answer is at least 0.
  If the value is less than 0, answer 0 - the value.
  The answer is the value.
'''
        for text, status in (
            (source, "holds"),
            (source.replace("0 - the value", "the value"), "fails"),
            (source.replace("The answer is the value.", "The answer is -1."), "fails"),
        ):
            with self.subTest(text=text):
                results, _, _ = prove_source(text)
                self.assertEqual([result.status for result in results], [status])

    def test_short_exits_need_no_header(self):
        source = 'To pause briefly:\n  If 1 is 1, stop.\n  Say "on".\nPause briefly.\nSay "after".\n'
        self.assertEqual(self.run_source(source), ["after"])

    def test_first_matching_answer_and_fallback(self):
        output = self.run_source('''Use structured English.
To choose label for a value (number), giving (text):
  If the value is at least 2, answer "first".
  If the value is at least 1, answer "second".
  The answer is "fallback".
Choose label for 3 and let one be the result.
Choose label for 1 and let two be the result.
Choose label for 0 and let three be the result.
Say one.
Say two.
Say three.
''')
        self.assertEqual(output, ["first", "second", "fallback"])

    def test_delimiters_inside_quoted_text(self):
        output = self.run_source('''Use structured English.
To describe label for a label (text), giving (text):
  If the label is "a, answer b, stop.", answer "yes, answer c, stop.".
  The answer is "no".
Describe label for "a, answer b, stop." and let result be the result.
Say result.
''')
        self.assertEqual(output, ["yes, answer c, stop."])

    def test_stop_runs_return_contract(self):
        source = '''Use structured English.
A counter has a value (number).
There is a counter called Main whose value is 0.
To advance a counter:
  On return:
    Expect the counter's value to be unchanged.
  Add 1 to the counter's value.
  If the counter's value is 1, stop.
  Set the counter's value to 0.
Advance Main.
'''
        with self.assertRaisesRegex(EnglishError, "On return expectation"):
            self.run_source(source)

    def test_guarded_finish_true_and_false(self):
        output = self.run_source('''Use structured English.
A ledger has a debit (number) and a credit (number).
There is a ledger called Main whose debit is 2 and whose credit is 7.
To settle a ledger:
  If the ledger's debit is 2, finish with:
    Set the ledger's debit to 5.
    Leave the ledger's credit unchanged.
  Set the ledger's debit to 9.
Settle Main.
Say Main's debit.
Settle Main.
Say Main's debit.
Say Main's credit.
''')
        self.assertEqual(output, ["5", "9", "7"])

    def test_leave_checks_each_named_field(self):
        for field in ("debit", "credit"):
            source = '''Use structured English.
A ledger has a debit (number) and a credit (number).
There is a ledger called Main whose debit is 2 and whose credit is 7.
To settle a ledger:
  Add 1 to Main's %s.
  If Main's debit is at least 2, finish with:
    Leave Main's debit and Main's credit unchanged.
Settle Main.
''' % field
            with self.subTest(field=field), self.assertRaisesRegex(EnglishError, "Finish with check failed"):
                self.run_source(source)

    def test_invalid_conditional_exits_are_rejected(self):
        for statement in ("If 1 is 1, answer.", "If 1 is 1, stop extra.", "If 1 is 1, answer missing value."):
            source = '''Use structured English.
To choose label, giving (number):
  %s
  The answer is 0.
''' % statement
            with self.subTest(statement=statement), self.assertRaises(EnglishError):
                compile_source(source)


if __name__ == "__main__":
    unittest.main()
