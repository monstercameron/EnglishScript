import json
import asyncio
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from englishscript import compile_file
from englishscript._decisions import DecisionError, DecisionStore, Identity
from englishscript.project import load_project


SECRET = b"durable workflow resume tests use this stable key"
MANAGER = Identity("company-login", "manager-1")
NOW = datetime(2026, 12, 12, 15, tzinfo=timezone.utc)
SOURCE = '''Use the decisions library.
Ask "Who is requesting this?" and let requester (text) be the reply.
Say "Starting {requester}.".
Request approval for "First review" from "manager" with "Approve the first review?" within 3 days as "first-review".
Let first id be the current approval request id.
Resolve the decision for the first id.
Let first result be the recorded decision for the first id.
Say "First {first result} for {requester}.".
Ask "Why is this needed?" and let reason (text) be the reply.
Request approval for "Second review" from "manager" with "Approve the second review?" within 3 days as "second-review".
Let second id be the current approval request id.
Wait for the decision on the second id.
Let second result be the recorded decision for the second id.
Say "Done: {requester}; {reason}; {second result}.".
'''


CHILD = r'''import asyncio, json, sys
from datetime import datetime, timezone
from pathlib import Path
from englishscript import compile_file
from englishscript._decisions import DecisionStore, Identity
from englishscript.project import load_project

root, workflow_id = Path(sys.argv[1]), sys.argv[2]
program = compile_file(root / "main.english")
manager = Identity("company-login", "manager-1")
project = load_project(root)
store = DecisionStore.for_project(project, b"durable workflow resume tests use this stable key",
                                  lambda credential: manager if credential == "manager-token" else None,
                                  actors={"manager": manager},
                                  clock=lambda: datetime(2026, 12, 12, 15, tzinfo=timezone.utc))
asked = []
def ask(prompt):
    asked.append(prompt)
    if prompt == "Why is this needed?":
        requests = store.resume(workflow_id, program)
        if requests[0].status != "consumed":
            raise RuntimeError("the first decision lock was held during a live question")
        return "Because it is needed."
    return "Ada"

async def run():
    output = []
    world = await program.run_async(out=output.append, ask=ask,
                                    session=store.resumable_session(workflow_id))
    print(json.dumps({"output": output, "suspended": hasattr(world, "decision_suspended"),
                      "asked": asked}))

asyncio.run(run())
'''


class DecisionResumeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / "project.english").write_text(
            'Project Durable Review.\nVersion 1.0.0.\nThe decision store is "state/approvals".\n'
            'Allow writing the saves folder.\n',
            encoding="utf-8")
        self.entry = self.root / "main.english"
        self.entry.write_text(SOURCE, encoding="utf-8")
        self.program = compile_file(self.entry)
        self.store = DecisionStore.for_project(
            load_project(self.root), SECRET,
            lambda credential: MANAGER if credential == "manager-token" else None,
            actors={"manager": MANAGER}, clock=lambda: NOW)
        self.workflow_id = self.store.create_workflow(self.program)

    def _child(self):
        result = subprocess.run(
            [sys.executable, "-c", CHILD, str(self.root), self.workflow_id],
            cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout.strip().splitlines()[-1])

    def _answer_request(self, request):
        return self.store.respond(self.workflow_id, request.request_id, self.program,
                                  token=request.token, credential="manager-token", choice="approved")

    def test_fresh_processes_replay_inputs_and_two_approval_checkpoints(self):
        first = self._child()
        self.assertTrue(first["suspended"])
        self.assertEqual(first["output"], ["Starting Ada."])
        self.assertEqual(first["asked"], ["Who is requesting this?"])
        first_request, = self.store.resume(self.workflow_id, self.program)
        self._answer_request(first_request)

        second = self._child()
        self.assertTrue(second["suspended"])
        self.assertEqual(second["output"], ["First approved for Ada."])
        self.assertEqual(second["asked"], ["Why is this needed?"])
        requests = self.store.resume(self.workflow_id, self.program)
        second_request = requests[1]
        self.assertEqual(second_request.status, "pending")
        self._answer_request(second_request)

        third = self._child()
        self.assertFalse(third["suspended"])
        self.assertEqual(third["output"], ["Done: Ada; Because it is needed.; approved."])
        self.assertEqual(third["asked"], [])
        self.assertEqual([item.status for item in self.store.resume(self.workflow_id, self.program)],
                         ["consumed", "consumed"])

    def test_resumable_workflow_rejects_file_effects_before_first_execution(self):
        source = '''Use the decisions library.
Write "once" to the file "saves/side-effect.txt".
Request approval for "Review" from "manager" with "Approve?" within 3 days as "file-review".
Let request id be the current approval request id.
Wait for the decision on the request id.
'''
        self.entry.write_text(source, encoding="utf-8")
        program = compile_file(self.entry)
        workflow_id = self.store.create_workflow(program)
        self.workflow_id = workflow_id
        (self.root / "saves").mkdir()
        target = self.root / "saves/side-effect.txt"
        with self.assertRaisesRegex(DecisionError, "reads or writes files, which cannot be replayed safely"):
            program.run(session=self.store.resumable_session(workflow_id))
        self.assertFalse(target.exists())

        helper_source = '''Use the decisions library.
To record the side effect:
  Write "once" to the file "saves/side-effect.txt".
Record the side effect.
Request approval for "Review" from "manager" with "Approve?" within 3 days as "helper-review".
Let request id be the current approval request id.
Wait for the decision on the request id.
'''
        self.entry.write_text(helper_source, encoding="utf-8")
        helper_program = compile_file(self.entry)
        helper_workflow = self.store.create_workflow(helper_program)
        with self.assertRaisesRegex(DecisionError, "reads or writes files, which cannot be replayed safely"):
            helper_program.run(session=self.store.resumable_session(helper_workflow))
        self.assertFalse(target.exists())

    def test_unrecorded_reads_and_scheduling_are_refused_before_any_output(self):
        for action in ('Say today.', 'Say the text of the file "saves/report.txt".',
                       'Judge "Ready?" about "report" and let confidence (percent) be the chance.',
                       'Wait for 1 second.'):
            with self.subTest(action=action):
                self.entry.write_text('Use the decisions library.\nSay "Starting".\n' + action + '\n',
                                      encoding="utf-8")
                program = compile_file(self.entry)
                workflow_id = self.store.create_workflow(program)
                written = []
                with self.assertRaisesRegex(DecisionError, "cannot be replayed safely"):
                    program.run(out=written.append, session=self.store.resumable_session(workflow_id))
                self.assertEqual(written, [])

    def test_replay_turns_output_back_on_at_a_new_question_after_interruption(self):
        source = '''Use the decisions library.
Ask "Who?" and let requester (text) be the reply.
Say "Welcome {requester}.".
Ask "Why?" and let reason (text) be the reply.
Say "Reason given was {reason}.".
Request approval for "Review" from "manager" with "Approve?" within 3 days as "interrupted-review".
Let request id be the current approval request id.
Wait for the decision on the request id.
'''
        self.entry.write_text(source, encoding="utf-8")
        program = compile_file(self.entry)
        workflow_id = self.store.create_workflow(program)

        written = []

        async def interrupted_run():
            prompts = []

            def ask(prompt):
                prompts.append(prompt)
                if len(prompts) == 1:
                    return "Ada"
                raise RuntimeError("process interrupted")

            await program.run_async(out=written.append, ask=ask, session=self.store.resumable_session(workflow_id))

        with self.assertRaisesRegex(RuntimeError, "process interrupted"):
            asyncio.run(interrupted_run())
        self.assertEqual(written, ["Welcome Ada."])

        output = []

        async def resumed_run():
            world = await program.run_async(
                out=output.append,
                ask=lambda prompt: "a replacement",
                session=self.store.resumable_session(workflow_id))
            return world

        world = asyncio.run(resumed_run())
        self.assertIsNotNone(world.decision_suspended)
        self.assertEqual(output, ["Reason given was a replacement."])

    def test_replay_does_not_repeat_output_after_an_interrupted_approval_run(self):
        source = '''Use the decisions library.
Request approval for "pay" from "manager" with "ok?" within 3 days as "pay".
Let request id be the current approval request id.
Wait for the decision on the request id.
Say "paid".
Say "done".
'''
        self.entry.write_text(source, encoding="utf-8")
        program = compile_file(self.entry)
        workflow_id = self.store.create_workflow(program)
        first = []
        world = program.run(out=first.append, session=self.store.resumable_session(workflow_id))
        self.assertIsNotNone(world.decision_suspended)
        request, = self.store.resume(workflow_id, program)
        self.store.respond(workflow_id, request.request_id, program, token=request.token,
                           credential="manager-token", choice="approved")

        delivered = []

        def fail_on_done(text):
            if text == "done":
                raise RuntimeError("interrupted after approval")
            delivered.append(text)

        with self.assertRaisesRegex(RuntimeError, "interrupted after approval"):
            program.run(out=fail_on_done, session=self.store.resumable_session(workflow_id))
        self.assertEqual(delivered, ["paid"])
        checkpoint = self.store.resume_checkpoint(workflow_id, program)
        self.assertIsNone(checkpoint["state"]["suspension"])
        self.assertEqual(checkpoint["state"]["outputs"], ["paid"])

        retried = []
        program.run(out=retried.append, session=self.store.resumable_session(workflow_id))
        self.assertEqual(retried, ["done"])


if __name__ == "__main__":
    unittest.main()
