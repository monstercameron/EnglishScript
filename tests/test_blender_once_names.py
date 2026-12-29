import unittest

from englishscript import EnglishError, compile_source

PROGRAM = """A stage is one of draft, sent or done.
A stage begins as draft.
A stage may move from draft to sent.
A stage may move from sent to done.
{sets}A bill has a phase (stage){more} and a tone (number).
{before}{rule}
{after}There is a bill called Amber{whose} whose tone is 1.
Set Amber's tone to 2.
Set Amber's tone to 1.
Say Amber's phase.
"""
RULE = "Once a bill is done, it may never become draft."
ADJECTIVES = "A bill is done when its tone is 2.\nA bill is draft when its tone is 1.\n"


def program(rule=RULE, sets="", more="", before="", after="", whose=""):
    return PROGRAM.format(rule=rule, sets=sets, more=more, before=before, after=after, whose=whose)


class OnceNames(unittest.TestCase):
    def refused(self, source, *parts):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        message = " ".join(caught.exception.render().split())
        for part in parts:
            self.assertIn(part, message)

    def test_a_state_alone_is_read(self):
        out = []
        compile_source(program()).run(out.append)
        self.assertEqual(out, ["draft"])

    def test_an_adjective_with_the_state_s_word(self):
        self.refused(program(before=ADJECTIVES), "can be read two ways", "the stage done, and the adjective done")

    def test_an_adjective_described_after_the_rule(self):
        self.refused(program(after=ADJECTIVES), "can be read two ways", "the adjective done")

    def test_another_choice_with_the_same_words(self):
        sets = "A colour is one of draft, blue or done.\n"
        self.refused(
            program(sets=sets, more=", a mark (colour)").replace("whose tone is 1", "whose mark is blue and whose tone is 1"),
            "can be read two ways", "as choices of stage, and as choices of colour",
        )

    def test_another_choice_with_one_of_the_words(self):
        sets = "A colour is one of grey, blue or done.\n"
        out = []
        compile_source(
            program(sets=sets, more=", a mark (colour)").replace("whose tone is 1", "whose mark is blue and whose tone is 1")
        ).run(out.append)
        self.assertEqual(out, ["draft"])


if __name__ == "__main__":
    unittest.main()
