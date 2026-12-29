import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from englishscript import EnglishError, compile_file, compile_source, lint  # noqa: E402
from englishscript.lexer import RULES  # noqa: E402


def run(source):
    out = []
    compile_source(source).run(out.append)
    return out


class Base(unittest.TestCase):
    def refuses(self, source, fragment, stage="compile"):
        with self.assertRaises(EnglishError) as caught:
            run(source)
        error = caught.exception
        self.assertIn(fragment, error.message + " " + (error.hint or ""))
        self.assertEqual(error.stage, stage)
        self.assertIsNotNone(error.line)
        return error


KNIGHT = "A knight has a gold (number).\nThere is a knight called Gawain whose gold is 3.\n"


class VerbsOfMoreThanOneWord(Base):
    def test_the_specs_verbs(self):
        source = KNIGHT + (
            "To pick up a treasure (text) for a knight:\n  Say \"{the knight} picks up {the treasure}\"\n"
            "To draw the battle screen:\n  Say \"drawn\"\n"
            "To show the moves for a knight:\n  Say \"moves of {the knight}\"\n"
            "To type the player nickname with a key (text):\n  Say \"player {the key}\"\n"
            "To type the rival nickname with a key (text):\n  Say \"rival {the key}\"\n"
            "Pick up \"Cup\" for Gawain.\nDraw the battle screen.\nShow the moves for Gawain.\n"
            "Type the rival nickname with \"b\".\nType the player nickname with \"a\".")
        self.assertEqual(run(source), ["Gawain picks up Cup", "drawn", "moves of Gawain", "rival b", "player a"])

    def test_a_longer_verb_and_a_shorter_one_are_told_apart(self):
        source = "To pick up:\n  Say \"up\"\nTo pick:\n  Say \"plain\"\nPick up.\nPick."
        self.assertEqual(run(source), ["up", "plain"])
        self.refuses("To pick up:\n  Say 1.\nPick.", 'I don\'t know the verb "Pick"')

    def test_a_verbs_words_are_plain_and_free(self):
        self.refuses("To name the rival:\n  Say 1.", 'The word "name" already has a meaning')
        self.refuses("To list the moves for a knight:\n  Say 1.", 'The word "list" already has a meaning')
        self.refuses("To type the rival's name:\n  Say 1.", 'without "of" or "\'s"')
        self.refuses("To show the moves of a knight:\n  Say 1.", 'without "of" or "\'s"')
        self.refuses("To draw the:\n  Say 1.", 'After "the" come the words that name what the verb does')
        self.refuses("To draw the screen the end:\n  Say 1.", 'with "the" once')
        self.refuses("To carry on:\n  Say 1.", 'After "on" comes what the verb works on')
        self.refuses(KNIGHT + "To feed knight:\n  Say 1.", 'A role takes an article: "a knight"')

    def test_two_verbs_that_both_fit_are_refused_with_both_readings(self):
        source = ("A screen has a size (number).\nLet the battle screen be a new screen whose size is 1.\n"
                  "To draw the battle screen:\n  Say \"fixed\"\nTo draw a screen:\n  Say \"object\"\n")
        error = self.refuses(source + "Draw the battle screen.", "This sentence can be read with more than one verb")
        self.assertIn("Draw the battle screen.", error.hint)
        self.assertIn("Draw <a screen>.", error.hint)
        self.assertEqual(run(source + "Let the main be a new screen whose size is 2.\nDraw the main."), ["object"])

    def test_a_thing_named_like_the_verbs_words_keeps_both_apart(self):
        source = ("A screen has a size (number).\nThere is a screen called battle screen whose size is 1.\n"
                  "To draw the battle screen:\n  Say \"fixed\"\nTo draw a screen:\n  Say \"object\"\n"
                  "Draw the battle screen.\nDraw battle screen.")
        self.assertEqual(run(source), ["fixed", "object"])

    def test_one_word_verbs_keep_their_shapes(self):
        source = KNIGHT + ("To send a knight to a place (text):\n  Say \"to {the place}\"\n"
                           "To send a knight against a foe (text):\n  Say \"against {the foe}\"\n"
                           "Send Gawain to \"Camelot\".\nSend Gawain against \"Smaug\".")
        self.assertEqual(run(source), ["to Camelot", "against Smaug"])


