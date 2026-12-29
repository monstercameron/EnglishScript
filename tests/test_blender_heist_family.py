"""Variations of examples/goblin_heist.english, each with the story it must tell, written before it was run.

The numbers are the items of the language review that asked for them.
"""
import itertools
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from englishscript import EnglishError, compile_source
from tests.test_blender_place_problems import asked, served, whole
from tests.test_goblin_heist import HEIST, SAID, changed


def part(start, end=None):
    return HEIST[HEIST.index(start):HEIST.index(end) if end else len(HEIST)]


CAST = HEIST[:HEIST.index("# First, only")]
RACE = part("# Whoever gets up", "# Pock is clumsy")
CHEST = "Repeat 3 times, pinch 1 for Pock.\n" + part("Meanwhile:", "# Grub grabs")
COUNT = ('Say "Nib {Nib\'s loot}, Pock {Pock\'s loot}, Grub {Grub\'s loot}, Smaug {Smaug\'s hoard}, '
         'temper {Smaug\'s temper}, scares {the scares}.".\n')
NOTHING_HAPPENED = "Nib 0, Pock 0, Grub 0, Smaug 20, temper 0, scares 0."
GRAB = 'Do as a step called "the grab":\n  Pinch 9 for Grub.\n'
UNDO = 'Try, undo "the grab".\nIf that fails, say "Too late: {the problem}".\n'
HAUL = '''To haul some coins (number) for a goblin:
  Subtract the coins from Smaug's hoard.
  Say "{the goblin} is halfway.".
  Wait for the goblin's nap * 1 second.
  Add the coins to the goblin's loot.
  Say "{the goblin} is out.".

'''
CONSERVED = '''Whenever everything has settled:
  If Smaug's hoard + the total loot of goblins is not 20:
    Fail because "a coin went missing".

'''


def naps(nib, pock, grub):
    cast = CAST
    for old, new in (("nap is 3", nib), ("nap is 1", pock), ("nap is 2", grub)):
        cast = cast.replace(old, f"nap  is {new}")
    return cast.replace("nap  is", "nap is")


def cast(more):
    """The cast, with more said about its kinds before anyone is made."""
    return CAST.replace("There is a dragon called", more + "There is a dragon called", 1)


def told(source, folder=None, **listeners):
    said = []
    try:
        compile_source(source, folder=folder).run(out=said.append, **listeners)
    except EnglishError as error:
        if error.stage != "run":
            raise
        said.append(f"stopped: {error.message}")
    return "\n".join(said).splitlines()


class Races(unittest.TestCase):
    def test_211_what_the_losers_did_before_waiting_is_gone(self):
        race = RACE.replace("  Wait for the", "  Pinch 2 for the goblin.\n  Wait for the")
        self.assertEqual(told(CAST + race + COUNT), [
            "The ruby is in Pock's pocket.", "Nib 0, Pock 2, Grub 0, Smaug 18, temper 1, scares 0."])

    def test_212_a_tie_goes_to_the_one_written_first(self):
        for order in itertools.permutations(("Nib", "Pock", "Grub")):
            race = RACE[:RACE.index("Whichever")] + "Whichever succeeds first:\n" + "".join(
                f"  Sneak up as {goblin}.\n" for goblin in order) + 'Say "The ruby is {the ruby}.".\n'
            for nap in (0, 1):
                with self.subTest(order=order, nap=nap):
                    self.assertEqual(told(naps(nap, nap, nap) + race), [f"The ruby is in {order[0]}'s pocket."])

    def test_225_a_loser_stopped_between_two_changes_leaves_neither(self):
        race = "Whichever succeeds first:\n  Haul 5 for Nib.\n  Haul 6 for Pock.\n  Haul 7 for Grub.\n"
        self.assertEqual(told(CAST + HAUL + race + COUNT), [
            "Nib is halfway.", "Pock is halfway.", "Grub is halfway.", "Pock is out.",
            "Nib 0, Pock 6, Grub 0, Smaug 14, temper 0, scares 0."])

    def test_225_a_try_that_runs_out_of_time_leaves_no_half(self):
        late = 'Try within 2 seconds:\n  Haul 5 for Pock.\n  Haul 5 for Nib.\nIf that fails:\n  Say "{the problem}".\n'
        self.assertEqual(told(CAST + HAUL + late + COUNT), [
            "Pock is halfway.", "Pock is out.", "Nib is halfway.", "This took longer than 2 seconds.", NOTHING_HAPPENED])


