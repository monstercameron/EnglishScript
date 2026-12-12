import asyncio
import copy
import pickle
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from englishscript import EnglishError
from englishscript.compiler import ChoiceSet, _Answer, ask_judge, ask_judge_distribution, judge_key, judge_request
from englishscript import models
from englishscript.runtime import ProviderValue, World, _NeedAnswer


class JudgeDistributionTests(unittest.TestCase):
    def choices(self):
        return ChoiceSet("mood", "mood", ["calm", "tense", "angry"], displays=["Calm", "Tense", "Angry"],
                         meanings={"calm": "at ease", "tense": "under pressure"})

    def test_distribution_is_exact_stable_and_sent_through_the_existing_listener_contract(self):
        calls = []

        def judge(question, state, choices, meanings):
            calls.append((question, state, list(choices), dict(meanings)))
            choices.clear()
            meanings.clear()
            return {"Calm": Fraction(1, 5), "Tense": Fraction(1, 3), "Angry": Fraction(7, 15)}

        world = World(judge=judge)
        cset = self.choices()
        expected = {"Calm": Fraction(1, 5), "Tense": Fraction(1, 3), "Angry": Fraction(7, 15)}
        self.assertEqual(ask_judge_distribution(world, "How does the customer feel?", "support ticket 17", cset),
                         expected)
        self.assertEqual(ask_judge_distribution(world, "How does the customer feel?", "support ticket 17", cset),
                         expected)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0], ("How does the customer feel?", "support ticket 17",
                                    ["Calm", "Tense", "Angry"],
                                    {"Calm": "at ease", "Tense": "under pressure"}))

    def test_a_prior_verdict_retains_all_margins_for_the_distribution(self):
        calls = []

        def judge(*args):
            calls.append(args)
            return {"Calm": Fraction(1, 5), "Tense": Fraction(1, 2), "Angry": Fraction(3, 10)}

        world = World(judge=judge)
        cset = self.choices()
        self.assertEqual(ask_judge(world, "Mood?", "ticket", cset), ("Tense", Fraction(1, 2)))
        self.assertEqual(ask_judge_distribution(world, "Mood?", "ticket", cset),
                         {"Calm": Fraction(1, 5), "Tense": Fraction(1, 2), "Angry": Fraction(3, 10)})
        self.assertEqual(len(calls), 1)

    def test_a_cached_distribution_derives_a_later_verdict_without_charging_again(self):
        calls = []

        def judge(*args):
            calls.append(args)
            return {"Calm": Fraction(1, 5), "Tense": Fraction(1, 2), "Angry": Fraction(3, 10)}

        world = World(judge=judge)
        cset = self.choices()
        ask_judge_distribution(world, "Mood?", "ticket", cset)
        self.assertEqual(ask_judge(world, "Mood?", "ticket", cset), ("Tense", Fraction(1, 2)))
        self.assertEqual(len(calls), 1)

    def test_cached_margins_are_not_mutable_and_survive_copy_and_pickle(self):
        world = World(judge=lambda *args: {"Calm": .2, "Tense": .5, "Angry": .3})
        cset = self.choices()
        ask_judge(world, "Mood?", "ticket", cset)
        cache_key = next(iter(world.answers))
        cached = world.answers[cache_key]
        self.assertIsInstance(cached, tuple)
        self.assertEqual((len(cached), tuple(cached)), (2, ("Tense", Fraction(1, 2))))
        cached.distribution["Calm"] = Fraction(1)
        for clone in (copy.deepcopy(cached), pickle.loads(pickle.dumps(cached))):
            self.assertEqual(clone, cached)
            self.assertEqual(clone.distribution,
                             {"Calm": Fraction(1, 5), "Tense": Fraction(1, 2), "Angry": Fraction(3, 10)})
        self.assertEqual(ask_judge_distribution(world, "Mood?", "ticket", cset),
                         {"Calm": Fraction(1, 5), "Tense": Fraction(1, 2), "Angry": Fraction(3, 10)})

    def test_invalid_vectors_fail_closed(self):
        replies = [
            {"Calm": .5, "Tense": .5},
            {"Calm": .5, "Tense": .3, "Angry": .2, "Other": 0},
            {"Calm": .5, "Tense": .3, "Angry": True},
            {"Calm": .5, "Tense": .3, "Angry": 1.1},
            {"Calm": .5, "Tense": .2, " calm ": .3, "Angry": 0},
            .5,
        ]
        for reply in replies:
            with self.subTest(reply=reply):
                world = World(judge=lambda *args, reply=reply: reply)
                with self.assertRaises(EnglishError):
                    ask_judge_distribution(world, "Mood?", "ticket", self.choices())

    def test_a_cached_scalar_judgement_cannot_fabricate_missing_margins(self):
        world = World(judge=lambda *args: self.fail("a cached verdict must not ask again"))
        cset = self.choices()
        request = judge_request("Mood?", "ticket", cset)
        world.answers[judge_key(request)] = ("Calm", Fraction(1, 2))
        with self.assertRaises(EnglishError):
            ask_judge_distribution(world, "Mood?", "ticket", cset)

    def test_transcripts_record_and_replay_the_same_vector_request(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "judgements.jsonl"
            recorded = []

            def judge(question, state, choices, meanings):
                recorded.append((question, state, choices, meanings))
                return {"Calm": .2, "Tense": .5, "Angry": .3}

            cset = self.choices()
            record_world = World(judge=models.Transcript(path, (None, judge)).judge)
            expected = {"Calm": Fraction(1, 5), "Tense": Fraction(1, 2), "Angry": Fraction(3, 10)}
            self.assertEqual(ask_judge_distribution(record_world, "Mood?", "ticket", cset), expected)
            replay_world = World(judge=models.Transcript(path).judge)
            self.assertEqual(ask_judge_distribution(replay_world, "Mood?", "ticket", cset), expected)
            self.assertEqual(len(recorded), 1)

    def test_active_judge_provider_supplies_the_vector_instead_of_falling_through(self):
        calls = []

        def provide(_frame):
            calls.append("provider")
            raise _Answer({"Calm": Fraction(1, 5), "Tense": Fraction(1, 2), "Angry": Fraction(3, 10)})

        provider = ProviderValue("local", "a judge provider",
                                 {"judge": SimpleNamespace(params=[], body=[provide])}, {})
        world = World(judge=lambda *args: self.fail("the active provider must win"))
        world.push_handler("judge", provider)
        self.assertEqual(ask_judge_distribution(world, "Mood?", "ticket", self.choices()),
                         {"Calm": Fraction(1, 5), "Tense": Fraction(1, 2), "Angry": Fraction(3, 10)})
        self.assertEqual(calls, ["provider"])

    def test_async_judge_reply_is_validated_and_cached(self):
        calls = []

        async def judge(question, state, choices, meanings):
            calls.append((question, state))
            return {"Calm": .2, "Tense": .5, "Angry": .3}

        world = World(judge=judge)
        world.awaiting = True
        cset = self.choices()
        with self.assertRaises(_NeedAnswer) as caught:
            ask_judge_distribution(world, "Mood?", "ticket", cset)

        async def listen(fn, *args):
            return await fn(*args)

        with patch("englishscript.compiler.listened", listen):
            asyncio.run(caught.exception.fetch())
        self.assertEqual(ask_judge_distribution(world, "Mood?", "ticket", cset),
                         {"Calm": Fraction(1, 5), "Tense": Fraction(1, 2), "Angry": Fraction(3, 10)})
        self.assertEqual(calls, [("Mood?", "ticket")])

    def test_async_malformed_vector_fails_closed(self):
        async def judge(*args):
            return {"Calm": .5, "Tense": .5}

        world = World(judge=judge)
        world.awaiting = True
        with self.assertRaises(_NeedAnswer) as caught:
            ask_judge_distribution(world, "Mood?", "ticket", self.choices())

        async def listen(fn, *args):
            return await fn(*args)

        with patch("englishscript.compiler.listened", listen):
            with self.assertRaises(EnglishError):
                asyncio.run(caught.exception.fetch())


if __name__ == "__main__":
    unittest.main()
