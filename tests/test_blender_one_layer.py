from pathlib import Path
import tempfile
import unittest

from englishscript import EnglishError, compile_file, compile_source


HEADER = "Use structured English.\n"


def run(source):
    said = []
    with tempfile.TemporaryDirectory() as folder:
        compile_source(source, folder=folder).run(said.append)
    return said


class OneLayerTests(unittest.TestCase):
    def both(self, source, expected):
        for text in (source, HEADER + source):
            with self.subTest(header=text.startswith(HEADER)):
                self.assertEqual(run(text), expected)

    def refused(self, source, message):
        for text in (source, HEADER + source):
            with self.subTest(header=text.startswith(HEADER)):
                with self.assertRaisesRegex(EnglishError, message):
                    run(text)

    def test_quoted_words_are_never_rewritten(self):
        self.both('Let cups be a list of 1.\nSay "Pick the only one of the cups, if any.".\n',
                  ["Pick the only one of the cups, if any."])
        self.both('Let q be an empty queue of text.\n'
                  'Add "go to the back of the queue of x" to the back of q.\n'
                  'Take the first of q as item.\nSay item.\n',
                  ["go to the back of the queue of x"])
        self.both('Let xs be a list of 5.\nFor each x in xs with their positions:\n'
                  '  Say "{x\'s value}, not x\'s value".\n', ["5, not x's value"])

    def test_require_takes_quoted_text(self):
        self.both('Let w be "Bo".\nRequire w to be "Bo".\nSay "ok".\n', ["ok"])
        self.refused('Let w be "Al".\nRequire w to be "Bo".\n', 'Requirement failed: w is "Bo".')
        self.both('Let w be "abc".\nRequire w to contain "a".\nSay "ok".\n', ["ok"])

    def test_require_of_two_conditions_checks_both(self):
        for n in (0, 2, 5):
            source = f"Let n be {n}.\nRequire n to be more than 1 and n is less than 3.\nSay n.\n"
            if n == 2:
                self.both(source, ["2"])
            else:
                self.refused(source, "Requirement failed")

    def test_require_does_not_negate_words_in_its_subject(self):
        self.both('A dog has an age (number).\nThere is a new dog whose age is 2.\n'
                  'Require the number of dogs whose age is 2 to be 1.\nSay "ok".\n', ["ok"])

    def test_a_declared_verb_keeps_its_sentences(self):
        self.both('To require a payment (number) to a payee (text):\n  Say the payee.\nRequire 3 to "Bo".\n', ["Bo"])
        self.both('To expect a guest (text):\n  Say the guest.\nExpect "Bo".\n', ["Bo"])
        self.both('To section a wall (text):\n  Say the wall.\nSection "north".\n', ["north"])

    def test_a_property_called_back_is_not_a_queue(self):
        self.both("A coin has a back (number).\nLet c be a new coin whose back is 1.\n"
                  "Add 1 to the back of c.\nSay the back of c.\n", ["2"])

    def test_a_property_called_count_leaves_tally_counts_working(self):
        self.assertEqual(run(HEADER + "A score has a count (number).\nA potion is one of tonic or salve.\n"
                             "A bag has an inventory (map from potion to number).\n"
                             "Let stock be a new bag whose inventory is an empty map from potion to number.\n"
                             "Set the entry for tonic in stock's inventory to 2.\n"
                             "Expect the count of tonics in stock's inventory to be 2.\n"
                             "Say the count of tonics in stock's inventory.\n"), ["2"])

    def test_queues_still_lower_beside_a_back_property_and_similar_verbs(self):
        self.assertEqual(run(HEADER + "A coin has a back (number).\nTo take a coin (coin):\n  Say coin's back.\n"
                             "To change a guard (text):\n  Say guard.\n"
                             "Let q be an empty queue of numbers.\nAdd 4 to the back of q.\n"
                             "Take the first of q as item.\nSay item.\n"), ["4"])

    def test_a_verb_that_changes_something_else_keeps_the_change_bound(self):
        self.refused("A box has a count (number) and a total (number).\n"
                     "Let thing be a new box whose count is 1 and whose total is 2.\n"
                     'To change a guard (text):\n  Say guard.\nTo bump a b (box):\n'
                     "  Change only the b's count.\n  Add 1 to the b's total.\nBump thing.\n",
                     "promises to change only")

    def test_tallies_need_no_header_and_add_to_a_count(self):
        self.both("A mood is one of glad or sad.\nLet t be an empty tally of moods.\n"
                  "Add 2 to the count of glads in t.\nSay the count of glads in t + 1.\n"
                  "Say the count of sads in t.\n", ["3", "0"])
        self.refused("A mood is one of glad or sad.\nLet t be an empty tally of moods.\n"
                     "Subtract 1 from the count of sads in t.\n", "The count of sads would go below 0")

    def test_example_bodies_read_the_same_forms(self):
        source = ('Use structured English.\nA mood is one of glad or sad.\nA person has a label (text).\n'
                  'There is a person called Ann whose label is "A".\n'
                  'Example "counting":\n  Let t be an empty tally of moods.\n  Set the count of glads in t to 2.\n'
                  '  Add 1 to the count of glads in t.\n  Let pool be a list of Ann.\n'
                  '  Say the label of (the only one of the pool, if any) or else "none".\n'
                  '  Expect the count of glads in t to be 3.\nSay "done".\n')
        output = []
        report = compile_source(source).run(output.append, testing=True)
        self.assertEqual(output[-1], "done")

    def test_a_possessive_reads_a_worked_out_value(self):
        box = ("A box has a side (number).\nA room has a chest (box).\n"
               "To work out the area (number) of a box:\n  The answer is its side * its side.\n"
               "There is a box called Tin whose side is 5.\nThere is a room called Den whose chest is Tin.\n")
        self.both(box + "Say Tin's area.\nSay Den's chest's area + the area of Tin.\n"
                  "For each box:\n  Say its area.\n", ["25", "50", "25"])
        self.refused(box + "Set Tin's area to 3.\n", "be changed")
        self.refused(box + "Say Den's area.\n", 'A room has no "area".')

    def test_a_worked_out_value_reads_wherever_a_property_does(self):
        tins = ("A tin has a width (number) and a private cost (number).\n"
                "There is a tin called Big whose width is 3 and whose cost is 1.\n"
                "There is a tin called Small whose width is 1 and whose cost is 2.\n"
                "To work out the area (number) of a tin:\n  The answer is its width * its width.\n")
        self.both(tins + "Say the number of tins whose area is more than 2.\n"
                  "Say the number of tins where its area is more than 2.\n"
                  "Say whether every tin's area is more than 0.\n"
                  "For each t in all tins in order of area:\n  Say t's width.\n"
                  "For each t in all tins in order of area descending:\n  Say t's width.\n",
                  ["1", "1", "yes", "1", "3", "3", "1"])
        self.refused(tins + "To work out the worth (number) of a tin:\n  The answer is its cost.\n"
                     "For each t in all tins in order of worth:\n"
                     '  Write t\'s name to the file "out.txt".\n', "private")
        self.both(tins + "Say the total area of all tins.\nSay the total area of all tins whose width is 3.\n",
                  ["10", "9"])
        self.refused(tins + "To work out the worth (number) of a tin:\n  The answer is its cost.\n"
                     'Write "{the total worth of all tins}" to the file "out.txt".\n', "private")

    def test_two_readings_of_a_count_are_refused_with_both_named(self):
        score = ("A score has a count (number).\nLet stock be a new score whose count is 9.\n"
                 "Let held be an empty map from score to number.\nLet other be an empty map from number to number.\n")
        self.refused(score + "Say the entry for the count of stock in held or else 5.\n",
                     'has two readings: your own "count"')
        self.both(score + "Say the entry for the count of stock in other or else 5.\n", ["5"])

    def test_forms_run_without_the_header(self):
        self.both("Let n be 1.\nExpect n to be 1.\nSay n.\n", ["1"])
        self.both("A die roll is a whole number between 1 and 6.\nLet d (die roll) be 3.\nSay d.\n", ["3"])
        self.both("A crew size is a whole number that is at least 1.\nLet d (crew size) be 3.\nSay d.\n", ["3"])
        self.both("Section Receipts.\nWhen the program starts:\n  Say 1.\n", ["1"])
        self.both('A dragon has:\n  An age (number).\n  A lair (text).\n'
                  'Let d be a new dragon whose age is 3 and whose lair is "x".\nSay d\'s age.\n', ["3"])
        self.both("Let xs be a list of 4.\nLet x be the only one of the xs, if any.\nSay x or else 0.\n", ["4"])
        self.refused("Let xs be a list of 1 and 2.\nLet x be the only one of the xs, if any.\n",
                     "Expected at most one result")
        self.both("To show a count (number):\n  If the count is 1, stop.\n  Say the count.\nShow 1.\nShow 2.\n", ["2"])
        self.both('To work out the sign (text) of a count (number):\n  If the count is less than 0, answer "minus".\n'
                  '  The answer is "plus".\nSay the sign of -1.\n', ["minus"])

    def test_verb_forms_run_without_the_header(self):
        box = ("A box has a count (number) and a total (number).\n"
               "Let thing be a new box whose count is 1 and whose total is 2.\nTo bump a b (box):\n")
        end = "Bump thing.\nSay thing's count.\n"
        self.both(box + "  Change only the b's count.\n  Add 1 to the b's count.\n" + end, ["2"])
        self.both(box + "  Finish with:\n    Add 1 to the b's count.\n    Leave the b's total unchanged.\n" + end,
                  ["2"])
        self.both(box + "  On return:\n    Expect the b's count to have increased by 1.\n"
                        "  Add 1 to the b's count.\n" + end, ["2"])
        self.both(box + "  If the b's count is more than 5, finish with:\n    Leave the b's count unchanged.\n"
                        "  Add 1 to the b's count.\n" + end, ["2"])
        self.refused(box + "  Change only the b's count.\n  Add 1 to the b's total.\n" + end, "promises to change only")


