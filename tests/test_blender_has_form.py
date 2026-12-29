import unittest

from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError

HEAD = """A stall has a price (money), a deposit (money, if any).
A stall can be lit.
There is a stall called S whose price is $3.
Now S is lit.
"""


def said(body):
    heard = []
    compile_source(HEAD + body, prove=False).run(out=heard.append)
    return heard


def refusal(body):
    try:
        compile_source(HEAD + body, prove=False)
    except EnglishError as error:
        return f"{error} {error.hint or ''}"
    raise AssertionError("not refused")


class ComparingAfterHas(unittest.TestCase):
    def test_the_refusal_shows_the_accepted_sentence(self):
        for condition, accepted in (
            ("S has a price of more than $1", "S's price is more than $1"),
            ("S has a price more than $1", "S's price is more than $1"),
            ("S has a price of over $1", "S's price is more than $1"),
            ("S has a price > $1", "S's price is more than $1"),
            ("S has a price of $3", "S's price is $3"),
            ("S has a price between $1 and $5", "S's price is between $1 and $5"),
            ("S has no price of at least $9", "S's price is not at least $9"),
            ("every lit stall has a price of more than $1", "every lit stall's price is more than $1"),
            ("no stall has a price of less than $1", "no stall's price is less than $1"),
            ("S has a deposit of less than $1", "S has a deposit and S's deposit is less than $1"),
        ):
            with self.subTest(condition):
                refused = refusal(f"If {condition}:\n  Say 1.\n")
                self.assertIn(f'write "{accepted}"', refused)
                self.assertNotIn("nothing to check", refused)
                said(f'If {accepted}:\n  Say "yes".\n')

    def test_every_stall_that_may_have_none_is_asked_one_at_a_time(self):
        refused = refusal("If every stall has a deposit of more than $1:\n  Say 1.\n")
        sentence = "If the stall has a deposit and the stall's deposit is more than $1:"
        self.assertIn(f'"{sentence}"', refused)
        self.assertEqual(said(f"For each stall:\n  {sentence}\n    Say 1.\n  Say 2.\n"), ["2"])

    def test_a_stall_picked_out_by_what_it_has_is_told_the_accepted_words(self):
        for condition, accepted, heard in (
            ("there is a stall that has a price of more than $1", "whose price is more than $1", ["yes"]),
            ("there is a stall with a price of more than $1", "whose price is more than $1", ["yes"]),
            ("there is a stall that has a deposit of more than $1",
             "where it has a deposit and its deposit is more than $1", []),
        ):
            with self.subTest(condition):
                self.assertIn(f'... {accepted}"', refusal(f"If {condition}:\n  Say 1.\n"))
                self.assertEqual(said(f'If there is a stall {accepted}:\n  Say "yes".\n'), heard)

    def test_asking_only_whether_there_is_one_is_as_before(self):
        self.assertEqual(said('If S has no deposit:\n  Say "none".\n'), ["none"])
        self.assertIn("nothing to check", refusal("If S has a price:\n  Say 1.\n"))


if __name__ == "__main__":
    unittest.main()
