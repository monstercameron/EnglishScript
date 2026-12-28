import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript.__main__ import main
from englishscript.describe import analyze_questions, build_certificate

KINDS = """A return has a calendar count (number) and a working count (number).
A return can be timely.
A return can be late.
A return can be referred.
"""
AGE = """It is undecided how to work out the age (number) of a return:
    By calendar days, use the return's calendar count.
    By working days, use the return's working count.
"""
UNTIL = """Until decided, if they disagree:
    Now the return is referred.
    Say "To a reviewer: {the return's calendar count}".
"""
JUDGE = """To judge a return:
    If the age of the return is at most 30:
        Now the return is timely.
    Otherwise:
        Now the return is late.
"""
CASES = ((25, 19), (30, 22), (45, 33), (31, 23))
OPEN = KINDS + AGE + UNTIL


def case(calendar, working):
    return f"Let day{calendar} be a new return whose calendar count is {calendar} " \
           f"and whose working count is {working}.\n"


def judged():
    source = "".join(case(*counts) + f"Judge day{counts[0]}.\n" for counts in CASES)
    for calendar, _ in CASES:
        for state in ("timely", "late", "referred"):
            source += f'If day{calendar} is {state}:\n    Say "{calendar} {state}".\n'
    return source


def decided(way):
    return f"It is decided that the age of a return is worked out by {way}.\n"


def output(source, folder=None):
    lines = []
    compile_source(source, folder=folder).run(out=lines.append)
    return lines


def referrals(source):
    return compile_source(source).run(out=lambda text: None).referrals