PEOPLE = """A placeholder looks like "[", some letters or spaces called the label, and "]".
A quotation looks like a quote mark, any text, and one of a quote mark or the end.
A curly apostrophe looks like "’".
A stray looks like a character other than one of the characters of "abcdefghijklmnopqrstuvwxyz'".
An adventure has a trainer (text), a starter (text) and a rival starter (text).
There is an adventure called Journey whose trainer is "Red", whose starter is "Bulbasaur" and whose rival starter is "Charmander".

To work out the filling (text) for a match (text) with a label (text):
  Choose the answer by the label:
    For "trainer", use Journey's trainer.
    For "starter", use Journey's starter.
    For "rival starter", use Journey's rival starter.
    Otherwise, use the match.

To work out the filled line (text) of a template (text):
  The answer is the template with each placeholder replaced by (the filling for the placeholder with the placeholder's label).

To work out the spoken words (text) of a question (text):
  Let the wording be the question in lower case with each quotation replaced by " ".
  Set the wording to the wording with each curly apostrophe replaced by "'".
  The answer is the wording with each stray replaced by " ".
"""


class PatternsInText(Base):
    def test_the_specs_patterns_and_uses(self):
        source = """A placeholder looks like "[", some letters or spaces called the label, and "]".
A quotation looks like a quote mark, any text, and one of a quote mark or the end.
A location looks like some letters or spaces called the place, ":", some digits called the column (number), ",", and some digits called the row (number).
A price looks like "$", some digits, perhaps ".", and 2 digits.
A greeting looks like the start, one of "hi", "hello" or "hey", and the end.
Let the question be "she said ""hello there"" ok".
If the question contains a quotation:
  Say "quoted".
If "Pallet Town:5,2" matches a location:
  Say "located".
Let the spot be the location in "Pallet Town:5,2".
If the spot is not nothing:
  Say the spot's column + 1.
  Say the spot.
  Say the place of the spot.
Let the line be "Hi [trainer], meet [rival starter]!".
For each found in the placeholders in the line:
  Say the found's label.
Let the plain be "café" with each "é" replaced by "e".
Say the plain.
If "$12.50" matches a price and "$12" does not match a price:
  Say "price".
If "hey" matches a greeting and "hey you" does not match a greeting:
  Say "greeting".
Say the number of items in the placeholders in the line.
"""
        self.assertEqual(run(source), ["quoted", "located", "6", "Pallet Town:5,2", "Pallet Town", "trainer",
                                       "rival starter", "cafe", "price", "greeting", "2"])

    def test_the_people_passages_rewritten(self):
        source = PEOPLE + ('Say the filled line of "Hi [trainer]! Take [starter], not [rival starter] or [foo].".\n'
                           'Say the spoken words of "Who’s ""THE"" best, Oak?".')
        self.assertEqual(run(source), ["Hi Red! Take Bulbasaur, not Charmander or [foo].", "who's   best  oak "])

    def test_an_unclosed_quotation_runs_to_the_end(self):
        source = PEOPLE + 'Say the spoken words of "ask ""me".'
        self.assertEqual(run(source), ["ask  "])

    def test_starts_and_ends_with_a_pattern(self):
        source = ('A number word looks like some digits.\n'
                  'If "12 apples" starts with a number word and "apples 12" ends with a number word:\n  Say "both".\n'
                  'If "apples" does not contain a number word and "x1" does not start with a number word:\n'
                  '  Say "neither".')
        self.assertRaises(EnglishError, run, source)
        source = source.replace("number word", "count word")
        self.assertEqual(run(source), ["both", "neither"])

    def test_counted_pieces_and_cases_of_letters(self):
        source = ('A code looks like 3 digits, 2 to 4 letters, at most 2 spaces and a letter or a digit.\n'
                  'Say whether "123ab 7" matches a code.\nSay whether "123a 7" matches a code.\n'
                  'A word looks like some capital letters, perhaps "-" called the dash, and at least 2 small letters.\n'
                  'Let the found be the word in "xx ÉCOLE-été".\nIf the found is not nothing:\n'
                  '  Say the found.\n  Say the found\'s dash or else "none".\n'
                  'Let the plain be the word in "ABcd".\nIf the plain is not nothing:\n'
                  '  Say the plain\'s dash or else "none".')
        self.assertEqual(run(source), ["yes", "no", "ÉCOLE-été", "-", "none"])

    def test_any_text_is_as_short_as_it_can_be(self):
        source = ('A quoted looks like a quote mark, any text called the inside, and a quote mark.\n'
                  'For each found in the quoteds in "say ""a"" and ""b""":\n  Say the found\'s inside.')
        self.assertEqual(run(source), ["a", "b"])

    def test_a_pattern_may_use_one_described_before_it(self):
        source = ('A pair looks like 2 digits.\nA date looks like a pair, "/", a pair called the month, "/" and 4 digits.\n'
                  'Let the day be the date in "on 01/12/2026".\nSay the day\'s month or else "?".')
        self.assertEqual(run(source), ["12"])
        self.refuses('A date looks like a pair, "/" and a pair.', "no piece of a pattern")
        self.refuses('A date looks like the start, "x" and the date.', 'never "the"')

    def test_a_patterns_name_is_its_own(self):
        self.refuses('A placeholder looks like "[".\nLet the placeholder be 3.', '"placeholder" already means something')
        self.refuses('A placeholder looks like "[".\nTo show a placeholder (text):\n  Say 1.',
                     'would read as the pattern')
        self.refuses('A placeholder looks like "[".\nSay the placeholder.', 'is a pattern: write "the placeholder in"')
        self.refuses('A knight has a gold (number).\nA knight looks like "k".', '"knight" already means something')

    def test_pieces_are_checked(self):
        self.refuses('A pair looks like some letters called the left, ":", some letters called the left.',
                     'Two parts are called "left"')
        self.refuses('A big looks like 20000 digits.', "at most 10,000 times")
        self.refuses('An odd looks like some letters called the x (number).', "made of digits")
        self.refuses('A gap looks like "".', "An empty text is no piece")
        self.refuses('A run looks like 4 to 2 digits.', "counts down")
        self.refuses('A run looks like some "a".', "a piece of one character, in the plural")
        self.refuses('A run looks like one of "a", "b".', '"One of" lists its pieces')
        self.refuses('A run looks like a character other than some digits.', 'After "other than"')

    def test_a_replacement_must_be_text(self):
        self.refuses('A digit run looks like some digits.\nSay "a1" with each digit run replaced by 3.',
                     "What replaces a match is text")

    def test_old_meanings_win(self):
        source = 'Let the key matches be "x".\nLet the key be "y".\nSay the key matches.'
        self.assertEqual(run(source), ["x"])
        self.assertEqual(run('If "abc" contains "b":\n  Say 1.'), ["1"])

    def test_matching_takes_time_in_proportion_to_the_text(self):
        source = ('A bad looks like some letters, some letters, some letters, and "!".\n'
                  f'Let the wording be "{"a" * 20000}".\nSay whether the wording contains a bad.')
        started = time.perf_counter()
        self.assertEqual(run(source), ["no"])
        self.assertLess(time.perf_counter() - started, 5)

    def test_regular_expression_symbols_are_plain_text(self):
        source = ('A symbols looks like ".*", "(", some digits called the inside, ")" and "[^x]".\n'
                  'Let the found be the symbols in "a.*(42)[^x]".\nSay the found\'s inside or else "none".\n'
                  'Say whether "aaa(42)[^x]" matches a symbols.\nSay "a+b" with each "+" replaced by "\\\\1".')
        self.assertEqual(run(source), ["42", "no", "a\\\\1b"])


