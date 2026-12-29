import unittest

from englishscript import EnglishError, compile_source, lint

DRAGONS = """A dragon has an age (number) and a shelf (list of text).
There is a dragon called Smaug whose age is 5.
There is a dragon called Norbert whose age is 1.
"""
FINDS = """Let the finds be a list of "cup" and "ring".
Let the arrivals be an empty list of text.
"""
PRIVATE = """An account has a private note (text).
There is an account called Main whose note is "secret".
Let notes be a list of Main's note.
Let out be an empty list of text.
"""


def said(source):
    out = []
    compile_source(source).run(out=out.append)
    return out


def refusal(source):
    try:
        compile_source(source)
    except EnglishError as error:
        return error
    raise AssertionError("the program was accepted")


class AddingEachOfAList(unittest.TestCase):
    def test_the_items_are_added_in_order(self):
        source = FINDS + 'Add each of the finds to the arrivals.\nAdd each of the arrivals to the arrivals.\nSay the arrivals joined with " ".\n'
        self.assertEqual(said(source), ["cup ring cup ring"])

    def test_into_the_property_of_each_thing_and_after_a_comma(self):
        source = (DRAGONS + FINDS + "For each dragon:\n  Add each of the finds to its shelf.\n" +
                  "If 1 is 1, add each of Smaug's shelf to the arrivals.\n" +
                  'Say Norbert\'s shelf joined with " ".\nSay the arrivals joined with " ".\n')
        self.assertEqual(said(source), ["cup ring", "cup ring"])

    def test_inside_another_loop(self):
        head = DRAGONS + 'Add "cup" to Smaug\'s shelf.\nLet held be an empty list of text.\n'
        tail = 'Say held joined with " ".\n'
        each = "  Add each of the dragon's shelf to held.\n"
        self.assertEqual(said(head + "For each dragon:\n" + each + tail), ["cup"])
        self.assertEqual(said(head + "Repeat 2 times:\n  For each dragon:\n  " + each + tail), ["cup cup"])

    def test_it_is_refused_where_it_could_mean_an_item(self):
        source = (DRAGONS + "A nest has some dragons (list of dragons) and a friends (list of dragons).\n" +
                  "There is a nest called Home.\nFor each nest:\n  Add each of Home's dragons to its friends.\n")
        self.assertIn('"it" could mean each item', refusal(source).message)

    def test_adding_a_whole_list_shows_the_sentence_that_works(self):
        error = refusal(FINDS + "Add the finds to the arrivals.\n")
        self.assertIn("a whole list of them", error.message)
        self.assertIn("Add each of the finds to the arrivals.", error.hint)
        self.assertEqual(error.fix, {"line": 3, "text": "Add each of the finds to the arrivals."})

    def test_what_is_not_a_list_is_refused(self):
        self.assertIn("not a list", refusal(DRAGONS + FINDS + "Add each of Smaug to the arrivals.\n").message)
        self.assertIn("puts items into a list", refusal(FINDS + "Let n be 0.\nAdd each of the finds to n.\n").message)
        self.assertIn("holds numbers", refusal(FINDS + "Let ns be an empty list of numbers.\nAdd each of the finds to ns.\n").message)

    def test_a_proof_names_the_sentence_and_not_a_loop_nobody_wrote(self):
        source = FINDS + "Add each of the finds to the arrivals.\nIn every case, the number of items in the arrivals is 2.\n"
        self.assertIn('"Add each of the finds to the arrivals." on line 3 is a loop with no', refusal(source).message)

    def test_private_items_are_treated_as_a_for_each_treats_them(self):
        short = PRIVATE + "Add each of notes to out.\n"
        long = PRIVATE + "For each word in notes:\n  Add the word to out.\n"
        self.assertEqual(refusal(short).message, refusal(long).message)
        found = [problem for problem in lint(short) if problem.kind == "error"]
        self.assertEqual([(problem.line, problem.col, problem.sentence) for problem in found],
                         [(5, 4, "Add each of notes to out.")])


if __name__ == "__main__":
    unittest.main()
