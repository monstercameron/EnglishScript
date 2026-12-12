import json
import hashlib
from fractions import Fraction
from pathlib import Path
import tempfile
import unittest

from englishscript._revision import dispatch_revision, offer_revision, prepare_compiled_program
from englishscript._revision_ledger import RevisionLedger, _canonical, _source_hash
from englishscript.compiler import compile_source
from englishscript.runtime import World


SOURCE = """To calculate discount for a purchase (money), giving (money):
  This verb may be rewritten.
  This verb works only when the purchase is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most 20% of the purchase.
  The answer is 10% of the purchase.

Calculate discount for $600 and let original be the result.
"""

VOLUME = """If the purchase is at least $500:
  The answer is 20% of the purchase.
The answer is 5% of the purchase."""

MULTI_SOURCE = SOURCE + """\nTo calculate rebate for a purchase (money), giving (money):
  This verb may be rewritten.
  This verb works only when the purchase is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most 20% of the purchase.
  The answer is 10% of the purchase.
"""


def make_world():
    program = compile_source(SOURCE)
    world = World(out=lambda _text: None)
    prepare_compiled_program(world, program.compiler)
    return world


def make_multi_world():
    program = compile_source(MULTI_SOURCE)
    world = World(out=lambda _text: None)
    prepare_compiled_program(world, program.compiler)
    return world