class ResultTests(unittest.TestCase):
    def run_source(self, source):
        out = []
        compile_source(source).run(out.append, ask=lambda question: "Ada")
        return out

    def test_be_the_result_names_what_a_sentence_produces(self):
        self.assertEqual(self.run_source('Ask "Who?" and let the label (text) be the result.\nSay the label.\n'), ["Ada"])

    def test_letting_a_name_be_a_verb_says_how_to_fetch_its_result(self):
        source = ('To greet a person (text), giving (text):\n  The answer is the person.\n'
                  'Let x be greet "Ann".\nSay x.\n')
        with self.assertRaisesRegex(EnglishError, "is something to do") as caught:
            compile_source(source)
        self.assertEqual(caught.exception.hint, 'Write: Greet "Ann" and let x be the result.')


class BookAndGlossaryTests(unittest.TestCase):
    def build(self, files):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        for name, text in files.items():
            path = Path(temporary.name) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        said = []
        compile_file(Path(temporary.name) / "main.english").run(said.append)
        return said

    def test_a_book_import_needs_no_header(self):
        self.assertEqual(self.build({"main.english": "From Almanac, use Calendar and Feasts.\n",
                                     "almanac/calendar.english": 'Say "calendar".\n',
                                     "almanac/feasts.english": 'Say "feasts".\n'}), ["calendar", "feasts"])

    def test_the_glossary_of_a_project_needs_no_header(self):
        project = "Project Reports.\nVersion 1.0.0.\nThe main program is Main.\nUse the glossary.\n"
        glossary = "Glossary.\nA rating is one of low or high.\nA score is a whole number that is at least 0.\n"
        for header in ("", HEADER):
            with self.subTest(header=header):
                self.assertEqual(self.build({
                    "project.english": project, "glossary.english": header + glossary,
                    "main.english": header + "Use the Ranks chapter.\nLet points (score) be 3.\nSay points.\n",
                    "ranks.english": 'Let the rank (rating) be high.\nSay the rank.\n',
                }), ["high", "3"])

    def test_a_chapter_may_still_describe_a_glossary_word_for_itself(self):
        self.assertEqual(self.build({
            "project.english": "Project Reports.\nVersion 1.0.0.\nThe main program is Main.\nUse the glossary.\n",
            "glossary.english": "Glossary.\nA rating is one of low or high.\n",
            "main.english": "A rating is one of poor or fine.\nLet r (rating) be fine.\nSay r.\n",
        }), ["fine"])