class Imagining(unittest.TestCase):
    def test_213_a_dragon_woken_in_a_thought_sleeps_on(self):
        self.assertEqual(told(CAST + '''Suppose:
  Repeat 3 times, pinch 2 for Nib.
  Say "Imagined scares: {the scares}. Awake: {whether Smaug is awake}.".
Say "Real scares: {the scares}. Awake: {whether Smaug is awake}.".
''' + COUNT), ["Imagined scares: 1. Awake: yes.", "Real scares: 0. Awake: no.", NOTHING_HAPPENED])

    def test_222_a_thought_inside_a_thought(self):
        self.assertEqual(told(CAST + '''Suppose:
  Pinch 5 for Nib.
  Suppose:
    Pinch 5 for Nib.
    Say "Deep down {Nib's loot} and {Smaug's hoard}.".
  Say "Half awake {Nib's loot} and {Smaug's hoard}.".
Say "Awake {Nib's loot} and {Smaug's hoard}.".
'''), ["Deep down 10 and 10.", "Half awake 5 and 15.", "Awake 0 and 20."])

    def test_224_what_cannot_be_taken_back_is_refused_before_anything_happens(self):
        for source, why in (
                ('Suppose:\n  Pinch 1 for Nib.\n  Write "Nib was here" to the file "note.txt".\n', "may not .*write files"),
                ('Do as a step called "a boast":\n  Pinch 1 for Nib.\n  Say "Ha!".\nUndo "a boast".\n',
                 "To compensate for")):
            with self.subTest(source), self.assertRaisesRegex(EnglishError, why) as met:
                compile_source(CAST + source)
            self.assertEqual(met.exception.stage, "compile")


class PuttingBack(unittest.TestCase):
    def test_214_several_good_pinches_go_with_the_bad_one(self):
        self.assertEqual(told(CAST + '''Try:
  Pinch 5 for Nib.
  Pinch 5 for Pock.
  Pinch 5 for Grub.
  Say "Scares so far: {the scares}.".
  Pinch 6 for Grub.
If that fails:
  Say "{the problem}".
''' + COUNT), ["Scares so far: 1.", 'That would break a rule: "A dragon\'s hoard is never less than 0."', NOTHING_HAPPENED])

    def test_223_the_inner_try_loses_its_part_and_the_outer_one_everything(self):
        self.assertEqual(told(CAST + '''Try:
  Pinch 2 for Nib.
  Try:
    Pinch 3 for Pock.
    Pinch 30 for Pock.
  If that fails:
    Say "Pock drops it: {Pock's loot}. Nib keeps {Nib's loot}.".
  Pinch 1 for Grub.
  Say "Inside: {Nib's loot}, {Pock's loot}, {Grub's loot}.".
  Fail because "the door slams".
If that fails:
  Say "Out: {the problem}".
''' + COUNT), ["Pock drops it: 0. Nib keeps 2.", "Inside: 2, 0, 1.", "Out: the door slams", NOTHING_HAPPENED])

    def test_224_what_was_said_stays_said(self):
        self.assertEqual(told(CAST + 'Try:\n  Say "Ha!".\n  Pinch 21 for Nib.\nIf that fails:\n  Say "Oh.".\n' + COUNT),
                         ["Ha!", "Oh.", NOTHING_HAPPENED])

    def test_217_a_grab_can_not_be_undone_past_a_newer_pinch(self):
        self.assertEqual(told(CAST + GRAB + "Pinch 1 for Nib.\n" + UNDO + COUNT), [
            'Too late: I can\'t undo the step called "the grab", because Smaug\'s hoard was 11 when the step ended '
            'and is 10 now (line 18).',
            "Nib 1, Pock 0, Grub 9, Smaug 10, temper 2, scares 0."])

    def test_217_a_grab_can_be_undone_when_only_other_things_changed(self):
        self.assertEqual(told(CAST + GRAB + "Add 4 to Nib's loot.\n" + UNDO + COUNT),
                         ["Nib 4, Pock 0, Grub 0, Smaug 20, temper 0, scares 0."])

    def test_217_the_newer_step_first_and_then_the_older(self):
        self.assertEqual(told(CAST + GRAB + 'Do as a step called "one more":\n  Pinch 1 for Nib.\n'
                              'Undo "one more".\n' + UNDO + COUNT), [NOTHING_HAPPENED])

    def test_217_the_scare_goes_back_with_the_grab(self):
        loud = GRAB.replace("  Pinch 9 for Grub.", "  Repeat 3 times, pinch 1 for Grub.")
        self.assertEqual(told(CAST + loud + "Say the scares.\n" + UNDO + COUNT), ["1", NOTHING_HAPPENED])