class RevisionLedgerTests(unittest.TestCase):
    def test_verified_revisions_and_active_pointer_survive_restart_and_restore(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "revisions.json"
            world = make_world()
            ledger = RevisionLedger(path)
            ledger.load(world)
            offered = offer_revision(world, "calculate discount", VOLUME)
            self.assertIsNone(offered.error)
            ledger.commit(world, (("calculate discount", offered.revision),))

            restarted = make_world()
            reopened = RevisionLedger(path)
            reopened.load(restarted)
            self.assertEqual(restarted.pending_swaps, {})
            self.assertEqual(restarted.code_epoch, 1)
            self.assertEqual(restarted.revisions["calculate discount"].active_rev, 2)
            self.assertEqual(dispatch_revision(restarted, "calculate discount", {"purchase": 600}), Fraction(120))

            reopened.commit(restarted, (("calculate discount", 1),))
            restored = make_world()
            RevisionLedger(path).load(restored)
            self.assertEqual(restored.code_epoch, 2)
            self.assertEqual(restored.revisions["calculate discount"].active_rev, 1)
            self.assertEqual(dispatch_revision(restored, "calculate discount", {"purchase": 600}), Fraction(60))

    def test_tampered_body_is_rejected_without_mutating_live_revisions(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "revisions.json"
            world = make_world()
            ledger = RevisionLedger(path)
            ledger.load(world)
            offered = offer_revision(world, "calculate discount", VOLUME)
            ledger.commit(world, (("calculate discount", offered.revision),))

            data = json.loads(path.read_text(encoding="utf-8"))
            data["slots"]["calculate discount"]["revisions"]["2"]["source"] = "The answer is 10% of the purchase."
            data["slots"]["calculate discount"]["revisions"]["2"]["sha256"] = _source_hash("The answer is 10% of the purchase.")
            path.write_text(json.dumps(data), encoding="utf-8")
            restarted = make_world()
            old_slot = restarted.revisions["calculate discount"]
            old_records = dict(old_slot.revisions)
            old_active = old_slot.active_rev
            with self.assertRaisesRegex(ValueError, "seal|hash"):
                RevisionLedger(path).load(restarted)
            self.assertEqual(old_slot.revisions, old_records)
            self.assertEqual(old_slot.active_rev, old_active)
            self.assertEqual(restarted.code_epoch, 0)

    def test_changed_initial_body_is_rejected_even_with_same_contract(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "revisions.json"
            world = make_world()
            ledger = RevisionLedger(path)
            ledger.load(world)
            offered = offer_revision(world, "calculate discount", VOLUME)
            ledger.commit(world, (("calculate discount", offered.revision),))

            data = json.loads(path.read_text(encoding="utf-8"))
            body = data["slots"]["calculate discount"]["revisions"]["1"]
            body["source"] = "The answer is 5% of the purchase."
            body["sha256"] = _source_hash(body["source"])
            payload = {key: value for key, value in data.items() if key not in {"authentication", "sha256"}}
            data["sha256"] = hashlib.sha256(_canonical(payload)).hexdigest()
            path.write_text(json.dumps(data), encoding="utf-8")

            restarted = make_world()
            old_slot = restarted.revisions["calculate discount"]
            old_records = dict(old_slot.revisions)
            with self.assertRaisesRegex(ValueError, "original"):
                RevisionLedger(path).load(restarted)
            self.assertIs(restarted.revisions["calculate discount"], old_slot)
            self.assertEqual(old_slot.revisions, old_records)

    def test_authenticated_file_rejects_resealed_edits_and_minimum_epoch_rejects_replay(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "revisions.json"
            key = "trusted test secret"
            world = make_world()
            ledger = RevisionLedger(path, secret=key)
            ledger.load(world)
            ledger.commit(world, ())
            old = path.read_bytes()
            offered = offer_revision(world, "calculate discount", VOLUME)
            ledger.commit(world, (("calculate discount", offered.revision),))

            data = json.loads(path.read_text(encoding="utf-8"))
            data["slots"]["calculate discount"]["active"] = 1
            payload = {key_name: value for key_name, value in data.items() if key_name not in {"authentication", "sha256"}}
            data["sha256"] = hashlib.sha256(_canonical(payload)).hexdigest()
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "seal"):
                RevisionLedger(path, secret=key).load(make_world())

            path.write_bytes(old)
            with self.assertRaisesRegex(ValueError, "minimum"):
                RevisionLedger(path, secret=key, minimum_epoch=1).load(make_world())

    def test_stale_concurrent_writer_cannot_overwrite_newer_epoch(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "revisions.json"
            first = make_world()
            first_ledger = RevisionLedger(path)
            first_ledger.load(first)
            first_ledger.commit(first, ())
            stale_world = make_world()
            stale_ledger = RevisionLedger(path)
            stale_ledger.load(stale_world)

            offered = offer_revision(first, "calculate discount", VOLUME)
            first_ledger.commit(first, (("calculate discount", offered.revision),))
            with self.assertRaisesRegex(ValueError, "another session"):
                stale_ledger.commit(stale_world, ())

    def test_public_program_run_loads_committed_revisions_after_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "revisions.json"
            program = compile_source(SOURCE)
            world = program.run(out=lambda _text: None, revision_ledger=RevisionLedger(path))
            offered = offer_revision(world, "calculate discount", VOLUME)
            self.assertIsNone(offered.error)
            world.settle()

            restarted = compile_source(SOURCE).run(
                out=lambda _text: None,
                revision_ledger=RevisionLedger(path),
            )
            self.assertEqual(restarted.code_epoch, 1)
            self.assertEqual(dispatch_revision(restarted, "calculate discount", {"purchase": 600}), Fraction(120))

    def test_very_large_revision_id_fails_closed_without_allocating_a_range(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "revisions.json"
            world = make_world()
            ledger = RevisionLedger(path)
            ledger.load(world)
            ledger.commit(world, ())
            data = json.loads(path.read_text(encoding="utf-8"))
            slot = data["slots"]["calculate discount"]
            slot["revisions"]["1000000000000"] = dict(slot["revisions"]["1"])
            payload = {key_name: value for key_name, value in data.items() if key_name not in {"authentication", "sha256"}}
            data["sha256"] = hashlib.sha256(_canonical(payload)).hexdigest()
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "limit|incomplete"):
                RevisionLedger(path).load(make_world())

    def test_commit_rejects_an_uncertified_record(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "revisions.json"
            world = make_world()
            ledger = RevisionLedger(path)
            ledger.load(world)
            offered = offer_revision(world, "calculate discount", VOLUME)
            slot = world.revisions["calculate discount"]
            slot.revisions[3] = dict(slot.revisions[offered.revision])
            with self.assertRaisesRegex(ValueError, "not verified"):
                ledger.commit(world, (("calculate discount", 3),))
            self.assertFalse(path.exists())

    def test_invalid_second_slot_does_not_partially_replace_live_slots(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "revisions.json"
            ledger = RevisionLedger(path)
            world = make_multi_world()
            ledger.load(world)
            proposed = offer_revision(world, "calculate rebate", VOLUME)
            ledger.commit(world, (("calculate rebate", proposed.revision),))
            data = json.loads(path.read_text(encoding="utf-8"))
            body = data["slots"]["calculate rebate"]["revisions"]["2"]
            body["source"] = "The answer is missing."
            body["sha256"] = _source_hash(body["source"])
            payload = {key_name: value for key_name, value in data.items() if key_name not in {"authentication", "sha256"}}
            data["sha256"] = hashlib.sha256(_canonical(payload)).hexdigest()
            path.write_text(json.dumps(data), encoding="utf-8")

            restarted = make_multi_world()
            old_map = restarted.revisions
            old_slots = {name: (slot, dict(slot.revisions)) for name, slot in old_map.items()}
            with self.assertRaisesRegex(ValueError, "verification"):
                RevisionLedger(path).load(restarted)
            self.assertIs(restarted.revisions, old_map)
            for name, (slot, records) in old_slots.items():
                self.assertIs(restarted.revisions[name], slot)
                self.assertEqual(slot.revisions, records)

    def test_equal_hash_contract_clone_is_rejected_before_any_slot_changes(self):
        from dataclasses import replace

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "revisions.json"
            ledger = RevisionLedger(path)
            world = make_multi_world()
            ledger.load(world)
            ledger.commit(world, ())

            restarted = make_multi_world()
            old_map = restarted.revisions
            old_slots = {name: (slot, dict(slot.revisions)) for name, slot in old_map.items()}
            slot = restarted.revisions["calculate rebate"]
            slot.sealed_contract = replace(slot.sealed_contract)
            with self.assertRaisesRegex(ValueError, "intact"):
                RevisionLedger(path).load(restarted)
            self.assertIs(restarted.revisions, old_map)
            for name, (old_slot, records) in old_slots.items():
                self.assertIs(restarted.revisions[name], old_slot)
                self.assertEqual(old_slot.revisions, records)

    def test_foreign_contract_and_stale_epoch_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "revisions.json"
            world = make_world()
            ledger = RevisionLedger(path)
            ledger.load(world)
            ledger.commit(world, ())

            foreign = make_world()
            slot = foreign.revisions["calculate discount"]
            from dataclasses import replace
            slot.sealed_contract = replace(slot.sealed_contract, contract_sha256="0" * 64)
            with self.assertRaisesRegex(ValueError, "intact|contract"):
                RevisionLedger(path).load(foreign)

            stale = make_world()
            stale.code_epoch = 1
            with self.assertRaisesRegex(ValueError, "stale"):
                RevisionLedger(path).load(stale)


if __name__ == "__main__":
    unittest.main()