class ChoosingByMoreThanOneValue(Base):
    OUTCOME = "An outcome is one of win, fainted or caught.\nA side has a count (number).\n" \
              "There is a side called Team whose count is 2.\n"

    def test_the_specs_example(self):
        source = self.OUTCOME + """To report an outcome (outcome) with a challenger (text):
  Depending on the outcome and the challenger:
    For (win and "Brock") or (win and "Misty"):
      Say "You earned a badge!".
    For win and anything:
      Say "You won!".
    For fainted and anything, when Team's count is more than 1:
      Say "Choose your next POKEMON.".
    Otherwise:
      Say "You blacked out!".
Report win with "Brock".
Report win with "Gary".
Report fainted with "Gary".
Set Team's count to 1.
Report fainted with "Gary".
Report caught with "Gary".
"""
        self.assertEqual(run(source), ["You earned a badge!", "You won!", "Choose your next POKEMON.",
                                       "You blacked out!", "You blacked out!"])

    def test_ranges_of_numbers(self):
        source = """To grade a level (number):
  Depending on the level:
    For less than 16:
      Say "young".
    For 16 to 35:
      Say "grown".
    Otherwise:
      Say "old".
Grade 3.
Grade 16.
Grade 35.
Grade 35.5.
To work out the size (text) of a hoard (money):
  Choose the answer by the hoard:
    For at most $99, use "small".
    For more than $99, use "great".
    Otherwise, use "none".
Say the size of $99.
Say the size of $100.
"""
        self.assertEqual(run(source), ["young", "grown", "grown", "old", "small", "great"])

    def test_patterns_in_cases_name_their_match(self):
        source = """A placeholder looks like "[", some letters or spaces called the label, and "]".
A location looks like some letters called the place, ":" and some digits.
To show a line (text):
  Depending on the line:
    For a placeholder:
      Say the placeholder's label.
    For a location or "x":
      Say "either".
    For "":
      Say "empty".
    Otherwise:
      Say "plain".
Show "[trainer]".
Show "Lab:5".
Show "".
Show "x".
Show "x [y]".
To work out the shown label (text) of a line (text):
  Choose the answer by the line:
    For a placeholder, when the placeholder's label is not "secret", use the placeholder's label.
    Otherwise, use "hidden".
Say the shown label of "[open]".
Say the shown label of "[secret]".
"""
        self.assertEqual(run(source), ["trainer", "either", "empty", "either", "plain", "open", "hidden"])
        self.refuses(source.replace("      Say \"either\".", "      Say the placeholder."),
                     'is a pattern: write "the placeholder in"')

    def test_several_cases_need_brackets(self):
        source = self.OUTCOME + ("To show an outcome (outcome) with a seen (text):\n"
                                 "  Depending on the outcome and the seen:\n"
                                 "    For win and \"Brock\" or win and \"Misty\":\n      Say 1.\n")
        self.refuses(source, "a list of cases puts each case in brackets")
        self.refuses(source.replace('For win and "Brock" or win and "Misty"', 'For win'),
                     'needs a value for each of the 2 subjects')

    def test_anything_is_only_a_cases_value(self):
        self.assertEqual(run('Let the anything be 3.\nDepending on "x":\n  For anything:\n    Say the anything.'),
                         ["3"])
        source = ('A word is one of anything or something.\nLet the said (word) be anything.\n'
                  'Depending on the said:\n  For anything:\n    Say "the choice".\n  For something:\n'
                  '    Say "other".')
        self.assertEqual(run(source), ["the choice"])

    def test_cases_never_reached_are_refused(self):
        level = "To show a level (number):\n  Depending on the level:\n"
        self.refuses(level + "    For 1 to 20:\n      Say 1.\n    For 5:\n      Say 2.",
                     "never reached: the case on line 3")
        self.refuses(level + "    For anything:\n      Say 1.\n    For 5:\n      Say 2.", "never reached")
        self.refuses(level + "    For less than 10:\n      Say 1.\n    For at most 9:\n      Say 2.", "never reached")
        self.assertEqual(run(level + "    For less than 10:\n      Say 1.\n    For at most 10:\n      Say 2.\n"
                             "Show 10."), ["2"])
        self.assertEqual(run(level + "    For 5, when 1 is 2:\n      Say 1.\n    For 5:\n      Say 2.\nShow 5."), ["2"])
        pattern = 'A placeholder looks like "[", some letters, and "]".\nTo show a line (text):\n  Depending on the line:\n'
        self.refuses(pattern + "    For a placeholder:\n      Say 1.\n    For a placeholder:\n      Say 2.",
                     "never reached")
        self.refuses(pattern + "    For a placeholder:\n      Say 1.\n    For \"[x]\":\n      Say 2.", "never reached")
        self.refuses(level + "    For 3 or 3:\n      Say 1.", '"3" is listed twice')

    def test_case_values_fit_their_subjects(self):
        self.refuses("To show a level (number):\n  Depending on the level:\n    For 20 to 1:\n      Say 1.",
                     "counts down")
        self.refuses("To show a level (money):\n  Depending on the level:\n    For 20:\n      Say 1.",
                     "This is a plain number, but the subject is money")
        self.refuses('Depending on "x":\n  For 3:\n    Say 1.', "Expected quoted text, a pattern")

    def test_every_value_is_covered_without_otherwise(self):
        choose = self.OUTCOME + ("To work out the word (text) for an outcome (outcome) against a seen (outcome):\n"
                                 "  Choose the answer by the outcome and the seen:\n")
        source = choose + ('    For win and anything, use "w".\n    For fainted and anything, when 1 is 2, use "never".\n'
                           '    For (fainted and win) or (fainted and fainted) or (fainted and caught), use "f".\n'
                           '    For caught and anything, use "c".\nSay the word for fainted against win.')
        self.assertEqual(run(source), ["f"])
        error = self.refuses(choose + '    For win and anything, use "w".\n    For fainted and win, use "f".',
                             "These choices are missing")
        self.assertIn("fainted and fainted; fainted and caught; caught and win", error.message)
        self.refuses("To work out the word (text) for a level (number):\n  Choose the answer by the level:\n"
                     '    For less than 16, use "young".\n    For more than 16, use "old".',
                     'needs a final "Otherwise, use ..." row')

    def test_choose_the_answer_takes_when_before_use(self):
        source = self.OUTCOME + ("To work out the next (text) for an outcome (outcome):\n"
                                 "  Choose the answer by the outcome:\n"
                                 '    For fainted, when Team\'s count is more than 1, use "next".\n'
                                 '    Otherwise, use "done".\n'
                                 "Say the next for fainted.\nSay the next for win.")
        self.assertEqual(run(source), ["next", "done"])

    def test_a_case_that_checks_for_nothing_carries_it_into_the_block(self):
        source = ("A knight has a mount (text, if any).\nThere is a knight called Tom whose mount is \"Bill\".\n"
                  "Depending on \"x\":\n  For anything, when Tom has a mount:\n    Say Tom's mount.")
        self.assertEqual(run(source), ["Bill"])


