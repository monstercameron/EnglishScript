import unittest

from englishscript import EnglishError, compile_source

DRAGONS = ('A dragon has a hoard (money).\nThere is a dragon called Smaug whose hoard is $5.\n'
           'Let nums be a list of 1, 2 and 3.\n')


class TheRefusalNamesTheSentenceToWrite(unittest.TestCase):
    def refused(self, sentence):
        with self.assertRaises(EnglishError) as caught:
            compile_source(DRAGONS + sentence + "\n")
        return caught.exception

    def test_a_total_of_a_property_over_a_kind(self):
        self.assertEqual(self.refused("Say the total of the hoard of dragons.").message,
                         'The total over every dragon is written "the total of the hoard of each dragon".')
        said = []
        compile_source(DRAGONS + "Say the total of the hoard of each dragon.\n").run(out=said.append)
        self.assertEqual(said, ["$5"])

    def test_the_only_one_without_if_any(self):
        for sentence in ("Say the only one of the nums.", "Let x be the only one of the nums."):
            with self.subTest(sentence):
                error = self.refused(sentence)
                self.assertEqual(error.message, 'There may be none, so "the only one of ..." ends with ", if any".')
                self.assertIn('"the only one of the nums, if any"', error.hint)


if __name__ == "__main__":
    unittest.main()
