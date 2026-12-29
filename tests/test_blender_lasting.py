import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from englishscript import compile_source, prove_source
from englishscript.lexer import EnglishError
from englishscript.native.c_program import build_c_program
from englishscript.native.ir import UnsupportedSemanticsError
from englishscript._location_build import PlaceServerState
from englishscript.web_targets import build_web_app

try:
    from test_blender_place_chapters import MAIN, Parts, built, put
except ImportError:
    from tests.test_blender_place_chapters import MAIN, Parts, built, put

CAVE = """EnglishScript 1.41.
A dragon has a temper (number).
A dragon can be asleep.
A dragon is awake when it is not asleep.
There is a dragon called Smaug whose temper is 0.
There is a dragon called Fafnir whose temper is 0.
"""
SNORE = """Whenever Smaug has been asleep for 5 seconds:
  Say "snore".
"""
ONCE = """Whenever Smaug becomes asleep, only the first time:
  Say "yawn".
"""


def run(source, **given):
    said = []
    compile_source(CAVE + source).run(out=said.append, simulated=True, **given)
    return said


class Cases(unittest.TestCase):
    def says(self, source, *lines):
        self.assertEqual(run(source), list(lines))

    def refuses(self, source, *words):
        with self.assertRaises(EnglishError) as caught:
            compile_source(CAVE + source)
        told = f"{caught.exception.message}\n{caught.exception.hint}"
        for word in words:
            self.assertIn(word, told)


class HowLong(Cases):
    def test_after_the_whole_time(self):
        self.says(SNORE + 'Now Smaug is asleep.\nWait for 4 seconds.\nSay "4".\nWait for 2 seconds.\nSay "6".\n',
                  "4", "snore", "6")

    def test_not_when_it_ends_sooner(self):
        self.says(SNORE + 'Now Smaug is asleep.\nWait for 4 seconds.\nNow Smaug is not asleep.\nWait for 4 seconds.\nSay "8".\n',
                  "8")

    def test_a_break_starts_the_time_again(self):
        self.says(SNORE + "Now Smaug is asleep.\nWait for 4 seconds.\nNow Smaug is not asleep.\nNow Smaug is asleep.\n"
                  'Wait for 4 seconds.\nSay "8".\nWait for 2 seconds.\nSay "10".\n', "8", "snore", "10")

    def test_other_changes_do_not(self):
        self.says(SNORE + "Now Smaug is asleep.\nWait for 4 seconds.\nAdd 1 to Smaug's temper.\nNow Smaug is asleep.\n"
                  'Wait for 2 seconds.\nSay "6".\n', "snore", "6")

    def test_once_for_each_time_it_comes_to_fit(self):
        self.says(SNORE + "Now Smaug is asleep.\nWait for 20 seconds.\nNow Smaug is not asleep.\nNow Smaug is asleep.\n"
                  "Wait for 6 seconds.\n", "snore", "snore")

    def test_the_end_of_the_program_waits_for_it(self):
        self.says(SNORE + 'Now Smaug is asleep.\nSay "end".\n', "end", "snore")

    def test_the_time_begins_with_the_sentence_when_it_fits_already(self):
        self.says("Now Smaug is asleep.\nWait for 10 seconds.\n" + SNORE + 'Wait for 4 seconds.\nSay "4".\n', "4", "snore")

    def test_a_kind_counts_for_each_thing(self):
        self.says("""Whenever a dragon has been asleep for 5 seconds:
  Say "{the dragon} snores".
Now Smaug is asleep.
Wait for 2 seconds.
Now Fafnir is asleep.
Wait for 2 seconds.
Now Smaug is not asleep.
""", "Fafnir snores")

    def test_a_thing_made_so(self):
        self.says("""Whenever a dragon has been awake for 5 seconds:
  Say "{the dragon} is up".
Now Smaug is asleep.
Now Fafnir is asleep.
There is a dragon called Glaurung whose temper is 0.
""", "Glaurung is up")

    def test_a_removed_thing(self):
        self.says(SNORE + 'Now Smaug is asleep.\nWait for 1 second.\nRemove Smaug.\nWait for 9 seconds.\nSay "gone".\n', "gone")

    def test_a_defined_adjective(self):
        self.says("""A dragon is grumpy when its temper is more than 2.
Whenever a dragon has been grumpy for 3 seconds:
  Say "{the dragon} growls".
Set Smaug's temper to 3.
Wait for 2 seconds.
Set Smaug's temper to 9.
Wait for 2 seconds.
Say "4".
""", "Smaug growls", "4")

    def test_a_state_of_a_choice(self):
        self.says("""A weather is one of sunny or rainy.
A valley has a sky (weather).
There is a valley called Dale whose sky is sunny.
Whenever Dale's sky has been rainy for 5 seconds:
  Say "flood".
Set Dale's sky to rainy.
Wait for 3 seconds.
Set Dale's sky to sunny.
Set Dale's sky to rainy.
Wait for 4 seconds.
Say "7".
""", "7", "flood")

    def test_a_block_that_has_begun_is_not_stopped(self):
        self.says("""Whenever Smaug has been asleep for 1 second:
  Say "one".
  Wait for 2 seconds.
  Say "two".
Now Smaug is asleep.
Wait for 2 seconds.
Now Smaug is not asleep.
""", "one", "two")

    def test_stopping_any_earlier_run(self):
        self.says("""Whenever Smaug has been asleep for 1 second, stopping any earlier run:
  Say "one".
  Wait for 5 seconds.
  Say "two".
Now Smaug is asleep.
Wait for 2 seconds.
Now Smaug is not asleep.
Now Smaug is asleep.
""", "one", "one", "two")


