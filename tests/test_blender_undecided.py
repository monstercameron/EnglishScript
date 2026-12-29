import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript._gaps import missing_guarantees, unprotected_state
from englishscript.libraries import page
from englishscript.describe import analyze_questions, build_certificate, render_certificate

KINDS = """A request has an age (number) and a working age (number).
A request can be approved.
A request can be refused.
A request can be referred.
Let the tally be 0.
"""
BLOCK = """It is undecided whether:
    Weekends count toward the deadline.
Until decided:
    Now the request is referred.
    Say "A person must decide.".
"""
JUDGE = """To decide a request:
    Add 1 to the tally.
    If the request's age is at most 30:
        Now the request is approved.
    Otherwise:
        If weekends count toward the deadline:
            Now the request is refused.
        Otherwise:
            If the request's working age is at most 30:
                Now the request is approved.
            Otherwise:
                Now the request is refused.
"""
RUN = """Let early be a new request whose age is 10 and whose working age is 8.
Let late be a new request whose age is 31 and whose working age is 22.
Decide early.
Decide late.
If late is referred and early is approved:
    Say "Only the late one waits.".
Say "{the tally}".
"""
REFUND = KINDS + BLOCK + JUDGE + RUN

ASK = """It is undecided whether:
    weekends count toward the deadline.
Until decided:
    Say "Ask a person.".
"""
QUESTION = "If weekends count toward the deadline:\n"

ACCOUNT = """An account has a balance (money).
An account can be frozen.
%s
To withdraw an amount (money) from an account:
%s    Subtract the amount from the account's balance.

Let mine be a new account whose balance is $5.
Withdraw $2 from mine.
Say "{mine's balance}".
"""


def output(source, folder=None):
    lines = []
    compile_source(source, folder=folder).run(out=lines.append)
    return lines


