"""What a verb that looks at forecasts gives back is imagined only where its answer is."""

import unittest

from englishscript import EnglishError, compile_source

HEAD = """EnglishScript 1.41.
A stall is a kind of thing.
A stall can be lit.
There is a lit stall called Ann.
A post has a sign (text).
There is a post called Ed whose sign is "".
"""
FORECAST = """  Imagine NAME over 1 day:
    Spend $COST today.
    Within 1 day, a crowd contributes $60.
    Consider these outcomes:
      100% have a crowd.
    Call the forecast the PLAN plan.
"""
PLAN = ("To plan, giving (text):\n"
        + FORECAST.replace("NAME", "staying").replace("COST", "0").replace("PLAN", "river")
        + FORECAST.replace("NAME", "moving").replace("COST", "6").replace("PLAN", "arcade")
        + """  Compare the river plan and the arcade plan over 1 day:
    Prefer the greatest expected contribution.
    When tied, prefer the lower cost today.
    Call the recommendation the advice.
""")
RIVER = 'the choice of the advice is "river plan"'
GUESS = '  The answer is the choice of the advice or else "x".\n'
ADAPTED = ('  Adapt the advice to reality using (the choice of the advice or else "x") and let sure be the result.\n'
           "  The answer is sure.\n")
FAILS = f'  If {RIVER}:\n    Fail because "no".\n  The answer is "b".\n'
CALL = "Plan and let the choice made be the result.\n"
PUT_OUT = "Now Ann is not lit.\n"
IF_RIVER = 'If the choice made is "river plan":\n  Now Ann is not lit.\n'
REPLAN = "To replan, giving (text):\n  Plan and let first be the result.\n  The answer is first.\n"
FROM_GUESS = {
    "itself": GUESS,
    "one of two answers": f'  If {RIVER}:\n    The answer is "river plan".\n  Otherwise:\n    The answer is "b".\n',
    "an early answer": f'  If {RIVER}:\n    The answer is "river plan".\n  The answer is "b".\n',
    "a variable": f'  Let x be "b".\n  If {RIVER}:\n    Set x to "river plan".\n  The answer is x.\n',
    "a loop that is left": "  Let the turn be 0.\n  Repeat 3 times:\n    Add 1 to the turn.\n    If the turn is 2:\n"
                           f'      The answer is "b".\n    If {RIVER}:\n      Stop repeating.\n  The answer is "river plan".\n',
    "a caught failure": f'  Let x be "b".\n  Try:\n    If {RIVER}:\n      Fail because "no".\n  If that fails:\n'
                        '    Set x to "river plan".\n  The answer is x.\n',
}


class AdaptedAnswerTests(unittest.TestCase):
    def runs(self, answer, after, call=CALL, more=""):
        out = []
        compile_source(HEAD + PLAN + answer + more + call + after + "Say the number of lit stalls.\n").run(out=out.append)
        return out

    def refused(self, answer, after, call=CALL, more=""):
        with self.assertRaises(EnglishError) as caught:
            compile_source(HEAD + PLAN + answer + more + call + after)
        self.assertIn("imagined", caught.exception.message)

    def test_an_adapted_answer_is_real(self):
        self.assertEqual(self.runs(ADAPTED, IF_RIVER), ["0"])
        self.assertEqual(self.runs(ADAPTED, IF_RIVER, more=REPLAN, call="Re" + CALL[0].lower() + CALL[1:]), ["0"])
        self.assertEqual(self.runs(ADAPTED, "Set Ed's sign to the choice made.\nSay Ed's sign.\n"), ["river plan", "1"])
        self.assertEqual(self.runs('  The answer is "river plan".\n', IF_RIVER), ["0"])

    def test_a_change_that_has_nothing_to_do_with_the_answer(self):
        for how, answer in FROM_GUESS.items():
            with self.subTest(how):
                self.assertEqual(self.runs(answer, PUT_OUT), ["0"])
        self.assertEqual(self.runs(GUESS, PUT_OUT, call="Plan and ignore the result.\n"), ["0"])

    def test_a_change_that_rests_on_the_answer(self):
        for how, answer in FROM_GUESS.items():
            with self.subTest(how):
                self.refused(answer, IF_RIVER)
        self.refused(GUESS, IF_RIVER, more=REPLAN, call="Re" + CALL[0].lower() + CALL[1:])
        self.refused(GUESS, "", call="Plan and set Ed's sign to the result.\n")
        self.refused(GUESS, IF_RIVER, call="Perform (the verb plan) and let the choice made be the result.\n")

    def test_a_change_after_a_verb_that_may_have_failed(self):
        self.refused(FAILS, PUT_OUT)
        self.refused(FAILS, PUT_OUT, call="Plan and ignore the result.\n")
        self.refused(FAILS, "", call=f"Try:\n  Plan and ignore the result.\n  {PUT_OUT}If that fails:\n  Say 1.\n")

    def test_a_verb_that_is_performed_by_its_name(self):
        perform = "Perform (the verb plan) and let the choice made be the result.\n"
        for call in (perform, "Perform (the verb plan) and ignore the result.\n"):
            with self.subTest(call):
                self.assertEqual(self.runs(GUESS, PUT_OUT, call=call), ["0"])
                self.assertEqual(self.runs(GUESS, PUT_OUT, call=f"Try:\n  {call}If that fails:\n  Say 1.\n"), ["0"])
                self.refused(FAILS, PUT_OUT, call=call)
        again = perform.replace("choice made", "next choice")
        self.refused(GUESS, "", call=f"{perform}If the choice made is \"river plan\":\n  {again}  {PUT_OUT}")
        echo = ('To echo a word (text), giving (text):\n  If the word is "river plan":\n    Fail because "no".\n'
                "  The answer is the word.\n")
        self.refused(GUESS, "Perform (the verb echo) with the choice made and ignore the result.\n" + PUT_OUT, more=echo)

    def test_a_change_inside_the_verb(self):
        self.refused(f'  If {RIVER}:\n    Now Ann is not lit.\n  The answer is "b".\n', "")

    def test_an_imagined_value_given_to_a_verb_that_can_fail(self):
        check = ('To check a word (text), giving (text):\n  If the word is "river plan":\n    Fail because "no".\n'
                 '  The answer is "b".\n')
        again = "Check the choice made and let checked be the result.\n"
        self.refused(GUESS, again + PUT_OUT, more=check)
        self.assertEqual(self.runs(ADAPTED, again.replace("the choice made", '"b"') + PUT_OUT, more=check), ["0"])

    def test_a_try_around_the_call_or_in_the_verb(self):
        inside = "  Try:\n    " + ADAPTED.strip().replace("\n  ", "\n    ") + '\n  If that fails:\n    The answer is "none".\n'
        self.assertEqual(self.runs(inside, IF_RIVER), ["0"])
        around = f"Try:\n  {CALL}  Set Ed's sign to the choice made.\nIf that fails:\n  Say 1.\n"
        self.assertEqual(self.runs(ADAPTED, "", call=around), ["1"])
        self.refused(GUESS, "", call=around)


if __name__ == "__main__":
    unittest.main()
