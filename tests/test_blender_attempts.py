""""The attempt" inside "Try up to ... times": which attempt this is, from 1, in the block and in its delay."""

import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript.lexer import EnglishError
from tests.test_blender_kept_on_pages import ENGINE, PRESS
from tests.test_blender_place_chapters import MAIN, Parts, built, put
from tests.test_blender_review_time import TICKS, Told

FAILS = '  Fail because "x".\nIf that fails, say "over".\n'


class TheAttempt(Told):
    def test_it_counts_from_one(self):
        self.check({
            "in a value and in text": ('Try up to 3 times:\n  Say "{the attempt} of 3".\n' + FAILS, "1 of 3 / 2 of 3 / 3 of 3 / over"),
            "in a condition": (
                'Try up to 5 times:\n  If the attempt is less than 3, fail because "early".\n  Say the attempt.\n'
                'If that fails, say "over".\n', "3"),
            "nested": (
                "Try up to 2 times:\n  Let the round be the attempt.\n  Try up to 2 times:\n    Say \"{the round}.{the attempt}\".\n"
                '    Fail because "x".\n  If that fails, fail again.\nIf that fails, say "over".\n', "1.1 / 1.2 / 2.1 / 2.2 / over"),
            "in work done at the same time": (
                'Try up to 2 times:\n  At the same time:\n    Say "a{the attempt}".\n    Say "b{the attempt}".\n' + FAILS,
                "a1 / b1 / a2 / b2 / over"),
        })

    def test_the_delay_is_worked_out_before_each_wait(self):
        end = "End the program.\n"
        self.check({
            "growing": (
                TICKS + "Try up to 3 times, waiting the attempt * 1 second between attempts:\n  Say the attempt.\n" + FAILS + end,
                "1 / 2 / tick / tick / 3 / over"),
            "doubling": (
                TICKS + "Try up to 3 times, waiting 1 second * 2 raised to the power of (the attempt - 1) between attempts:\n"
                "  Say the attempt.\n" + FAILS + end, "1 / 2 / tick / tick / 3 / over"),
            "changed by other work": (
                "Meanwhile:\n  Wait for 0.5 seconds.\n  Set Nib's nap to 1 second.\n" + TICKS
                + "Try up to 3 times, waiting Nib's nap between attempts:\n  Say the attempt.\n" + FAILS + end,
                "1 / tick / tick / 2 / tick / 3 / over"),
            "never negative": (
                "Try up to 3 times, waiting 1 second - the attempt * 1 second between attempts:\n  Say the attempt.\n" + FAILS,
                "1 / 2 / ended: The wait between attempts cannot be negative."),
        })

    def test_a_delay_that_is_always_negative_is_refused_before_the_run(self):
        self.refused({delay: (f"Try up to 3 times, waiting {delay} between attempts:\n" + FAILS, "cannot be negative")
                      for delay in ("-1 seconds", "0 seconds - 1 second", "0.5 seconds - the attempt * 1 second")})

    def test_the_name_has_one_meaning(self):
        only = "only means something inside"
        self.refused({
            "outside": ("Say the attempt.\n", only),
            "in the handler": ('Try up to 2 times:\n  Fail because "x".\nIf that fails, say the attempt.\n', only),
            "in a verb used there": ("To dig:\n  Say the attempt.\nTry up to 2 times:\n  Dig.\n" + FAILS, only),
            "beside a variable": ("Let the attempt be 7.\nTry up to 2 times:\n  Say the attempt.\n" + FAILS, "can be read two ways"),
            "made again": ("Try up to 2 times:\n  Let the attempt be 7.\n" + FAILS, "the number of this attempt"),
            "changed": ("Try up to 2 times:\n  Set the attempt to 7.\n" + FAILS, "can't be changed"),
        })
        self.check({"a variable that is not used there": (
            'Let the attempt be 7.\nTry up to 2 times:\n  Say "try".\n' + FAILS + "Say the attempt.\n", "try / try / over / 7")})

    def test_the_prover_knows_its_range(self):
        fill = ("A box has a size (number).\nA box's size is never more than {}.\nThere is a box called Crate whose size is 0.\n"
                "Try up to 3 times:\n  Set Crate's size to the attempt.\nIf that fails, say \"over\".\n")
        from englishscript.compiler import prove_source
        for most, kept in ((3, True), (2, False)):
            with self.subTest(most):
                results, *_ = prove_source(fill.format(most))
                self.assertEqual(all(result.status == "holds" for result in results), kept)

    def test_what_private_data_decides_stays_private(self):
        body = ("A person has a private pin (number).\nA person's pin is never more than 9.\n"
                "There is a person called Ada whose pin is 7.\nA box has a size (number).\nThere is a box called Crate whose size is 0.\n"
                "Try up to 3 times:\n  Set Crate's size to the attempt.\n  Add 5 to Ada's pin.\nIf that fails, say 1.\n")
        with self.assertRaises(EnglishError) as caught:
            compile_source(body)
        self.assertIn("reveal private data", caught.exception.message)


