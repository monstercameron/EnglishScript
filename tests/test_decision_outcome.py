import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from englishscript import EnglishError, compile_file, compile_source, lint
from englishscript._decisions import DecisionError, DecisionStore, Identity
from englishscript.project import load_project

START = """Use the decisions library.
A purchase has a cost (money).
There is a purchase called Laptop whose cost is $900.
To approve a purchase (purchase) by a manager (text):
  Request approval for "{the purchase's name} for {the purchase's cost}" from the manager with "Approve this purchase?" within 3 days as "review of {the purchase's name}".
  Wait for the decision on the current approval request id and let the outcome be the decision.
"""
SOURCE = START + """  Depending on the outcome:
    For approved:
      Say "Buying {the purchase's name}.".
    For rejected:
      Say "Purchase declined.".
    For timed out:
      Say "Referred to the regional manager.".
Approve Laptop by "manager".
"""


class DecisionOutcomeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "project.english").write_text(
            'Project Purchases.\nVersion 1.0.0.\nThe decision store is "state/approvals".\n', encoding="utf-8")
        self.entry = self.root / "main.english"
        self.entry.write_text(SOURCE, encoding="utf-8")
        self.now = datetime(2026, 12, 12, 15, tzinfo=timezone.utc)
        self.manager = Identity("company-login", "manager-1")
        self.other = Identity("company-login", "clerk-7")
        self.workflow = self.store().create_workflow(compile_file(self.entry))

    def store(self):
        people = {"manager-token": self.manager, "clerk-token": self.other}
        return DecisionStore.for_project(load_project(self.root), b"a stable key for these outcome tests", people.get,
                                         actors={"manager": self.manager}, clock=lambda: self.now)

    def go_on(self):
        output, store = [], self.store()
        world = compile_file(self.entry).run(out=output.append, session=store.resumable_session(self.workflow))
        return output, hasattr(world, "decision_suspended")

    def respond(self, choice, credential="manager-token"):
        store, program = self.store(), compile_file(self.entry)
        request, = store.resume(self.workflow, program)
        store.respond(self.workflow, request.request_id, program, token=request.token, credential=credential,
                      choice=choice)
        return request

    def test_a_program_goes_on_days_later_with_the_answer(self):
        for choice, said in (("approved", "Buying Laptop."), ("rejected", "Purchase declined.")):
            with self.subTest(choice):
                self.workflow = self.store().create_workflow(compile_file(self.entry))
                self.assertEqual(self.go_on(), ([], True))
                self.assertEqual(self.go_on(), ([], True))
                self.now += timedelta(days=2)
                self.assertEqual(self.respond(choice).subject, "Laptop for $900")
                self.assertEqual(self.go_on(), ([said], False))

    def test_no_answer_in_time_is_an_outcome_of_its_own(self):
        self.assertEqual(self.go_on(), ([], True))
        self.now += timedelta(days=4)
        self.assertEqual(self.go_on(), (["Referred to the regional manager."], False))

    def test_only_the_named_person_can_answer(self):
        self.go_on()
        with self.assertRaises(DecisionError):
            self.respond("approved", credential="clerk-token")
        self.assertEqual(self.go_on(), ([], True))

    def test_a_waiting_run_keeps_to_the_program_it_started_with(self):
        self.go_on()
        self.entry.write_text(SOURCE.replace("Buying", "Ordering"), encoding="utf-8")
        with self.assertRaisesRegex((DecisionError, EnglishError), "program"):
            self.go_on()

    def test_a_verb_that_does_what_cannot_be_repeated_is_refused_before_it_starts(self):
        for sentence in ('Ask the model "Why?" and let reason (text) be the reply.', "Wait for 1 second."):
            with self.subTest(sentence):
                self.entry.write_text(START + f"  {sentence}\nApprove Laptop by \"manager\".\n", encoding="utf-8")
                self.workflow = self.store().create_workflow(compile_file(self.entry))
                with self.assertRaisesRegex(DecisionError, "cannot be replayed safely"):
                    self.go_on()

    def test_a_forgotten_outcome_is_pointed_out(self):
        problems = lint(SOURCE.replace('    For timed out:\n      Say "Referred to the regional manager.".\n', ""))
        self.assertTrue(any("timed out" in problem.message for problem in problems), problems)

    def test_the_outcome_is_one_of_the_three(self):
        with self.assertRaises(EnglishError):
            compile_source(START + '  If the outcome is maybe:\n    Say "x".\n')


if __name__ == "__main__":
    unittest.main()