class PutBack(Cases):
    def test_a_time_begun_in_a_failed_try(self):
        self.says(SNORE + 'Try:\n  Now Smaug is asleep.\n  Fail because "no".\nIf that fails:\n  Say "failed".\n'
                  'Wait for 9 seconds.\nSay "9".\n', "failed", "9")

    def test_a_break_in_a_failed_try(self):
        self.says(SNORE + "Now Smaug is asleep.\nWait for 3 seconds.\nTry:\n  Now Smaug is not asleep.\n"
                  '  Fail because "no".\nIf that fails:\n  Say "failed".\nWait for 1 second.\nSay "4".\nWait for 2 seconds.\n'
                  'Say "6".\n', "failed", "4", "snore", "6")

    def test_a_break_in_a_try_that_waits_and_fails(self):
        self.says(SNORE + "Now Smaug is asleep.\nWait for 3 seconds.\nTry:\n  Now Smaug is not asleep.\n  Wait for 1 second.\n"
                  '  Fail because "no".\nIf that fails:\n  Say "failed".\nWait for 2 seconds.\nSay "6".\n',
                  "failed", "snore", "6")

    def test_a_try_that_waits_and_succeeds(self):
        self.says(SNORE + "Try:\n  Now Smaug is asleep.\n  Wait for 1 second.\nIf that fails:\n  Say \"failed\".\n"
                  'Wait for 4 seconds.\nSay "5".\nWait for 2 seconds.\nSay "7".\n', "5", "snore", "7")

    def test_an_inner_try_that_fails_in_one_that_waits(self):
        inner = ("Try:\n  Try:\n    {}\n    Fail because \"no\".\n  If that fails:\n    Say \"failed\".\n"
                 "  Wait for 1 second.\nIf that fails:\n  Say \"outer\".\n")
        self.says(SNORE + inner.format("Now Smaug is asleep.") + "Wait for 9 seconds.\n", "failed")
        self.says(SNORE + "Now Smaug is asleep.\nWait for 3 seconds.\n" + inner.format("Now Smaug is not asleep.")
                  + 'Say "4".\nWait for 2 seconds.\nSay "6".\n', "failed", "4", "snore", "6")

    def test_what_a_losing_branch_of_a_race_did(self):
        race = """To {} a dragon:
  Now the dragon is {}.
  Wait for 3 seconds.
To blink:
  Wait for 1 second.
"""
        run_it = "Whichever succeeds first:\n  {} Smaug.\n  Blink.\n"
        self.says(race.format("doze", "asleep") + SNORE + run_it.format("Doze") + 'Wait for 9 seconds.\nSay "end".\n', "end")
        self.says(race.format("rouse", "not asleep") + SNORE + "Now Smaug is asleep.\nWait for 3 seconds.\n"
                  + run_it.format("Rouse") + 'Say "4".\nWait for 2 seconds.\nSay "6".\n', "4", "snore", "6")

    def test_what_the_winner_of_a_race_did(self):
        self.says("""To doze a dragon:
  Now the dragon is asleep.
  Wait for 1 second.
To blink:
  Wait for 3 seconds.
""" + SNORE + "Whichever succeeds first:\n  Doze Smaug.\n  Blink.\nWait for 4 seconds.\nSay \"5\".\nWait for 2 seconds.\n",
                  "5", "snore")

    def test_what_is_only_imagined(self):
        self.says(ONCE + "Suppose:\n  Now Smaug is asleep.\nNow Smaug is asleep.\n", "yawn", "yawn")

    def test_a_late_failure(self):
        said = []
        program = compile_source(CAVE + """Whenever Smaug has been asleep for 1 second, only the first time:
  Add 1 to Smaug's temper.
  If Fafnir is awake, fail because "too soon".
  Say "done".
Now Smaug is asleep.
Wait for 2 seconds.
Now Fafnir is asleep.
Now Smaug is not asleep.
Now Smaug is asleep.
Wait for 2 seconds.
Say Smaug's temper.
Now Smaug is not asleep.
Now Smaug is asleep.
""")
        program.run(out=said.append, simulated=True)
        self.assertEqual([line for line in said if "too soon" not in line], ["done", "1"])