JAM = "If that fails because of a jam, without trying again, say \"jam\".\n"
REST = 'If that fails, say "over: {the problem}".\n'


def jammed(body, clauses=JAM + REST, head="Try up to 3 times"):
    return f'A jam is a kind of problem.\nA broken key is a kind of problem.\n{head}:\n  Say "try".\n{body}{clauses}'


class WithoutTryingAgain(Told):
    def test_a_named_problem_ends_the_attempts(self):
        fail = "  Fail because of a jam.\n"
        self.check({
            "that problem": (jammed(fail), "try / jam"),
            "another one": (jammed("  Fail because of a broken key.\n"), "try / try / try / over: A broken key."),
            "in a later attempt": (jammed('  If the attempt is 2, fail because of a jam.\n  Fail because "x".\n'), "try / try / jam"),
            "as a block": (jammed(fail, JAM.replace(", say", ":\n  Say") + REST), "try / jam"),
            "a broken rule": (
                jammed("  Subtract 21 from Smaug's hoard.\n", JAM.replace("a jam", "a broken rule") + REST), "try / jam"),
            "the first clause that catches it decides": (
                jammed(fail, JAM + "If that fails because of a failure, say \"f\".\n"), "try / jam"),
            "everything but one kind": (
                jammed('  Fail because "x".\n', 'If that fails because of a jam, say "jam".\nIf that fails, without trying again, say "once".\n'),
                "try / once"),
            "without its delay": (
                TICKS + jammed(fail, head="Try up to 3 times, waiting 5 seconds between attempts") + "End the program.\n", "try / jam"),
            "either way": (jammed(fail, JAM + REST + 'Either way, say "shut".\n'), "try / jam / shut"),
        })

    def test_nested_and_with_other_blocks(self):
        inner = ('  Try up to 2 times:\n    Say "in".\n    Fail because of a jam.\n')
        race = "  Whichever succeeds first:\n    Fail because of {}.\n    Fail because of {}.\n"
        self.check({
            "the inner one ends only itself": (
                jammed(inner + "  " + JAM.replace('say "jam"', "fail again") + "  " + REST, REST),
                "try / in / try / in / try / in / over: A jam."),
            "the outer one ends the outer": (jammed(inner + "  If that fails, fail again.\n"), "try / in / in / jam"),
            "a race that ends with it": (jammed(race.format("a broken key", "a jam")), "try / jam"),
            "a race that ends with another": (
                jammed(race.format("a jam", "a broken key")), "try / try / try / over: A broken key."),
            "imagined": (
                "A jam is a kind of problem.\nSuppose:\n  Try up to 3 times:\n    Add 1 to Grub's loot.\n    Fail because of a jam.\n  "
                + JAM.replace('"jam"', "Grub's loot") + "  " + REST + "  Say \"supposed\".\n", "0 / supposed"),
            "around a step": (
                jammed("  Do as a step called \"the grab\":\n    Add 1 to Grub's loot.\n  Fail because of a jam.\n")
                + "Say Grub's loot.\n", "try / jam / 0"),
            "in a step that is undone": (
                "A jam is a kind of problem.\nDo as a step called \"the grab\":\n  Try up to 3 times:\n    Add 1 to Grub's loot.\n"
                "    Fail because of a jam.\n  If that fails because of a jam, without trying again, add 5 to Grub's loot.\n"
                "  If that fails, add 9 to Grub's loot.\nSay Grub's loot.\nUndo \"the grab\".\nSay Grub's loot.\n", "5 / 0"),
        })

    def test_refusals(self):
        fail = "  Fail because of a jam.\n"
        self.refused({
            "a plain Try": (jammed(fail, head="Try"), 'Only "Try up to'),
            "every clause": (jammed(fail, JAM), "never a second attempt"),
            "no comma": (jammed(fail, JAM.replace("jam, w", "jam w") + REST), "A comma goes before"),
        })


