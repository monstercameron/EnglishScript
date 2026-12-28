import contextlib
import io
import json
import os
import tempfile
import unittest

from englishscript.__main__ import main
from englishscript._replay import Reports
from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError


KINDS = '''A depot has a vans (number) and a bikes (number).
A depot's vans is never less than 0.
A depot's bikes is never less than 0.
A parcel has a weight (number), a cost (money) and a status (text).
A parcel's cost is never less than $0.
There is a depot called North whose vans is 2 and whose bikes is 5.
There is a parcel called Book whose weight is 1, whose cost is $0 and whose status is "waiting".
There is a parcel called Lamp whose weight is 3, whose cost is $0 and whose status is "waiting".
There is a parcel called Sofa whose weight is 40, whose cost is $0 and whose status is "waiting".
'''

DISPATCH = '''
To dispatch a parcel (parcel) from a depot (depot):
  This verb may be rewritten.
  This verb changes only the parcel's cost, the parcel's status, the depot's vans and the depot's bikes.
  This verb produces no external effects.
  This verb never fails.
  By the end, the parcel's cost is at least $0.
  If the depot's vans is at least 1:
    Subtract 1 from the depot's vans.
    Set the parcel's cost to $12.
    Set the parcel's status to "sent".
  Otherwise:
    Set the parcel's status to "delayed".

A revision called bikes first for dispatch:
  If the parcel's weight is at most 5 and the depot's bikes is at least 1:
    Subtract 1 from the depot's bikes.
    Set the parcel's cost to {bike}.
    Set the parcel's status to "sent".
  Otherwise:
    If the depot's vans is at least 1:
      Subtract 1 from the depot's vans.
      Set the parcel's cost to {van}.
      Set the parcel's status to "sent".
    Otherwise:
      Set the parcel's status to "delayed".

'''

SENT = '''Dispatch Book from North.
Dispatch Lamp from North.
Dispatch Sofa from North.
'''

INSTALL = '''Install bikes first only when, replaying the last {count} calls:
  Let the late count be the number of parcels whose status is "delayed".
  Let the spend be the total cost of all parcels.
  No promise is broken.
  The late count is less than the old late count.
  The spend is at most the old spend.
'''


def program(body=SENT, bike="$2", van="$9", count="1,000", install=INSTALL, kinds=KINDS):
    return kinds + DISPATCH.format(bike=bike, van=van) + body + install.format(count=count)


def run(source, **options):
    said, reports = [], []
    world = compile_source(source).run(out=said.append, reports=reports, **options)
    return world, said, reports


def measured(report):
    return {item["name"]: (item["old"], item["new"]) for item in report["measures"]}


class AcceptanceTests(unittest.TestCase):
    def test_a_revision_that_costs_more_stays_out_and_nothing_changes(self):
        source = program(bike="$8", van="$12") + '''Let current be the active revision of dispatch.
Say current.
Let why be the last rollback reason of dispatch.
Say why.
Say "{Lamp's cost} {North's bikes} {Sofa's status}".
'''
        world, said, reports = run(source)
        self.assertEqual(said[0], "1")
        self.assertEqual(said[1], 'Revision "bikes first" was not accepted: this did not hold: '
                                  '"The spend is at most the old spend."')
        self.assertEqual(said[2], "$12 5 delayed")
        self.assertFalse(reports[0]["accepted"])
        self.assertEqual(measured(reports[0]), {"late count": ("1", "0"), "spend": ("$24", "$28")})

    def test_a_better_revision_is_installed_and_the_past_is_not_rewritten(self):
        source = program() + '''Let current be the active revision of dispatch.
Say current.
Say "{Sofa's status} {North's bikes}".
There is a parcel called Cup whose weight is 1, whose cost is $0 and whose status is "waiting".
Dispatch Cup from North.
Say Cup's cost.
'''
        world, said, reports = run(source)
        self.assertTrue(reports[0]["accepted"])
        self.assertEqual(measured(reports[0]), {"late count": ("1", "0"), "spend": ("$24", "$13")})
        self.assertEqual(said, ["2", "delayed 5", "$2"])