class Undecided(unittest.TestCase):
    def refused(self, source, *parts):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        said = caught.exception.message + " " + (caught.exception.hint or "")
        for part in parts:
            self.assertIn(part, said)
        return caught.exception

    def test_only_what_depends_on_the_question_waits(self):
        self.assertEqual(output(REFUND), ["A person must decide.", "Only the late one waits.", "1"])

    def test_one_sentence_decides(self):
        for said, late in (("weekends count toward the deadline", "refused"),
                           ("weekends do not count toward the deadline", "approved")):
            for source in (REFUND.replace("    Weekends count toward the deadline.\n", f"    It is decided that {said}.\n"),
                           REFUND.replace(BLOCK, f"It is decided that {said}.\n")):
                checked = source + f"If late is {late}:\n    Say \"{late}\".\n"
                self.assertEqual(output(checked), ["2", late])

    def test_the_bare_sentence_is_answered_with_the_line_to_write(self):
        for said in ("Weekends count toward the deadline", "Weekends do not count toward the deadline"):
            self.refused(KINDS + BLOCK + said + ".\n",
                         f'"It is decided that {said[0].lower()}{said[1:]}."')

    def test_one_question_has_one_line(self):
        line = "    Weekends count toward the deadline.\n"
        self.refused(REFUND.replace(line, line + "    It is decided that weekends count toward the deadline.\n"),
                     "undecided on line 7 and decided on line 8")
        self.refused("It is decided that weekends count.\nIt is decided that weekends do not count.\n",
                     "decided twice: on line 1 and on line 2")

    def test_a_question_is_the_whole_condition(self):
        for condition in ("not weekends count toward the deadline",
                          "weekends count toward the deadline and the tally is 0",
                          "the tally is 0 or weekends count toward the deadline"):
            self.refused(KINDS + ASK + f"If {condition}:\n    Say \"x\".\n", "the whole condition")
        self.refused(KINDS + ASK + "If weekends do not count toward the deadline:\n    Say \"x\".\n", "Otherwise:")

    def test_a_question_that_reads_as_a_condition_is_refused(self):
        self.refused(KINDS + ASK.replace("weekends count toward the deadline", "the tally is 0")
                     + "If the tally is 0:\n    Say \"x\".\n", "reads two ways")

    def test_what_is_missing_is_refused(self):
        self.refused(KINDS + ASK.split("Until")[0], "Until decided:")
        self.refused(KINDS + BLOCK + QUESTION + "    Say \"x\".\n", "no one request is in view")
        self.refused(ASK.replace('    Say "Ask a person.".\n', "    " + QUESTION + '        Say "x".\n'),
                     "may not ask an open question")

    def test_what_cannot_be_put_back_comes_after_the_question(self):
        write = '    Write "x" to the file "note.txt".\n'
        self.refused(KINDS + BLOCK + JUDGE.replace("    Add 1 to the tally.\n", write) + RUN, "could not be put back")
        compile_source(KINDS + BLOCK + JUDGE + write + RUN)
        self.refused(ASK + "To note:\n" + write + "To look:\n    " + QUESTION + '        Say "x".\n'
                     + "To do both:\n    Note.\n    Look.\nDo both.\n", "could not be put back")
        self.refused(KINDS + ASK + "Whenever a request becomes approved:\n" + write
                     + "Let one be a new request whose age is 1 and whose working age is 1.\nNow one is approved.\n"
                     + QUESTION + '    Say "x".\n', "This reaction")

    def test_a_name_cannot_come_from_a_sentence_that_may_be_put_back(self):
        self.refused(ASK + "To work out the fee (number):\n    " + QUESTION + "        The answer is 1.\n"
                     + "    Otherwise:\n        The answer is 2.\nLet found be the fee.\n", 'names "found"')

    def test_try_can_handle_it(self):
        source = REFUND.replace("Decide late.\n", "Try:\n    Decide late.\n"
                                "If that fails because of an open question:\n    Say \"Kept: {the tally}\".\n")
        self.assertEqual(output(source), ["Kept: 1", "1"])

    def test_each_round_of_a_loop_stands_alone(self):
        source = KINDS + BLOCK + """Let one be a new request whose age is 1 and whose working age is 1.
Let two be a new request whose age is 2 and whose working age is 1.
Let three be a new request whose age is 3 and whose working age is 1.
For each request:
    Add 1 to the tally.
    If the request's age is 2:
        If weekends count toward the deadline:
            Say "counted".
    Now the request is approved.
If two is referred and three is approved:
    Say "{the tally}".
"""
        self.assertEqual(output(source), ["A person must decide.", "2"])

    def test_reactions_steps_and_atomic_blocks_are_put_back(self):
        setup = KINDS + ASK + "Let one be a new request whose age is 1 and whose working age is 1.\n"
        add = "    Add 1 to the tally.\n    " + QUESTION + "        Add 10 to the tally.\n"
        for block in ("Together as one change:\n", 'Do as a step called "count":\n',
                      "When the program starts:\n"):
            expected = ["Ask a person.", "1" if "starts" in block else "0"]
            source = setup + block + add + ('    Say "{the tally}".\n' if "starts" in block else
                                            'Say "{the tally}".\n')
            self.assertEqual(output(source), expected, block)
        source = setup + "Whenever a request becomes approved:\n" + add + \
            "Now one is approved.\nIf one is approved:\n    Say \"wrong\".\nSay \"{the tally}\".\n"
        self.assertEqual(output(source), ["Ask a person.", "0"])

    def test_a_hypothetical_cannot_wait_for_a_decision(self):
        head = "EnglishScript 1.29.\nLet the tally be 0.\n" + ASK
        asked = "    Add 1 to the tally.\n    " + QUESTION + "        Add 10 to the tally.\n"
        self.refused(head + "Suppose:\n" + asked, 'Inside "Suppose:" nothing is real')
        self.refused(head + "To tally:\n" + asked + "Suppose:\n    Tally.\n", 'Inside "Suppose:" nothing is real')
        self.refused("EnglishScript 1.29.\nA plan is a record with a size (number).\n" + head.split("\n", 1)[1]
                     + "Imagine ideal (plan):\n" + asked + "    The answer is a plan whose size is the tally.\n",
                     'Inside "Imagine:" nothing is real')

    def test_a_plain_handler_lets_an_open_question_pass(self):
        source = REFUND.replace("Decide late.\n", "Try:\n    Decide late.\nIf that fails:\n    Say \"caught\".\n")
        self.assertEqual(output(source), ["A person must decide.", "Only the late one waits.", "1"])
        self.refused(source.replace("    Add 1 to the tally.\n", "    This verb never fails.\n"),
                     "cannot be promised never to fail")

    def test_asking_through_a_verb_on_a_private_condition_is_refused(self):
        self.refused(ASK + """A patient has a private illness (text).
To look:
    """ + QUESTION + """        Say "x".
Let one be a new patient whose illness is "flu".
If one's illness is "flu":
    Look.
""", "private")

    def test_an_event_that_needs_the_answer_is_put_back(self):
        program = compile_source("""A button has a count (number).
There is a button called Go whose count is 0.
""" + ASK + """A button can be pressed.
Whenever a button becomes pressed:
    Add 1 to the button's count.
    If weekends count toward the deadline:
        Say "x".
""")
        said = []
        world = program.run(out=said.append)
        button = world.things["button"][0]
        self.assertTrue(world.event(lambda: button.marks.add("pressed")))
        self.assertEqual((said, button.fields["count"], button.marks), (["Ask a person."], 0, set()))

    def test_end_the_program_in_the_until_steps_ends_it_however_it_was_asked(self):
        ending = ASK.replace('    Say "Ask a person.".\n', "    Set the seen to 1.\n    End the program.\n")
        ask = "    " + QUESTION + "        Set the seen to 9.\n"
        button = ("A button has a count (number).\nThere is a button called Go whose count is 0.\n"
                  "Let the seen be 0.\n" + ending
                  + "A button can be pressed.\nWhenever a button becomes pressed:\n" + ask)
        world = compile_source(button).run(testing=True)
        go = world.things["button"][0]
        self.assertTrue(world.event(lambda: go.marks.add("pressed")))
        self.assertEqual((world.ended, world.globals.vars["seen"], go.marks), (True, 1, set()))
        self.assertFalse(world.event(lambda: go.marks.add("pressed")))

        route = ("Use the page library.\nLet the seen be 0.\nThere is a panel called Home.\n" + ending
                 + 'At "/":\n    Show Home.\nAt "/ask":\n' + ask + "At any other path:\n    Show Home.\n")
        world = compile_source(route).run(lambda *_: None, testing=True)
        page.navigate(world, "/ask")
        self.assertEqual((world.ended, world.globals.vars["seen"]), (True, 1))

        lamp = "A lamp has a level (number).\nLet desk be a new lamp whose level is 0.\nLet the seen be 0.\n"
        after = "Set desk's level to 1.\nWait for 3 seconds.\nSet the seen to 7.\n"
        for waiting in (
            "Whenever a lamp's level changes, after 1 second of stillness:\n" + ask + after,
            "Whenever a lamp's level changes, stopping any earlier run:\n" + ask + after,
            "Let ticks be 0.\nEvery 1 second until ticks is 2:\n    Add 1 to ticks.\n" + ask + "Set the seen to 7.\n",
        ):
            world = compile_source(lamp + ending + waiting).run(testing=True, simulated=True)
            self.assertEqual((world.ended, world.globals.vars["seen"]), (True, 1), waiting)

    def test_a_delayed_reaction_that_asks_is_put_back_and_takes_the_until_steps(self):
        said = []
        world = compile_source("A lamp has a level (number).\nLet desk be a new lamp whose level is 0.\n"
                               "Let the seen be 0.\n" + ASK + "Whenever a lamp's level changes, after 1 second of "
                               "stillness:\n    Set the seen to 5.\n    " + QUESTION + '        Say "x".\n'
                               "Set desk's level to 1.\nWait for 3 seconds.\n").run(out=said.append, simulated=True)
        self.assertEqual((said, world.globals.vars["seen"]), (["Ask a person."], 0))

    def test_a_delayed_reaction_can_end_the_program(self):
        world = compile_source("A lamp has a level (number).\nLet desk be a new lamp whose level is 0.\n"
                               "Whenever a lamp's level changes, after 1 second of stillness:\n    End the program.\n"
                               "Set desk's level to 1.\nWait for 3 seconds.\nSet desk's level to 9.\n").run(simulated=True)
        self.assertEqual((world.ended, world.things["lamp"][0].fields["level"]), (True, 1))

    def test_a_reaction_that_waits_may_not_ask(self):
        self.refused("A lamp has a level (number).\nLet desk be a new lamp whose level is 0.\n" + ASK
                     + "To dawdle:\n    Wait for 1 second.\nWhenever a lamp's level changes:\n    Dawdle.\n    " + QUESTION
                     + '        Say "x".\n', "waits and could meet an open question")

    def test_a_change_a_reaction_may_undo_is_not_taken_as_proved(self):
        head = "A lamp has a level (number).\nLet desk be a new lamp whose level is 0.\nLet the total be 0.\n" + ASK
        change = ("If 1 is 1:\n    Set the total to 100.\n    Set desk's level to 1.\n"
                  "To announce an amount (number):\n    This verb works only when the amount is more than 0.\n"
                  '    Say "{the amount}".\nAnnounce the total.\n')
        asked = "    " + QUESTION + '        Say "x".\n'
        for reaction in ("Whenever a lamp's level changes:\n" + asked,
                         "To consider:\n" + asked + "Whenever a lamp's level changes:\n    Consider.\n"):
            self.refused(head + reaction + change, "works only when the amount is more than 0")

    def test_asking_on_a_private_condition_is_refused(self):
        self.refused(ASK + """A patient has a private illness (text).
Let one be a new patient whose illness is "flu".
If one's illness is "flu":
    """ + QUESTION + "        Say \"x\".\n", "private")

    def test_an_option_that_needs_an_answer_does_not_put_the_search_back(self):
        source = """Use structured English.
A company has a cash (number).
There is a company called Acme whose cash is 60.
""" + ASK + """Look 2 steps ahead, giving the first action (text, if any) and the outcome (number, if any):
    Each step:
        Subtract 10 from Acme's cash.
    Stay safe when Acme's cash is at least 0.
    Option "wait" does nothing.
    Option "borrow":
        If weekends count toward the deadline:
            Add 100 to Acme's cash.
    Score by Acme's cash.
    Search at most 10 states.
Say "{the first action}".
"""
        self.assertEqual(output(source), ["wait"])

    def test_a_chapter_shares_its_question(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "policy.english").write_text(
                ASK + "To audit:\n    " + QUESTION + "        Say \"counted\".\n", encoding="utf-8")
            source = "Use the policy chapter.\nAudit.\n" + QUESTION + "    Say \"main\".\nSay \"After.\".\n"
            self.assertEqual(output(source, Path(folder)), ["Ask a person.", "Ask a person.", "After."])

    def test_a_promise_holds_under_every_answer(self):
        source = """An account has a balance (number).
""" + ASK + """To refund an account:
    By the end, the account's balance is at most 2.
    If weekends count toward the deadline:
        Set the account's balance to 1.
    Otherwise:
        Set the account's balance to 2.
Let mine be a new account whose balance is 5.
Refund mine.
Say "{mine's balance}".
"""
        self.assertEqual(output(source), ["Ask a person.", "5"])
        self.refused(source.replace("at most 2", "at most 1"),
                     "This breaks if the answer to whether weekends count toward the deadline is no.")
        self.refused(source.replace("By the end, the account's balance is at most 2.", "This verb never fails."),
                     "an open question")

    def test_questions_show_a_case_where_the_answers_differ(self):
        found = {item["question"]: item["detail"] for item in analyze_questions(
            KINDS + BLOCK.replace("deadline.\n", "deadline.\n    A damaged product extends the deadline.\n")
            + JUDGE + RUN) if item["check"] == "undecided_question"}
        first = found["It is undecided whether weekends count toward the deadline."]
        self.assertIn('"decide" is used on a request whose age is 31 and whose working age is 0.', first)
        self.assertIn("the request is refused", first)
        self.assertIn("the request is approved", first)
        self.assertIn("Nothing asks this", found["It is undecided whether a damaged product extends the deadline."])

    def test_questions_say_when_an_answer_may_not_matter(self):
        source = ASK + "To nudge a count (number):\n    " + QUESTION + '        Say "{the count}".\n' \
            + "    Otherwise:\n        Say \"{the count}\".\n"
        found = [item["detail"] for item in analyze_questions(source) if item["check"] == "undecided_question"]
        self.assertIn('may not matter: no difference was found (400 sample cases of "nudge"', found[0])

    def test_only_the_returns_the_policy_splits_are_referred(self):
        head = """A return has a calendar count (number) and a working count (number).
A return can be timely.
A return can be late.
A return can be referred.
"""
        policy = """It is undecided whether:
    Weekends count toward the window.
Until decided:
    Now the return is referred.
    Say "To a reviewer: {the return's calendar count}".
"""
        rest = """To judge a return:
    If the return's calendar count is at most 30:
        Now the return is timely.
    Otherwise if the return's working count is more than 30:
        Now the return is late.
    Otherwise:
        If weekends count toward the window:
            Now the return is late.
        Otherwise:
            Now the return is timely.
"""
        for calendar, working in ((25, 19), (30, 22), (45, 33), (31, 23)):
            rest += f"Let day{calendar} be a new return whose calendar count is {calendar} " \
                    f"and whose working count is {working}.\nJudge day{calendar}.\n"
        for calendar in (25, 30, 45, 31):
            for state in ("timely", "late", "referred"):
                rest += f'If day{calendar} is {state}:\n    Say "{calendar} {state}".\n'
        clear = ["25 timely", "30 timely", "45 late"]
        self.assertEqual(output(head + policy + rest), ["To a reviewer: 31", *clear, "31 referred"])
        for said, close in (("weekends count", "late"), ("weekends do not count", "timely")):
            self.assertEqual(output(head + f"It is decided that {said} toward the window.\n" + rest),
                             [*clear, f"31 {close}"])

    def test_looking_for_a_case_writes_nothing(self):
        source = ASK + "To note a count (number):\n    " + QUESTION \
            + '        Write "written" to the file "side.txt".\nNote 3.\n'
        with tempfile.TemporaryDirectory() as folder:
            analyze_questions(source, folder=Path(folder), name="side.english")
            self.assertEqual(list(Path(folder).iterdir()), [])
        self.assertFalse(Path("side.txt").exists())