class Timing(unittest.TestCase):
    def test_218_the_bat_and_the_chest_take_turns_as_promised(self):
        reach, bat = "Grub reaches into the chest.", "A bat hums a lullaby."
        for wait, story in {
                "0 seconds": [reach, bat, reach, "Grub has 6."],
                "1 second": [reach, reach, bat, reach, "Grub has 6."],
                "1.5 seconds": [reach, reach, bat, reach, "Grub has 6."],
                "2 seconds": [reach, reach, bat, reach, "Grub has 6."],
                "4 seconds": [reach] * 4 + [bat, reach, "Grub has 6."],
                "4.5 seconds": [reach] * 5 + ["Grub gives up: Smaug is watching.", "Grub has 0.", bat]}.items():
            with self.subTest(wait):
                self.assertEqual(told(CAST + CHEST.replace("Wait for 2 seconds", f"Wait for {wait}")), story)

    def test_219_every_waking_counts_once(self):
        self.assertEqual(told(CAST + '''Repeat 3 times:
  Repeat 4 times, pinch 1 for Pock.
  Set Smaug's temper to 0.
''' + COUNT), ["Nib 0, Pock 12, Grub 0, Smaug 8, temper 0, scares 3."])

    def test_219_a_dragon_that_starts_awake_has_not_woken(self):
        awake = CAST.replace("temper is 0", "temper is 5")
        self.assertEqual(told(awake + "Pinch 1 for Nib.\n" + COUNT), [
            "Nib 1, Pock 0, Grub 0, Smaug 19, temper 6, scares 0."])
        self.assertEqual(told(awake + "Set Smaug's temper to 0.\nSet Smaug's temper to 3.\nSay the scares.\n"), ["1"])


class TheWholeHeist(unittest.TestCase):
    def test_215_the_ruby_has_one_holder(self):
        race = RACE.replace('Let the ruby be "under a claw".', "A ruby has a holder (goblin, if any).\n"
                            "There is a ruby called Red Eye.").replace(
            "Set the ruby to \"in {the goblin's name}'s pocket\".", "Set Red Eye's holder to the goblin.").replace(
            'Say "The ruby is {the ruby}.".', "")
        hands = 'For each goblin, say "{the goblin}: {the number of rubies whose holder is the goblin}".\n'
        self.assertEqual(told(CAST + race + hands + "Set Red Eye's holder to Grub.\n" + hands),
                         ["Nib: 0", "Pock: 1", "Grub: 0", "Nib: 0", "Pock: 0", "Grub: 1"])

    def test_216_the_chest_can_be_pinched_from_too(self):
        by_hand = "  Add 6 to Grub's loot.\n  Subtract 6 from Smaug's hoard.\n"
        self.assertEqual(told(changed((by_hand, "  Pinch 6 for Grub.\n"))),
                         SAID.replace("Scares: 1", "Scares: 2").splitlines())

    def test_220_the_outcome_can_be_checked_in_the_program(self):
        good = "For example, Nib's loot is 1.\nFor example, Smaug is not awake.\nFor example, the total loot of goblins is 11.\n"
        self.assertEqual(told(HEIST + good), SAID.splitlines())
        self.assertEqual(told(HEIST + "For example, Nib's loot is 2.\n"),
                         [*SAID.splitlines(), "stopped: This example doesn't hold."])
        held = compile_source(HEIST + "Expect Nib's loot to be 1.\nExpect Pock's loot to be 4.\n"
                              "Expect Smaug's hoard to be 10.\n").test()
        self.assertEqual([each.held for each in held], [True, True, False])

    def test_221_no_coin_is_made_or_lost(self):
        watched = changed(("# First, only in their heads.\n", CONSERVED))
        self.assertEqual(told(watched), SAID.splitlines())
        leak = "Pinch 3 for Nib.\nSay Nib's loot.\nSubtract 1 from Smaug's hoard.\nSay \"never said\".\n"
        self.assertEqual(told(CAST + CONSERVED + leak), ["3", "stopped: a coin went missing"])

    def test_221_not_even_when_hauls_race_fail_and_are_undone(self):
        for nib, pock in itertools.product((0, 1, 3), repeat=2):
            with self.subTest(nib=nib, pock=pock):
                said = told(naps(nib, pock, 2) + CONSERVED + HAUL
                            + "Whichever succeeds first:\n  Haul 5 for Nib.\n  Haul 6 for Pock.\n  Haul 21 for Grub.\n"
                            + GRAB + 'Undo "the grab".\n' + COUNT)
                winner = "Nib 5, Pock 0, Grub 0, Smaug 15" if nib <= pock else "Nib 0, Pock 6, Grub 0, Smaug 14"
                self.assertEqual(said[-1], winner + ", temper 0, scares 0.")