class ReplayedPastTests(unittest.TestCase):
    def test_what_the_program_changed_between_calls_happens_again(self):
        body = '''Dispatch Book from North.
Add 1 to North's vans.
Dispatch Lamp from North.
There is a parcel called Desk whose weight is 30, whose cost is $0 and whose status is "waiting".
Dispatch Desk from North.
Remove Book.
Dispatch Sofa from North.
'''
        install = '''Install bikes first only when, replaying the last {count} calls:
  Let the spend be the total cost of all parcels.
  Let the vans left be North's vans.
  Let the bikes left be North's bikes.
  Let the parcels be the number of parcels.
  No promise is broken.
Say "{{North's vans}} {{North's bikes}} {{the number of parcels}}".
'''
        world, said, reports = run(program(body=body, install=install))
        found = measured(reports[0])
        self.assertEqual(reports[0]["calls_replayed"], 4)
        self.assertEqual(found["spend"], ("$24", "$20"))
        self.assertEqual(found["vans left"], ("0", "1"))
        self.assertEqual(found["bikes left"], ("5", "3"))
        self.assertEqual(found["parcels"], ("3", "3"))
        self.assertEqual(said, ["0 5 3"])

    def test_only_the_last_calls_are_replayed_and_calls_that_never_happened_are_not(self):
        body = '''Dispatch Book from North.
Try:
  Dispatch Lamp from North.
  Fail because "no".
If that fails:
  Say "back".
Suppose:
  Dispatch Lamp from North.
Within an allowance of $1:
  Dispatch Sofa from North.
'''
        _, _, reports = run(program(body=body, count="5"))
        self.assertEqual(reports[0]["calls_replayed"], 2)
        _, _, reports = run(program(count="2"))
        self.assertEqual(reports[0]["calls_replayed"], 2)
        self.assertEqual(reports[0]["calls_asked"], 2)

    def test_with_no_recorded_call_nothing_is_accepted(self):
        _, _, reports = run(program(body=""))
        self.assertFalse(reports[0]["accepted"])
        self.assertEqual(reports[0]["problems"], ["there is no recorded call to replay"])

    def test_a_later_change_that_would_break_a_rule_refuses_the_revision(self):
        install = '''A revision called two vans for dispatch:
  If the depot's vans is at least 2:
    Subtract 2 from the depot's vans.
    Set the parcel's status to "sent".
  Otherwise:
    Set the parcel's status to "delayed".

Install two vans only when, replaying the last 9 calls:
  No promise is broken.
Let current be the active revision of dispatch.
Say current.
'''
        body = "Dispatch Book from North.\nSubtract 1 from North's vans.\n"
        _, said, reports = run(program(body=body, install=install))
        self.assertEqual(said, ["1"])
        self.assertIn('broke the rule "A depot\'s vans is never less than 0."', reports[0]["problems"][0])

    def test_undoing_a_replayed_call_refuses_the_replay(self):
        body = '''To compensate for dispatching a parcel (parcel) from a depot (depot):
  Say "recalled".
Do as a step called "one":
  Dispatch Book from North.
Undo the step called "one".
'''
        with self.assertRaisesRegex(EnglishError, 'made a call of "dispatch" and was undone'):
            run(program(body=body))


class ReplayedVariableTests(unittest.TestCase):
    def test_a_verb_that_changes_a_variable_is_refused_by_name_and_not_by_a_crash(self):
        source = ('Let total be 0.\nTo count a step (number):\n  This verb may be rewritten.\n'
                  '  This verb changes only total.\n  This verb produces no external effects.\n'
                  '  This verb never fails.\n  By the end, the step is the step.\n  Set total to total + the step.\n'
                  'Verify a revision called doubled for count:\n  Set total to total + the step + the step.\n'
                  'Count 1.\nInstall doubled only when, replaying the last 5 calls:\n  No promise is broken.\n')
        with self.assertRaisesRegex(EnglishError, "only stored properties of things"):
            compile_source(source)


class SameResultTests(unittest.TestCase):
    def test_two_ways_of_writing_one_change_are_not_different(self):
        source = ('A depot has a vans (number) and a trips (number).\nThere is a depot called North whose vans is 5 '
                  'and whose trips is 0.\nTo send from a depot (depot):\n  This verb may be rewritten.\n'
                  '  This verb changes only the depot\'s vans and the depot\'s trips.\n'
                  '  This verb produces no external effects.\n  This verb never fails.\n'
                  '  By the end, the depot\'s vans is the depot\'s vans.\n  Subtract 1 from the depot\'s vans.\n'
                  '  Add 1 to the depot\'s trips.\nA revision called reordered for send:\n'
                  '  Set the depot\'s trips to the depot\'s trips + 1.\n'
                  '  Set the depot\'s vans to the depot\'s vans - 1.\nSend from North.\n'
                  'Install reordered only when, replaying the last 5 calls:\n  No promise is broken.\n')
        reports = Reports()
        compile_source(source).run(out=lambda text: None, reports=reports)
        [report] = reports
        self.assertEqual((report["accepted"], report["cases_changed"], report["things"]), (True, 0, []))


