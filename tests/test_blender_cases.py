import unittest

from englishscript import EnglishError, compile_source


def run(source):
    out = []
    compile_source(source).run(out.append)
    return out


class CaseTests(unittest.TestCase):
    def both(self, source, expected):
        for head in ("", "Use structured English.\n"):
            self.assertEqual(run(head + source), expected)

    def refused(self, source, message):
        for head in ("", "Use structured English.\n"):
            with self.assertRaisesRegex(EnglishError, message):
                run(head + source)

    def test_is_one_of_lists_numbers_dates_and_yes_or_no(self):
        self.both('Let n be 2.\nIf n is one of 1, 2 or 3:\n  Say "in".\nIf n is not one of 4, 5:\n  Say "out".\n'
                  'Let d be the date "2026-03-01".\n'
                  'Say whether d is one of the date "2026-03-01" or the date "2026-04-01".\n'
                  'Let f be no.\nSay whether f is one of yes.\n', ["in", "out", "yes", "no"])
        self.refused("Let n be 1.\nSay whether n is one of 1, 1.\n", "listed twice")
        self.refused('Let n be 1.\nSay whether n is one of "a", "b".\n', "This is text")

    def test_a_range_reads_the_same_in_a_condition_and_a_case(self):
        self.both('Let n be 2.\nSay whether n is 1 to 3.\nSay whether n is between 1 and 3.\n'
                  'If n is not 3 to 5:\n  Say "outside".\n'
                  'Depending on n:\n  For between 1 and 3:\n    Say "within".\n  Otherwise:\n    Say "no".\n',
                  ["yes", "yes", "outside", "within"])
        self.refused('Depending on 2:\n  For between 3 and 1, say "a".\n  Otherwise, say "b".\n', "counts down")

    def test_depending_on_takes_one_sentence_rows(self):
        self.both('Let n be 2.\nDepending on n:\n  For 1, say "one".\n  For 2, 3 or 4, say "few, {n}".\n'
                  '  Otherwise, say "many".\n'
                  'Let word be "c".\nDepending on word:\n  For "a", say "A".\n  For "b", "c", say "B or C".\n'
                  '  Otherwise, say "no".\n'
                  'A mood is one of glad or sad.\nLet t be an empty tally of moods.\n'
                  'Depending on n:\n  For 2, add 1 to the count of glads in t.\n  Otherwise, say "no".\n'
                  'Say the count of glads in t.\n',
                  ["few, 2", "B or C", "1"])
        self.both('To check a count (number):\n  Depending on the count:\n    For 1, stop.\n'
                  '    Otherwise, say "went on".\n  Say "end".\nCheck 1.\nCheck 2.\n', ["went on", "end"])
        self.refused('Depending on 1:\n  For 1.\n  Otherwise, say "no".\n', "ends with a colon")

    def test_choose_rows_on_these_lines_stay_as_they_were(self):
        self.both('To work out the word (text) for a count (number):\n  Choose the answer by the count:\n'
                  '    For 1, use these lines:\n      "one"\n    Otherwise, use "many".\n'
                  'Say the word for 1.\n', ["one"])

    def test_choose_takes_block_rows(self):
        verb = ("To work out the word (text) for a count (number):\n  Choose the answer by the count:\n"
                "    For 1:\n      Let w be \"one\".\n      The answer is w.\n"
                "    For 2 to 4, use \"few\".\n    Otherwise, use \"many\".\n")
        self.both(verb + "Say the word for 1.\nSay the word for 3.\nSay the word for 9.\n", ["one", "few", "many"])
        self.refused("To work out the word (text) for a count (number):\n  Choose the answer by the count:\n"
                     "    For 1:\n      Let w be \"one\".\n    Otherwise, use \"many\".\nSay the word for 1.\n",
                     "gives an answer")


class OneLineRowTests(unittest.TestCase):
    both = CaseTests.both
    refused = CaseTests.refused

    def test_every_part_of_an_if_takes_one_sentence(self):
        self.both('To describe a count (number):\n  If the count is 1, say "one".\n'
                  '  Otherwise if the count is 2, say "two, {the count}.".\n  Otherwise, say "many".\n'
                  'Describe 1.\nDescribe 2.\nDescribe 3.\n', ["one", "two, 2.", "many"])

    def test_the_comma_after_a_list_is_found(self):
        self.both('Let n be 2.\nIf n is one of 1, 2 or 3, say "in".\nIf n is one of 1, 2, say "also".\n',
                  ["in", "also"])

    def test_a_block_opener_cannot_follow_a_comma(self):
        self.refused('Let n be 1.\nIf n is 1, if n is 1, say "x".\n', "opens a block")


if __name__ == "__main__":
    unittest.main()
