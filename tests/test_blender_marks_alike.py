import random
import unittest

from englishscript._marks import Marks, Summary, comes_from_imagined, settled


class QuickAnswersAgreeWithSlowOnes(unittest.TestCase):
    def web(self, chance, size):
        summaries = [Summary() for _ in range(size)]
        for summary in summaries:
            summary.marks = Marks(imagined=chance.random() < 0.08,
                                  via=frozenset(chance.sample(summaries, chance.randrange(3))))
        return summaries

    def test_a_value_is_imagined_just_when_something_it_came_through_is(self):
        chance = random.Random(7)
        for _ in range(300):
            summaries = self.web(chance, 9)
            known = {}
            for _ in range(8):
                marks = Marks(via=frozenset(chance.sample(summaries, chance.randrange(4))))
                self.assertEqual(comes_from_imagined(marks, known), settled(marks).imagined)

    def test_joining_marks_keeps_everything_either_one_says(self):
        chance = random.Random(11)

        def some():
            return Marks(chance.random() < 0.3, *(frozenset(chance.sample("abc", chance.randrange(4)))
                                                  for _ in range(3)), chance.random() < 0.3)

        for _ in range(2000):
            one, other = some(), some()
            both = one | other
            for name in ("imagined", "via", "opinion", "deps"):
                self.assertEqual(getattr(both, name), getattr(one, name) | getattr(other, name))
            if one and other:
                self.assertEqual(both.outside, one.outside | other.outside)


if __name__ == "__main__":
    unittest.main()