class AnswerTests(unittest.TestCase):
    PRICE = '''To price a weight (number), giving (number):
  This verb may be rewritten.
  This verb works only when the weight is at least 0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least 0.
  The answer is the weight.
A revision called double for price:
  The answer is the weight * 2.
'''

    def test_the_answers_of_the_replayed_calls_can_be_compared(self):
        source = self.PRICE + '''Price 3 and let first be the result.
Price 4 and let second be the result.
Install double only when, replaying the last 10 calls:
  Let given be the total of the answers.
  Given is more than the old given.
  The total of the answers is more than the total of the old answers.
Price 5 and let third be the result.
Say third.
'''
        _, said, reports = run(source)
        self.assertEqual(measured(reports[0]), {"given": ("7", "14")})
        self.assertEqual(said, ["10"])

    def test_a_report_cannot_show_answers_worked_out_from_private_data(self):
        source = '''A patient has a private weight (number).
There is a patient called Ann whose weight is 61.
''' + self.PRICE + '''Price Ann's weight and let first be the result.
Install double only when, replaying the last 10 calls:
  Let given be the total of the answers.
  Given is at least the old given.
'''
        with self.assertRaisesRegex(EnglishError, "a replay report that shows each call") as caught:
            compile_source(source)
        self.assertIn('install the revision without replaying, as "Install <revision>."', caught.exception.message)

    def test_the_advice_for_private_data_works(self):
        source = '''A patient has a private weight (number).
There is a patient called Ann whose weight is 61.
''' + self.PRICE + '''Price Ann's weight and let first be the result.
Install double.
Price Ann's weight and let second be the result.
Say "done".
'''
        lines = []
        compile_source(source).run(out=lines.append)
        self.assertEqual(lines, ["done"])


class AnswerNameTests(unittest.TestCase):
    def test_a_variable_called_answers_makes_the_answers_ambiguous(self):
        source = "Let answers be a list of 1 and 2.\n" + AnswerTests.PRICE + """Price 3 and let first be the result.
Install double only when, replaying the last 10 calls:
  The total of the answers is more than 1.
"""
        with self.assertRaisesRegex(EnglishError, "could mean your"):
            compile_source(source)


class RefusalTests(unittest.TestCase):
    def refused(self, source, message):
        with self.assertRaisesRegex(EnglishError, message):
            compile_source(source)

    def test_private_information_opinions_and_things_cannot_be_measures(self):
        secret = KINDS + "A clerk has a private code (number).\nThere is a clerk called Kim whose code is 4.\n"
        install = "Install bikes first only when, replaying the last {count} calls:\n  {line}\n"
        for line, message in (("Let hidden be Kim's code.", "private information"),
                              ("Kim's code is 4.", "private information"),
                              ("Let chosen be North.", "not a thing")):
            self.refused(program(kinds=secret, install=install.replace("{line}", line)), message)
        self.refused(program(install='Ask the model "How many?" and let n (number) be the reply.\n'
                                     "Install bikes first only when, replaying the last {count} calls:\n"
                                     "  North's vans is less than n.\n"), "An opinion cannot decide")

    def test_the_block_says_what_must_be_true(self):
        self.refused(program(install="Install bikes first only when, replaying the last {count} calls:\n"
                                     "  Let g be North's vans.\n"), "Say what must be true")
        self.refused(program(count="0"), "at least 1")

    def test_old_values_belong_to_conditions(self):
        self.refused(program(install="Install bikes first only when, replaying the last {count} calls:\n"
                                     "  Let g be North's vans.\n  Let h be the old g.\n  h is g.\n"), "old g")

    def test_a_measure_cannot_hide_a_name_the_program_uses(self):
        install = "Install bikes first only when, replaying the last {count} calls:\n  Let g be North's vans.\n  g is the old g.\n"
        for taken in ("g", "old g"):
            self.refused(program(install=f"Let {taken} be 1.\n" + install), "already")

    def test_a_program_that_waits_cannot_replay(self):
        self.refused(program(body=SENT + "Wait 1 second.\n"), "waits or does things at once")

    def test_calls_inside_another_rewritable_verb_cannot_be_replayed_apart(self):
        caller = SENT + '''To batch a parcel (parcel) from a depot (depot):
  This verb may be rewritten.
  This verb changes only the parcel's cost, the parcel's status, the depot's vans and the depot's bikes.
  This verb produces no external effects.
  This verb never fails.
  By the end, the parcel's cost is at least $0.
  Dispatch the parcel from the depot.
'''
        self.refused(program(body=caller), 'Replay "batch" instead')

    def test_properties_that_expire_cannot_be_replayed(self):
        kinds = "Use structured English.\n" + KINDS.replace(
            "a cost (money) and a status (text).",
            "a cost (money), a status (text) and a forgettable quote (text, if any), expiring after 5 minutes.")
        self.refused(program(kinds=kinds), "properties that expire")

    def test_a_reaction_that_reads_a_changed_value_through_another_kind_is_not_lost(self):
        log = '''A log has a count (number).
There is a log called Diary whose count is 0.
The room of a log is North's vans.
A log is busy when the log's room is 0.
Whenever a log becomes busy:
  Add 1 to the log's count.
'''
        self.refused(KINDS + log + DISPATCH.format(bike="$2", van="$9"),
                     'cannot change values that a "Whenever" or "Keep" sentence follows')


