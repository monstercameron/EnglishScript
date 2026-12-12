import unittest
import asyncio
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from englishscript import EnglishError, compile_file, compile_source
from englishscript._decision_wait import wait_for_decision
from englishscript._decisions import DecisionError
from englishscript._decisions import DecisionStore, Identity
from englishscript.project import load_project


class FakeStore:
    def __init__(self, status, choice=None):
        self.request = SimpleNamespace(request_id="request-1", deadline="2026-12-15T15:00:00+00:00",
                                       status=status)
        self.choice = choice
        self.resumed = []
        self.claimed = []

    def resume(self, workflow_id, program):
        self.resumed.append((workflow_id, program))
        return (self.request,)

    def claim_decision(self, workflow_id, request_id, program, *, consume_timeout=False):
        self.claimed.append((workflow_id, request_id, program, consume_timeout))
        if self.request.status == "consumed":
            raise DecisionError("this decision has already been consumed")
        return self.choice


class FakeSession:
    def __init__(self):
        self.resumed = []

    def replay_decision(self, request_id):
        return None

    def resume_at_decision(self, request_id, outcome):
        self.resumed.append((request_id, outcome))


class DecisionWaitTests(unittest.TestCase):
    def world(self, status, choice=None):
        world = SimpleNamespace(decision_store=FakeStore(status, choice), decision_workflow_id="workflow-1",
                                program=object(), decision_session=FakeSession())
        return world

    def test_pending_decision_suspends_with_deadline_and_request_checkpoint_state(self):
        from englishscript._decision_resume import DecisionSuspended

        world = self.world("pending")
        with self.assertRaises(DecisionSuspended) as caught:
            wait_for_decision(world, "request-1")
        self.assertEqual(caught.exception.request_id, "request-1")
        self.assertEqual(caught.exception.deadline, "2026-12-15T15:00:00+00:00")
        self.assertEqual(caught.exception.state,
                         {"request_id": "request-1", "deadline": "2026-12-15T15:00:00+00:00"})
        self.assertEqual(world.decision_session.resumed, [])

    def test_approved_and_rejected_choices_resume_the_replay_boundary(self):
        for choice in ("approved", "rejected"):
            with self.subTest(choice=choice):
                world = self.world("decided", choice)
                self.assertEqual(wait_for_decision(world, "request-1"), choice)
                self.assertEqual(world.decision_store.claimed,
                                 [("workflow-1", "request-1", world.program, False)])
                self.assertEqual(world.decision_session.resumed, [("request-1", choice)])

    def test_timeout_is_a_terminal_result_and_resumes_replay_boundary(self):
        world = self.world("timed_out")
        self.assertEqual(wait_for_decision(world, "request-1"), "timed out")
        self.assertEqual(world.decision_store.claimed,
                         [("workflow-1", "request-1", world.program, True)])
        self.assertEqual(world.decision_session.resumed, [("request-1", "timed out")])

    def test_consumed_request_is_not_replayed(self):
        world = self.world("consumed")
        with self.assertRaisesRegex(DecisionError, "already been consumed"):
            wait_for_decision(world, "request-1")

    def test_unknown_request_fails_closed(self):
        world = self.world("pending")
        world.decision_store.resume = lambda *_: ()
        with self.assertRaisesRegex(DecisionError, "unknown decision request"):
            wait_for_decision(world, "missing")


