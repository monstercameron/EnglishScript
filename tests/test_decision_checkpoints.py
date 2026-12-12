import json
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from englishscript import compile_file
from englishscript._decisions import DecisionError, DecisionStore, Identity
from englishscript.project import load_project


class DecisionCheckpointTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "project.english").write_text(
            'Project Checkpoints.\nVersion 1.0.0.\nThe decision store is "state/approvals".\n',
            encoding="utf-8")
        self.entry = self.root / "main.english"
        self.entry.write_text('Say "ready".\n', encoding="utf-8")
        self.project = load_project(self.root)
        self.now = datetime(2026, 12, 12, 15, tzinfo=timezone.utc)
        self.manager = Identity("company-login", "manager-1")
        self.identities = {"manager-token": self.manager}
        self.secret = b"persistent decision checkpoint key material"

    def store(self):
        return DecisionStore.for_project(
            self.project, self.secret, lambda token: self.identities.get(token),
            actors={"manager": self.manager}, clock=lambda: self.now)

    def program(self, source='Say "ready".\n'):
        self.entry.write_text(source, encoding="utf-8")
        return compile_file(self.entry)

    def test_checkpoint_survives_restart_is_version_pinned_and_idempotent(self):
        program = self.program()
        store = self.store()
        workflow = store.create_workflow(program)
        state = {"chapter": "review", "locals": {"amount": 12, "approved": False}}
        first = store.checkpoint(workflow, program, "after-review", state)
        retry = self.store().checkpoint(workflow, program, "after-review", state)
        self.assertEqual(first, retry)
        state["locals"]["amount"] = 999
        restarted = self.store()
        self.assertEqual(restarted.resume_checkpoint(workflow, program), first)
        self.assertEqual(restarted.resume_checkpoint(workflow, program, "after-review"), first)
        self.assertIsNone(restarted.resume_checkpoint(workflow, program, "missing"))
        with self.assertRaisesRegex(DecisionError, "different state"):
            restarted.checkpoint(workflow, program, "after-review", {"chapter": "changed"})
        with self.assertRaisesRegex(DecisionError, "another program version"):
            restarted.resume_checkpoint(workflow, self.program('Say "changed".\n'))

    def test_checkpoint_state_must_be_finite_json_and_copied(self):
        program = self.program()
        store = self.store()
        workflow = store.create_workflow(program)
        for invalid in ([], {"value": object()}, {"value": float("nan")}):
            with self.subTest(invalid=type(invalid).__name__):
                with self.assertRaisesRegex(DecisionError, "JSON object|finite JSON"):
                    store.checkpoint(workflow, program, "invalid", invalid)
        original = {"rows": [1, 2]}
        store.checkpoint(workflow, program, "copy", original)
        original["rows"].append(3)
        self.assertEqual(store.resume_checkpoint(workflow, program)["state"], {"rows": [1, 2]})

    def test_tampering_and_replayed_checkpoint_events_fail_closed(self):
        program = self.program()
        store = self.store()
        workflow = store.create_workflow(program)
        store.checkpoint(workflow, program, "step-1", {"cursor": 1})
        path = self.root / "state/approvals" / (workflow + ".json")
        original = json.loads(path.read_text(encoding="utf-8"))
        altered = json.loads(json.dumps(original))
        altered["events"][-1]["payload"]["state"]["cursor"] = 2
        path.write_text(json.dumps(altered), encoding="utf-8")
        with self.assertRaisesRegex(DecisionError, "integrity check"):
            self.store().resume_checkpoint(workflow, program)
        path.write_text(json.dumps(original), encoding="utf-8")
        replay = self.store()
        document = replay._read(path)
        replay._append(document, document["events"][-1]["payload"])
        replay._write(path, document)
        with self.assertRaisesRegex(DecisionError, "repeated checkpoint"):
            self.store().resume_checkpoint(workflow, program)

    def test_multiple_decisions_keep_independent_deadlines_and_actor_authority(self):
        program = self.program()
        store = self.store()
        workflow = store.create_workflow(program)
        first = store.request(workflow, program, subject="Purchase A", actor=self.manager,
                              choices=("yes", "no"), deadline=self.now + timedelta(days=1),
                              request_key="purchase-a")
        second = store.request(workflow, program, subject="Purchase B", actor=self.manager,
                               choices=("yes", "no"), deadline=self.now + timedelta(days=3),
                               request_key="purchase-b")
        store.checkpoint(workflow, program, "waiting", {"requests": [first.request_id, second.request_id]})
        self.identities["stale-manager-token"] = Identity("company-login", "manager-old")
        with self.assertRaisesRegex(DecisionError, "named decision maker"):
            store.respond(workflow, first.request_id, program, token=first.token,
                          credential="stale-manager-token", choice="yes")
        self.now += timedelta(days=2)
        with self.assertRaisesRegex(DecisionError, "expired"):
            store.respond(workflow, first.request_id, program, token=first.token,
                          credential="manager-token", choice="yes")
        store.respond(workflow, second.request_id, program, token=second.token,
                      credential="manager-token", choice="no")
        statuses = {item.request_id: item.status for item in self.store().resume(workflow, program)}
        self.assertEqual(statuses, {first.request_id: "timed_out", second.request_id: "decided"})
        self.assertEqual(self.store().resume_checkpoint(workflow, program)["state"]["requests"],
                         [first.request_id, second.request_id])

    def test_timed_out_wait_claims_and_consumes_once_and_checkpoint_reuses_lock(self):
        program = self.program()
        store = self.store()
        workflow = store.create_workflow(program)
        request = store.request(workflow, program, subject="Purchase", actor=self.manager,
                                choices=("yes", "no"), deadline=self.now + timedelta(hours=1),
                                request_key="deadline")
        self.now += timedelta(hours=1)
        self.assertEqual(store.resume(workflow, program)[0].status, "timed_out")
        world = SimpleNamespace(decision_workflow_id=workflow, decision_claims={}, decision_lock=None)
        self.assertIsNone(store.claim_decision(workflow, request.request_id, program, world))
        self.assertEqual(store.claim_decision(workflow, request.request_id, program, world,
                                              consume_timeout=True), "timed out")
        store.checkpoint(workflow, program, "timeout-branch", {"ran": True}, lock=world.decision_lock)
        store.finish_run(world, True)
        self.assertEqual(store.resume(workflow, program)[0].status, "consumed")
        next_world = SimpleNamespace(decision_workflow_id=workflow, decision_claims={}, decision_lock=None)
        with self.assertRaisesRegex(DecisionError, "already been consumed"):
            store.claim_decision(workflow, request.request_id, program, next_world, consume_timeout=True)

    def test_empty_request_key_is_refused(self):
        program = self.program()
        store = self.store()
        workflow = store.create_workflow(program)
        with self.assertRaisesRegex(DecisionError, "must be text and nonempty"):
            store.request(workflow, program, subject="Purchase", actor=self.manager,
                          choices=("yes", "no"), deadline=self.now + timedelta(hours=1),
                          request_key="  ")

    def test_checkpoint_after_take_reuses_the_claimed_workflow_lock(self):
        program = self.program()
        store = self.store()
        workflow = store.create_workflow(program)
        request = store.request(workflow, program, subject="Purchase", actor=self.manager,
                                choices=("yes", "no"), deadline=self.now + timedelta(hours=1))
        store.respond(workflow, request.request_id, program, token=request.token,
                      credential="manager-token", choice="yes")
        world = SimpleNamespace()
        store.bind(world, program, workflow)
        store.claim_decision(workflow, request.request_id, program, world)
        self.addCleanup(store.finish_run, world, False)
        session = store.resumable_session(workflow)
        session.program = program
        session.world = world
        session.state = {"version": 2, "seed": 0, "inputs": [], "suspension": None,
                         "completed_decisions": {request.request_id: "yes"}, "finished": False}
        session._ask = lambda _: "confirmed"
        self.assertEqual(session._answer("Confirm the approval?"), "confirmed")
        store.finish_run(world, False)

    def test_live_question_releases_claim_before_other_actor_responds(self):
        program = self.program()
        store = self.store()
        workflow = store.create_workflow(program)
        first = store.request(workflow, program, subject="First", actor=self.manager,
                              choices=("yes", "no"), deadline=self.now + timedelta(hours=1),
                              request_key="first")
        second = store.request(workflow, program, subject="Second", actor=self.manager,
                               choices=("yes", "no"), deadline=self.now + timedelta(hours=1),
                               request_key="second")
        store.respond(workflow, first.request_id, program, token=first.token,
                      credential="manager-token", choice="yes")
        world = SimpleNamespace()
        store.bind(world, program, workflow)
        session = store.resumable_session(workflow)
        session.program = program
        session.world = world
        session.state = {"version": 2, "seed": 0, "inputs": [], "suspension": None,
                         "completed_decisions": {first.request_id: "yes"}, "finished": False}
        asked = threading.Event()
        answer = threading.Event()

        def ask(_):
            asked.set()
            if not answer.wait(3):
                raise TimeoutError("the response stayed blocked by the question")
            return "confirmed"

        session._ask = ask

        def run_question():
            store.claim_decision(workflow, first.request_id, program, world)
            try:
                return session._answer("Confirm the approval?")
            finally:
                if world.decision_lock is not None:
                    store.finish_run(world, False)

        with ThreadPoolExecutor(max_workers=1) as workers:
            future = workers.submit(run_question)
            if not asked.wait(2):
                self.fail(f"the question did not start: {future.exception(timeout=1)!r}")
            self.assertEqual(store.respond(workflow, second.request_id, program, token=second.token,
                                           credential="manager-token", choice="yes"), "yes")
            answer.set()
            self.assertEqual(future.result(timeout=3), "confirmed")

    def test_resumable_session_lease_is_nonblocking_cross_process_and_does_not_block_response(self):
        source = '''Use the decisions library.
Request approval for "Purchase" from "manager" with "Approve?" within 1 hour as "lease-test".
Let request id be the current approval request id.
Ask "Why?" and let reason (text) be the reply.
Wait for the decision on the request id.
Say "Finished {reason}.".
'''
        program = self.program(source)
        store = self.store()
        workflow = store.create_workflow(program)
        asked = threading.Event()
        release_ask = threading.Event()
        outputs = []

        def ask(_):
            asked.set()
            if not release_ask.wait(5):
                raise TimeoutError("the lease test did not release the question")
            return "needed"

        def run_workflow():
            return program.run(out=outputs.append, ask=ask, session=store.resumable_session(workflow))

        with ThreadPoolExecutor(max_workers=1) as workers:
            run_future = workers.submit(run_workflow)
            self.assertTrue(asked.wait(3))
            lease_path = self.root / "state/approvals" / (workflow + ".run.lock")
            child_code = (
                "from englishscript._decisions import _FileLock; from pathlib import Path; import sys; "
                "lock = _FileLock(Path(sys.argv[1])); acquired = lock.acquire(blocking=False); "
                "print('acquired' if acquired else 'busy', flush=True); "
                "lock.__exit__(None, None, None) if acquired else None"
            )
            child = subprocess.run([sys.executable, "-c", child_code, str(lease_path)],
                                   cwd=Path(__file__).resolve().parents[1], capture_output=True,
                                   text=True, timeout=5)
            self.assertEqual(child.returncode, 0, child.stderr)
            self.assertEqual(child.stdout.strip(), "busy")
            with self.assertRaisesRegex(DecisionError, "already running"):
                program.run(session=store.resumable_session(workflow))
            request, = store.resume(workflow, program)
            self.assertEqual(store.respond(workflow, request.request_id, program, token=request.token,
                                            credential="manager-token", choice="approved"), "approved")
            release_ask.set()
            run_future.result(timeout=5)

        lease = store.acquire_run_lease(workflow)
        store.release_run_lease(lease)

    def test_resumable_run_lease_releases_after_bind_or_finish_failure(self):
        blocked = self.program('''Use the decisions library.
Write "once" to the file "saves/blocked.txt".
''')
        blocked_workflow = self.store().create_workflow(blocked)
        with self.assertRaisesRegex(DecisionError, "cannot be replayed safely"):
            blocked.run(session=self.store().resumable_session(blocked_workflow))
        lease = self.store().acquire_run_lease(blocked_workflow)
        self.store().release_run_lease(lease)

        program = self.program('Say "complete".\n')
        workflow = self.store().create_workflow(program)
        store = self.store()
        session = store.resumable_session(workflow)

        def fail_finish(*_args, **_kwargs):
            raise RuntimeError("finish failed")

        store.finish_run = fail_finish
        with self.assertRaisesRegex(RuntimeError, "finish failed"):
            program.run(session=session)
        lease = self.store().acquire_run_lease(workflow)
        self.store().release_run_lease(lease)


if __name__ == "__main__":
    unittest.main()
