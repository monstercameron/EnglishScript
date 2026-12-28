import unittest

from englishscript import lint
from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError

SHOP = "A shop has a title (text), a motto (text) and some errands (list of text).\n"
FIG = ('There is a shop called Fig whose title is "f", whose errands is an empty list of text '
       'and whose motto is "".\n')
NUT = ('There is a shop called Nut whose title is "n", whose errands is a list of "go" '
       'and whose motto is "go".\n')


def said(source):
    out = []
    compile_source(source).run(out.append)
    return out


def refusal(source):
    try:
        compile_source(source).run(lambda _: None)
    except EnglishError as error:
        return f"{error}\n{error.hint or ''}"
    raise AssertionError("not refused")


class EmptyTests(unittest.TestCase):
    def test_lists_sets_maps_queues_and_text_can_be_empty(self):
        for made in ('a list of "a"', 'a set of "a"', "an empty queue of text", "an empty list of numbers",
                     "an empty set of text", "an empty map from text to number", '""', '"a"'):
            full = made in ('a list of "a"', 'a set of "a"', '"a"')
            with self.subTest(made=made):
                source = (f'Let held be {made}.\nIf held is empty, say "empty".\n'
                          f'If held is not empty, say "full".\n')
                self.assertEqual(said(source), ["full" if full else "empty"])

    def test_a_loop_runs_until_the_list_is_empty(self):
        source = ('Let errands be a list of "a" and "b".\nWhile errands is not empty:\n'
                  "  Say item 1 of errands.\n  Remove the first item from errands.\n"
                  'Expect errands to be empty.\nSay "done".\n')
        self.assertEqual(said(source), ["a", "b", "done"])

    def test_filters_definitions_and_examples_read_it(self):
        source = (SHOP + FIG + NUT
                  + "A shop is idle when its errands is empty.\n"
                  "Say the number of idle shops.\n"
                  "Say the number of shops where its errands is empty.\n"
                  "Say the number of shops whose motto is not empty.\n"
                  "For example, the number of shops whose motto is empty is 1.\n")
        self.assertEqual(said(source), ["1", "1", "1"])

    def test_a_call_may_require_it(self):
        verb = ("To finish a shop:\n  This verb works only when the shop's errands is not empty.\n"
                "  Say item 1 of the shop's errands.\n")
        self.assertEqual(said(SHOP + NUT + verb + "Finish Nut.\n"), ["go"])
        self.assertIn("may not hold", refusal(SHOP + FIG + verb + "Finish Fig.\n"))

    def test_rules_may_say_never_empty_always_empty_or_not_empty(self):
        for rule in ("is never empty", "is not empty"):
            with self.subTest(rule=rule):
                source = SHOP + f"A shop's motto {rule}.\n" + NUT + 'Set Nut\'s motto to "".\n'
                self.assertIn("break a rule", refusal(source))
        source = SHOP + "A shop's errands is always empty.\n" + FIG + 'Add "a" to Fig\'s errands.\n'
        self.assertIn("break a rule", refusal(source))

    def test_a_name_called_empty_keeps_its_meaning(self):
        source = 'Let empty be "x".\nLet held be "x".\nIf held is empty, say "same".\n'
        self.assertEqual(said(source), ["same"])

    def test_a_number_is_not_empty_or_full(self):
        self.assertIn('I don\'t know what "empty" refers to', refusal('Let n be 3.\nIf n is empty, say "x".\n'))


class KindNamedPropertyTests(unittest.TestCase):
    STALL = "A stall has a fee (money).\n"
    CHORE = "A chore has a stall and a job (text).\n"
    MADE = ('There is a stall called Ash whose fee is $1.\n'
            'There is a chore called Sweep whose stall is Ash and whose job is "s".\n'
            "Say the fee of the stall of Sweep.\n")

    def test_a_property_named_after_a_kind_holds_one_of_that_kind(self):
        for source in (self.STALL + self.CHORE, self.CHORE + self.STALL):
            with self.subTest(source=source):
                self.assertEqual(said(source + self.MADE), ["$1"])

    def test_a_property_named_after_a_choice_holds_one_of_them(self):
        source = ("A colour is one of red or green.\nA lamp has a colour.\n"
                  "There is a lamp called Ash whose colour is red.\nSay Ash's colour.\n")
        self.assertEqual(said(source), ["red"])

    def test_other_names_still_need_their_type(self):
        self.assertIn('What sort of value is "stall"?', refusal("A chore has a stall.\nSay 1.\n"))
        self.assertIn("(list of stalls)", refusal(self.STALL + "A row has some stalls.\nSay 1.\n"))