class DecisionWaitIntegrationTests(unittest.TestCase):
    source = '''Use the decisions library.
Request approval for "Laptop purchase" from "manager" with "Approve this purchase?" within 3 days as "purchase-review".
Let the request id be the current approval request id.
Wait for the decision on the request id.
Let the result be the recorded decision for the request id.
Say "Decision: {the result}.".
'''

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / "project.english").write_text(
            'Project Decision Wait.\nVersion 1.0.0.\nThe decision store is "state/approvals".\n',
            encoding="utf-8")
        self.entry = self.root / "main.english"
        self.entry.write_text(self.source, encoding="utf-8")
        self.project = load_project(self.root)
        self.now = datetime(2026, 12, 12, 15, tzinfo=timezone.utc)
        self.manager = Identity("company-login", "manager-1")
        self.identities = {"manager-token": self.manager}
        self.secret = b"persistent decision wait test key material"
        self.program = compile_file(self.entry)

    def store(self):
        return DecisionStore.for_project(
            self.project, self.secret, lambda token: self.identities.get(token),
            actors={"manager": self.manager}, clock=lambda: self.now)

    def test_waiting_refuses_a_public_promise_that_the_verb_changes_nothing(self):
        source = '''Use the decisions library.
To process a request id (text):
  This verb does not change anything.
  Wait for the decision on the request id.
'''
        with self.assertRaisesRegex(EnglishError, "changes nothing"):
            compile_source(source)

    def test_wait_refuses_the_legacy_nonresumable_session_with_a_clear_error(self):
        store = self.store()
        workflow_id = store.create_workflow(self.program)
        with self.assertRaisesRegex(EnglishError, "resumable decision session"):
            self.program.run(session=store.session(workflow_id))
        request, = store.resume(workflow_id, self.program)
        self.assertEqual(request.status, "pending")

    def test_async_entrypoint_can_suspend_without_sleeping(self):
        store = self.store()
        workflow_id = store.create_workflow(self.program)
        world = asyncio.run(self.program.run_async(session=store.resumable_session(workflow_id)))
        self.assertIsNotNone(world.decision_suspended)
        request, = store.resume(workflow_id, self.program)
        self.assertEqual(request.status, "pending")

    def test_two_requests_created_before_two_separate_waits(self):
        source = '''Use the decisions library.
Request approval for "First review" from "manager" with "Approve the first review?" within 3 days as "first-review".
Let the first id be the current approval request id.
Request approval for "Second review" from "manager" with "Approve the second review?" within 3 days as "second-review".
Let the second id be the current approval request id.
Wait for the decision on the first id.
Let the first result be the recorded decision for the first id.
Say "First: {the first result}.".
Wait for the decision on the second id.
Let the second result be the recorded decision for the second id.
Say "Second: {the second result}.".
'''
        self.entry.write_text(source, encoding="utf-8")
        program = compile_file(self.entry)
        store = self.store()
        workflow_id = store.create_workflow(program)
        first_world = program.run(session=store.resumable_session(workflow_id))
        self.assertEqual([item.status for item in store.resume(workflow_id, program)], ["pending", "pending"])
        first_request, second_request = store.resume(workflow_id, program)
        store.respond(workflow_id, first_request.request_id, program, token=first_request.token,
                      credential="manager-token", choice="approved")
        output = []
        second_world = self.store().resumable_session(workflow_id, first_request.request_id)
        suspended = program.run(out=output.append, session=second_world)
        self.assertIsNotNone(suspended.decision_suspended)
        self.assertEqual(output, ["First: approved."])
        self.assertEqual([item.status for item in self.store().resume(workflow_id, program)],
                         ["consumed", "pending"])
        self.store().respond(workflow_id, second_request.request_id, program,
                             token=second_request.token, credential="manager-token", choice="rejected")
        output.clear()
        finished = self.store().resumable_session(workflow_id, second_request.request_id)
        result = program.run(out=output.append, session=finished)
        self.assertFalse(hasattr(result, "decision_suspended"))
        self.assertEqual(output, ["Second: rejected."])
        self.assertEqual([item.status for item in self.store().resume(workflow_id, program)],
                         ["consumed", "consumed"])

    def test_replay_after_interrupted_question_emits_unwritten_output(self):
        source = '''Use the decisions library.
Ask "Who is requesting this?" and let requester (text) be the reply.
Say "Welcome {the requester}.".
Request approval for "Laptop purchase" from "manager" with "Approve this purchase?" within 3 days as "interrupted-review".
Let the request id be the current approval request id.
Wait for the decision on the request id.
'''
        self.entry.write_text(source, encoding="utf-8")
        program = compile_file(self.entry)
        store = self.store()
        workflow_id = store.create_workflow(program)
        observed = []

        def interrupted_output(text):
            if text == "Welcome Ada.":
                raise OSError("output interrupted")
            observed.append(text)

        with self.assertRaisesRegex(OSError, "output interrupted"):
            program.run(out=interrupted_output, ask=lambda _: "Ada",
                       session=store.resumable_session(workflow_id))
        self.assertEqual(observed, [])
        output = []
        world = self.store().resumable_session(workflow_id)
        resumed = program.run(out=output.append, ask=lambda _: self.fail("saved reply should be replayed"),
                              session=world)
        self.assertIsNotNone(resumed.decision_suspended)
        self.assertEqual(output, ["Welcome Ada."])

    def test_same_request_key_cannot_authorize_two_actions_in_one_run(self):
        source = '''Use the decisions library.
Repeat 2 times:
  Request approval for "pay $100" from "manager" with "ok?" within 1 day as "pay".
  Let the request id be the current approval request id.
  Wait for the decision on the request id.
  Say "paid".
'''
        self.entry.write_text(source, encoding="utf-8")
        program = compile_file(self.entry)
        store = self.store()
        workflow_id = store.create_workflow(program)
        first = program.run(session=store.resumable_session(workflow_id))
        self.assertIsNotNone(first.decision_suspended)
        request, = store.resume(workflow_id, program)
        store.respond(workflow_id, request.request_id, program, token=request.token,
                      credential="manager-token", choice="approved")
        output = []
        with self.assertRaisesRegex(EnglishError, "request key.*already been used"):
            program.run(out=output.append,
                        session=self.store().resumable_session(workflow_id, request.request_id))
        self.assertEqual(output, ["paid"])
        requests = self.store().resume(workflow_id, program)
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0].status, "consumed")

    def test_take_decision_with_output_is_supported_in_a_resumable_session(self):
        source = '''Use the decisions library.
Let the request id be the current approval request id.
Take the decision for the request id.
Let the result be the recorded decision for the request id.
Say "Decision: {the result}.".
'''
        self.entry.write_text(source, encoding="utf-8")
        program = compile_file(self.entry)
        store = self.store()
        workflow_id = store.create_workflow(program)
        request = store.request(workflow_id, program, subject="Review", actor=self.manager,
                                choices=("approved", "rejected"), deadline=self.now + timedelta(days=1),
                                prompt="Approve?")
        store.respond(workflow_id, request.request_id, program, token=request.token,
                      credential="manager-token", choice="approved")
        output = []
        program.run(out=output.append,
                    session=store.resumable_session(workflow_id, request.request_id))
        self.assertEqual(output, ["Decision: approved."])
        self.assertEqual(self.store().resume(workflow_id, program)[0].status, "consumed")

    def test_take_decision_does_not_wait_while_request_is_pending(self):
        source = '''Use the decisions library.
Let the request id be the current approval request id.
Take the decision for the request id.
Say "continued".
'''
        self.entry.write_text(source, encoding="utf-8")
        program = compile_file(self.entry)
        store = self.store()
        workflow_id = store.create_workflow(program)
        request = store.request(workflow_id, program, subject="Review", actor=self.manager,
                                choices=("approved", "rejected"), deadline=self.now + timedelta(days=1),
                                prompt="Approve?")
        output = []
        program.run(out=output.append,
                    session=store.resumable_session(workflow_id, request.request_id))
        self.assertEqual(output, ["continued"])
        self.assertEqual(store.resume(workflow_id, program)[0].status, "pending")

    def test_pending_request_suspends_then_authenticated_decision_replays_once(self):
        store = self.store()
        workflow_id = store.create_workflow(self.program)
        output = []
        first_world = self.program.run(out=output.append, session=store.resumable_session(workflow_id))
        self.assertIsNotNone(first_world.decision_suspended)
        self.assertEqual(output, [])
        request, = store.resume(workflow_id, self.program)
        self.assertEqual(request.status, "pending")
        self.assertEqual(datetime.fromisoformat(request.deadline), self.now + timedelta(days=3))
        store.respond(workflow_id, request.request_id, self.program, token=request.token,
                      credential="manager-token", choice="approved")
        output.clear()
        restarted = self.store()
        world = self.program.run(out=output.append,
                                 session=restarted.resumable_session(workflow_id, request.request_id))
        self.assertEqual(output, ["Decision: approved."])
        self.assertFalse(hasattr(world, "decision_suspended"))
        self.assertEqual(self.store().resume(workflow_id, self.program)[0].status, "consumed")
        output.clear()
        with self.assertRaisesRegex(EnglishError, "workflow has already completed"):
            self.program.run(out=output.append,
                             session=self.store().resumable_session(workflow_id, request.request_id))
        self.assertEqual(output, [])

    def test_expired_request_resumes_as_timed_out_and_is_consumed_once(self):
        store = self.store()
        workflow_id = store.create_workflow(self.program)
        self.program.run(session=store.resumable_session(workflow_id))
        request, = store.resume(workflow_id, self.program)
        self.now += timedelta(days=3)
        output = []
        world = self.store().resumable_session(workflow_id, request.request_id)
        result = self.program.run(out=output.append, session=world)
        self.assertEqual(output, ["Decision: timed out."])
        self.assertFalse(hasattr(result, "decision_suspended"))
        self.assertEqual(self.store().resume(workflow_id, self.program)[0].status, "consumed")
        with self.assertRaisesRegex(EnglishError, "workflow has already completed"):
            self.program.run(session=self.store().resumable_session(workflow_id, request.request_id))


if __name__ == "__main__":
    unittest.main()
