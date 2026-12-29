import unittest

from englishscript import EnglishError, compile_source, lint, prove_source
from englishscript._check_tests import edits
from englishscript.rename import rename

HEAD = ('A dragon has an age (number).\n'
        'There is a dragon called Smaug whose age is 771.\n'
        'There is a dragon called Norbert whose age is 1.\n'
        'Let count be 0.\nLet nums be a list of 1, 2 and 3.\n'
        'To bump:\n  Add 1 to the count.\n'
        'To shout a word (text) with an echo (text):\n  Say "{the word} {the echo}".\n')

OPENERS = {
    "Repeat 2 times": "",
    "For each n in nums": "",
    "For each dragon": "",
    "While count is less than 3": "",
    "Whenever Smaug's age changes": "Set Smaug's age to 3.\n",
    "Every 1 second until count is at least 2": "",
    "Meanwhile": "Wait for 2 seconds.\n",
    "Try": None,
    "Try up to 2 times": None,
    "Try within 5 seconds": None,
}

SENTENCES = ("add 1 to count", "bump", 'shout "a, b" with "c and d"', 'say "count is {count}, and more"',
             "skip this round", "stop repeating", "wait for 1 second", 'fail because "no, not now"',
             "set count to count plus 1")

NEVER_ENDS = ("While", "Every")
ENDS_THEM = ("add 1 to count", "bump", "stop repeating", 'fail because "no, not now"', "set count to count plus 1")


def pairs():
    for opener, after in OPENERS.items():
        for sentence in SENTENCES:
            if opener.startswith(NEVER_ENDS) and sentence not in ENDS_THEM:
                continue
            short = f"{opener}, {sentence}.\n"
            long = f"{opener}:\n  {sentence[0].upper()}{sentence[1:]}.\n"
            if after is None:
                short += 'If that fails, say "failed".\n'
                long += 'If that fails:\n  Say "failed".\n'
            end = (after or "") + "Say count.\n"
            yield HEAD + short + end, HEAD + long + end


def ran(source):
    said = []
    try:
        compile_source(source).run(out=said.append, simulated=True)
    except EnglishError as error:
        return said, error.message
    return said, None


def linted(source):
    return [(problem.kind, problem.message) for problem in lint(source)]


def proved(source):
    try:
        found = prove_source(source)
    except EnglishError as error:
        return error.message
    return [[str(item).replace("line ", "") for item in found[0]], len(found[1])]


class OneSentenceAfterAComma(unittest.TestCase):
    def test_the_short_form_runs_and_lints_as_the_block_does(self):
        for short, long in pairs():
            with self.subTest(short=short[len(HEAD):]):
                self.assertEqual(ran(short), ran(long))
                self.assertEqual(linted(short), linted(long))

    def test_the_short_form_is_proved_as_the_block_is(self):
        for short, long in list(pairs())[::4]:
            with self.subTest(short=short[len(HEAD):]):
                self.assertEqual(len(proved(short)), len(proved(long)))

    def test_it_says_what_the_block_would(self):
        for body, said in (
                ("For each n in nums, say n.\n", ["1", "2", "3"]),
                ('Try, fail because "x".\nIf that fails, say the problem.\nEither way, say "done".\n', ["x", "done"]),
                ('Try:\n  For each n in nums, fail because "x".\nIf that fails, say "no".\n', ["no"]),
                ("For each n in nums, at most 2 at a time, say n.\n", ["1", "2", "3"]),
                ("Repeat 2 times, for example, 1 is 1.\n", [])):
            with self.subTest(body=body):
                self.assertEqual(ran(HEAD + body), (said, None))

    def test_a_generator_is_held_to_the_same_places(self):
        verb = "To count up, giving each (number):\n{}For each n in count up:\n  Say n.\n"
        self.assertEqual(ran(verb.format("  For each n among 1 and 2, give the next value n.\n")),
                         (["1", "2"], None))
        for body in ("  Try, give the next value 1.\n  If that fails, say 2.\n",
                     "  Try:\n    If 1 is 1, give the next value 1.\n  If that fails:\n    Say 2.\n"):
            with self.subTest(body=body):
                with self.assertRaises(EnglishError) as caught:
                    compile_source(verb.format(body))
                self.assertIn("can't give a value inside", caught.exception.message)

    def test_refusals(self):
        for body, words in (
                ('Repeat 2 times, if count is 0, say "a".\n', "opens a block"),
                ("For each n in nums, for each m in nums, say m.\n", "opens a block"),
                ('Repeat 2 times, say "a", say "b".\n', "complete before"),
                ("For each n in nums, the biggest.\n", "ends with a colon"),
                ('Repeat 2 times, say "a".\n  Say "b".\n', "does not open a block")):
            with self.subTest(body=body):
                with self.assertRaises(EnglishError) as caught:
                    compile_source(HEAD + body)
                self.assertIn(words, caught.exception.message)

    def test_every_other_opener_takes_one_sentence_or_says_to_write_the_block(self):
        box = ("A box has a weight (number).\nThere is a box called Crate whose weight is 1.\n"
               "To bump:\n  Set Crate's weight to 2.\n")
        for body, said in (
                ('When the program starts, say "a".\n', ["a"]),
                ("When the program starts, bump.\n", []),
                ('Inside Crate, say "a".\n', ["a"]),
                ("Suppose, bump.\nSay Crate's weight.\n", ["1"]),
                ('Within an allowance of $1,000, say "a".\n', ["a"])):
            with self.subTest(body=body):
                self.assertEqual(ran(box + body), (said, None))
        for opening in ("Together", "At the same time", "Whichever succeeds first", "On the server", "Depending on 1",
                        'Example "x"'):
            with self.subTest(opening=opening):
                with self.assertRaises(EnglishError) as caught:
                    compile_source(box + f'{opening}, say "a".\n')
                self.assertIn("takes a block", caught.exception.message)

    def test_a_word_of_another_language_is_answered_after_any_opening(self):
        box = "A dog has a bark (text).\nLet n be 1.\n"
        for row, mended in (("Repeat 2 times, increase n by 1.", "Repeat 2 times, add 1 to n."),
                            ("If n is 1, increase n by 1.", "If n is 1, add 1 to n."),
                            ("Repeat 2 times, print n.", None),
                            ("For each dog, print its bark.", None),
                            ("Repeat 2 times, n = n + 1.", None)):
            with self.subTest(row=row):
                found = [problem for problem in lint(box + row + "\n") if problem.kind == "error"][0].as_dict()
                self.assertNotIn("colon", found["message"])
                self.assertEqual(found["col"], row.index(", ") + 2)
                if mended:
                    self.assertEqual(found["fix"], {"line": 3, "text": mended})

    def test_check_tests_changes_what_stands_after_the_comma(self):
        source = ("Let till be 0.\nTo pay:\n  If till is 0, add 2 to till.\nPay.\n"
                  'Example "the till":\n  Pay.\n  Expect till to be 2.\n')
        compiler = compile_source(source).compiler
        row = source.splitlines()[2]
        found = [(edit.column, edit.before, edit.kind) for edit in edits(source, compiler) if edit.line == 3]
        self.assertIn((row.index("2") + 1, "2", "amount"), found)
        self.assertEqual([column for column, before, kind in found if kind == "omission"], [3])

    def test_a_name_is_renamed_in_the_short_form(self):
        source = "Let total be 0.\nRepeat 2 times, add 1 to total.\nSay total.\n"
        self.assertEqual(rename(source, "total", "sum so far"),
                         "Let sum so far be 0.\nRepeat 2 times, add 1 to sum so far.\nSay sum so far.\n")


if __name__ == "__main__":
    unittest.main()
