"""Variations of examples/goblin_heist.english, each with the story it must tell, written before it was run.

The numbers are the items of the language review that asked for them.
"""
import itertools
import unittest

from englishscript import EnglishError, compile_source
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
UNDO = 'Try, undo the step called "the grab".\nIf that fails, say "Too late: {the problem}".\n'
HAUL = '''To haul some coins (number) for a goblin:
  Subtract the coins from Smaug's hoard.
  Say "{the goblin} is halfway.".
  Wait the goblin's nap * 1 second.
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


def told(source):
    said = []
    try:
        compile_source(source).run(out=said.append)
    except EnglishError as error:
        if error.stage != "run":
            raise
        said.append(f"stopped: {error.message}")
    return "\n".join(said).splitlines()


class Races(unittest.TestCase):
    def test_211_what_the_losers_did_before_waiting_is_gone(self):
        race = RACE.replace("  Wait the", "  Pinch 2 for the goblin.\n  Wait the")
        self.assertEqual(told(CAST + race + COUNT), [
            "The ruby is in Pock's pocket.", "Nib 0, Pock 2, Grub 0, Smaug 18, temper 1, scares 0."])

    def test_212_a_tie_goes_to_the_one_written_first(self):
        for order in itertools.permutations(("Nib", "Pock", "Grub")):
            race = RACE[:RACE.index("Whichever")] + "Whichever finishes first:\n" + "".join(
                f"  Sneak up as {goblin}.\n" for goblin in order) + 'Say "The ruby is {the ruby}.".\n'
            for nap in (0, 1):
                with self.subTest(order=order, nap=nap):
                    self.assertEqual(told(naps(nap, nap, nap) + race), [f"The ruby is in {order[0]}'s pocket."])

    def test_225_a_loser_stopped_between_two_changes_leaves_neither(self):
        race = "Whichever finishes first:\n  Haul 5 for Nib.\n  Haul 6 for Pock.\n  Haul 7 for Grub.\n"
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
                ('Do as a step called "a boast":\n  Pinch 1 for Nib.\n  Say "Ha!".\nUndo the step called "a boast".\n',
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
                              'Undo the step called "one more".\n' + UNDO + COUNT), [NOTHING_HAPPENED])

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
                self.assertEqual(told(CAST + CHEST.replace("Wait 2 seconds", f"Wait {wait}")), story)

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
                            + "Whichever finishes first:\n  Haul 5 for Nib.\n  Haul 6 for Pock.\n  Haul 21 for Grub.\n"
                            + GRAB + 'Undo the step called "the grab".\n' + COUNT)
                winner = "Nib 5, Pock 0, Grub 0, Smaug 15" if nib <= pock else "Nib 0, Pock 6, Grub 0, Smaug 14"
                self.assertEqual(said[-1], winner + ", temper 0, scares 0.")


if __name__ == "__main__":
    unittest.main()
