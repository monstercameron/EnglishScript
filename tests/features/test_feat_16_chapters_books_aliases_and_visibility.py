import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_file, compile_source, lint
from tests.features._helpers import (
    assert_clean_lint,
    assert_error_is_clean,
    assert_no_banned_words,
    assert_refused,
    run_output,
)


def write_files(root, mapping):
    for rel, content in mapping.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


class ChaptersBooksAliasesAndVisibilityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_single_chapter_and_book_chapter_imports(self):
        write_files(
            self.root,
            {
                "helpers.english": (
                    "Let base bonus be 5.\n"
                    "To work out the bumped (number) of a value (number):\n"
                    "  The answer is the value + base bonus.\n"
                ),
                "almanac/calendar.english": (
                    "To work out the season (text) of a month (number):\n"
                    "  If the month is less than 4:\n"
                    '    The answer is "Winter".\n'
                    '  The answer is "Warm".\n'
                ),
            },
        )
        source = (
            "Use the helpers chapter.\n"
            "Use the calendar chapter of the almanac book.\n"
            'Say "{the bumped of 7} | {the season of 2} | {the season of 6}".\n'
        )
        self.assertEqual(run_output(source, folder=self.root), ["12 | Winter | Warm"])
        assert_clean_lint(self, source, folder=self.root)

    def test_multi_word_chapter_and_book_names_map_to_underscores(self):
        write_files(
            self.root,
            {
                "roman_numerals.english": (
                    "To work out the numeral (text) of a count (number):\n"
                    "  Choose the answer by the count:\n"
                    '    For 1, use "I".\n'
                    '    For 5, use "V".\n'
                    '    Otherwise, use "X".\n'
                ),
                "old_chronicle/king_list.english": 'Let monarch title be "Arthur".\n',
            },
        )
        source = (
            "Use the roman numerals chapter.\n"
            "Use the king list chapter of the old chronicle book.\n"
            'Say "{monarch title} {the numeral of 5}".\n'
        )
        self.assertEqual(run_output(source, folder=self.root), ["Arthur V"])
        assert_clean_lint(self, source, folder=self.root)

    def test_grouped_chapters_and_library_with_chapter_import(self):
        write_files(
            self.root,
            {
                "a.english": 'Say "load-a".\nLet alpha label be "A".\n',
                "b.english": 'Say "load-b".\nLet beta label be "B".\n',
                "c.english": 'Say "load-c".\nLet gamma label be "C".\n',
                "notes/first.english": 'Let first note be "N1".\n',
                "notes/second.english": 'Let second note be "N2".\n',
            },
        )
        grouped = (
            "Use the a, b and c chapters.\n"
            "Use the first and second chapters of the notes book.\n"
            'Say "{alpha label}-{beta label}-{gamma label}-{first note}-{second note}".\n'
        )
        self.assertEqual(
            run_output(grouped, folder=self.root),
            ["load-a", "load-b", "load-c", "A-B-C-N1-N2"],
        )

        with_lib = (
            "Use the page library and the a chapter.\n"
            'There is a heading called Banner whose wording is "Hi {alpha label}".\n'
            "Say Banner's wording.\n"
        )
        out_with_lib = run_output(with_lib, folder=self.root)
        self.assertEqual(out_with_lib[:2], ["load-a", "Hi A"])

    def test_chapter_read_once_across_diamond_imports(self):
        write_files(
            self.root,
            {
                "core.english": 'Say "core-init".\nLet core count be 1.\n',
                "left.english": "Use the core chapter.\nAdd 10 to core count.\n",
                "right.english": "Use the core chapter.\nAdd 100 to core count.\n",
            },
        )
        source = (
            "Use the left chapter.\n"
            "Use the right chapter.\n"
            "Use the core chapter.\n"
            "Say core count.\n"
        )
        self.assertEqual(run_output(source, folder=self.root), ["core-init", "111"])

    def test_chapter_aliases_for_vars_things_workouts_verbs_and_kinds(self):
        write_files(
            self.root,
            {
                "alpha.english": (
                    "A box has a size (number).\n"
                    "There is a box called Crate whose size is 10.\n"
                    "Let tally be 1.\n"
                    "To bump by a step (number):\n"
                    "  Add the step to tally.\n"
                    "  Add the step to Crate's size.\n"
                    "To work out the double (number) of a value (number):\n"
                    "  The answer is the value * 2.\n"
                ),
                "beta.english": (
                    "A box has a size (number).\n"
                    "There is a box called Crate whose size is 50.\n"
                    "Let tally be 200.\n"
                    "To bump by a step (number):\n"
                    "  Add the step to tally.\n"
                    "  Add the step to Crate's size.\n"
                    "To work out the double (number) of a value (number):\n"
                    "  The answer is the value * 3.\n"
                ),
            },
        )
        source = (
            "Use the alpha chapter as Alpha.\n"
            "Use the beta chapter as Beta.\n"
            "Let tally be 999.\n"
            "In Alpha, bump by 4.\n"
            "In Beta, bump by 7.\n"
            "Let first box (Alpha's box) be Alpha's Crate.\n"
            "Let second box (Beta's box) be Beta's Crate.\n"
            'Say "{tally}|{Alpha\'s tally}|{Beta\'s tally}".\n'
            'Say "{first box\'s size}|{second box\'s size}".\n'
            'Say "{Alpha\'s double of 5}|{Beta\'s double of 5}".\n'
        )
        self.assertEqual(
            run_output(source, folder=self.root),
            ["999|5|207", "14|57", "10|15"],
        )
        assert_clean_lint(self, source, folder=self.root)

    def test_aliased_book_chapter_and_private_names_still_hidden_through_alias(self):
        write_files(
            self.root,
            {
                "mathpack/calc.english": (
                    "This chapter shares only visible count.\n"
                    "Let visible count be 12.\n"
                    "Let secret count be 99.\n"
                ),
            },
        )
        ok_source = (
            "Use the calc chapter of the mathpack book as Calc.\n"
            "Say Calc's visible count.\n"
        )
        self.assertEqual(run_output(ok_source, folder=self.root), ["12"])

        bad_source = (
            "Use the calc chapter of the mathpack book as Calc.\n"
            "Say Calc's secret count.\n"
        )
        assert_refused(self, bad_source, folder=self.root)

    def test_shares_only_and_shares_nothing_isolate_private_definitions(self):
        write_files(
            self.root,
            {
                "east.english": (
                    "This chapter shares only run east.\n"
                    "A marker has a rank (number).\n"
                    "A marker is high when its rank is at least 5.\n"
                    "There is a marker called Flag whose rank is 7.\n"
                    "Let secret note be 10.\n"
                    "To bump private:\n"
                    "  Add 1 to secret note.\n"
                    "To run east:\n"
                    "  Bump private.\n"
                    '  Say "east:{the number of high markers}:{Flag\'s rank}:{secret note}".\n'
                ),
                "west.english": (
                    "This chapter shares only run west.\n"
                    "A marker has a rank (number).\n"
                    "A marker is high when its rank is at least 5.\n"
                    "There is a marker called Flag whose rank is 2.\n"
                    "Let secret note be 20.\n"
                    "To bump private:\n"
                    "  Add 2 to secret note.\n"
                    "To run west:\n"
                    "  Bump private.\n"
                    '  Say "west:{the number of high markers}:{Flag\'s rank}:{secret note}".\n'
                ),
                "quiet.english": (
                    "This chapter shares nothing.\n"
                    "Let hidden flag be 42.\n"
                    'Say "quiet-ran".\n'
                ),
            },
        )
        source = (
            "Use the east chapter.\n"
            "Use the west chapter.\n"
            "Use the quiet chapter.\n"
            "Let secret note be 300.\n"
            "Run east.\n"
            "Run west.\n"
            "Say secret note.\n"
        )
        self.assertEqual(
            run_output(source, folder=self.root),
            ["quiet-ran", "east:1:7:11", "west:0:2:22", "300"],
        )

    def test_private_name_of_used_chapter_refused_in_main(self):
        write_files(
            self.root,
            {
                "vault.english": (
                    "This chapter shares only open door.\n"
                    "Let secret pin be 1234.\n"
                    "To open door:\n"
                    '  Say "opened".\n'
                ),
            },
        )
        source = (
            "Use the vault chapter.\n"
            "Say secret pin.\n"
        )
        assert_refused(self, source, fragment="does not share", folder=self.root)

    def test_non_transitive_visibility(self):
        write_files(
            self.root,
            {
                "base.english": "Let base value be 77.\n",
                "middle.english": (
                    "Use the base chapter.\n"
                    "To work out the wrapped (number):\n"
                    "  The answer is base value + 1.\n"
                ),
            },
        )
        ok_source = (
            "Use the middle chapter.\n"
            "Say the wrapped.\n"
        )
        self.assertEqual(run_output(ok_source, folder=self.root), ["78"])

        bad_source = (
            "Use the middle chapter.\n"
            "Say base value.\n"
        )
        assert_refused(self, bad_source, folder=self.root)

    def test_shared_kind_brings_stored_properties_and_their_choice_sets(self):
        write_files(
            self.root,
            {
                "duel.english": (
                    "This chapter shares only duel, Match.\n"
                    "An outcome is one of win, draw or loss.\n"
                    "A duel has a status (outcome) and a round count (number).\n"
                    "There is a duel called Match whose status is draw and whose round count is 1.\n"
                ),
            },
        )
        source = (
            "Use the duel chapter.\n"
            "Set Match's status to win.\n"
            "Add 2 to Match's round count.\n"
            'Say "{Match\'s status}:{Match\'s round count}".\n'
        )
        self.assertEqual(run_output(source, folder=self.root), ["win:3"])
        assert_clean_lint(self, source, folder=self.root)

    def test_shared_kind_keeps_unlisted_adjectives_and_worked_out_properties_private(self):
        write_files(
            self.root,
            {
                "items.english": (
                    "This chapter shares only crate, Crate One.\n"
                    "A crate has a weight (number).\n"
                    "A crate is heavy when its weight is at least 10.\n"
                    "The doubled weight of a crate is its weight * 2.\n"
                    "There is a crate called Crate One whose weight is 15.\n"
                ),
            },
        )
        assert_refused(
            self,
            "Use the items chapter.\nIf Crate One is heavy:\n  Say 1.\n",
            folder=self.root,
        )
        assert_refused(
            self,
            "Use the items chapter.\nSay Crate One's doubled weight.\n",
            folder=self.root,
        )

    def test_unshared_kind_returned_by_shared_workout_cannot_read_property_or_be_removed(self):
        write_files(
            self.root,
            {
                "opaque.english": (
                    "This chapter shares only mint handle.\n"
                    "A handle has a code (number).\n"
                    "There is a handle called First Handle whose code is 42.\n"
                    "To work out the mint handle (handle):\n"
                    "  The answer is First Handle.\n"
                ),
            },
        )
        ok_source = (
            "Use the opaque chapter.\n"
            "Let h be the mint handle.\n"
            "Say h.\n"
        )
        self.assertEqual(run_output(ok_source, folder=self.root), ["First Handle"])

        assert_refused(
            self,
            "Use the opaque chapter.\nLet h be the mint handle.\nSay h's code.\n",
            folder=self.root,
        )
        assert_refused(
            self,
            "Use the opaque chapter.\nLet h be the mint handle.\nRemove h.\n",
            folder=self.root,
        )

    def test_cross_chapter_rules_and_reactions_apply_to_shared_world(self):
        write_files(
            self.root,
            {
                "ledger.english": (
                    "This chapter shares only account, Main Account.\n"
                    "An account has a balance (money).\n"
                    "An account's balance is never less than $0.\n"
                    "An account is empty when its balance is $0.\n"
                    "There is an account called Main Account whose balance is $50.\n"
                    "Whenever an account becomes empty:\n"
                    '  Say "alarm:{the account}".\n'
                ),
            },
        )
        source = (
            "Use the ledger chapter.\n"
            "Try:\n"
            "  Subtract $60 from Main Account's balance.\n"
            "If that fails because of a broken rule:\n"
            '  Say "rule-held".\n'
            "Subtract $50 from Main Account's balance.\n"
            "Say Main Account's balance.\n"
        )
        self.assertEqual(
            run_output(source, folder=self.root),
            ["rule-held", "alarm:Main Account", "$0"],
        )

    def test_v1_program_using_v01_chapter(self):
        write_files(
            self.root,
            {
                "legacy.english": (
                    "EnglishScript 0.1.\n"
                    "This chapter shares only legacy sum.\n"
                    "To work out the legacy sum (number) of a left (number) with a right (number):\n"
                    "  The answer is the left + the right.\n"
                ),
            },
        )
        source = (
            "EnglishScript 1.0.\n"
            "Use the legacy chapter.\n"
            "Say the legacy sum of 14 with 28.\n"
        )
        self.assertEqual(run_output(source, folder=self.root), ["42"])
        assert_clean_lint(self, source, folder=self.root)

    def test_chapter_alias_implementing_behavioral_contract(self):
        write_files(
            self.root,
            {
                "flat_pricing.english": (
                    "This chapter shares only fee.\n"
                    "To work out the fee (money) for an amount (money):\n"
                    "  This value works only when the amount is at least $0.\n"
                    "  This value never fails.\n"
                    "  By the end, the answer is at least $0.\n"
                    "  The answer is $3.\n"
                ),
                "percent_pricing.english": (
                    "This chapter shares only fee.\n"
                    "To work out the fee (money) for an amount (money):\n"
                    "  This value works only when the amount is at least $0.\n"
                    "  This value never fails.\n"
                    "  By the end, the answer is at least $0.\n"
                    "  The answer is 10% of the amount.\n"
                ),
            },
        )
        source = (
            "Use the flat pricing chapter as Flat.\n"
            "Use the percent pricing chapter as Pct.\n"
            "A fee engine must know how to:\n"
            "  work out the fee (money) for an amount (money).\n"
            "A fee engine must promise that:\n"
            "  For the fee:\n"
            "    This value works only when the amount is at least $0.\n"
            "    This value never fails.\n"
            "    By the end, the answer is at least $0.\n"
            "Flat is a fee engine.\n"
            "Pct is a fee engine.\n"
            "To quote with an engine (fee engine) for a sum (money):\n"
            "  This verb works only when the sum is at least $0.\n"
            "  Say the engine's fee for the sum.\n"
            "Quote with Flat for $50.\n"
            "Quote with Pct for $50.\n"
        )
        self.assertEqual(run_output(source, folder=self.root), ["$3", "$5"])

    def test_circular_imports_refused(self):
        write_files(
            self.root,
            {
                "a.english": "Use the b chapter.\nLet a val be 1.\n",
                "b.english": "Use the a chapter.\nLet b val be 2.\n",
            },
        )
        assert_refused(self, "Use the a chapter.\n", fragment="->", folder=self.root)

    def test_missing_chapter_refused_cleanly(self):
        write_files(self.root, {"present.english": "Let x be 1.\n"})
        assert_refused(self, "Use the missing chapter.\n", fragment="missing", folder=self.root)

    def test_duplicate_use_of_same_chapter_refused(self):
        write_files(self.root, {"once.english": "Let x be 1.\n"})
        source = "Use the once chapter.\nUse the once chapter.\n"
        assert_refused(self, source, folder=self.root)

    def test_use_inside_block_refused(self):
        write_files(self.root, {"once.english": "Let x be 1.\n"})
        source = "If 1 is 1:\n  Use the once chapter.\n"
        assert_refused(self, source, folder=self.root)

    def test_shares_not_first_sentence_refused(self):
        write_files(
            self.root,
            {
                "late_share.english": (
                    "Let x be 1.\n"
                    "This chapter shares only x.\n"
                ),
            },
        )
        assert_refused(self, "Use the late share chapter.\n", folder=self.root)

    def test_sharing_undefined_name_refused(self):
        write_files(
            self.root,
            {
                "bad_share.english": (
                    "This chapter shares only ghost value.\n"
                    "Let real value be 1.\n"
                ),
            },
        )
        assert_refused(self, "Use the bad share chapter.\n", fragment="ghost value", folder=self.root)

    def test_two_chapters_sharing_same_global_name_without_alias_refused(self):
        write_files(
            self.root,
            {
                "first.english": "Let shared total be 1.\n",
                "second.english": "Let shared total be 2.\n",
            },
        )
        source = "Use the first chapter.\nUse the second chapter.\n"
        assert_refused(self, source, fragment="shared total", folder=self.root)

    def test_ambiguous_book_folder_in_both_chapter_dir_and_main_dir_refused(self):
        write_files(
            self.root,
            {
                "shared/item.english": "Let v be 1.\n",
                "sub/shared/item.english": "Let v be 2.\n",
                "sub/entry.english": "Use the item chapter of the shared book.\n",
            },
        )
        source = "Use the entry chapter of the sub book.\n"
        assert_refused(self, source, folder=self.root)

    def test_in_memory_read_override_for_unsaved_editor_chapters(self):
        write_files(
            self.root,
            {
                "draft.english": 'This chapter shares only slogan.\nLet slogan be "disk".\n',
            },
        )
        unsaved = {
            "draft.english": 'This chapter shares only slogan.\nLet slogan be "memory".\n',
            "virtual_only.english": 'This chapter shares only tag.\nLet tag be "unsaved".\n',
        }

        def read_override(path):
            return unsaved.get(path.name)

        source = (
            "Use the draft chapter.\n"
            "Use the virtual only chapter.\n"
            'Say "{slogan}:{tag}".\n'
        )
        out = []
        program = compile_source(source, self.root, read=read_override)
        program.run(out.append)
        self.assertEqual(out, ["memory:unsaved"])

        problems = lint(source, self.root, read=read_override)
        self.assertEqual([p for p in problems if p.kind == "error"], [])
        for problem in problems:
            assert_no_banned_words(self, problem.message, "lint message")

    def test_chapter_runtime_error_names_chapter_and_stays_clean(self):
        write_files(
            self.root,
            {
                "boom.english": (
                    "To trigger boom:\n"
                    "  Say 1 / 0.\n"
                ),
            },
        )
        main = self.root / "main.english"
        main.write_text("Use the boom chapter.\nTrigger boom.\n", encoding="utf-8")
        with self.assertRaises(EnglishError) as caught:
            compile_file(main).run(lambda *_: None)
        assert_error_is_clean(self, caught.exception, "chapter runtime error")
        self.assertIn("boom.english", caught.exception.render("main.english").lower())


if __name__ == "__main__":
    unittest.main()
