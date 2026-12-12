import json
import threading
from concurrent.futures import ThreadPoolExecutor
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from englishscript import EnglishError, compile_file
from englishscript._decisions import DecisionError, DecisionStore, Identity
from englishscript.project import load_project


class Clock:
    def __init__(self):
        self.value = datetime(2026, 12, 12, 15, tzinfo=timezone.utc)

    def __call__(self):
        return self.value


class DecisionStoreTests(unittest.TestCase):
    source = 'Say "ready".\n'
    changed_source = 'Say "reviewed".\n'
    secret = b"test-only persistent decision key material"
    manager = Identity("company-login", "employee-42")

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / "project.english").write_text(
            'Project Procurement.\nVersion 1.0.0.\nThe decision store is "state/approvals".\n',
            encoding="utf-8")
        self.entry = self.root / "main.english"
        self.entry.write_text(self.source, encoding="utf-8")
        self.project = load_project(self.root)
        self.clock = Clock()
        self.identities = {"signed-manager-credential": self.manager}
        self.authenticate_calls = []
        self.authenticate = lambda credential: self.identities.get(credential)

    def store(self):
        return DecisionStore.for_project(self.project, self.secret, self.authenticate,
                                         actors={"manager": self.manager}, clock=self.clock)

    def program(self, source=None):
        self.entry.write_text(source or self.source, encoding="utf-8")
        return compile_file(self.entry)

    def workflow_with_request(self):
        store = self.store()
        program = self.program()
        workflow_id = store.create_workflow(program)
        request = store.request(workflow_id, program, subject="Laptop purchase",
                                actor=self.manager, choices=("approved", "rejected"),
                                prompt="Approve this laptop?", deadline=self.clock.value + timedelta(days=3))
        return workflow_id, request, program

    def test_within_is_a_link_between_roles_and_remains_available_in_names(self):
        program = self.program('''Let the cost within budget be 2.
To review a quote (number) within a period (time):
  Say "{the quote} in {the period / 1 hour} hours".
Review the cost within budget within 2 days.
''')
        output = []
        program.run(out=output.append)
        self.assertEqual(output, ["2 in 48 hours"])

    def test_project_entry_persists_request_and_authenticated_response_after_restart(self):
        workflow_id, request, program = self.workflow_with_request()
        self.assertTrue((self.root / "state/approvals" / (workflow_id + ".json")).is_file())
        restarted = self.store()
        pending = restarted.resume(workflow_id, program)
        self.assertEqual([(item.request_id, item.status) for item in pending], [(request.request_id, "pending")])
        self.assertEqual(restarted.respond(workflow_id, request.request_id, program,
                                           token=request.token, credential="signed-manager-credential",
                                           choice="approved"), "approved")
        replayed = self.store().resume(workflow_id, program)[0]
        self.assertEqual(replayed.status, "decided")
        self.assertEqual(replayed.choice, "approved")
        self.assertEqual(replayed.answered_by, self.manager)
        self.assertIsNotNone(replayed.answered_at)
        document = json.loads((self.root / "state/approvals" / (workflow_id + ".json")).read_text())
        self.assertTrue(document["events"][-1]["payload"]["user_confirmed"])

    def test_authored_program_requests_then_reads_in_a_separate_invocation(self):
        source = '''Use the decisions library.
Let the request id be the current approval request id.
If the request id is "":
  Request approval for "Laptop purchase" from "manager" with "Approve this purchase?" within 3 days as "purchase-review-2026".
Otherwise:
  Take the decision for the request id.
  Let the decision be the recorded decision for the request id.
  Let the repeated decision be the recorded decision for the request id.
  If the decision is nothing:
    Say "Approval is pending."
  Otherwise:
    Say "Decision: {decision}; again: {repeated decision}."
'''
        self.entry.write_text(source, encoding="utf-8")
        program = compile_file(self.entry)
        store = self.store()
        workflow_id = store.create_workflow(program)
        output = []
        program.run(out=output.append, session=store.session(workflow_id))
        self.assertEqual(output, [])
        program.run(out=output.append, session=store.session(workflow_id))
        self.assertEqual(output, [])
        document = json.loads((self.root / "state/approvals" / (workflow_id + ".json")).read_text())
        request_events = [event for event in document["events"] if event["payload"]["type"] == "request"]
        self.assertEqual(len(request_events), 1)
        request = store.resume(workflow_id, program)[0]
        self.assertEqual(request.status, "pending")
        self.assertEqual(datetime.fromisoformat(request.deadline), self.clock.value + timedelta(days=3))
        store.respond(workflow_id, request.request_id, program, token=request.token,
                      credential="signed-manager-credential", choice="approved")
        output.clear()
        world = program.run(out=output.append, session=store.session(workflow_id, request.request_id))
        self.assertEqual(output, ["Decision: approved; again: approved."])
        self.assertEqual(world.decision_workflow_id, workflow_id)
        replayed = store.resume(workflow_id, program)
        self.assertEqual(len(replayed), 1)
        self.assertEqual(replayed[0].status, "consumed")
        document = json.loads((self.root / "state/approvals" / (workflow_id + ".json")).read_text())
        request_events = [event for event in document["events"] if event["payload"]["type"] == "request"]
        self.assertEqual(len(request_events), 1)
        output.clear()
        with self.assertRaisesRegex(EnglishError, "already been consumed"):
            program.run(out=output.append, session=store.session(workflow_id, request.request_id))
        self.assertEqual(output, [])

    def test_authored_program_requires_a_host_created_workflow(self):
        self.entry.write_text('Use the decisions library.\n', encoding="utf-8")
        program = compile_file(self.entry)
        with self.assertRaisesRegex(DecisionError, "host must create"):
            program.run(session=self.store().session())

    def test_failed_program_run_releases_decision_for_retry(self):
        source = '''Use the decisions library.
Let the request id be the current approval request id.
If the request id is "":
  Request approval for "Laptop purchase" from "manager" with "Approve?" within 3 days as "retry-request".
Otherwise:
  Take the decision for the request id.
  Let the decision be the recorded decision for the request id.
  Say "Decision: {decision}."
'''
        self.entry.write_text(source, encoding="utf-8")
        program = compile_file(self.entry)
        store = self.store()
        workflow_id = store.create_workflow(program)
        program.run(session=store.session(workflow_id))
        request = store.resume(workflow_id, program)[0]
        store.respond(workflow_id, request.request_id, program, token=request.token,
                      credential="signed-manager-credential", choice="approved")
        attempts = []
        def fail_after_take(_):
            attempts.append("failed")
            raise OSError("output sink failed")
        with self.assertRaisesRegex(OSError, "output sink failed"):
            program.run(out=fail_after_take, session=store.session(workflow_id, request.request_id))
        self.assertEqual(store.resume(workflow_id, program)[0].status, "decided")
        output = []
        program.run(out=output.append, session=store.session(workflow_id, request.request_id))
        self.assertEqual(output, ["Decision: approved."])
        self.assertEqual(store.resume(workflow_id, program)[0].status, "consumed")

    def test_concurrent_takes_serialize_and_only_successful_run_consumes(self):
        source = '''Use the decisions library.
Let the request id be the current approval request id.
If the request id is "":
  Request approval for "Laptop purchase" from "manager" with "Approve?" within 3 days as "concurrent-request".
Otherwise:
  Take the decision for the request id.
  Let the decision be the recorded decision for the request id.
  Say "Decision: {decision}."
'''
        self.entry.write_text(source, encoding="utf-8")
        program = compile_file(self.entry)
        store = self.store()
        workflow_id = store.create_workflow(program)
        program.run(session=store.session(workflow_id))
        request = store.resume(workflow_id, program)[0]
        store.respond(workflow_id, request.request_id, program, token=request.token,
                      credential="signed-manager-credential", choice="approved")
        first_in_output = threading.Event()
        release_first = threading.Event()
        second_entered_bind = threading.Event()
        original_resume = store.resume
        def observed_resume(*args, **kwargs):
            second_entered_bind.set()
            return original_resume(*args, **kwargs)
        def blocked_output(_):
            first_in_output.set()
            if not release_first.wait(5):
                raise TimeoutError("the test did not release the first run")
        def first_run():
            return program.run(out=blocked_output, session=store.session(workflow_id, request.request_id))
        def second_run():
            return program.run(out=lambda _: None, session=store.session(workflow_id, request.request_id))
        with ThreadPoolExecutor(max_workers=2) as workers:
            first = workers.submit(first_run)
            self.assertTrue(first_in_output.wait(2))
            store.resume = observed_resume
            second = workers.submit(second_run)
            self.assertTrue(second_entered_bind.wait(2))
            self.assertFalse(second.done())
            release_first.set()
            first.result(timeout=5)
            with self.assertRaisesRegex(EnglishError, "already been consumed"):
                second.result(timeout=5)
        self.assertEqual(store.resume(workflow_id, program)[0].status, "consumed")

    def test_request_after_take_is_refused_without_self_deadlock_and_releases_claim(self):
        source = "\n".join((
            'Use the decisions library.',
            'Let the request id be the current approval request id.',
            'If the request id is "":',
            '  Request approval for "Laptop purchase" from "manager" with "Approve?" within 3 days as "first-request".',
            'Otherwise:',
            '  Take the decision for the request id.',
            '  Request approval for "Follow up" from "manager" with "One more?" within 1 day as "second-request".',
        ))
        self.entry.write_text(source, encoding="utf-8")
        program = compile_file(self.entry)
        store = self.store()
        workflow_id = store.create_workflow(program)
        program.run(session=store.session(workflow_id))
        request = store.resume(workflow_id, program)[0]
        store.respond(workflow_id, request.request_id, program, token=request.token,
                      credential="signed-manager-credential", choice="approved")
        with self.assertRaisesRegex(EnglishError, "cannot be requested after taking"):
            program.run(session=store.session(workflow_id, request.request_id))
        self.assertEqual(store.resume(workflow_id, program)[0].status, "decided")

    def test_explicit_end_status_controls_claim_commit(self):
        for status, consumed in ((0, True), (7, False)):
            with self.subTest(status=status):
                source = "\n".join((
                    'Use the decisions library.',
                    'Let the request id be the current approval request id.',
                    'If the request id is "":',
                    f'  Request approval for "Laptop purchase" from "manager" with "Approve?" within 3 days as "end-{status}".',
                    'Otherwise:',
                    '  Take the decision for the request id.',
                    f'  End the program with status {status}.',
                ))
                self.entry.write_text(source, encoding="utf-8")
                program = compile_file(self.entry)
                store = self.store()
                workflow_id = store.create_workflow(program)
                program.run(session=store.session(workflow_id))
                request = store.resume(workflow_id, program)[0]
                store.respond(workflow_id, request.request_id, program, token=request.token,
                              credential="signed-manager-credential", choice="approved")
                world = program.run(session=store.session(workflow_id, request.request_id))
                self.assertEqual(world.exit_status, status)
                self.assertEqual(store.resume(workflow_id, program)[0].status,
                                 "consumed" if consumed else "decided")

    def test_authored_getter_without_host_service_fails_with_a_friendly_error(self):
        self.entry.write_text('''Use the decisions library.
Let the decision be the recorded decision for "request-1".
''', encoding="utf-8")
        program = compile_file(self.entry)
        with self.assertRaisesRegex(EnglishError, "host-configured decision store"):
            program.run()

    def test_authored_take_without_host_service_fails_with_a_friendly_error(self):
        self.entry.write_text('''Use the decisions library.
Take the decision for "request-1".
''', encoding="utf-8")
        program = compile_file(self.entry)
        with self.assertRaisesRegex(EnglishError, "host-configured decision store"):
            program.run()

    def test_authored_request_refuses_a_negative_native_time_period(self):
        source = '''Use the decisions library.
Request approval for "Laptop purchase" from "manager" with "Approve?" within -1 day as "bad-period".
'''
        self.entry.write_text(source, encoding="utf-8")
        program = compile_file(self.entry)
        store = self.store()
        workflow_id = store.create_workflow(program)
        with self.assertRaisesRegex(EnglishError, "greater than zero"):
            program.run(session=store.session(workflow_id))
        self.assertEqual(store.resume(workflow_id, program), ())

    def test_wrong_authenticated_identity_cannot_answer_and_does_not_append(self):
        workflow_id, request, program = self.workflow_with_request()
        self.identities["other-credential"] = Identity("company-login", "employee-99")
        path = self.root / "state/approvals" / (workflow_id + ".json")
        before = path.read_bytes()
        with self.assertRaisesRegex(DecisionError, "named decision maker"):
            self.store().respond(workflow_id, request.request_id, program, token=request.token,
                                 credential="other-credential", choice="approved")
        self.assertEqual(path.read_bytes(), before)

    def test_duplicate_response_is_refused_after_restart(self):
        workflow_id, request, program = self.workflow_with_request()
        self.store().respond(workflow_id, request.request_id, program, token=request.token,
                             credential="signed-manager-credential", choice="rejected")
        before = (self.root / "state/approvals" / (workflow_id + ".json")).read_bytes()
        with self.assertRaisesRegex(DecisionError, "already been answered"):
            self.store().respond(workflow_id, request.request_id, program, token=request.token,
                                 credential="signed-manager-credential", choice="approved")
        self.assertEqual((self.root / "state/approvals" / (workflow_id + ".json")).read_bytes(), before)

    def test_late_response_records_timeout_once_and_refuses_reply(self):
        workflow_id, request, program = self.workflow_with_request()
        self.clock.value += timedelta(days=3)
        with self.assertRaisesRegex(DecisionError, "expired"):
            self.store().respond(workflow_id, request.request_id, program, token=request.token,
                                 credential="signed-manager-credential", choice="approved")
        events_path = self.root / "state/approvals" / (workflow_id + ".json")
        first = json.loads(events_path.read_text())
        self.assertEqual(first["events"][-1]["payload"]["type"], "timeout")
        with self.assertRaisesRegex(DecisionError, "already been answered"):
            self.store().respond(workflow_id, request.request_id, program, token=request.token,
                                 credential="signed-manager-credential", choice="approved")
        second = json.loads(events_path.read_text())
        self.assertEqual(len(second["events"]), len(first["events"]))
        self.assertEqual(self.store().resume(workflow_id, program)[0].status, "timed_out")

    def test_resume_after_deadline_persists_timeout(self):
        workflow_id, request, program = self.workflow_with_request()
        self.clock.value += timedelta(days=4)
        resumed = self.store().resume(workflow_id, program)
        self.assertEqual(resumed[0].status, "timed_out")
        path = self.root / "state/approvals" / (workflow_id + ".json")
        document = json.loads(path.read_text())
        self.assertEqual(document["events"][-1]["payload"]["type"], "timeout")
        before = path.read_bytes()
        self.assertEqual(self.store().resume(workflow_id, program)[0].status, "timed_out")
        self.assertEqual(path.read_bytes(), before)

    def test_resume_and_response_refuse_changed_program_version(self):
        workflow_id, request, original = self.workflow_with_request()
        newer = self.program(self.changed_source)
        self.assertEqual(self.store().resume(workflow_id, original)[0].status, "pending")
        with self.assertRaisesRegex(DecisionError, "another program version"):
            self.store().resume(workflow_id, newer)
        path = self.root / "state/approvals" / (workflow_id + ".json")
        before = path.read_bytes()
        with self.assertRaisesRegex(DecisionError, "another program version"):
            self.store().respond(workflow_id, request.request_id, newer, token=request.token,
                                 credential="signed-manager-credential", choice="approved")
        self.assertEqual(path.read_bytes(), before)

    def test_compiled_pin_freezes_imported_chapter_content(self):
        chapter = self.root / "rules.english"
        chapter.write_text('Say "old rule".\n', encoding="utf-8")
        self.entry.write_text('Use the rules chapter.\nUse the decisions library.\nSay "ready".\n',
                              encoding="utf-8")
        original = compile_file(self.entry)
        store = self.store()
        workflow_id = store.create_workflow(original)
        chapter.write_text('Say "new rule".\n', encoding="utf-8")
        updated = compile_file(self.entry)
        self.assertEqual(store.resume(workflow_id, original), ())
        with self.assertRaisesRegex(DecisionError, "another program version"):
            store.resume(workflow_id, updated)

    def test_response_token_is_bound_to_request_and_choice_set(self):
        workflow_id, request, program = self.workflow_with_request()
        with self.assertRaisesRegex(DecisionError, "link is not valid"):
            self.store().respond(workflow_id, request.request_id, program, token="forged",
                                 credential="signed-manager-credential", choice="approved")
        with self.assertRaisesRegex(DecisionError, "choice is not available"):
            self.store().respond(workflow_id, request.request_id, program, token=request.token,
                                 credential="signed-manager-credential", choice="cancelled")

    def test_response_token_requires_exact_ascii_text_and_remains_retryable(self):
        workflow_id, request, program = self.workflow_with_request()
        store = self.store()
        for token in (request.token + "Ω", request.token.encode("ascii"), 7):
            with self.subTest(token_type=type(token).__name__):
                with self.assertRaisesRegex(DecisionError, "link is not valid"):
                    store.respond(workflow_id, request.request_id, program, token=token,
                                  credential="signed-manager-credential", choice="approved")
        self.assertEqual(store.respond(workflow_id, request.request_id, program, token=request.token,
                                       credential="signed-manager-credential", choice="approved"), "approved")

    def test_identity_rejects_non_text_fields_without_coercion(self):
        for value in ({"issuer": 42, "subject": "employee"},
                      {"issuer": "login", "subject": True},
                      (42, "employee"), ("login", None)):
            with self.subTest(value=value):
                with self.assertRaises(DecisionError):
                    DecisionStore._identity(value)

    def test_signed_request_cannot_be_replayed_under_another_workflow(self):
        workflow_id, request, program = self.workflow_with_request()
        store = self.store()
        foreign_id = store.create_workflow(program)
        source_path = self.root / "state/approvals" / (workflow_id + ".json")
        foreign_path = self.root / "state/approvals" / (foreign_id + ".json")
        source_document = store._read(source_path)
        foreign_document = store._read(foreign_path)
        request_payload = next(event["payload"] for event in source_document["events"]
                               if event["payload"]["type"] == "request")
        with self.assertRaisesRegex(DecisionError, "not valid|does not belong"):
            store._append(foreign_document, request_payload)
        store._write(foreign_path, {**source_document, "workflow_id": foreign_id})
        with self.assertRaisesRegex(DecisionError, "not valid|does not belong"):
            store.resume(foreign_id, program)

    def test_bad_request_key_does_not_make_the_workflow_unreadable(self):
        workflow_id, request, program = self.workflow_with_request()
        with self.assertRaisesRegex(DecisionError, "key must be text"):
            self.store().request(workflow_id, program, subject="Delivery", actor=self.manager,
                                 choices=("yes", "no"), deadline=self.clock.value + timedelta(days=1),
                                 request_key=5)
        self.assertEqual([r.request_id for r in self.store().resume(workflow_id, program)], [request.request_id])

    def test_malformed_histories_raise_decision_error(self):
        workflow_id, _, program = self.workflow_with_request()
        path = self.root / "state/approvals" / (workflow_id + ".json")
        for malformed in ([], {"workflow_id": workflow_id, "events": [{"payload": []}]},
                          {"workflow_id": workflow_id, "events": [{"sequence": 1,
                           "previous": "0" * 64, "payload": {}, "signature": []}]}):
            with self.subTest(malformed=malformed):
                path.write_text(json.dumps(malformed), encoding="utf-8")
                with self.assertRaises(DecisionError):
                    self.store().resume(workflow_id, program)

    def test_tampered_history_fails_closed(self):
        workflow_id, _, program = self.workflow_with_request()
        path = self.root / "state/approvals" / (workflow_id + ".json")
        document = json.loads(path.read_text())
        document["events"][1]["payload"]["prompt"] = "Tampered"
        path.write_text(json.dumps(document), encoding="utf-8")
        with self.assertRaisesRegex(DecisionError, "integrity check"):
            self.store().resume(workflow_id, program)

    def test_project_store_path_cannot_escape_project_root(self):
        (self.root / "project.english").write_text(
            'Project Procurement.\nVersion 1.0.0.\nThe decision store is "../outside".\n', encoding="utf-8")
        project = load_project(self.root)
        with self.assertRaisesRegex(DecisionError, "inside the project"):
            DecisionStore.for_project(project, self.secret, self.authenticate)


if __name__ == "__main__":
    unittest.main()
