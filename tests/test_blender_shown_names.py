"""A thing in the braces of a text puts only its name there, so it can go wherever its name can."""

import unittest

from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError

BOARD = """A member has a private street (text).
A tool has a borrower (member, if any).
A safe has a private keeper (member).
A board has some notices (list of text).
There is a board called Cork.
There is a member called Olu whose street is "Hill".
There is a member called Ann whose street is "Dale".
There is a tool called Drill whose borrower is Olu.
There is a safe called Vault whose keeper is Ann.
"""
STORE = 'Add "%s is back" to Cork\'s notices.\n'
DESK = """A nurse has some nights (number).
A nurse lives on the front desk.
There is a nurse called Ivo whose nights is 2.
To inquire:
  Let the news be "none".
  On the tablet:
    Try:
      On the front desk:
        Set the news to "it is %s".
    If that fails because of a network outage:
      Say "lost".
  Say the news.
Inquire.
"""


def said(source):
    out = []
    compile_source(source).run(out=out.append, simulated=True)
    return out


class ShownNames(unittest.TestCase):
    def test_a_name_can_be_stored(self):
        for shown, name in {"{Olu}": "Olu", "{the name of Olu}": "Olu", "{Drill}": "Drill"}.items():
            with self.subTest(shown):
                program = BOARD + STORE % shown + 'Say "{the first of Cork\'s notices}".\n'
                self.assertEqual(said(program), [f"{name} is back"])

    def test_a_name_can_be_sent(self):
        for shown in ("{Ivo}", "{the name of Ivo}"):
            with self.subTest(shown):
                self.assertEqual(said(DESK % shown), ["it is Ivo"])

    def test_a_thing_that_a_private_value_picks_stays_private(self):
        programs = {
            "a private property": STORE % "{Vault's keeper}",
            "saved first": "Let who be Vault's keeper.\n" + STORE % "{who}",
            "found by a private property": 'Let who be the first of all members whose street is "Hill".\n' + STORE % "{who}",
            "set where a private value decides":
                'Let who be Ann.\nIf Ann\'s street is "Dale", set who to Olu.\n' + STORE % "{who}",
            "in a loop over a private property": 'For each member whose street is "Hill":\n  ' + STORE % "{the member}",
        }
        for name, program in programs.items():
            with self.subTest(name), self.assertRaisesRegex(EnglishError, "private"):
                compile_source(BOARD + program)

    def test_a_thing_that_may_never_leave_its_place(self):
        kept = DESK.replace("lives on the front desk.", "lives on the front desk and may never leave it.")
        with self.assertRaisesRegex(EnglishError, "may never leave"):
            compile_source(kept % "{Ivo}")


if __name__ == "__main__":
    unittest.main()
