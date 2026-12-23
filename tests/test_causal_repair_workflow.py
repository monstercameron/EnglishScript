import asyncio
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from englishscript import _patches, compile_source
from englishscript._causal_repair import (
    IrreversibleEffect,
    RepairEvent,
    TraceObserver,
    plan_repair,
)
from tests.test_causal_repair import allow, make_world, patch_field


REVERSIBLE_PROGRAM = '''An order has an amount (number).
An order can be reserved.
There is an order called First whose amount is 50.
There is an order called Second whose amount is 20.
To reserve an order:
  Now the order is reserved.
  Add 50 to the order's amount.
Reserve First.
Set Second's amount to 30.
'''

OUTPUT_PROGRAM = '''An order has an amount (number).
An order can be charged.
An order can be refunded.
There is an order called First whose amount is 50.
There is an order called Second whose amount is 20.
To charge an order:
  Now the order is charged.
  Add 50 to the order's amount.
  Say "Receipt sent".
To record cancellation:
  Now First is refunded.
Charge First.
Set Second's amount to 30.
'''


class CausalRepairProposalTests(unittest.TestCase):
    def run_causes(self, source, *args):
        repo = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            program_path = root / "case.english"
            program_path.write_text(source, encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, "-m", "englishscript", "causes", str(program_path), *args],
                cwd=repo,
                capture_output=True,
                text=True,
                check=False,
            )
            return proc.returncode, proc.stdout, proc.stderr

    def test_propose_repair_previews_reversible_verb_and_refuses_incomplete_or_conflict(self):
        code, stdout, stderr = self.run_causes(
            REVERSIBLE_PROGRAM, "--event", "3", "--propose-repair", "--json"
        )
        self.assertEqual(code, 0, stdout + stderr)
        self.assertEqual(json.loads(stdout)["status"], "provenance_incomplete")

        code, stdout, stderr = self.run_causes(
            REVERSIBLE_PROGRAM, "--event", "3", "--propose-repair", "--assume-complete", "--json"
        )
        self.assertEqual(code, 0, stdout + stderr)
        proposal = json.loads(stdout)
        self.assertTrue(proposal["read_only"])
        self.assertEqual(proposal["status"], "unverified_preview")
        self.assertEqual(proposal["causal_cone"], ["trace-3", "trace-4", "trace-5"])
        self.assertEqual([a["event"] for a in proposal["reversible_actions"]], ["trace-5", "trace-4"])
        self.assertEqual(proposal["compensation_handoffs"], [])

        conflicting = REVERSIBLE_PROGRAM + "Set First's amount to 200.\n"
        code, stdout, stderr = self.run_causes(
            conflicting, "--event", "3", "--propose-repair", "--assume-complete", "--json"
        )
        self.assertEqual(code, 0, stdout + stderr)
        refused = json.loads(stdout)
        self.assertEqual(refused["status"], "refused_conflict")
        self.assertEqual(refused["reversible_actions"], [])

    def test_mixed_cone_offers_both_reversals_and_compensations_when_all_outside_effects_are_compensated(self):
        code, stdout, stderr = self.run_causes(
            OUTPUT_PROGRAM, "--event", "3", "--propose-repair", "--assume-complete", "--json"
        )
        self.assertEqual(code, 0, stdout + stderr)
        uncompensated = json.loads(stdout)
        self.assertEqual(uncompensated["status"], "needs_compensation")
        self.assertEqual(uncompensated["reversible_actions"], [])
        self.assertEqual(len(uncompensated["compensation_handoffs"]), 1)
        self.assertEqual(uncompensated["compensation_handoffs"][0]["status"],
                         "no_compensator_declared_manual_review_required")

        code, stdout, stderr = self.run_causes(
            OUTPUT_PROGRAM, "--event", "3", "--propose-repair", "--assume-complete",
            "--compensate", "9=record cancellation", "--json"
        )
        self.assertEqual(code, 0, stdout + stderr)
        mixed = json.loads(stdout)
        self.assertEqual(mixed["status"], "reverse_and_compensate")
        self.assertEqual([a["event"] for a in mixed["reversible_actions"]], ["trace-5", "trace-4"])
        self.assertEqual(len(mixed["compensation_handoffs"]), 1)
        self.assertEqual(mixed["compensation_handoffs"][0]["compensator"], "record cancellation")
        self.assertEqual(mixed["compensation_handoffs"][0]["status"],
                         "declared_compensator_requires_human_approval")
        self.assertFalse(mixed["compensation_handoffs"][0]["executed"])

    def test_plan_repair_reverses_internal_delta_alongside_compensated_outside_effect(self):
        world, account = make_world()
        patch = patch_field(world, account, "balance", 20)
        event = RepairEvent("approval", patch, (
            IrreversibleEffect("receipt", "Receipt emailed", "Send refund notice"),
        ))
        plan = plan_repair(world, "approval", (event,), caller_asserts_complete=True)
        self.assertEqual(plan.status, "reverse_and_compensate")
        self.assertEqual(len(plan.inverse_actions), 1)
        self.assertEqual(len(plan.compensation_handoffs), 1)
        _patches.apply(world, plan.inverse_actions[0].patch, authorize=allow)
        self.assertEqual(account.fields["balance"], 10)

    def test_traced_verb_with_repeated_field_writes_reverses_and_preserves_unrelated_order(self):
        source = (
            "An order has an amount (number).\n"
            "An order can be reserved.\n"
            "There is an order called First whose amount is 50.\n"
            "There is an order called Second whose amount is 20.\n"
            "To reserve an order:\n"
            "  Now the order is reserved.\n"
            "  Add 20 to the order's amount.\n"
            "  Add 30 to the order's amount.\n"
            "Reserve First.\n"
            "Set Second's amount to 30.\n"
        )
        observer = TraceObserver(classify_internal=lambda item: True)
        program = compile_source(source)

        async def run():
            world = await program.run_async(
                out=observer.observe_output,
                err=lambda *_: None,
                trace=observer,
                on_world=observer.bind_world,
                simulated=True,
            )
            observer.finish(world)
            return world

        world = asyncio.run(run())
        reserve_call = next(item for item in observer.observations if item.sentence == "Reserve First.")
        plan = observer.plan_repair(reserve_call.event_id, caller_asserts_complete=True)
        self.assertEqual(plan.status, "unverified_preview")
        self.assertEqual(len(plan.inverse_actions), 3)
        for action in plan.inverse_actions:
            _patches.apply(world, action.patch, authorize=allow)
        self.assertEqual(world.named["first"].fields["amount"], 50)
        self.assertNotIn("reserved", world.named["first"].marks)
        self.assertEqual(world.named["second"].fields["amount"], 30)

    def test_reactive_program_propose_repair_explains_assume_complete_and_proposes_cone(self):
        source = '''An order has a total (number).
An order can be approved.
An order can be flagged.
An order can be refunded.
There is an order called Order1042 whose total is 100.
Whenever an order becomes approved:
  Now the order is flagged.
  Add 25 to the order's total.
  Say "alert sent".
To record cancellation:
  Now Order1042 is refunded.
Now Order1042 is approved.
'''
        code, stdout, stderr = self.run_causes(source, "--event", "3", "--propose-repair")
        self.assertEqual(code, 0, stdout + stderr)
        self.assertIn("provenance_incomplete", stdout)
        self.assertIn("--assume-complete", stdout)
        self.assertNotIn("could not be safely compiled", stderr)

        code, stdout, stderr = self.run_causes(
            source, "--event", "3", "--propose-repair", "--assume-complete", "--json"
        )
        self.assertEqual(code, 0, stdout + stderr)
        needs = json.loads(stdout)
        self.assertEqual(needs["status"], "needs_compensation")
        self.assertEqual(needs["causal_cone"], ["trace-3", "trace-5", "trace-6", "trace-7"])

        code, stdout, stderr = self.run_causes(
            source, "--event", "3", "--propose-repair", "--assume-complete",
            "--compensate", "9=record cancellation", "--json"
        )
        self.assertEqual(code, 0, stdout + stderr)
        mixed = json.loads(stdout)
        self.assertEqual(mixed["status"], "reverse_and_compensate")
        self.assertEqual([a["event"] for a in mixed["reversible_actions"]], ["trace-6", "trace-5", "trace-3"])
        self.assertEqual(mixed["compensation_handoffs"][0]["compensator"], "record cancellation")

    def test_reactive_property_change_triggers_are_included_in_repair_proposal(self):
        source = '''An order has a total (number).
An order can be flagged.
There is an order called Order1042 whose total is 100.
Whenever an order's total changes:
  Now the order is flagged.
Add 25 to Order1042's total.
'''
        code, stdout, stderr = self.run_causes(
            source, "--event", "3", "--propose-repair", "--assume-complete", "--json"
        )
        self.assertEqual(code, 0, stdout + stderr)
        proposal = json.loads(stdout)
        self.assertEqual(proposal["status"], "unverified_preview")
        self.assertEqual(proposal["causal_cone"], ["trace-3", "trace-5"])
        self.assertEqual([a["event"] for a in proposal["reversible_actions"]], ["trace-5", "trace-3"])


if __name__ == "__main__":
    unittest.main()