BOSS = "A goblin also has a boss (goblin, if any).\n"
STASH = "A goblin also has a private stash (number).\nA goblin starts with a stash of 4.\n"
SACK = """A gram is a unit of mass.
A kilogram is 1,000 grams.
A goblin also has a sack (mass).
A goblin's sack is never more than 1 kilogram.
A goblin starts with a sack of 0 grams.
"""
ORDERS = """A goblin (g) takes orders from an elder (goblin) when:
  g's boss is the elder.
  or there is a goblin (m) where g's boss is m and m takes orders from the elder.
"""
CUT = """To cut a haul (number), giving (number):
  This verb may be rewritten.
  This verb works only when the haul is at least 0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least 0.
  By the end, the answer is at most the haul.
  The answer is the haul / 2.
A revision called greedy cut for cut:
  The answer is the haul.
"""
BRIBE = """To bribe a goblin:
  This verb spends $2.
  Add 1 to the goblin's loot.
"""


class OneMoreThing(unittest.TestCase):
    """The heist with one more part of the language in it."""

    def test_who_takes_orders_from_whom(self):
        self.assertEqual(told(cast(BOSS) + ORDERS + """Set Pock's boss to Nib.
Set Grub's boss to Pock.
Say "{whether Grub takes orders from Nib}, {whether Nib takes orders from Grub}.".
"""), ["yes, no."])

    def test_only_a_dragon_may_count_the_hoard(self):
        self.assertEqual(told(CAST + """Only a dragon may recount.
To recount:
  Say "{Smaug's hoard} coins.".
Acting as Smaug:
  Recount.
Try:
  Acting as Nib:
    Recount.
If that fails because of an unauthorized action, say "Nib may not.".
"""), ["20 coins.", "Nib may not."])

    def test_a_secret_stash_stays_out_of_the_loot(self):
        hide = """To hide some coins (number) for a goblin:
  Subtract the coins from the goblin's loot.
  Add the coins to the goblin's stash.
Pinch 5 for Grub.
Hide 2 for Grub.
"""
        self.assertEqual(told(cast(STASH) + hide + 'Say "They show {the total loot of goblins}.".\n'), ["They show 3."])
        for leak in ("Set Grub's loot to Grub's stash.", "Ask the model \"Is {Grub's stash} much?\" and let the hunch "
                     "(yes or no) be the reply."):
            with self.subTest(leak), self.assertRaisesRegex(EnglishError, "private data"):
                compile_source(cast(STASH) + leak + "\n")

    def test_coins_weigh_and_a_sack_rips(self):
        self.assertEqual(told(cast(SACK) + """To stuff some coins (number) for a goblin:
  Pinch the coins for the goblin.
  Add the coins * 90 grams to the goblin's sack.
Stuff 11 for Nib.
Say Nib's sack shown in kilograms.
Try, stuff 1 for Nib.
If that fails, say "The sack rips.".
""" + COUNT), ["0.99 kilograms", "The sack rips.", "Nib 11, Pock 0, Grub 0, Smaug 9, temper 1, scares 0."])

    def test_the_night_before_the_full_moon(self):
        night = 'Let the moon be the date "2027-01-22".\nLet the night be the date "2027-01-19".\n'
        self.assertEqual(told(CAST + night + """Say "{the days from the night to the moon} days to go.".
Set the night to 2 days after the night.
Say "{the night}, {whether the night is less than the moon}.".
"""), ["3 days to go.", "2027-01-21, yes."])
        for wrong, right in (("the moon - the night", "the days from the night to the moon"),
                             ("the night + 3 days", "3 days after the night"),
                             ("the night - 3 days", "3 days before the night")):
            with self.subTest(wrong), self.assertRaises(EnglishError) as caught:
                compile_source(night + f"Say {wrong}.\n")
            self.assertIn(right, caught.exception.hint)
            compile_source(night + f"Say {right}.\n")

    def test_a_new_way_to_cut_the_loot(self):
        self.assertEqual(told(CAST + CUT + """Cut 6 and let the fair share be the result.
Install greedy cut.
Cut 6 and let the greedy share be the result.
Restore cut to the original.
Cut 6 and let the last share be the result.
Say "{the fair share}, {the greedy share}, {the last share}.".
"""), ["3, 6, 3."])

    def test_the_omen_counts_the_cost_and_touches_nothing(self):
        self.assertEqual(told(CAST + """Imagine waking the dragon over 3 days:
  Spend $1 today.
  Within 2 days, each scare costs $4.
  Within 3 days, a ruby contributes $20.
  Consider these outcomes:
    50% have a ruby without a scare.
    20% have a ruby with two scares.
    30% have one scare without a ruby.
  Let the omen be the forecast.
Say "{the omen's expected contribution}, at worst {the omen's worst contribution}.".
""" + COUNT), ["$10.20, at worst -$5.", NOTHING_HAPPENED])

    def test_back_to_the_quiet_night(self):
        calm = CAST.replace("Whenever Smaug becomes awake, add 1 to the scares.\n", "")
        self.assertEqual(told(calm + """Let the quiet night be a snapshot of the world.
Pinch 5 for Nib.
Restore the world to the quiet night.
""" + COUNT), [NOTHING_HAPPENED])

    def test_silver_runs_out(self):
        self.assertEqual(told(CAST + BRIBE + """Within an allowance of $5:
  For each goblin:
    Try, bribe the goblin.
    If that fails because of an exhausted allowance, say "No silver left for {the goblin}.".
""" + COUNT), ["No silver left for Grub.", "Nib 1, Pock 1, Grub 0, Smaug 20, temper 0, scares 0."])

    def test_pock_owes_nib_a_ruby(self):
        self.assertEqual(told(CAST + """Whenever an obligation becomes overdue, say "Pock never paid.".
Record that Pock owes Nib a ruby within 2 seconds and let the promise be the obligation.
Wait for 3 seconds.
Say the promise's status.
"""), ["Pock never paid.", "overdue"])


