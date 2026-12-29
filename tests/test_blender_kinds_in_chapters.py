"""Kinds that sentences bring with them, such as a forecast or an account, work in a chapter as they do in a program."""

import unittest

from englishscript import EnglishError, compile_source


ACCOUNTS = '''A package has a label (text).
A package can be delivered.
Let box be a new package whose label is "a".
A participant has a role (text).
Let customer be a new participant whose role is "customer".
According to the customer, the box is delivered.
Let report be the accounts of the box.
For each account in the report:
  Say the account's property.
'''
FORECAST = '''To weigh:
  Imagine waiting over 30 days:
    Spend $0 today.
    Within 30 days, a return contributes $7.
    Consider these outcomes:
      100% have a return.
    Call the forecast slow plan.
  Imagine going over 30 days:
    Spend $0 today.
    Within 30 days, a return contributes $9.
    Consider these outcomes:
      100% have a return.
    Call the forecast fast plan.
  Compare slow plan and fast plan over 30 days:
    Prefer the greatest expected contribution.
    When tied, prefer the lower cost today.
    Call the recommendation the advice.
  Say slow plan's expected contribution.
  Say the choice of the advice or else "none".
'''
OWN = '''An account has a balance (number).
There is an account called Mine whose balance is 5.
For each account:
  Say the account's balance.
'''
HEAD = "EnglishScript 1.41.\n"


def run(source, chapter=None):
    said = []
    compile_source(HEAD + source, folder="/", name="/main.english",
                   read=lambda path: None if chapter is None else HEAD + chapter).run(out=said.append)
    return said


class KindsInChaptersTests(unittest.TestCase):
    USE = "Use the desk chapter.\n"

    def test_a_forecast_and_a_comparison(self):
        self.assertEqual(run(self.USE + "Weigh.\n", FORECAST), ["$7", "fast plan"])
        self.assertEqual(run(self.USE + FORECAST.replace("weigh", "ponder") + "Weigh.\nPonder.\n", FORECAST),
                         ["$7", "fast plan"] * 2)

    def test_an_account(self):
        alone = run(ACCOUNTS)
        self.assertEqual(run(self.USE, ACCOUNTS), alone)
        self.assertEqual(run(self.USE + ACCOUNTS, "This chapter shares nothing.\n" + ACCOUNTS), alone * 2)

    def test_a_kind_called_account(self):
        self.assertEqual(run(self.USE + OWN, "This chapter shares only report.\n" + ACCOUNTS)[-1], "5")
        with self.assertRaisesRegex(EnglishError, '"account" already means'):
            run(self.USE + OWN, ACCOUNTS)

    def test_what_a_chapter_imagines_marks_only_what_rests_on_it(self):
        chapter = """A tray has an amount (number).
There is a tray called Tin whose amount is 0.
Imagine guess (number):
  The answer is 3.
Let near be guess + 1.
Let plain be 5.
"""
        self.assertEqual(run(self.USE + "Set Tin's amount to plain.\nSay Tin's amount.\n", chapter), ["5"])
        for name in ("near", "guess"):
            with self.subTest(name), self.assertRaisesRegex(EnglishError, "Adapt it to reality first"):
                run(self.USE + f"Set Tin's amount to {name}.\n", chapter)


if __name__ == "__main__":
    unittest.main()
