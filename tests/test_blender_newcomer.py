import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source, lint

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def source(name):
    return (EXAMPLES / f"{name}.english").read_text(encoding="utf-8")


class NewcomerPrograms(unittest.TestCase):
    def test_every_scenario_holds(self):
        for name, scenarios in (("bakery", 3), ("greenhouse", 2)):
            with self.subTest(name):
                self.assertEqual(lint(source(name)), [])
                report = compile_source(source(name)).test_report(seed=0)
                self.assertFalse(report.failed)
                self.assertEqual(len(report.runs), scenarios)

    def test_the_greenhouse_waters_its_dry_beds(self):
        said = []
        compile_source(source("greenhouse")).run(out=said.append, simulated=True)
        self.assertEqual(said, ["Watered South: 60.", "Watered North: 60.", "Watered South: 65.", "South is dry",
                                "East is dry", "North is dry", "South is dry", "Tank: 130."])


class NewcomerMessages(unittest.TestCase):
    def refused(self, text, *said):
        with self.assertRaises(EnglishError) as caught:
            compile_source(text)
        shown = caught.exception.render()
        for part in said:
            self.assertIn(part, shown)

    PATIENTS = ('A patient has a wait (number).\nA patient can be waiting.\nA doctor has a count (number).\n'
                'A doctor can be free.\nThere is a patient called Ada whose wait is 0.\n'
                'There is a doctor called Osei whose count is 0.\n')

    def test_names_that_are_taken(self):
        self.refused("A tool has a name (text).\n", "A thing is named where it is made")
        self.refused('A patient has a wait (number).\nA patient can be called.\n', '"summoned"')

    def test_one_adjective_to_a_sentence(self):
        kind = "A doctor has a count (number).\n"
        self.refused(kind + "A doctor can be free or busy.\n", '"can be" gives one yes-or-no fact')
        self.refused(kind + "A doctor can be waiting for.\n", "takes a role")
        self.refused(kind + "A doctor can be very busy.\n", 'An adjective is one word, and "very busy" is two.')

    def test_states_and_advice(self):
        self.refused(self.PATIENTS + "Ada is now waiting.\n", "Write: Now Ada is waiting.")
        self.refused(self.PATIENTS + "The doctor must be free.\n", '"must be" is not a sentence')
        self.refused("A doctor has a count (number).\nA doctor can be free.\n"
                     "There is a doctor called Osei whose count is 0 and who is free.\n",
                     "A state is written before the kind")
        self.refused('If there is nobody waiting:\n  Say "a".\n', '"There is no ..." can\'t be asked as a condition.')

    def test_definitions_and_rules(self):
        self.refused("A shop has a count (number).\nIf 1 is 1:\n  There is a shop called Main whose count is 1.\n"
                     "  A shop can be open.\n", "belongs at the top level")
        self.refused("Let till be $1.\nThe till is never less than $0.\n",
                     "A rule is about a property of a kind of thing, not about a variable.")
        self.refused('A tool has a count (number).\nTo mark a tool broken:\n  Say "x".\n',
                     'A verb\'s name ends where "a tool" begins')

    def test_a_plural_property_takes_some(self):
        self.refused("A player has points (number).\n", 'A property takes an article: "some points".')
        compile_source("A player has some points (number).\n")

    def test_when_is_not_how_a_reaction_begins(self):
        self.refused('A door has a size (number).\nA door can be open.\nWhen a door becomes open:\n  Say "in".\n',
                     'A reaction begins with "Whenever", not "When".')

    def test_a_second_role_of_one_kind_needs_a_name(self):
        self.refused('A player has a rank (number).\nTo pair a player with another player:\n  Say "x".\n',
                     'such as "a rival (player)"')

    def test_a_variable_made_further_down(self):
        self.refused('To count:\n  Add 1 to the tally.\nLet tally be 0.\nCount.\n',
                     "It is made further down, on line 3.")

    def test_a_set_of_choices_as_a_role(self):
        self.refused('A result is one of win or loss.\nTo record a result:\n  Say "x".\n',
                     '"Result" is a set of choices', '"a chosen result (result)"')

    def test_otherwise_if_reads_with_or_without_the_comma(self):
        for branch in ("Otherwise if", "Otherwise, if"):
            said = []
            compile_source('A mood is one of glad or cross.\nTo judge a mood (mood):\n  If the mood is glad:\n'
                           f'    Say "a".\n  {branch} the mood is cross:\n    Say "b".\n'
                           'Let moods be a list of glad, cross.\nFor each found in moods:\n  Judge found.\n').run(out=said.append)
            self.assertEqual(said, ["a", "b"], branch)

    def test_a_list_item_may_fill_a_choice(self):
        said = []
        compile_source('A result is one of win or loss.\nLet results be a list of win, loss.\n'
                       'To show an outcome (result):\n  Say "{the outcome}".\n'
                       'Let found be item 2 of results.\nIf found is not nothing:\n  Show found.\n'
                       'Show the first of results or else win.\n').run(out=said.append)
        self.assertEqual(said, ["loss", "win"])
        self.refused('A result is one of win or loss.\nLet results be a list of win.\n'
                     'To show an outcome (result):\n  Say "x".\nShow item 1 of results.\n', "may be nothing")

    def test_ways_to_order_and_to_add_up(self):
        start = 'A tool has a price (number).\nThere is a tool called Saw whose price is 1.\n'
        self.refused(start + "Let found be all tools sorted by price.\n", '"in order of <property>"')
        self.refused(start + "Say the sum of the price of all tools.\n", 'Write "the total price of ...".')

    def test_a_table_written_another_way(self):
        self.refused("The price table has the columns crop and dose:\n  tomato, 30.\n",
                     "This isn't how a table is written.")

    def test_an_adjective_of_two_words(self):
        self.refused("A good has a stock (number).\nA good is sold out when its stock is 0.\n",
                     'An adjective is one word, and "sold out" is two.')

    def test_text_is_not_a_page_element(self):
        self.refused("Use the page library.\nThere is a text called Total.\n", "Words on a page go in a paragraph")


if __name__ == "__main__":
    unittest.main()