class NeighbouringFormsTests(unittest.TestCase):
    both = OneLayerTests.both
    refused = OneLayerTests.refused
    PATIENT = "A patient has an age (number) and a nickname (text).\nTo work out the score (number) of a patient:\n"

    def test_a_one_sentence_exit_may_say_the_answer_is(self):
        self.both('To work out the size (text) of a count (number):\n  If the count is 1, the answer is "one".\n'
                  '  The answer is "many".\nSay the size of 1.\n', ["one"])

    def test_every_part_of_an_if_takes_a_one_sentence_exit(self):
        self.both('To check a count (number):\n  If the count is 1, stop.\n  Otherwise if the count is 2, stop.\n'
                  '  Otherwise, stop.\n  Say "never".\nCheck 1.\nCheck 3.\nSay "end".\n', ["end"])

    def test_both_dependency_promises_read_articles_and_blocks_alike(self):
        for promise in ("depends only on a patient's age", "depends only on:\n    a patient's age",
                        "may never depend on:\n    a patient's nickname"):
            self.both(self.PATIENT + f"  The answer {promise}.\n  The answer is the patient's age.\nSay 1.\n",
                      ["1"])
        self.refused(self.PATIENT + "  The answer depends only on:\n    the patient's nickname.\n"
                     "  The answer is the patient's age.\n", "which is not listed")

    def test_a_range_type_needs_no_header(self):
        for words in ("between 1 and 5", "that is at least 1"):
            self.both(f"An age is a whole number {words}.\nLet x be 3 as an age.\nSay x.\n", ["3"])
        self.refused("An age is a whole number from 1 through 5.\n", 'written "between 1 and 5"')
        self.refused("An age is a whole number between 5 and 1.\n", "lower bound \\(5\\) is more than")

    def test_a_chapter_heading_names_its_file(self):
        self.both('Chapter Main.\nSay "x".\n', ["x"])
        self.refused('Say "x".\nChapter Late.\n', "Chapter")