class TwoMoreThings(unittest.TestCase):
    """Two parts of the language that have to agree about what is put back."""

    def test_the_lair_is_a_chapter_and_keeps_its_rule(self):
        lair, camp = CAST.split("A goblin has", 1)
        with TemporaryDirectory() as folder:
            Path(folder, "lair.english").write_text("This chapter shares only dragon and awake.\n" + lair, encoding="utf-8")
            self.assertEqual(told("Use the lair chapter.\nA goblin has" + camp + "Try, pinch 21 for Nib.\n"
                                  "If that fails because of a broken rule, say the problem.\n" + COUNT, folder),
                             ['That would break a rule: "A dragon\'s hoard is never less than 0."', NOTHING_HAPPENED])

    def test_a_coup_that_is_imagined_or_undone(self):
        ask = "Say whether Nib takes orders from Grub.\n"
        for start, end in (("Suppose:\n", ""), ('Do as a step called "the coup":\n', 'Undo "the coup".\n')):
            with self.subTest(start):
                coup = start + "  Set Nib's boss to Grub.\n" + ("" if end else "  ") + ask + end
                self.assertEqual(told(cast(BOSS) + ORDERS + coup + ask), ["yes", "no"])

    def test_silver_comes_back_with_a_failed_try_and_from_the_losers(self):
        tempt = "To tempt a goblin:\n  Bribe the goblin.\n  Wait for the goblin's nap * 1 second.\n"
        failed = """  Try:
    Bribe Nib.
    Pinch 21 for Nib.
  If that fails, say "Caught.".
"""
        race = "  Whichever succeeds first:\n    Tempt Nib.\n    Tempt Pock.\n    Tempt Grub.\n"
        twice = "  Bribe Grub.\n  Bribe Grub.\n"
        for block, limit, before, count in ((failed, 4, ["Caught."], "Pock 0"), (race, 6, [], "Pock 1")):
            with self.subTest(block):
                self.assertEqual(told(CAST + BRIBE + tempt + f"Within an allowance of ${limit}:\n" + block + twice + COUNT),
                                 [*before, f"Nib 0, {count}, Grub 2, Smaug 20, temper 0, scares 0."])

    def test_a_hoard_that_may_never_grow_still_goes_back_after_a_failure(self):
        self.assertEqual(told(cast("A dragon's hoard may never increase.\n") + """Try:
  Pinch 9 for Nib.
  Fail because "a twig snapped".
If that fails, say the problem.
Try, add 1 to Smaug's hoard.
If that fails because of a broken rule, say "He never gets any back.".
""" + COUNT), ["a twig snapped", "He never gets any back.", NOTHING_HAPPENED])

    def test_a_voice_that_answers_badly_or_greedily(self):
        ask = CAST + """Try:
  Pinch 1 for Pock.
  Ask the model "How many coins?" and let the guess (number) be the reply.
  Pinch the guess for Nib.
If that fails because of a bad reply, say "It only hums.".
If that fails because of a broken rule, say "Too many.".
""" + COUNT
        for reply, story in (("hmm", ["It only hums.", NOTHING_HAPPENED]), ("20", ["Too many.", NOTHING_HAPPENED]),
                             ("4", ["Nib 4, Pock 1, Grub 0, Smaug 15, temper 2, scares 0."])):
            with self.subTest(reply):
                self.assertEqual(told(ask, model=lambda *_, reply=reply: reply), story)

    def test_the_first_goblin_with_a_good_omen_wins(self):
        self.assertEqual(told(CAST + """To listen as a goblin:
  Wait for the goblin's nap * 1 second.
  Ask the model "Is it safe for {the goblin's name}?" and let the hunch (yes or no) be the reply.
  If the hunch is no, fail because "not safe".
  Pinch 2 for the goblin.
Whichever succeeds first:
  Listen as Nib.
  Listen as Pock.
  Listen as Grub.
""" + COUNT, model=lambda question, *_: "no" if "Pock" in question else "yes"),
                         ["Nib 0, Pock 0, Grub 2, Smaug 18, temper 1, scares 0."])