class OnlyTheFirstTime(Cases):
    def test_once(self):
        self.says(ONCE + "Now Smaug is asleep.\nNow Smaug is not asleep.\nNow Smaug is asleep.\n", "yawn")

    def test_a_time_that_is_put_back_does_not_count(self):
        self.says(ONCE + 'Try:\n  Now Smaug is asleep.\n  Fail because "no".\nIf that fails:\n  Say "failed".\n'
                  "Now Smaug is asleep.\nNow Smaug is not asleep.\nNow Smaug is asleep.\n", "yawn", "failed", "yawn")

    def test_a_try_that_waits(self):
        self.says(ONCE + "Meanwhile:\n  Wait for 9 seconds.\nTry:\n  Now Smaug is asleep.\n  Wait for 1 second.\nIf that fails:\n"
                  '  Say "failed".\nNow Smaug is not asleep.\nNow Smaug is asleep.\n', "yawn")

    def test_a_first_time_in_a_waiting_try_and_outside_it(self):
        both = """Whenever Smaug becomes asleep, only the first time:
  Add 1 to Smaug's temper.
Meanwhile:
  Wait for 1 second.
  Now Smaug is asleep.
%sTry:
  Now Smaug is asleep.
%s  Wait for 2 seconds.
If that fails:
  Say "clashed".
Say Smaug's temper.
"""
        self.says(both % ("", ""), "1")
        self.says(both % (("  Now Smaug is not asleep.\n",) * 2), "clashed", "1")

    def test_once_for_each(self):
        self.says("""Whenever a dragon becomes asleep, only the first time for each dragon:
  Say "{the dragon} yawns".
Now Smaug is asleep.
Now Smaug is not asleep.
Now Smaug is asleep.
Now Fafnir is asleep.
""", "Smaug yawns", "Fafnir yawns")

    def test_with_a_time(self):
        self.says("""Whenever Smaug has been asleep for 5 seconds, only the first time:
  Say "snore".
Now Smaug is asleep.
Wait for 2 seconds.
Now Smaug is not asleep.
Now Smaug is asleep.
Wait for 6 seconds.
Now Smaug is not asleep.
Now Smaug is asleep.
Wait for 6 seconds.
""", "snore")

    def test_with_stillness(self):
        self.says("""Whenever Smaug's temper changes, after 2 seconds of stillness, only the first time:
  Say Smaug's temper.
Add 1 to Smaug's temper.
Wait for 1 second.
Add 1 to Smaug's temper.
Wait for 5 seconds.
Add 1 to Smaug's temper.
""", "2")

    def test_two_triggers_of_one_thing(self):
        self.says("Whenever Smaug becomes asleep or Smaug becomes awake, only the first time:\n  Say \"turned\".\n"
                  "Now Smaug is asleep.\nNow Smaug is not asleep.\n", "turned")

    def test_a_reaction_that_sets_itself_off(self):
        self.says("Whenever Smaug's temper changes, only the first time:\n  Add 1 to Smaug's temper.\n"
                  "Add 1 to Smaug's temper.\nSay Smaug's temper.\n", "2")