class Ways(unittest.TestCase):
    def refused(self, source, *parts):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        said = caught.exception.message + " " + (caught.exception.hint or "")
        for part in parts:
            self.assertIn(part, said)

    def test_only_a_disagreement_waits(self):
        self.assertEqual(output(OPEN + JUDGE + judged()),
                         ["To a reviewer: 31", "25 timely", "30 timely", "45 late", "31 referred"])

    def test_one_sentence_picks_a_way(self):
        clear = ["25 timely", "30 timely", "45 late"]
        for way, close in (("calendar days", "late"), ("working days", "timely")):
            for source in (OPEN + decided(way), KINDS + AGE + decided(way)):
                self.assertEqual(output(source + JUDGE + judged()), [*clear, f"31 {close}"])

    def test_a_value_used_outside_a_condition_has_to_agree(self):
        note = 'To note a return:\n    Say "{the age of the return}".\n'
        self.assertEqual(output(OPEN + note + case(31, 31) + "Note day31.\n"), ["31"])
        self.assertEqual(output(OPEN + note + case(31, 23) + "Note day31.\n"), ["To a reviewer: 31"])

    def test_adjectives_and_counts_are_decisions_too(self):
        stale = 'A return is stale when the age of it is more than 30.\n'
        looked = stale + case(31, 23) + "Say the number of stale returns.\nSay \"after\".\n"
        self.assertEqual(output(OPEN + looked), ["To a reviewer: 31", "after"])

    def test_the_run_says_why_each_case_was_referred(self):
        found, = referrals(OPEN + JUDGE + judged())
        self.assertEqual(found["question"], "It is undecided how to work out the age of a return.")
        self.assertEqual(found["holds"], {"by calendar days": "no", "by working days": "yes"})
        self.assertEqual(found["values"], {"calendar days": "31", "working days": "23"})
        self.assertEqual(found["about"], {"return": "return 4"})
        self.assertEqual(found["asked_line"], 12)

    def test_the_command_writes_the_referrals(self):
        with tempfile.TemporaryDirectory() as folder:
            program, report = Path(folder, "returns.english"), Path(folder, "referrals.json")
            program.write_text(OPEN + JUDGE + judged(), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main([str(program), "--write-referrals", str(report)]), 0)
            self.assertEqual(len(json.loads(report.read_text(encoding="utf-8"))["referrals"]), 1)

    def test_two_open_questions_are_tried_together(self):
        fee = """It is undecided how to work out the fee (number) of a return:
    By the day, use the age of the return.
    By the piece:
        Let total be 40.
        The answer is total.
Until decided, if they disagree:
    Say "fee referred".
To charge a return:
    If the fee of the return is more than 30:
        Say "big".
    Otherwise:
        Say "small".
"""
        for counts, expected in (((45, 33), "big"), ((31, 23), "To a reviewer: 31")):
            self.assertEqual(output(OPEN + fee + case(*counts) + f"Charge day{counts[0]}.\n"), [expected])
        self.assertEqual(output(OPEN + fee.replace("40", "4") + case(45, 33) + "Charge day45.\n"), ["fee referred"])

    def test_a_way_that_fails_is_unresolved(self):
        source = OPEN.replace("use the return's working count.", "use 1 / (the return's working count - 23).")
        self.assertEqual(output(source + JUDGE + case(31, 23) + "Judge day31.\n"), ["To a reviewer: 31"])

    def test_only_a_named_handler_catches_it(self):
        run = OPEN + JUDGE + case(31, 23) + 'Try:\n    Judge day31.\n%s\n    Say "caught".\n'
        self.assertEqual(output(run % "If that fails:"), ["To a reviewer: 31"])
        self.assertEqual(output(run % "If that fails because of an open question:"), ["caught"])

    def test_the_form_is_checked(self):
        self.refused(KINDS + AGE, "Until decided, if they disagree:")
        self.refused(KINDS + AGE + UNTIL.replace(", if they disagree", ""), "Until decided, if they disagree:")
        self.refused(KINDS + AGE.replace("    By working days, use the return's working count.\n", "") + UNTIL,
                     "at least two ways")
        self.refused(OPEN + decided("weeks"), 'no way called "weeks"', "calendar days, working days")
        self.refused(OPEN + decided("calendar days") + decided("working days"), "decided twice")
        self.refused(OPEN + "It is decided that the ages are worked out by calendar days.\n", "goes by that name")
        self.refused(KINDS + "A dragon has a wingspan (number).\n" + AGE
                     + UNTIL.replace("the return's calendar count", "the dragon's wingspan"), "speak of the dragon")

    def test_ways_reach_nothing_outside_and_nothing_private(self):
        head = "It is undecided how to work out the note (text):\n"
        tail = '    By rule, use "a".\nUntil decided, if they disagree:\n    Say "x".\n'
        self.refused(head + '    By file, use the text of the file "x.txt".\n' + tail, "outside the program")
        self.refused("""A patient has a private age (number) and a count (number).
It is undecided how to work out the score (number) of a patient:
    By age, use the patient's age.
    By count, use the patient's count.
Until decided, if they disagree:
    Say "x".
""", "private")

    def test_what_cannot_wait_is_refused(self):
        self.refused("EnglishScript 1.29.\n" + OPEN + JUDGE + case(31, 23) + "Suppose:\n    Judge day31.\n",
                     'Inside "Suppose:" nothing is real')
        self.refused(OPEN + "A return is stale when the age of it is more than 30.\n"
                     "Whenever a return becomes stale:\n    Say \"stale\".\n", "cannot tell when to react")
        self.refused(OPEN + JUDGE.replace("To judge a return:\n", "To judge a return:\n    This verb never fails.\n"),
                     "cannot be promised never to fail")
        self.refused(OPEN.replace("A return can be timely.\n", "A return can be timely.\nA return also has a limit "
                                  "(number).\n") + "Keep each return's limit as the age of it.\n",
                     "keeps something in step")

    def test_a_chapter_shares_the_ways(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "policy.english").write_text(OPEN + JUDGE, encoding="utf-8")
            source = "Use the policy chapter.\n" + case(31, 23) + "Judge day31.\nSay \"after\".\n"
            self.assertEqual(output(source, Path(folder)), ["To a reviewer: 31", "after"])

    def test_questions_show_where_the_ways_part(self):
        found, = [item for item in analyze_questions(OPEN + JUDGE)
                  if item["check"] == "undecided_question"]
        self.assertEqual(found["question"], "It is undecided how to work out the age of a return.")
        self.assertEqual(found["ways"], ["calendar days", "working days"])
        self.assertIn('"judge" is used on a return whose calendar count is', found["detail"])
        self.assertIn("By calendar days: the return is late. By working days: the return is timely.", found["detail"])
        self.assertIn("worked out by calendar days.", found["detail"])

    def test_the_certificate_tells_open_from_chosen(self):
        self.assertEqual([item["question"] for item in build_certificate(OPEN + JUDGE).open_questions],
                         ["how to work out the age of a return"])
        chosen = build_certificate(OPEN + decided("working days") + JUDGE)
        self.assertEqual(chosen.open_questions, [])
        self.assertEqual([item["sentence"] for item in chosen.choices], [decided("working days").strip()])