class DeliberateAnswers(unittest.TestCase):
    def refused(self, source, part):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn(part, caught.exception.message)

    def test_they_change_nothing(self):
        for top, head in (("Anyone may withdraw.", ""), ("An account's balance may be less than $0.", ""),
                          ("", "    This verb works even when the account is frozen.\n"),
                          ("", "    This verb works even when the amount is less than $0.\n")):
            self.assertEqual(output(ACCOUNT % (top, head)), ["$3"])

    def test_they_cannot_contradict_a_rule(self):
        self.refused(ACCOUNT % ("Nobody may withdraw.\nAnyone may withdraw.", ""), "limits who may withdraw")
        self.refused(ACCOUNT % ("A supervisor has a badge (text).\nAnyone may withdraw.\n"
                                "Only a supervisor may withdraw.", ""), "limits who may withdraw")
        self.refused(ACCOUNT % ("An account's balance is never less than $0.\n"
                                "An account's balance may be less than $0.", ""), "keeps the balance")
        self.refused(ACCOUNT % ("", "    This verb works only when the account is not frozen.\n"
                                    "    This verb works even when the account is frozen.\n"), "cannot work when")

    def test_each_pair_works_alike(self):
        kinds = "An account has a balance (money).\n"
        for word, far, rule in (("less than $0", "low", "never less than $0"),
                                ("more than $100", "high", "never more than $100")):
            said = f"An account's balance may be {word}.\n"
            self.assertEqual(output(kinds + said), [])
            self.refused(kinds + f"An account's balance is {rule}.\n" + said, f"going that {far}")
        for type_, refused, allowed in (("at least 0", "less than 0", "more than 10"),
                                        ("at most 10", "more than 10", "less than 0")):
            card = f"A score is a number that is {type_}.\nA card has a mark (score).\nA card's mark may be %s.\n"
            self.refused(card % refused, "The type of the property")
            self.assertEqual(output(card % allowed), [])
        head = "To work out the fee (number) for an amount (number):\n"
        even = "    This value works even when the amount is less than 0.\n"
        body = "    The answer is the amount.\nSay \"{the fee for 1}\".\n"
        self.assertEqual(output(head + even + body), ["1"])
        self.refused(head + "    This value works only when the amount is more than 0.\n" + even + body,
                     "The value cannot work when")
        self.refused(head + even.replace("value", "verb") + body, 'Write "This value works even when ..."')

    def test_they_close_the_report_items(self):
        asked = {item["question"] for item in missing_guarantees(ACCOUNT % ("", ""))["questions"]}
        self.assertEqual(len(asked), 5)
        source = ACCOUNT % (
            "Anyone may withdraw.\nAn account's balance may be less than $0.",
            "    This verb works even when the account is frozen.\n"
            "    This verb works even when the amount is at most $0.\n"
            "    This verb changes only the account's balance.\n")
        self.assertEqual(missing_guarantees(source)["questions"], [])
        self.assertEqual(unprotected_state(source)["unprotected"], [])

    def test_the_certificate_lists_them_as_choices(self):
        source = ACCOUNT % ("Anyone may withdraw.\nIt is decided that weekends count.\n" + ASK.replace(
            "weekends count toward the deadline", "fees apply"), "")
        certificate = build_certificate(source)
        self.assertEqual([item["sentence"] for item in certificate.choices],
                         ["Anyone may withdraw.", "It is decided that weekends count."])
        self.assertEqual([item["question"] for item in certificate.open_questions], ["fees apply"])
        self.assertIn("These are decisions, not guarantees.", render_certificate(certificate))


