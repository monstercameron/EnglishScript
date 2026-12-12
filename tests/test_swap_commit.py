import unittest
from tempfile import TemporaryDirectory

from englishscript._revision import initialize_revisions, offer_revision, seal_contract
from englishscript.models import Transcript
from englishscript.pgre import VerbSlot, verify_candidate_rewrite
from englishscript.runtime import World


BASE = "The answer is 10% of the purchase."
VOLUME = "The answer is 20% of the purchase."


def make_contract(name):
    return seal_contract(
        name,
        (("for", "purchase", "money"),),
        "money",
        pre_texts=("the purchase is at least $0",),
        post_texts=("the answer is at least $0", "the answer is at most 20% of the purchase"),
    )


def register(world, name):
    contract = make_contract(name)
    slot, error = initialize_revisions(
        world, contract,
        verify_candidate_rewrite(VerbSlot(name, contract, {}, 1), BASE)[0],
    )
    if error:
        raise AssertionError(error)
    return slot


class SwapCommitTests(unittest.TestCase):
    def test_valid_batch_activates_all_revisions_after_one_transcript_batch(self):
        world = World(out=lambda _text: None)
        first = register(world, "first")
        second = register(world, "second")
        offer_revision(world, "first", VOLUME)
        offer_revision(world, "second", VOLUME)

        class Transcript:
            def __init__(self):
                self.events = None

            def record_code_swaps(self, events):
                self.events = events

        transcript = Transcript()
        world.trace_transcript = transcript
        world.settle()

        self.assertEqual((first.active_rev, second.active_rev), (2, 2))
        self.assertEqual(world.code_epoch, 2)
        self.assertEqual(world.pending_swaps, {})
        self.assertEqual([event["epoch"] for event in transcript.events], [1, 2])
        self.assertEqual([event["old_revision"] for event in transcript.events], [1, 1])
        self.assertEqual([event["new_revision"] for event in transcript.events], [2, 2])
        self.assertTrue(all(event["contract_sha256"] and event["source_sha256"] for event in transcript.events))

    def test_invalid_pointer_rejects_entire_batch_without_activation(self):
        world = World(out=lambda _text: None)
        first = register(world, "first")
        second = register(world, "second")
        offer_revision(world, "first", VOLUME)
        offer_revision(world, "second", VOLUME)
        world.pending_swaps["second"] = True

        with self.assertRaisesRegex(Exception, "could not match a verb or revision"):
            world.settle()

        self.assertEqual((first.active_rev, second.active_rev), (1, 1))
        self.assertEqual(world.code_epoch, 0)
        self.assertEqual(world.pending_swaps["first"], 2)

    def test_changed_revision_record_rejects_entire_batch(self):
        world = World(out=lambda _text: None)
        first = register(world, "first")
        second = register(world, "second")
        offer_revision(world, "first", VOLUME)
        offer_revision(world, "second", VOLUME)
        second.revisions[2]["invoke"] = lambda *_args, **_kwargs: 0

        with self.assertRaisesRegex(Exception, "damaged"):
            world.settle()

        self.assertEqual((first.active_rev, second.active_rev), (1, 1))
        self.assertEqual(world.code_epoch, 0)

    def test_transcript_failure_does_not_partially_activate_batch(self):
        world = World(out=lambda _text: None)
        first = register(world, "first")
        second = register(world, "second")
        offer_revision(world, "first", VOLUME)
        offer_revision(world, "second", VOLUME)

        class Transcript:
            def record_code_swaps(self, events):
                raise OSError("disk full")

        world.trace_transcript = Transcript()
        with self.assertRaisesRegex(OSError, "disk full"):
            world.settle()

        self.assertEqual((first.active_rev, second.active_rev), (1, 1))
        self.assertEqual(world.code_epoch, 0)

    def test_ledger_failure_does_not_partially_activate_batch(self):
        world = World(out=lambda _text: None)
        first = register(world, "first")
        second = register(world, "second")
        offer_revision(world, "first", VOLUME)
        offer_revision(world, "second", VOLUME)

        class Ledger:
            def commit(self, _world, swaps):
                self.swaps = swaps
                raise OSError("ledger unavailable")

        ledger = Ledger()
        world.revision_ledger = ledger
        with self.assertRaisesRegex(OSError, "ledger unavailable"):
            world.settle()

        self.assertEqual(ledger.swaps, (("first", 2), ("second", 2)))
        self.assertEqual((first.active_rev, second.active_rev), (1, 1))
        self.assertEqual(world.code_epoch, 0)

    def test_ledger_and_transcript_without_staged_transcript_api_refuse_before_commit(self):
        world = World(out=lambda _text: None)
        slot = register(world, "first")
        offer_revision(world, "first", VOLUME)

        class Ledger:
            called = False

            def commit(self, _world, _swaps):
                self.called = True

        class Transcript:
            def record_code_swaps(self, _events):
                pass

        ledger = Ledger()
        world.revision_ledger = ledger
        world.trace_transcript = Transcript()
        with self.assertRaisesRegex(Exception, "cannot be used together"):
            world.settle()

        self.assertFalse(ledger.called)
        self.assertEqual(slot.active_rev, 1)
        self.assertEqual(world.code_epoch, 0)

    def test_replay_preflights_and_consumes_a_swap_batch_without_a_ledger(self):
        world = World(out=lambda _text: None)
        slot = register(world, "first")
        offer_revision(world, "first", VOLUME)

        class ReplayTranscript:
            def __init__(self):
                self.expected = None
                self.consumed = False

            def prepare_code_swaps(self, events):
                self.expected = events
                return events

            def commit_prepared_code_swaps(self, token):
                self.consumed = token is self.expected

        transcript = ReplayTranscript()
        world.trace_transcript = transcript
        world.settle()

        self.assertTrue(transcript.consumed)
        self.assertEqual(slot.active_rev, 2)
        self.assertEqual(world.code_epoch, 1)

    def test_world_swap_batches_record_and_replay(self):
        with TemporaryDirectory() as directory:
            path = f"{directory}/swaps.jsonl"
            recording = Transcript(path, (None, None))
            recorded_world = World(out=lambda _text: None)
            recorded_world.trace_transcript = recording
            register(recorded_world, "first")
            register(recorded_world, "second")
            offer_revision(recorded_world, "first", VOLUME)
            offer_revision(recorded_world, "second", VOLUME)
            recorded_world.settle()
            recording.finish()

            replay = Transcript(path)
            replay_world = World(out=lambda _text: None)
            replay_world.trace_transcript = replay
            first = register(replay_world, "first")
            second = register(replay_world, "second")
            offer_revision(replay_world, "first", VOLUME)
            offer_revision(replay_world, "second", VOLUME)
            replay_world.settle()
            replay.finish()

            self.assertEqual((first.active_rev, second.active_rev), (2, 2))
            self.assertEqual(replay_world.code_epoch, 2)


if __name__ == "__main__":
    unittest.main()