class TitledNameTests(unittest.TestCase):
    BAND = ("A band has a fee (money).\nA band can be playing.\n"
            "There is a band called The Tin Whistles whose fee is $1.\n")

    def test_a_name_may_begin_with_the(self):
        source = (self.BAND + "Say The Tin Whistles.\nSay the Tin Whistles' fee.\nSay Tin Whistles.\n"
                  "Now the Tin Whistles is playing.\nIf The Tin Whistles is playing:\n  Say \"on\".\n"
                  "Set The Tin Whistles' fee to $2.\nSay the fee of The Tin Whistles.\n")
        self.assertEqual(said(source), ["The Tin Whistles", "$1", "The Tin Whistles", "on", "$2"])

    def test_the_linter_accepts_it(self):
        found = lint(self.BAND.replace("A band can be playing.\n", "") + 'If the fee of The Tin Whistles is $1, say "y".\n')
        self.assertEqual([problem.message for problem in found], [])

    def test_two_names_may_not_differ_only_by_the(self):
        self.assertIn("already means something",
                      refusal(self.BAND + "There is a band called Tin Whistles whose fee is $2.\n"))

    def test_an_article_still_cannot_begin_an_ordinary_name(self):
        self.assertIn('The word "The" already has a meaning',
                      refusal("A band has a fee (money).\nThere is a band called The old ones whose fee is $1.\n"))


class MeasureSaidTests(unittest.TestCase):
    def test_a_measure_is_said_as_a_plain_number_is(self):
        source = ('A metre is a unit of length.\nLet n be 7.256 metres.\nSay n.\nSay "{n * 2} long".\n'
                  "Let xs be a list of n and 1.5 metres.\nFor each x in xs:\n  Say x.\n")
        self.assertEqual(said(source), ["7.256", "14.512 long", "7.256", "1.5"])


class QuestionWordingTests(unittest.TestCase):
    def test_fixed_words_may_stand_before_the_linking_word(self):
        made = 'A find has a note (text).\nThere is a find called Glove whose note is "n".\n'
        for asked in ("might know about", "has the say over", "is in charge of", "vouches for"):
            with self.subTest(asked):
                source = (made + f"Who {asked} a lost thing (find)?\n  Answer with text.\n"
                          "  The answer is the lost thing's note.\n" + f"Say whoever {asked} Glove.\n")
                self.assertEqual(said(source), ["n"])


class ListEqualityTests(unittest.TestCase):
    def test_lists_of_one_type_are_equal_with_and_without_the_header(self):
        body = ('Let errands be a list of 1 and 2.\nExpect errands to be (a list of 1 and 2).\n'
                'If errands is not (a list of 2 and 1), say "order counts".\n')
        for head in ("", "Use structured English.\n\n"):
            with self.subTest(head=head):
                self.assertEqual(said(head + body), ["order counts"])

    def test_lists_of_two_types_and_ordering_are_refused(self):
        made = "Let errands be a list of 1 and 2.\n"
        self.assertIn("a list of numbers with a list of text",
                      refusal(made + 'If errands is (a list of "a"), say "x".\n'))
        self.assertIn("can't be put in order",
                      refusal(made + 'If errands is less than (a list of 3), say "x".\n'))


class NamedSentenceTests(unittest.TestCase):
    MADE = 'A stall has a standing (number).\nA stall can be lit.\nThere is a stall called Ash whose standing is 2.\n'

    def test_a_refusal_gives_the_sentence_to_write(self):
        for written, instead in (
            ("Let s be all stalls ordered by standing, greatest first.\n", '"in reverse order of standing"'),
            ("Let s be all stalls sorted by standing, least first.\n", '"in order of standing"'),
            ("Say the number of stalls that are not lit.\n", '"... where it is not lit"'),
            ('To send a gust along a stall:\n  Say "g".\n', "is not a linking word"),
            ('To fetch oil from the boathouse for a stall:\n  Say "g".\n', 'ends where "from" begins'),
        ):
            with self.subTest(written):
                self.assertIn(instead, refusal(self.MADE + written))

    def test_a_missing_kind_can_be_declared_without_properties(self):
        self.assertIn('"A band is a kind of thing."', refusal("A band can be playing.\n"))


if __name__ == "__main__":
    unittest.main()