class CommandLineTests(unittest.TestCase):
    def report(self, source, *options):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "depot.english")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(source)
            with open(os.path.join(folder, "fines.english"), "w", encoding="utf-8") as handle:
                handle.write("To work out the fine (money) for a count (number):\n  The answer is $5 * the count.\n")
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                status = main([path, "--check-revisions", *options])
            return status, out.getvalue(), sorted(os.listdir(folder))

    def test_replay_reports_and_shows_and_writes_nothing_else(self):
        source = "Use the fines chapter.\n" + program(
            body=SENT + 'Say "loud".\nWrite "sent" to the file "log.txt".\n',
            install=INSTALL.replace("  No promise", "  Let the owed be the fine for the late count.\n  No promise"))
        status, out, files = self.report(source, "--json")
        self.assertEqual(status, 0)
        replay = json.loads(out)["replays"][0]
        self.assertTrue(replay["accepted"])
        self.assertEqual(measured(replay)["owed"], ("$5", "$0"))
        self.assertEqual(files, ["depot.english", "fines.english"])

    def test_replay_exits_with_1_when_refused_or_when_there_is_nothing_to_report(self):
        status, out, _ = self.report(program(bike="$40", van="$40"))
        self.assertEqual(status, 1)
        self.assertIn("fails: The spend is at most the old spend.", out)
        self.assertIn("Refused; the version in use stays.", out)
        status, out, _ = self.report('Say "hello".\n')
        self.assertEqual((status, out), (1, 'No "Install ... only when, replaying ..." sentence was reached.\n'))


FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "compare_schedulers.english")


def schedulers(**bodies):
    with open(FIXTURE, encoding="utf-8") as handle:
        text = handle.read()
    head, rest = text.split("A revision called light riders", 1)
    tail = "Send Book from North.\n" + rest.split("Send Book from North.\n", 1)[1]
    if bodies:
        revisions = "".join(f"A revision called {name} for send:\n{body}\n" for name, body in bodies.items())
        tail = tail.replace("heavy riders", next(iter(bodies)))
    else:
        revisions = "A revision called light riders" + rest.split("Send Book from North.\n", 1)[0]
    return head + revisions + tail


VAN = '''  Add 3 to the depot's van hour.
  Set the parcel's wait to the depot's van hour.
  Set the parcel's cost to $10.
  If the parcel's wait is at most the parcel's deadline:
    Set the parcel's status to "on time".
  Otherwise:
    Set the parcel's status to "late".
'''
BIKE = VAN.replace("van hour", "bike hour").replace("Add 3", "Add 2").replace("$10", "$3")


def compared(source):
    reports = Reports(compare=True)
    world = compile_source(source).run(out=lambda text: None, reports=reports, testing=True)
    return world, reports[0]


def candidates(report):
    return {entry["revision"]: entry for entry in report["candidates"]}