RAID = CAST[:CAST.index("A goblin has")] + """A dragon lives on the server.
There is a dragon called Smaug whose hoard is 20 and whose temper is 0.
To raid for some coins (number):
  Let the haul be 0.
  Let the news (text) be "quiet".
  On the phone:
    Try:
      On the server:
        Subtract the coins from Smaug's hoard.
        Add 2 to Smaug's temper.
        If Smaug is awake, fail because "he looks up".
        Set the haul to the coins.
    If that fails because of a broken rule:
      Say "Too greedy.".
    If that fails because of a failure:
      Say "The door: {the problem}.".
    If that fails because of a network outage:
      Say "The mountain is far.".
  Say "{the haul} home, {the news}.".
Raid for 6.
Raid for 21.
Raid for 3.
"""


class TheMountainIsFar(unittest.TestCase):
    def test_a_raid_across_two_places_tells_the_same_story(self):
        story = ["6 home, quiet.", "Too greedy.", "0 home, quiet.", "The door: he looks up.", "0 home, quiet."]
        self.assertEqual(whole(RAID), story)
        with served(RAID) as (folder, address, state):
            self.assertEqual(asked(folder, address), story)
            self.assertEqual(state.world.things["dragon"][0].fields["hoard"], 14)


if __name__ == "__main__":
    unittest.main()
