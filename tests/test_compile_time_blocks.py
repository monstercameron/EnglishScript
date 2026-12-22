import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source, prove_source
from englishscript.compiler import Compiler
from englishscript.lexer import read_source
from englishscript.prover import SConst, SListLit


PRIMES = '''To work out the primes (list of numbers) for a limit (number):
  Let found (list of numbers) be an empty list of numbers.
  Let candidate be 2.
  While candidate is at most the limit:
    Let prime be yes.
    For each divisor in found:
      If the remainder of candidate divided by divisor is 0:
        Set prime to no.
    If prime is yes:
      Add candidate to found.
    Add 1 to candidate.
  The answer is found.

'''
NEWTON = '''To work out the {name} (number) for a goal (number):
  Let guess be 1.
  Repeat {rounds} times:
    Set guess to {step}.
  The answer is guess.

'''


def numbers(*values):
    return tuple(Fraction(value) for value in values)


def globals_of(source):
    return compile_source(source).run(lambda _: None).globals.vars


class CompileTimeBlockTests(unittest.TestCase):
    def test_a_table_of_primes_is_fixed_before_the_program_runs(self):
        source = PRIMES + "Before running, let the table always be the primes for 30.\n"
        self.assertEqual(globals_of(source)["table"], numbers(2, 3, 5, 7, 11, 13, 17, 19, 23, 29))
        compiler = Compiler(None, None)
        steps = compiler.program(read_source(source, unit=compiler.main))
        assignment = steps[-1].sym
        self.assertIsInstance(assignment.expr, SListLit)
        self.assertTrue(all(isinstance(item, SConst) for item in assignment.expr.items))

    def test_a_block_can_work_a_value_out_before_running(self):
        source = '''Let limit always be 5.
Let the squares (list of numbers) always be worked out before running:
  Let found (list of numbers) be an empty list of numbers.
  Let next be 1.
  Repeat the limit times:
    Add next * next to found.
    Set next to next + 1.
  The answer is found.
Before running, let the sum always be the total of x for each x in squares.
'''
        values = globals_of(source.replace("next", "step"))
        self.assertEqual(values["squares"], numbers(1, 4, 9, 16, 25))
        self.assertEqual(values["sum"], Fraction(55))

    def test_the_prover_uses_the_exact_result(self):
        source = PRIMES + '''Before running, let the table always be the primes for 10.
In every case, the number of items in the table is 4.
In every case, every p in the table is less than 8.
'''
        self.assertEqual([result.status for result in prove_source(source)[0]], ["holds", "holds"])

    def test_the_result_is_the_same_as_at_run_time(self):
        expressions = (
            "the remainder of -7 divided by 2",
            "7 / 2 rounded",
            "-5 / 2 rounded up",
            "the larger of 2 and 5 / 2",
            "the total of x * x for each x in values where x is more than 1",
            "the product of x for each x in values",
            "the number of items in distinct",
            "the first of values or else 9",
            "the absolute value of (2 - 5)",
        )
        fixed = "Let values always be a list of 1, 2, 2 and 3.\nLet distinct always be a set of 1, 2 and 2.\n"
        fixed = "Before running, l".join(fixed.split("L"))
        for expression in expressions:
            with self.subTest(expression=expression):
                values = globals_of(f"{fixed}Before running, let early always be {expression}.\nLet late be {expression}.\n")
                self.assertEqual(values["early"], values["late"])

    def test_list_changes_match_run_time(self):
        source = '''To work out the edited (list of numbers) for a start (number):
  Let found (list of numbers) be a list of 5, 6, 7, 8 and 6.
  Add the start to found.
  Remove 6 from found.
  Remove the last item from found.
  Remove the first item from found.
  Set item 1 of found to 9.
  Remove item 2 from found.
  The answer is found.
Before running, let early always be the edited for 1.
Let late be the edited for 1.
'''
        values = globals_of(source)
        self.assertEqual(values["early"], values["late"])
        self.assertEqual(values["early"], numbers(9, 6))

    def test_problems_are_reported_before_the_program_runs(self):
        cases = {
            NEWTON.format(name="forever", rounds="60", step="guess * 3 * guess")
            + "Before running, let x always be the forever for 2.\n": "too large",
            NEWTON.format(name="long", rounds="200000", step="guess")
            + "Before running, let x always be the long for 2.\n": "step limit",
            NEWTON.format(name="broken", rounds="3", step="1 / (guess - 1)")
            + "Before running, let x always be the broken for 2.\n": "divide by zero",
            "Let the x always be worked out before running:\n  The answer is 1.\n": "What sort of value",
            "Let the x (number) always be worked out before running:\n  Let y be 1.\n": "reaches an answer",
            "Let y be 2.\nLet the x (number) always be worked out before running:\n  The answer is y.\n": "earlier constant",
            "Let the x (number) be worked out before running:\n  The answer is 1.\n": "always",
        }
        for source, reason in cases.items():
            with self.subTest(source=source), self.assertRaisesRegex(EnglishError, reason):
                compile_source(source)

    def test_today_and_chance_cannot_be_read(self):
        for expression in ("today", "a random number from 1 to 6"):
            with self.subTest(expression=expression), self.assertRaises(EnglishError):
                compile_source(f"Before running, let x always be {expression}.\n")

    def test_an_early_value_can_hold_an_ordinary_name(self):
        self.assertEqual(globals_of("Let worked be 3.\nLet copy be worked.\n")["copy"], Fraction(3))


if __name__ == "__main__":
    unittest.main()