STABLE = "A knight has a score (number, if any).\nAn outcome is one of win or loss.\n" \
         "A duel has an outcome (outcome, if any).\nThere is a duel called Combat.\nThere is a knight called Tom.\n"


class ChangeOneAmendments(Base):
    def test_is_compares_a_value_that_may_be_nothing(self):
        source = STABLE + ("If Combat's outcome is win:\n  Say \"won\".\nIf Combat's outcome is not win:\n"
                           "  Say \"not won\".\nIf Combat's outcome is one of win or loss:\n  Say \"one\".\n"
                           "If Tom's score is 3:\n  Say \"three\".\nSet Combat's outcome to win.\n"
                           "If Combat's outcome is win:\n  Say Combat's outcome as a number.\n"
                           "If win is Combat's outcome:\n  Say \"reversed\".")
        self.assertEqual(run(source), ["not won", "1", "reversed"])

    def test_everything_else_still_needs_the_check(self):
        for sentence in ("If Tom's score is more than 3:\n  Say 1.", "Say Tom's score + 1.",
                         "Let the kinds be a list of 1 and 2.\nIf Tom's score is in the kinds:\n  Say 1."):
            with self.subTest(sentence):
                self.refuses(STABLE + sentence, "may be nothing")

    def test_a_chapter_shares_a_set_by_name_and_with_its_kind(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            chapter = "A result is one of win or loss.\nA duel has a result (result, if any).\nThere is a duel called Combat.\n"
            (folder / "duel.english").write_text("This chapter shares only duel and Combat.\n" + chapter, encoding="utf-8")
            (folder / "contest.english").write_text("This chapter shares only result.\n" + chapter, encoding="utf-8")
            (folder / "main.english").write_text("Use the duel chapter.\nSet Combat's result to loss.\n"
                                                 "Say Combat's result.\n", encoding="utf-8")
            (folder / "other.english").write_text("Use the contest chapter.\nLet the mine (result) be win.\n"
                                                  "Say the mine.\n", encoding="utf-8")
            for name, said in (("main.english", ["loss"]), ("other.english", ["win"])):
                out = []
                compile_file(folder / name).run(out.append)
                self.assertEqual(out, said)


class ReviewOfChangesFourToSeven(Base):
    def test_an_adjective_called_between_keeps_its_meaning(self):
        source = ("A knight has a purse (number).\nA knight is between when its purse is more than 3.\n"
                  "There is a knight called Gawain whose purse is 4.\nIf Gawain is between:\n  Say \"ok\".\n"
                  "If Gawain is not between:\n  Say \"no\".\nIf Gawain is between and Gawain's purse is 4:\n"
                  "  Say \"both\".\nFor each knight:\n  If it is between:\n    Say \"loop\".")
        self.assertEqual(run(source), ["ok", "both", "loop"])
        stored = ("A knight has a purse (number).\nA knight can be between.\n"
                  "There is a knight called Gawain whose purse is 4.\nNow Gawain is between.\n"
                  "If Gawain is between:\n  Say \"stored\".")
        self.assertEqual(run(stored), ["stored"])
        self.refuses(source + "\nIf Gawain is between 2 and 5:\n  Say 1.", '"is between" can be read two ways')

    def test_reversed_ends_are_simply_false(self):
        self.assertEqual(run("If 27 is between 29 and 26:\n  Say 1.\nOtherwise:\n  Say 2."), ["2"])

    def test_only_a_name_blank_line_makes_it_read_two_ways(self):
        self.assertEqual(run("Let the blank be 3.\nSay a blank line.\nSay the blank."), ["", "3"])

    def test_an_adjectives_roles_are_told_apart(self):
        self.refuses("A dragon has an age (number).\nA dragon is senior to a rival (dragon) to a margin (number) "
                     "when its age is more than 1.", '"to" is used twice')
        self.refuses("A dragon has an age (number).\nA dragon is senior to an age (number) when its age is more "
                     "than 1.", 'already has a property called "age"')

    def test_the_next_choice_after_what_may_be_nothing(self):
        source = ("A mood is one of calm or cross.\nA knight has a command (mood, if any).\n"
                  "There is a knight called B.\nSay the next choice after B's command or else calm.\n"
                  "Set B's command to calm.\nSay the next choice after B's command or else calm.")
        self.assertEqual(run(source), ["calm", "cross"])

    def test_a_bracketed_lookup_says_it_may_be_nothing(self):
        source = ('The immunities are type, in that order:\n  "poison" has "ground".\n'
                  'Let the kinds be a list of "ground" and "rock".\n'
                  'If (the immunities for "poison")\'s type is in the kinds:\n  Say "is in".')
        self.refuses(source, "may be nothing")


class Linter(unittest.TestCase):
    def found(self, source, rule):
        return [p for p in lint(source) if p.rule == RULES[rule][1]]

    def test_between_is_suggested_for_whole_numbers(self):
        found = self.found("Let the row be 27.\nIf the row is at least 26 and the row is less than 30:\n  Say 1.\n",
                           "between")
        self.assertEqual(len(found), 1)
        self.assertIn('"the row is between 26 and 29"', found[0].message)
        self.assertIsNone(found[0].fix)
        self.assertEqual(len(self.found("Let the row be 27.\nIf the row is more than 25 and the row is at most 29:\n"
                                        "  Say 1.\n", "between")), 1)
        self.assertFalse(self.found("Let the row be 27.\nIf the row is at least 2.5 and the row is less than 30:\n"
                                    "  Say 1.\n", "between"))
        self.assertFalse(self.found("Let the row be 27.\nLet the column be 3.\n"
                                    "If the row is at least 26 and the column is less than 30:\n  Say 1.\n", "between"))

    def test_a_blank_line_is_suggested_for_empty_text(self):
        found = self.found('Say "".\n', "blank_line")
        self.assertEqual([p.fix["text"] for p in found], ["Say a blank line."])
        self.assertFalse(self.found('Say "x".\n', "blank_line"))

    def test_the_examples_need_neither(self):
        for path in sorted((ROOT / "examples").rglob("*.english")):
            with self.subTest(path.name):
                source = path.read_text(encoding="utf-8")
                found = [p for p in lint(source, folder=path.parent, name=path.name)
                         if p.rule in (RULES["between"][1], RULES["blank_line"][1])]
                self.assertFalse(found)


if __name__ == "__main__":
    unittest.main()