class LookAheadInOtherPlacesTests(unittest.TestCase):
    """An option of "Look ahead" that asks an open question is not taken, wherever the "Look ahead" stands."""

    WORLD = """EnglishScript 1.41.
A tray has an amount (number).
There is a tray called Tin whose amount is 0.
It is undecided whether:
  Weekends count.
Until decided:
  Say "wrong".
"""
    LOOK = """  Look 1 step ahead, giving the act (text, if any) and the score (number, if any):
    Option "wait" does nothing.
    Option "go":
      If weekends count:
        Set Tin's amount to 3.
    Score by Tin's amount.
    Search at most 10 states.
"""

    def test_in_an_example(self):
        program = compile_source(self.WORLD + 'Example "Looking":\n' + self.LOOK + '  Expect the act to be "wait".\n')
        self.assertEqual([run.status for run in program.test_report().runs], ["passed"])

    def test_when_the_program_starts(self):
        said = []
        compile_source(self.WORLD + "When the program starts:\n" + self.LOOK
                       + '  Say the act or else "none".\n').run(out=said.append)
        self.assertEqual(said, ["wait"])

    def test_a_suppose_in_an_example_still_may_not_ask(self):
        with self.assertRaisesRegex(EnglishError, "nothing is real"):
            compile_source(self.WORLD + 'Example "Supposing":\n  Suppose:\n    If weekends count:\n'
                           "      Set Tin's amount to 3.\n  Expect Tin's amount to be 0.\n")


if __name__ == "__main__":
    unittest.main()
