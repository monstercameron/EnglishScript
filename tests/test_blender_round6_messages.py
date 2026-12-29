from pathlib import Path
import tempfile
import unittest

from englishscript import EnglishError, compile_source


class RoundSixMessageTests(unittest.TestCase):
    def refused(self, source, message):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn(message, caught.exception.message)

    def test_a_spanish_role_word_is_named(self):
        self.refused("Este programa está escrito en español.\nUn socio tiene un nivel (número).\n"
                     "Para sumar un monto (número) a un miembro (socio):\n  Diga monto.\n",
                     "«a» no puede unir un papel")

    def test_a_tensor_fill_is_a_written_number(self):
        self.refused("EnglishScript 1.25.\nUse the tensors library.\nLet k be 2.\n"
                     "Let X be a matrix of size 2 by 2 filled with k.\n", "takes a number written out")

    def test_a_place_block_outside_a_verb_is_named(self):
        self.refused("A catalog has a stock (number).\nA catalog lives on the server.\n"
                     "There is a catalog called Main whose stock is 5.\nTry:\n  On the server:\n"
                     "    Add 1 to Main's stock.\nIf that fails because of a network outage:\n  Say \"offline\".\n",
                     "goes inside a verb")

    def test_a_count_change_at_a_private_choice_says_it_can_fail(self):
        self.refused("A mood is one of glad, sad or calm.\nA member has a private mood (mood).\n"
                     "There is a member called Ann whose mood is sad.\nLet t be an empty tally of moods.\n"
                     "Subtract 1 from the count of Ann's mood in t.\n", "Changing a count can fail")

    def test_a_loop_on_an_open_question_is_named(self):
        self.refused("Let n be 0.\nIt is undecided whether:\n  Weekends count.\nUntil decided:\n"
                     '  Say "ask".\nWhile weekends count:\n  Set n to 1.\n', "can't govern a loop")

    def test_a_reversible_step_that_asks_says_so(self):
        self.refused('Let n be 0.\nDo as a step called "x":\n  Add 1 to n.\n'
                     '  Ask the model "hi" and let r (text) be the reply.\n', "cannot ask")

    def test_a_bad_row_of_cases_gives_the_rule_for_case_files(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "cases.json").write_text("nonsense\n", encoding="utf-8")
            source = ('An order is a record with an amount (number).\nExample "Orders" for each order in the file "cases.json":\n'
                      "  Expect the order's amount to be at least 0.\n")
            report = compile_source(source, folder=folder).test_report()
        said = report.refused[0][1].render("cases.english")
        self.assertIn("starting with [", said)
        self.assertIn("a file of cases is a JSON list", said)


    def test_a_tally_without_empty_is_explained(self):
        self.refused("A mood is one of glad or sad.\nLet t be a tally of moods.\n", "an empty tally")

    def test_a_total_of_text_is_refused_with_a_space_after_the_colon(self):
        self.refused('A sale has a note (text).\nLet x be the total note of all sales.\n', '"note": it is')

if __name__ == "__main__":
    unittest.main()
