"""A new or copied record can be written wherever a value can stand: each way of writing one against each place,
with and without brackets."""

import unittest

from englishscript import compile_source

HEAD = '''A token is a record with a line (number) and a kind (text).
Let one be a token whose line is 1 and whose kind is "a".
Let stock be an empty list of tokens.
Add one to stock.
Let seen be an empty set of tokens.
Let held be an empty map from text to token.
Let names be an empty map from token to text.
Let last be one.
A box has a token (token).
There is a box called Tin whose token is one.
To keep an item (token):
  Say the item's line.
To work out the rank (number) of an item (token):
  The answer is the item's line.
To work out the usual token (token):
  The answer is {answer}.
'''

FORMS = {
    "new": 'a token whose line is 7 and whose kind is "b"',
    "copy": "a copy of one whose line is 7",
    "bracketed new": '(a token whose line is 7 and whose kind is "b")',
    "bracketed copy": "(a copy of one whose line is 7)",
}

LINES = "For each token in stock:\n  Say the token's line.\n"


def either(condition, yes, no):
    return f'If {condition}:\n  Say "{yes}".\nOtherwise:\n  Say "{no}".'


PLACES = {
    "Let": ("Let got be V.\nSay got's line.", ["7"]),
    "Set": ("Set last to V.\nSay last's line.", ["7"]),
    "Set a property": ("Set Tin's token to V.\nSay Tin's token's line.", ["7"]),
    "Add to a list": ("Add V to stock.\n" + LINES, ["1", "7"]),
    "Add to a set": ("Add V to seen.\nFor each token in seen:\n  Say the token's line.", ["7"]),
    "Set an item": ("Set item 1 of stock to V.\n" + LINES, ["7"]),
    "Remove from a list": ("Add V to stock.\nRemove V from stock.\n" + LINES, ["1"]),
    "in a list": ("Let both be a list of V and one.\nFor each token in both:\n  Say the token's line.", ["7", "1"]),
    "in a set": ("Let both be a set of V and one.\nFor each token in both:\n  Say the token's line.", ["7", "1"]),
    "a map entry": ('Set the entry for "k" in held to V.\nSay the line of (the entry for "k" in held or else one).',
                    ["7"]),
    "a map key": ('Set the entry for V in names to "x".\nSay (the entry for (V) in names or else "none").', ["x"]),
    "a verb's input": ("Keep V.", ["7"]),
    "a worked-out value's input": ("Say the rank of V.", ["7"]),
    "an answer": ("Say the usual token's line.", ["7"]),
    "after is": (either("last is V", "same", "other"), ["other"]),
    "before is": (either("V is last", "same", "other"), ["other"]),
    "before is in": (either("V is in stock", "in", "out"), ["out"]),
    "after contains": (either("stock contains V", "in", "out"), ["out"]),
    "an inline if": ("Let got be V if last is one, otherwise one.\nSay got's line.", ["7"]),
    "after otherwise": ("Let got be one if last is not one, otherwise V.\nSay got's line.", ["7"]),
    "a new thing's property": ("There is a new box whose token is V.\nSay the number of boxes whose token is one.",
                               ["1"]),
    "For each": ("For each token in (a list of V):\n  Say the token's line.", ["7"]),
}


class RecordsWhereValuesStand(unittest.TestCase):
    def test_every_form_in_every_place(self):
        for place, (body, expected) in PLACES.items():
            for form, value in FORMS.items():
                with self.subTest(place=place, form=form):
                    answer = value if place == "an answer" else "one"
                    out = []
                    program = HEAD.format(answer=answer) + body.replace("V", value) + "\n"
                    compile_source(program).run(out=out.append, simulated=True)
                    self.assertEqual(out, expected)

    def test_said(self):
        out = []
        compile_source(HEAD.format(answer="one") + "Say " + FORMS["new"] + ".\n").run(out=out.append)
        self.assertEqual(out, ["token (line is 7, kind is b)"])

    def test_a_thing_is_still_made_only_by_its_own_sentences(self):
        for sentence in ("Add a new box whose token is one to crates.", "Keep a new box whose token is one."):
            with self.subTest(sentence=sentence):
                with self.assertRaisesRegex(Exception, 'whole value of "Let"'):
                    compile_source(HEAD.format(answer="one") + "Let crates be an empty list of boxes.\n"
                                   + sentence + "\n")


if __name__ == "__main__":
    unittest.main()
