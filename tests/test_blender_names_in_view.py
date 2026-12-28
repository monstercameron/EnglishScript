"""A name in view keeps its one meaning, whichever sentence tries to give it another."""
import unittest

from englishscript import EnglishError, compile_source

BASE = '''Use the random library.
A mood is one of calm or angry.
A small count is a number between 0 and 5.
A cat has an age (number).
There is a cat called Tom whose age is 2.
There is a cat called Ann whose age is 3.
Let nums be a list of 1, 2 and 3.
Let drafts be a list of "a" and "b".
To double a value (number), giving (number):
  The answer is the value times 2.
To gather up, giving (number):
  The answer is 3.
'''

EARLIER = {
    "a variable": "Let twice (small count) be 1.\n",
    "a thing": "There is a cat called Twice whose age is 1.\n",
    "a worked-out value": "To work out the twice (number):\n  The answer is 4.\n",
}

FORMS = {
    "let": "Let twice (number) be 2.",
    "result": "Double 4 and let twice be the result.",
    "typed result": "Double 4 and let twice (number) be the result.",
    "giving": "Gather up, giving the twice.",
    "perform": "Perform (the verb double) with 4 and let twice be the result.",
    "draw": "Draw a whole number from 1 to 6 and let twice be the result.",
    "suppose": "Suppose, giving (number) and let twice be the result:\n  The answer is 3.",
    "reply": 'Ask "n?" and let twice (number) be the reply.',
    "short reply": 'Ask "n?" for twice (number).',
    "model": 'Ask the model "n?" and let twice (number) be the reply.',
    "verdict": 'Judge "n?" about "z" and let twice (mood) be the verdict.',
    "chance": 'Judge "n?" about "z" and let twice (percent) be the chance.',
    "likelihood": 'Judge "n?" about "z" and let view (mood) be the verdict and the twice (percent) be the likelihood.',
    "compare": 'Compare "A" and "B" by "clarity" and let twice be the result.',
    "rank": 'Rank drafts by "clarity" and let twice be the result.',
    "summary": 'Summarize "message" in at most 20 words and let twice (text) be the result.',
    "try": 'Try:\n  Double 4 and let twice be the result.\nIf that fails:\n  Say "x".',
    "race": "Whichever finishes first:\n  Double 4 and let twice be the result.\n  Double 5 and let other be the result.",
    "same time": 'At the same time:\n  Double 4 and let twice be the result.\n  Say "x".',
    "loop": 'For each twice in nums:\n  Say "x".',
    "group loop": 'For each twice in cats:\n  Say "x".',
    "loop position": 'For each n at twice in nums:\n  Say "x".',
    "loop at the same time": 'For each twice in nums at the same time:\n  Say "x".',
    "loop with positions": 'For each twice in nums with their positions:\n  Say "x".',
    "where each": "Let good be nums where each twice is more than 1.",
    "each value": "Let good be the list of 1 for each twice in nums.",
    "for every": 'If for every twice in nums, 1 is 1:\n  Say "x".',
    "at least one": 'If at least one twice in nums is 1:\n  Say "x".',
    "find": "Find a twice (whole number between 1 and 3) where:\n  1 is 1.",
    "loop in find": "Find a q (whole number between 1 and 3) where:\n  For each twice in nums:\n    q is more than 0.",
}


def indented(text):
    return "".join(f"  {line}\n" for line in text.splitlines())


def said(source):
    out = []
    compile_source(source).run(out=out.append)
    return out


class NamesInViewTests(unittest.TestCase):
    def refused(self, source, words="already"):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn(words, caught.exception.message)

    def test_every_naming_form_takes_a_new_name(self):
        for form, text in FORMS.items():
            with self.subTest(form=form):
                compile_source(BASE + text + "\n")

    def test_every_naming_form_refuses_a_name_in_view(self):
        for form, text in FORMS.items():
            for what, earlier in EARLIER.items():
                with self.subTest(form=form, earlier=what, place="top level"):
                    self.refused(BASE + earlier + text + "\n")
                with self.subTest(form=form, earlier=what, place="verb"):
                    self.refused(BASE + earlier + "To act:\n" + indented(text))

    def test_every_naming_form_refuses_a_role_or_a_variable_of_its_verb(self):
        for form, text in FORMS.items():
            with self.subTest(form=form, earlier="role"):
                self.refused(BASE + "To act with a twice (number):\n" + indented(text))
            with self.subTest(form=form, earlier="variable"):
                self.refused(BASE + "To act:\n  Let twice (small count) be 1.\n" + indented(text))

    def test_a_name_used_in_two_blocks_is_free_again(self):
        self.assertEqual(["8", "12"], said(
            BASE + "If 1 is 1:\n  Double 4 and let q be the result.\n  Say q.\n"
            "Otherwise:\n  Double 5 and let q be the result.\n  Say q.\n"
            "Double 6 and let q be the result.\nSay q.\n"))

    def test_a_role_refuses_a_variable_and_a_worked_out_value(self):
        role = "To show a twice (number):\n  Say the twice.\n"
        self.refused(EARLIER["a variable"].replace("small count", "number") + role)
        self.refused(EARLIER["a worked-out value"] + role)

    def test_a_role_that_shares_a_things_name_is_read_after_the(self):
        cats = "A cat has an age (number).\nThere is a cat called Twice whose age is 2.\n" \
               "There is a cat called Bob whose age is 7.\n"
        show = "To show a twice (cat):\n  Say {}'s age.\nShow Bob.\n"
        self.assertEqual(["7"], said(cats + show.format("the twice")))
        self.assertEqual(["2"], said(cats + show.format("Twice")))
        self.refused(cats + show.format("twice"), "two ways")

    def test_a_loop_over_a_kind_is_not_read_as_a_value_of_that_name(self):
        quotes = ("A quote has a price (number).\nThere is a quote called Low whose price is 2.\n"
                  "There is a quote called High whose price is 9.\n"
                  "To work out the quote (quote):\n  The answer is High.\n")
        self.refused(quotes + "For each quote:\n  Say the quote's price.\n", "two ways")
        self.assertEqual(["2", "9"], said(quotes + "For each offer in quotes:\n  Say offer's price.\n"))
        self.assertEqual(["9"], said(quotes + "Say the quote's price.\n"))


if __name__ == "__main__":
    unittest.main()