class CompareTests(unittest.TestCase):
    def command(self, *options):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main([FIXTURE, *options])
        return status, out.getvalue()

    def test_a_better_average_cannot_hide_the_delivery_that_is_now_late(self):
        status, out = self.command("--compare-revisions", "--json")
        self.assertEqual(status, 0)
        payload = json.loads(out)
        self.assertEqual((payload["format"], payload["mode"], payload["evidence"]), (1, "compare", "empirical"))
        self.assertEqual(len(payload["source_sha256"]), 64)
        found = candidates(payload["replays"][0])
        heavy = found["heavy riders"]
        self.assertEqual(measured(heavy)["late count"], ("1", "1"))
        self.assertEqual(measured(heavy)["average wait"], ("7.5", "6"))
        self.assertIn("Sofa's status is late instead of on time", heavy["things"])
        sofa = next(case for case in heavy["cases"] if case["given"]["parcel"] == "Sofa")
        self.assertIn("Sofa's status becomes on time", sofa["current"]["changes"])
        self.assertIn("Sofa's status becomes late", sofa["revision"]["changes"])
        self.assertFalse(heavy["accepted"])
        self.assertTrue(found["light riders"]["accepted"])
        self.assertEqual((heavy["cases_changed"], heavy["calls_completed"]), (3, 4))

    def test_comparing_installs_nothing(self):
        source = schedulers() + '''Let current be the active revision of send.
Say "{current} {Cake's status} {North's van hour} {North's bike hour}".
'''
        said = []
        compile_source(source).run(out=said.append, reports=Reports(compare=True), testing=True)
        self.assertEqual(said, ["1 late 12 0"])
        status, out = self.command("--compare-revisions")
        self.assertEqual(status, 0)
        self.assertIn("Nothing was installed.", out)
        self.assertNotIn("Accepted and installed.", out)

    def test_replay_of_one_revision_also_names_each_call_that_differs(self):
        status, out = self.command("--check-revisions")
        self.assertEqual(status, 1)
        self.assertIn('fails: Every item in the late ones is in the old late ones.', out)
        self.assertIn("call 3 (parcel Sofa, depot North):", out)

    def test_the_order_of_the_versions_changes_nothing(self):
        _, forward = compared(schedulers(one=BIKE, two=VAN))
        _, backward = compared(schedulers(two=VAN, one=BIKE))
        self.assertTrue(forward["same_in_either_order"])
        self.assertTrue(forward["live_state_unchanged"])
        for name in ("one", "two"):
            first, second = dict(candidates(forward)[name]), dict(candidates(backward)[name])
            del first["declared_line"], second["declared_line"]
            self.assertEqual(first, second)

    def test_a_change_taken_back_leaves_the_next_run_as_it_was(self):
        wobble = "  Add 7 to the depot's van hour.\n  Subtract 7 from the depot's van hour.\n" + VAN
        _, report = compared(schedulers(wobble=wobble, plain=VAN))
        for name in ("wobble", "plain"):
            self.assertEqual((candidates(report)[name]["cases_changed"], candidates(report)[name]["things"]), (0, []))

    def test_a_version_that_cannot_finish_stays_in_the_results(self):
        source = schedulers(riders=BIKE, plain=VAN).replace(
            "Send Lamp from North.\n", "Subtract 3 from North's van hour.\nSend Lamp from North.\n")
        _, report = compared(source)
        riders = candidates(report)["riders"]
        self.assertFalse(report["completed"])
        self.assertFalse(riders["completed"])
        self.assertFalse(riders["accepted"])
        self.assertEqual(riders["calls_completed"], 1)
        self.assertIn("before call 2 of 4", riders["problems"][0])
        self.assertTrue(candidates(report)["plain"]["completed"])

    def test_a_version_that_reaches_outside_stops_the_whole_experiment(self):
        for sentence in ('Write "x" to the file "leak.txt".', 'Ask the model "How long?" and let n (number) be the reply.',
                         'Say "sent".'):
            with self.assertRaisesRegex(EnglishError, "no external effects"):
                compile_source(schedulers(reaching=f"  {sentence}\n" + VAN))

    def test_no_recorded_call_is_reported_not_passed(self):
        source = schedulers()
        for name in ("Book", "Lamp", "Sofa", "Cake"):
            source = source.replace(f"Send {name} from North.\n", "")
        _, report = compared(source)
        self.assertFalse(report["completed"])
        self.assertEqual(report["problems"], ["there is no recorded call to replay"])

    def test_a_report_cannot_be_handed_forgettable_data(self):
        source = '''Use structured English.
A patient has a forgettable history (text, if any).
There is a patient called Ann whose history is "asthma".
To echo a word (text), giving (text):
  This verb may be rewritten.
  This verb produces no external effects.
  This verb never fails.
  The answer is the word.

A revision called twice for echo:
  The answer is "{the word}{the word}".

Echo (Ann's history or else "none") and let first be the result.
Install twice only when, replaying the last 10 calls:
  The number of items in the answers is at least 1.
'''
        with self.assertRaisesRegex(EnglishError, "replay report that shows each call"):
            compile_source(source)

    def test_compare_takes_no_other_mode(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main([FIXTURE, "--compare-revisions", "--test"])


if __name__ == "__main__":
    unittest.main()