class HeaderMakesNoDifferenceTests(unittest.TestCase):
    def test_dated_properties_read_the_same_without_the_header(self):
        source = (
            'A worker has a historical salary (money).\n'
            'There is a worker called Alice whose salary is $0.\n'
            'Set Alice\'s salary to $5, effective on the date "2026-01-01".\n'
            'Say Alice\'s salary.\n'
            'Say Alice\'s salary as of date "2025-01-01" or else $1.\n'
        )
        for head in ("", "Use structured English.\n"):
            with self.subTest(head):
                said = []
                compile_source(head + source).run(said.append)
                self.assertEqual(said, ["$5", "$1"])


class ExampleBodyTests(unittest.TestCase):
    SOURCE = (
        'A desk has a count (number).\n'
        'There is a desk called Office whose count is 0.\n'
        'Example "one":\n'
        '    Add 1 to Office\'s count.\n'
        '\n'
        '    Expect Office\'s count to be 1.\n'
    )

    def test_a_body_may_be_indented_and_hold_blank_lines_with_either_header(self):
        for head in ("", "Use structured English.\n"):
            with self.subTest(head):
                results = compile_source(head + self.SOURCE).test_examples()
                self.assertEqual([item.held for items in results.values() for item in items], [True])

    def test_a_tab_is_refused_the_same_way_with_either_header(self):
        for head in ("", "Use structured English.\n"):
            with self.subTest(head), self.assertRaisesRegex(EnglishError, "indented with a tab"):
                compile_source(head + self.SOURCE.replace("    ", "\t"))

if __name__ == "__main__":
    unittest.main()