class Refused(Cases):
    def test_what_can_be_read_two_ways(self):
        block = ":\n  Say \"x\".\n"
        self.refuses("Whenever a dragon becomes asleep, only the first time" + block,
                     "two ways", "only the first time for each dragon")
        self.refuses("Whenever Smaug becomes asleep or Fafnir becomes asleep, only the first time" + block, "two ways")
        self.refuses("Whenever Smaug has not been asleep for 5 seconds" + block, "two ways", "opposite")
        self.refuses("Whenever Smaug has been asleep for 5 seconds or Fafnir becomes asleep" + block, "stands alone")
        self.refuses("Whenever Fafnir becomes asleep or Smaug has been asleep for 5 seconds" + block, "stands alone")

    def test_what_makes_no_sense(self):
        block = ":\n  Say \"x\".\n"
        self.refuses("Whenever Smaug has been asleep" + block, 'comes "for" and a time')
        self.refuses("Whenever Smaug has been asleep for 0 seconds" + block, "above 0")
        self.refuses("Whenever Smaug has been asleep for 5" + block, "length of time")
        self.refuses("Whenever Smaug has been asleep for 5 seconds, after 1 second of stillness" + block, "already says how long")
        self.refuses("Whenever Smaug becomes asleep, only the first time, stopping any earlier run" + block, "no earlier run")
        self.refuses("Whenever Smaug becomes asleep, only the first time for each dragon" + block, "a dragon")


class Built(Cases):
    def test_a_native_program_refuses_a_time(self):
        with TemporaryDirectory() as folder, self.assertRaises(UnsupportedSemanticsError) as caught:
            build_c_program(compile_source(CAVE + SNORE), Path(folder) / "program")
        self.assertIn("delayed", str(caught.exception))

    def test_a_page_without_python_refuses_a_time(self):
        page = """Use the page library.
There is a note called Out whose wording is "0".
A dragon has a hoard (number).
A dragon can be asleep.
There is a dragon called Smaug whose hoard is 5.
Whenever Smaug has been asleep for 5 seconds:
  Set Out's wording to "1".
"""
        with self.assertRaises(EnglishError) as caught:
            build_web_app(page)
        self.assertIn("not supported in --build-web", caught.exception.message)

    def test_a_trace_says_why(self):
        heard = []
        run(SNORE + "Now Smaug is asleep.\n", trace=lambda *event: heard.append(event[-1]))
        self.assertIn("Smaug has been asleep for 5 seconds", heard)


class AtAPlace(unittest.TestCase):
    SHOP = """A tally has a count (number).
A tally can be hot.
A tally lives on the server.
There is a tally called Main whose count is 0.
%s:
  Add 1 to Main's count.
To heat:
  On the server:
    Now Main is hot.
To cool:
  On the server:
    Now Main is not hot.
To go:
  On the customer device:
    Try:
      Heat.
      Cool.
      Heat.
      Cool.
    If that fails because of a network outage:
      Say "lost".
Go.
"""

    def test_the_first_time_is_remembered_over_a_restart(self):
        with TemporaryDirectory() as folder:
            put(built({MAIN: self.SHOP % "Whenever Main becomes hot, only the first time"}).files, folder)
            own = Path(folder, "customer_device")
            for _ in range(2):
                parts = Parts(folder, ())
                server = PlaceServerState(folder, "server", state_path=Path(folder, "state.json"))
                parts.states["server"] = server
                server.peer_transport = server.world.places = parts
                compile_source((own / MAIN).read_text(encoding="utf-8"), folder=own).run(lambda line: None, places=parts)
                count, = (thing.fields["count"] for things in server.world.things.values() for thing in things)
                self.assertEqual(count, 1)

    def test_what_runs_after_the_reply_is_refused(self):
        for trigger in ("Whenever Main has been hot for 1 second",
                        "Whenever Main becomes hot, after 1 second of stillness"):
            with self.subTest(trigger=trigger), self.assertRaises(EnglishError) as caught:
                built({MAIN: self.SHOP % trigger})
            self.assertIn("would never run there", caught.exception.message)


class Proved(Cases):
    def test_what_it_may_change_is_not_relied_on(self):
        start = """Whenever Smaug has been asleep for 5 seconds:
  Set Smaug's temper to 7.
Now Smaug is asleep.
Set Smaug's temper to 1.
"""
        found, _, _ = prove_source(CAVE + start + "Wait for 9 seconds.\nIn every case, Smaug's temper is 1.\n")
        self.assertNotEqual(found[-1].status, "holds")

    def test_a_first_time_reaction_may_or_may_not_run(self):
        found, _, _ = prove_source(CAVE + """Whenever Smaug becomes asleep, only the first time:
  Add 1 to Smaug's temper.
Now Smaug is asleep.
Now Smaug is not asleep.
Now Smaug is asleep.
In every case, Smaug's temper is 2.
""")
        self.assertNotEqual(found[-1].status, "holds")


if __name__ == "__main__":
    unittest.main()