SHOP = '''A jam is a kind of problem.
A tally has a count (number).
A tally can be hot.
A tally lives on the server.
There is a tally called Main whose count is 0.
Whenever Main becomes hot:
  Try up to 3 times:
    Add the attempt to Main's count.
    If the attempt is less than 3, fail because "x".
  If that fails, set Main's count to 99.
To go:
  On the customer device:
{}
Go.
'''
SENT = '''Try up to 3 times, waiting the attempt * 1 second between attempts:
  Let seen be 0.
  On the server:
    Add the attempt to Main's count.
    If the attempt is less than 3, fail because "x{the attempt}".
    Try up to 2 times:
      Add the attempt * 10 to Main's count.
      If the attempt is 1, fail because "y".
    If that fails, fail again.
    Set seen to Main's count.
  Say seen.
If that fails, say "over: {the problem}".
'''
SET_OFF = '''Let seen be 0.
Try:
  On the server:
    Now Main is hot.
    Set seen to Main's count.
If that fails, say "over: {the problem}".
Say seen.
'''
JAMMED = '''Try up to 3 times:
  Say "try".
  On the server:
    Fail because of a jam.
If that fails because of a jam, without trying again, say "jam".
If that fails, say "over".
'''


class AtAServedPlace(unittest.TestCase):
    def test_a_built_place_does_as_one_computer(self):
        for body, expected in ((SENT, ["23"]), (SET_OFF, ["3"]), (JAMMED, ["try", "jam"])):
            source = SHOP.format("".join(f"    {line}\n" for line in body.splitlines()))
            with self.subTest(expected), tempfile.TemporaryDirectory() as folder:
                here, apart = [], []
                compile_source(source).run(here.append, simulated=True)
                put(built({MAIN: source}).files, folder)
                own = Path(folder, "customer_device")
                compile_source((own / MAIN).read_text(), folder=own).run(
                    apart.append, places=Parts(folder, ("server",)), simulated=True)
                self.assertEqual((here, apart), (expected, expected))


PAGE = '''Use the page library.
A jam is a kind of problem.
A broken key is a kind of problem.
There is a heading called Banner whose wording is "".
There is a button called Change whose label is "Go".
There is a button called Show whose label is "Show".
Whenever Change is pressed:
  Try:
    Try up to 3 times:
      If the attempt is less than 3, fail because of {}.
      Set Banner's wording to "{{the attempt}}".
    If that fails because of a jam{}, set Banner's wording to "jam".
    {}
  If that fails, set Banner's wording to "out".
Whenever Show is pressed, set Banner's wording to "{{Banner's wording}}!".
'''
ENDS = ", without trying again"


@unittest.skipUnless(ENGINE, "no JavaScript engine")
class OnAPage(unittest.TestCase):
    def test_only_what_a_clause_names_is_tried_again(self):
        from englishscript.web_targets import build_web_app
        for problem, ends, last, expected in (
                ("a jam", "", "", "3!"), ("a broken key", "", "", "out!"),
                ("a jam", ENDS, "If that fails, fail again.", "jam!"), ("a broken key", ENDS, "If that fails, fail again.", "3!")):
            with self.subTest(problem=problem, ends=ends), tempfile.TemporaryDirectory() as folder:
                page = build_web_app(PAGE.format(problem, ends, last)).files["app.js"].decode()
                script = Path(folder, "page.js")
                script.write_text(re.sub(r"(?m)^export ", "", page) + PRESS)
                ran = subprocess.run([ENGINE, str(script)], capture_output=True, text=True, timeout=30, check=False)
                self.assertEqual((ran.stdout.strip(), ran.stderr), (expected, ""))


if __name__ == "__main__":
    unittest.main()
