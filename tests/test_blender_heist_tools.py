import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from englishscript import rename
from englishscript.__main__ import main
from englishscript._completion import complete

LAIR = ("A dragon has a hoard (number) and a temper (number).\n"
        "A dragon is awake when its temper is at least 3.\n"
        "A dragon's hoard is never less than 0.\n"
        "A goblin has a loot (number).\n"
        "There is a dragon called Smaug whose hoard is 20 and whose temper is 0.\n"
        "There is a goblin called Nib whose loot is 0.\n"
        "\n"
        "To pinch some coins (number) for a goblin:\n"
        "  Subtract the coins from Smaug's hoard.\n"
        "  Add the coins to the goblin's loot.\n")

TREASURY = ("This chapter shares only dragon, Smaug and raid.\n"
            "A dragon has a hoard (number).\n"
            "There is a dragon called Smaug whose hoard is 20.\n"
            "Let the tally be 0.\n"
            "To raid a dragon by some coins (number):\n"
            "  Subtract the coins from the dragon's hoard.\n"
            "  Add the coins to the tally.\n")


class Folder(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def write(self, name, text):
        path = self.folder / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    def command(self, *args, typed=""):
        out, problems = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(problems), \
                mock.patch("sys.stdin", io.StringIO(typed)):
            try:
                status = main(list(args))
            except SystemExit as ended:
                status = ended.code
        return status, out.getvalue() + problems.getvalue()


class ToolsOnTheHeist(Folder):

    def test_a_pinch_is_explained_phrase_by_phrase(self):
        path = self.write("lair.english", LAIR + "Pinch 3 for Nib.\n")
        status, said = self.command(path, "--read-at", "11")
        self.assertEqual(status, 0, said)
        self.assertIn("calls “To pinch some coins (number) for a goblin”", said)
        self.assertIn("supplies goblin", said)

    def test_the_hoard_says_who_checks_and_changes_it(self):
        path = self.write("lair.english", LAIR + "Pinch 3 for Nib.\n")
        status, said = self.command(path, "--context", "a dragon's hoard")
        self.assertEqual(status, 0, said)
        self.assertIn("is checked by A dragon's hoard is never less than 0", said)
        self.assertIn("pinch", said)

    def test_what_may_follow_a_goblins_possessive(self):
        found = complete(LAIR + "Say Nib's \n", 11)
        self.assertEqual({entry["text"] for entry in found["suggestions"]}, {"name", "loot"})

    def test_a_dragon_among_two_is_not_guessed(self):
        path = self.write("two.english", "A dragon has a hoard (number).\n"
                          "There is a dragon called Smaug whose hoard is 20.\n"
                          "There is a dragon called Glaurung whose hoard is 5.\n"
                          "Say the dragon's hoard.\n")
        status, said = self.command(path, "--check")
        self.assertNotEqual(status, 0)
        self.assertIn('Which dragon? Nothing here says which one "the dragon" is.', said)

    def test_a_misspelt_hoard_comes_with_its_correction_as_data(self):
        path = self.write("typo.english", LAIR.replace("from Smaug's hoard", "from Smaug's horde"))
        status, said = self.command(path, "--lint", "--json")
        self.assertEqual(status, 1, said)
        problem = next(found for found in json.loads(said) if found["kind"] == "error")
        self.assertEqual(problem["category"], "spelling")
        self.assertEqual(problem["fix"]["text"].strip(), "Subtract the coins from Smaug's hoard.")

    def test_the_debugger_keeps_imagined_and_put_back_coins_apart(self):
        path = self.write("imagined.english", LAIR + "Suppose:\n  Pinch 3 for Nib.\n")
        status, said = self.command("debug", path, typed="Stop when Nib's loot changes.\nContinue.\n"
                                    "Continue.\nContinue.\nShow what changed.\nQuit.\n")
        self.assertEqual(status, 0, said)
        self.assertIn("(only imagined)", said)
        self.assertIn("(put back)", said)


class RenamingOnTheHeist(Folder):

    def test_renaming_loot_reaches_every_use(self):
        source = LAIR + 'Say "{Nib\'s loot} and {the total loot of goblins}".\n'
        renamed = rename.rename(source, "loot", "swag")
        self.assertNotIn("loot", renamed)
        self.assertIn("the total swag of goblins", renamed)


class DiffingTheHeist(Folder):

    def diff(self, old, new, *flags):
        return self.command("--diff", self.write("old.english", old), self.write("new.english", new), *flags)

    def test_a_temper_that_rises_faster_is_found_by_running_both(self):
        verb = LAIR + "  Add 1 to Smaug's temper.\n\nPinch 3 for Nib.\n"
        status, said = self.diff(verb, verb.replace("Add 1 to", "Add 2 to"))
        self.assertEqual(status, 1, said)
        self.assertIn("Conclusion: changed.", said)
        self.assertIn("At the end, Smaug's temper was 1 and is 2.", said)

    def test_a_different_thing_said_is_shown_with_its_line(self):
        start = LAIR + "  Add 1 to Smaug's temper.\n\nPinch 3 for Nib.\n"
        status, said = self.diff(start + 'Say "{Nib\'s loot}".\n', start + 'Say "{Nib\'s loot} coins".\n')
        self.assertEqual(status, 1, said)
        self.assertIn("before: 3\n", said)
        self.assertIn("now:    3 coins\n", said)

    def test_a_change_one_run_does_not_reach_is_not_settled_and_says_so(self):
        idle = LAIR + "  Add 1 to Smaug's temper.\n"
        status, said = self.diff(idle, idle.replace("Add 1 to Smaug", "Add 2 to Smaug"))
        self.assertEqual(status, 1, said)
        self.assertIn("Conclusion: not settled.", said)
        self.assertIn("showed no difference. That is one run, not every case.", said)
        self.assertNotIn("No changed result", said)

    def test_the_run_is_part_of_the_data(self):
        verb = LAIR + "Pinch 3 for Nib.\n"
        status, said = self.diff(verb, verb.replace("Pinch 3", "Pinch 4"), "--json")
        report = json.loads(said)
        self.assertEqual((report["verdict"], report["run"]["status"]), ("changed", "differs"))
        self.assertIn({"what": "Nib's loot", "old": "3", "new": "4"}, report["run"]["state"])


class RenamingAcrossChapters(Folder):

    def renaming(self, *args):
        out, problems = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(problems):
            status = rename.main(list(args))
        return status, out.getvalue() + problems.getvalue()

    def setUp(self):
        super().setUp()
        self.treasury = self.write("treasury.english", TREASURY)
        self.plain = self.write("main.english", "Use the treasury chapter.\nRaid Smaug by 3.\nSay Smaug's hoard.\n")
        self.aliased = self.write("alias.english", "Use the treasury chapter as Gold.\n"
                                  "In Gold, raid Gold's Smaug by 3.\nSay Gold's Smaug's hoard.\n")

    def test_every_file_that_uses_the_chapter_is_renamed_with_it(self):
        for old, new in (("raid", "plunder"), ("hoard", "stash")):
            status, said = self.renaming(self.treasury, old, new, "--write")
            self.assertEqual(status, 0, said)
            self.assertIn("in 3 files", said)
        for path in (self.plain, self.aliased):
            status, said = self.command(path)
            self.assertEqual((status, said), (0, "17\n"))
        self.assertIn("In Gold, plunder Gold's Smaug by 3.", Path(self.aliased).read_text(encoding="utf-8"))

    def test_without_write_the_changed_lines_are_listed_and_nothing_changes(self):
        status, said = self.renaming(self.treasury, "raid", "plunder")
        self.assertEqual(status, 0, said)
        self.assertIn("main.english:2: Plunder Smaug by 3.", said)
        self.assertIn("Nothing was written.", said)
        self.assertEqual(Path(self.treasury).read_text(encoding="utf-8"), TREASURY)

    def test_a_user_with_the_new_name_already_stops_the_whole_rename(self):
        self.write("main.english", "Use the treasury chapter.\nLet the plunder be 1.\nRaid Smaug by 3.\nSay the plunder.\n")
        status, said = self.renaming(self.treasury, "raid", "plunder", "--write")
        self.assertEqual(status, 1, said)
        self.assertIn('main.english uses this chapter and already has a "plunder"', said)
        self.assertEqual(Path(self.treasury).read_text(encoding="utf-8"), TREASURY)

    def test_an_unrelated_folder_beside_this_one_is_left_alone(self):
        for name in ("bank", "other"):
            (self.folder / name).mkdir()
            self.write(f"{name}/treasury.english", TREASURY)
        self.write("other/main.english", "Use the treasury chapter.\nRaid Smaug by 3.\n")
        self.write("above.english", "Use the treasury chapter.\nRaid Smaug by 3.\n")
        self.assertEqual(list(rename._near(self.folder / "bank" / "treasury.english", None)), [])

    def test_a_program_above_the_book_is_renamed_with_its_chapter(self):
        (self.folder / "vault").mkdir()
        chapter = self.write("vault/treasury.english", TREASURY)
        program = self.write("heist.english", "Use the treasury chapter of the vault book.\nRaid Smaug by 3.\n"
                                              "Say Smaug's hoard.\n")
        status, said = self.renaming(chapter, "raid", "plunder", "--write")
        self.assertEqual(status, 0, said)
        self.assertEqual(self.command(program), (0, "17\n"))


class ScaleOfTheHeist(Folder):

    def test_a_private_tally_does_not_clash_and_cannot_be_said(self):
        self.write("treasury.english", TREASURY)
        path = self.write("main.english", "Use the treasury chapter.\nLet the tally be 7.\n"
                          "Raid Smaug by 3.\nSay the tally.\nSay Smaug's hoard.\n")
        status, said = self.command(path)
        self.assertEqual((status, said), (0, "7\n17\n"))

    def test_two_shared_raids_are_refused_and_aliases_keep_both(self):
        self.write("treasury.english", TREASURY)
        self.write("caves.english", "This chapter shares only raid.\nA cave has a depth (number).\n"
                   'To raid a cave:\n  Say "cave".\n')
        path = self.write("clash.english", "Use the treasury and caves chapters.\n")
        status, said = self.command(path, "--check")
        self.assertNotEqual(status, 0)
        self.assertIn('"raid" is also shared by the treasury chapter', said)
        path = self.write("alias.english", "Use the treasury chapter as Gold.\n"
                          "Use the caves chapter as Rock.\n"
                          "In Gold, raid Gold's Smaug by 3.\nSay Gold's Smaug's hoard.\n")
        status, said = self.command(path)
        self.assertEqual((status, said), (0, "17\n"))

    def test_the_advice_for_an_aliased_verb_is_a_sentence_that_works(self):
        self.write("treasury.english", TREASURY)
        path = self.write("main.english", "Use the treasury chapter as Gold.\nRaid Gold's Smaug by 3.\n")
        status, said = self.command(path, "--check")
        self.assertNotEqual(status, 0)
        self.assertIn('which this file uses as "Gold".', said)
        self.assertIn('Write "In Gold, raid ...".', said)
        path = self.write("main.english", "Use the treasury chapter as Gold.\n"
                          "In Gold, raid Gold's Smaug by 3.\nSay Gold's Smaug's hoard.\n")
        status, said = self.command(path)
        self.assertEqual((status, said), (0, "17\n"))

    def test_shuffling_a_goblin_leaves_the_random_library_its_lists(self):
        path = self.write("main.english", "Use the random library.\nA goblin has a loot (number).\n"
                          "There is a goblin called Nib whose loot is 0.\nTo shuffle a goblin:\n"
                          "  Set the goblin's loot to 9.\nLet the pack be a list of 7 and 7.\n"
                          "Shuffle the pack.\nShuffle Nib.\nSay the first of the pack.\nSay Nib's loot.\n")
        status, said = self.command(path)
        self.assertEqual((status, said), (0, "7\n9\n"))

    def test_a_shuffle_that_fits_the_library_and_my_verb_is_refused(self):
        path = self.write("main.english", "Use the random library.\nTo shuffle a deck (list of numbers):\n"
                          '  Say "mine".\nLet the pack be a list of 1 and 2.\nShuffle the pack.\n')
        status, said = self.command(path, "--check")
        self.assertNotEqual(status, 0)
        self.assertIn("fits both a sentence of the random library and a verb of your own", said)
        self.assertIn('"Shuffle <a list>." of the random library', said)
        self.assertIn('"Shuffle <a deck>." (line 2)', said)

    def test_closing_a_shop_and_closing_a_dialog_each_keep_their_meaning(self):
        source = ("Use the page library.\nA shop has a till (number).\nThere is a shop called Mill whose till is 0.\n"
                  "There is a dialog called help.\nTo close a shop:\n  Set the shop's till to 1.\n"
                  "Close Mill.\nClose help.\nSay Mill's till.\n")
        status, said = self.command(self.write("main.english", source))
        self.assertEqual(status, 0, said)
        self.assertTrue(said.startswith("1\n"), said)

    def test_chapters_in_a_circle_are_refused_by_name(self):
        self.write("goblins.english", "Use the dragons chapter.\n")
        path = self.write("dragons.english", "Use the goblins chapter.\n")
        status, said = self.command(path, "--check")
        self.assertNotEqual(status, 0)
        self.assertIn("use each other in a circle", said)

    def test_a_worked_out_property_shortens_a_possessive_chain(self):
        path = self.write("chain.english", "A dragon has a hoard (number).\n"
                          "A lair has a dragon (dragon).\n"
                          "The wealth of a lair is its dragon's hoard.\n"
                          "There is a dragon called Smaug whose hoard is 20.\n"
                          "There is a lair called Den whose dragon is Smaug.\n"
                          "Say Den's wealth.\n")
        status, said = self.command(path)
        self.assertEqual((status, said), (0, "20\n"))


class ExplainingSmallThings(Folder):

    def refused(self, text):
        status, said = self.command(self.write("small.english", text), "--check")
        self.assertEqual(status, 1, said)
        return said

    def test_context_knows_an_adjective_a_thing_and_a_kind_by_name(self):
        path = self.write("lair.english", LAIR + "A dragon can be asleep.\nSay whether Smaug is awake.\n")
        status, said = self.command(path, "--context", "awake")
        self.assertEqual(status, 0, said)
        self.assertIn("whether the dragon is awake", said)
        for asked, told in (("Smaug", '"Smaug" is a dragon. Ask about one of its properties, as "a dragon\'s hoard"'),
                            ("dragon", '"dragon" is a kind of thing.'),
                            ("asleep", '"asleep" is kept on each dragon and has no rule of its own')):
            with self.subTest(asked):
                status, said = self.command(path, "--context", asked)
                self.assertEqual(status, 2, said)
                self.assertIn(told, said)

    def test_a_limit_that_is_lifted_is_one_sentence(self):
        path = self.write("limit.english", "A dragon has a hoard (number).\nA dragon's hoard is never less than 0.\n"
                          "There is a dragon called Smaug whose hoard is 20.\nSay Smaug's hoard.\n")
        status, said = self.command(path, "--what-if-removed", "2")
        self.assertIn("Without line 2: 1 limit is lifted.", said)

    def test_for_every_with_a_comma_is_told_for_each(self):
        said = self.refused(LAIR + 'For every goblin, say the goblin\'s loot.\n')
        self.assertIn('To do something to each one, write "For each".', said)

    def test_a_possessive_definition_is_told_the_worked_out_form(self):
        said = self.refused("A dragon has a hoard (number).\nA lair has a dragon (dragon).\n"
                            "A lair's wealth is its dragon's hoard.\n")
        self.assertIn('write "The wealth of a lair is its dragon\'s hoard."', said)

    def test_a_titled_for_example_is_told_the_example_form(self):
        said = self.refused('For example, "a calm dragon":\n  Say 1.\n')
        self.assertIn('Write: Example "a calm dragon":', said)

    def test_chapters_in_a_circle_are_named_one_way(self):
        self.write("loop_two.english", "Use the loop one chapter.\n")
        status, said = self.command(self.write("loop_one.english", "Use the loop two chapter.\n"), "--check")
        self.assertIn("in a circle: loop one -> loop two -> loop one.", said)

    def test_a_list_of_next_words_cut_short_says_so(self):
        from englishscript import _completion
        cut = {"status": "incomplete", "explanation": "More words are needed.", "complete": False,
               "suggestions": [{"text": "name", "kind": "word", "lines": ["Say Nib's name."]}]}
        self.assertIn("This list may be short", _completion.describe(cut))


if __name__ == "__main__":
    unittest.main()
