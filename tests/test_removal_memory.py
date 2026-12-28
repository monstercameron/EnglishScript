import contextlib
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript.__main__ import main
from englishscript._memory import replay, replay_safety_reason
from englishscript.describe import explain_why, semantic_diff, simulate_removal

GUARD = 'If Claim\'s approval count is less than 2:\n  Set advice to "no".\n'
INCIDENT = '''A refund has an amount (number) and an approval count (number).
There is a refund called Claim whose amount is 900 and whose approval count is 1.
Let the payout be 0.

Ask the model "Should this refund be paid?" and let advice (text) be the reply.
''' + GUARD + '''If advice is "yes":
  Set the payout to Claim's amount.
In every case, the payout is 0 because "One approver paid out a large refund." [verified by "incident.jsonl"].
Say "Paid {the payout}.".
For example, the payout is 0.
'''
UNGUARDED = INCIDENT.replace(GUARD, "").replace(
    'In every case, the payout is 0 because "One approver paid out a large refund." [verified by "incident.jsonl"].\n', "")
ANSWER = '{"kind":"ask","question":"Should this refund be paid?","state":null,"answer":"yes"}\n'
FEE = '''A refund has an amount (number) and a note (text).
Let the limit be 500.
To work out the fee (number) of a refund:
  If the refund's amount is more than the limit:
    The answer is the refund's amount + 1.
  The answer is 0.
Set the limit to 4.
'''


def line_of(source, start):
    return next(number for number, line in enumerate(source.splitlines(), 1) if line.startswith(start))


class Project(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.path = self.folder / "refund.english"
        self.path.write_text(INCIDENT, encoding="utf-8")
        (self.folder / "incident.jsonl").write_text(ANSWER, encoding="utf-8")

    def cli(self, *arguments):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main([str(self.path), *arguments]), 0)
        return out.getvalue()


class RemovalTests(Project):
    def test_a_recorded_incident_comes_back_without_its_guard(self):
        report = simulate_removal(INCIDENT, line_of(INCIDENT, "If Claim"), folder=self.folder, name=str(self.path))
        incident, = report["incidents"]
        self.assertTrue(incident["returns"])
        self.assertEqual(incident["before"]["output"], ["Paid 0."])
        self.assertEqual(incident["after"]["output"], ["Paid 900."])
        self.assertEqual(incident["after"]["broken_examples"], ["For example, the payout is 0."])
        self.assertEqual([promise["new_status"] for promise in report["flipped_promises"]], ["fails"])
        self.assertEqual(self.path.read_text(encoding="utf-8"), INCIDENT)

    def test_the_command_prints_what_the_incident_would_do(self):
        told = self.cli("--what-if-removed", str(line_of(INCIDENT, "If Claim")))
        self.assertIn("Incident incident.jsonl with the lines finishes and says: Paid 0.", told)
        self.assertIn("Incident incident.jsonl without them finishes and says: Paid 900.", told)

    def test_an_unrelated_line_leaves_the_incident_as_it_was(self):
        source = INCIDENT + 'Say "Done.".\nLet spare be 1.\n'
        report = simulate_removal(source, line_of(source, "Let spare"), folder=self.folder, name=str(self.path))
        self.assertIsNone(report["incidents"][0]["change"])

    def test_removing_a_limit_of_a_verb_is_listed(self):
        source = '''To greet a count (number):
  This verb works only when the count is more than 0.
  This verb asks no model.
  Say "Hello.".
Greet 3.
'''
        for line, effect in ((2, "accepts calls it used to refuse"), (3, "may reach further outside the program")):
            with self.subTest(line=line):
                item, = simulate_removal(source, line)["loosened"]
                self.assertEqual((item["verb"], item["effect"]), ("greet", effect))

    def test_removing_an_authority_rule_or_a_property_rule_is_listed(self):
        source = '''A manager is a kind of person.
A person has a level (number).
A person's level is never less than 0.
To refund:
  Say "Refunded.".
Only a manager may refund.
'''
        self.assertEqual(simulate_removal(source, 3)["loosened"][0]["effect"], "is no longer refused")
        self.assertEqual(simulate_removal(source, 6)["loosened"][0]["effect"], "may be used by more actors")

    def test_a_changed_worked_out_value_comes_with_an_example(self):
        changed, = simulate_removal(FEE, 4)["changed_values"]
        self.assertEqual(changed["name"], "fee")
        self.assertNotEqual(changed["witness"]["old_value"], changed["witness"]["new_value"])

    def test_a_value_that_reads_the_world_equals_itself(self):
        same, = semantic_diff(FEE, FEE)["compared"]
        self.assertEqual((same["status"], same["method"]), ("equivalent", "symbolic"))
        other, = semantic_diff(FEE, FEE.replace("more than", "at least"))["compared"]
        self.assertEqual(other["status"], "changed")


class ReplayTests(unittest.TestCase):
    def test_programs_with_verbs_and_reactions_can_be_replayed(self):
        program = compile_source('To cheer:\n  Say "Hooray!".\nCheer.\nFor example, 1 is 1.\n')
        self.assertIsNone(replay_safety_reason(program))
        self.assertEqual(replay(program)["output"], ["Hooray!"])

    def test_an_endless_program_is_stopped(self):
        program = compile_source("Let x be 0.\nWhile x is at least 0:\n  Try:\n    Add 1 to x.\n  If that fails:\n    Say x.\n")
        self.assertEqual(replay(program)["status"], "unfinished")

    def test_programs_that_reach_outside_are_refused(self):
        for source in ('Write "x" to the file "a.txt".\n', "Let start be today.\n"):
            with self.subTest(source=source):
                self.assertIn("another run might not do the same", replay_safety_reason(compile_source(source)))


class HistoryTests(Project):
    def git(self, *arguments):
        subprocess.run(["git", "-C", str(self.folder), "-c", "user.name=Writer", "-c", "user.email=writer@example.com",
                        *arguments], check=True, capture_output=True)

    def commit(self, source, message):
        self.path.write_text(source, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def test_why_replays_the_incident_against_the_version_before_the_guard(self):
        self.git("init", "-q")
        self.commit(UNGUARDED, "Pay refunds")
        self.commit(INCIDENT, "Need two approvers")
        line = line_of(INCIDENT, "In every case")
        original = explain_why(INCIDENT, line, folder=self.folder, name=str(self.path))["original"]
        self.assertEqual(original["incident"]["before"]["output"], ["Paid 900."])
        self.assertEqual(original["incident"]["after"]["output"], ["Paid 0."])
        told = self.cli("--why", str(line))
        self.assertIn("The recorded incident then finishes and says: Paid 900.", told)
        self.assertIn("The recorded incident now finishes and says: Paid 0.", told)

    def test_a_line_from_the_first_commit_has_no_earlier_version(self):
        self.git("init", "-q")
        self.commit(INCIDENT, "Start")
        report = json.loads(self.cli("--why", str(line_of(INCIDENT, "In every case")), "--json"))
        self.assertIsNone(report["original"])


if __name__ == "__main__":
    unittest.main()
