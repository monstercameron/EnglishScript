import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError

MOCK = """A responder must know how to:
  respond to a q (text), giving (text).
Parrot is a responder:
  To respond to a q (text), giving (text):
    The answer is "mock".
"""
ASK = 'Ask the model "hi" and let r (text) be the reply.'
CONSULT = f"To consult, giving (text):\n  {ASK}\n  The answer is r.\n"
JUDGE = 'Judge "Is it raining?" about the note and let the rain (percent) be the chance.'


class QuestionsWhileImagining(unittest.TestCase):
    def says(self, source, *lines, **listeners):
        said = []
        compile_source("EnglishScript 1.41.\n" + source).run(out=said.append, testing=True, **listeners)
        self.assertEqual(said, list(lines))

    def refuses(self, source, block="Suppose:"):
        with self.assertRaises(EnglishError) as caught:
            compile_source("EnglishScript 1.41.\n" + source)
        self.assertIn(f'Inside "{block}"', caught.exception.message)
        self.assertIn("ask a model or a judge", caught.exception.message)
        self.assertEqual(caught.exception.key, "counterfactual")

    def test_a_model_is_not_asked(self):
        self.refuses(f"Suppose:\n  {ASK}\n")
        self.refuses(f"Suppose, giving (text) and let guessed be the result:\n  {ASK}\n  The answer is r.\n")

    def test_a_judge_is_not_asked(self):
        self.refuses(f'Let the note be "rain".\nSuppose:\n  {JUDGE}\n')

    def test_a_possibility_does_not_ask(self):
        self.refuses(f'''Let the score be 0.
Consider these possibilities:
  Possibility "A":
    {ASK}
    Set the score to 1.
  Possibility "B":
    Set the score to 2.
Carry out the possibility with the largest score.
''', "Consider these possibilities:")

    def test_a_verb_does_not_ask_for_it(self):
        self.refuses(CONSULT + "Suppose:\n  Consult and let x be the result.\n")
        self.refuses(CONSULT + "To wonder:\n  Consult and let x be the result.\nSuppose:\n  Wonder.\n")

    def test_a_reaction_does_not_ask_for_it(self):
        self.refuses(f"""A goblin has a loot (number).
There is a goblin called Nib whose loot is 1.
Whenever a goblin's loot changes:
  {ASK}
Suppose:
  Add 1 to Nib's loot.
""")

    def test_a_mock_answers(self):
        self.says(MOCK + f"Suppose:\n  Using Parrot as the model:\n    {ASK}\n    Say r.\n", "mock")
        self.says(MOCK + f"Using Parrot as the model:\n  Suppose:\n    {ASK}\n    Say r.\n", "mock")
        self.says(MOCK + CONSULT + "Suppose:\n  Using Parrot as the model:\n"
                  "    Consult and let x be the result.\n    Say x.\n", "mock")

    def test_a_mock_judge_answers(self):
        self.says(f'''A weigher must know how to:
  judge a q (text), giving (percent).
Fair is a weigher:
  To judge a q (text), giving (percent):
    The answer is 40%.
Let the note be "rain".
Suppose:
  Using Fair as the judge:
    {JUDGE}
    Say the rain.
''', "40%")

    def test_a_verb_that_brings_its_own_mock(self):
        self.says(MOCK + f'''To consult, giving (text):
  Using Parrot as the model:
    {ASK}
    The answer is r.
  Fail because "no".
Suppose:
  Consult and let x be the result.
  Say x.
''', "mock")

    def test_a_question_outside_is_still_asked(self):
        self.says(f'Suppose:\n  Say "imagined".\n{ASK}\nSay r.\n', "imagined", "real", model=lambda *_: "real")


if __name__ == "__main__":
    unittest.main()