FEE = "It is undecided how to work out the fee (money) for an order (money):\n"
NOT_BELOW = "    This value works only when the order is at least $0.\n"
AT_MOST = "    By the end, the answer is at most $5.\n"
FLAT = "    By flat, use $1.\n"
WHOLE = "    By whole, use the order.\n"
COUNTED = """    By counted:
        Let total be $0.
        Repeat 3 times:
            Each time round, total is at least $0 and total is at most $30.
            If total is less than $20:
                Set total to total + $10.
        The answer is total.
"""
AGREEING = 'Until decided, if they disagree:\n    Say "A person decides.".\n'
ASKED = 'If the fee for $5 is at most $5:\n    Say "fine".\n'
PICK = "It is decided that the fee is worked out by {}.\n"


class WayPromises(unittest.TestCase):
    refused = Ways.refused

    def test_every_open_way_keeps_the_promises(self):
        capped = "    By capped:\n        If the order is more than $5:\n            The answer is $5.\n" \
                 "        The answer is the order.\n"
        self.assertEqual(output(FEE + NOT_BELOW + AT_MOST + FLAT + capped + AGREEING + ASKED), ["fine"])

    def test_a_way_that_breaks_a_promise_is_named_whichever_it_is(self):
        for ways in (FLAT + WHOLE, WHOLE + FLAT):
            self.refused(FEE + AT_MOST + ways + AGREEING + ASKED, "If the fee is worked out by whole:",
                         "by the end")
        for ways in (FLAT + COUNTED, COUNTED + FLAT):
            self.refused(FEE + AT_MOST + ways + AGREEING + ASKED, "If the fee is worked out by counted:",
                         "it breaks")

    def test_once_decided_only_the_chosen_way_must_keep_it(self):
        source = FEE + AT_MOST + FLAT + WHOLE + AGREEING + ASKED
        self.assertEqual(output(source + PICK.format("flat")), ["fine"])
        with self.assertRaises(EnglishError) as caught:
            compile_source(source + PICK.format("whole"))
        self.assertNotIn("If the fee", caught.exception.message)

    def test_a_caller_may_rely_on_what_is_promised(self):
        bill = "To work out the bill (money) for an order (money):\n    By the end, the answer is at most ${}.\n" \
               "    The answer is (the fee for the order) * 2.\n"
        source = FEE + AT_MOST + FLAT + "    By two, use $2.\n" + AGREEING
        compile_source(source + bill.format(10))
        self.refused(source + bill.format(9), "can't tell")

    def test_every_open_way_meets_what_it_calls(self):
        big = "To work out the big fee (money) for an order (money):\n" \
              "    This value works only when the order is at least $100.\n    The answer is the order - $100.\n"
        ways = FEE + FLAT + "    By big, use the big fee for the order.\n" + AGREEING + ASKED
        self.refused(big + ways, "If the fee is worked out by big:", "at least $100")
        self.assertEqual(output(big + ways + PICK.format("flat")), ["fine"])

    def test_the_condition_is_asked_at_the_call(self):
        self.refused(FEE + NOT_BELOW + FLAT + WHOLE + AGREEING + ASKED.replace("for $5", "for ($0 - $5)"),
                     "works only when")

    def test_what_stays_refused(self):
        self.refused(FEE + FLAT + AT_MOST + WHOLE + AGREEING, "Promises go above the ways")
        self.refused(FEE + "    This value never fails.\n" + FLAT + WHOLE + AGREEING, "can be promised")
        self.refused(FEE + "    On success, the answer is $1.\n" + FLAT + WHOLE + AGREEING, "can be promised")
        member = "A member has a confidential balance (money).\n" \
                 "It is undecided how to work out the fee (money) for a member (member):\n"
        for promise in ("    By the end, the answer is at most the member's balance.\n",
                        "    This value works only when the member's balance is at least $0.\n"):
            self.refused(member + promise + FLAT + "    By two, use $2.\n" + AGREEING, "private")

    def test_the_certificate_does_not_vouch_for_one_way_alone(self):
        for way, guaranteed in (("    By two, use $2.\n", ["By the end, the answer is at most $5."]), (WHOLE, [])):
            certificate = build_certificate(FEE + AT_MOST + FLAT + way + AGREEING + ASKED)
            self.assertEqual([item["claim"] for item in certificate.unconditional], guaranteed)


if __name__ == "__main__":
    unittest.main()
