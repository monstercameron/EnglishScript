import unittest

from englishscript import EnglishError, compile_source, prove_source

FIRMS = '''Use structured English.
A firm has a size (number) and a label (text).
A firm can be closed.
A firm is big when its size is more than 1.
There is a firm called Acme whose size is 1 and whose label is "a".
There is a firm called Bolt whose size is 2 and whose label is "b".
There is a firm called Cask whose size is 3 and whose label is "c".
Now Cask is closed.
Let floor be 1.
Let marks be a list of 4, 5, 6.
'''


def find(*rules, goal="Minimize n.", found="a n (number between 0 and 10)"):
    lines = "".join(f"  {rule}\n" for rule in rules)
    return f'{FIRMS}Find {found} where:\n{lines}{goal}\nIf none exists:\n  Say "none".\n  End the program.\nSay n.\n'


def wish(rule, stored="floor"):
    return f"{FIRMS}Wish for changes:\n  Propose newer for {stored} with weight 1.\n  Require newer is at least {rule}.\nSay newer.\n"


def adapt(rule):
    return (f"{FIRMS}Imagine ideal (number):\n  The answer is 1.\n"
            f"Adapt ideal to reality and let actual be the result where:\n  actual is at least {rule}.\nSay actual.\n")


FIXED = {
    "the number of firms": "3",
    "the number of closed firms": "1",
    "the number of big firms": "2",
    "the number of firms whose size is more than floor": "2",
    "the number of items in marks": "3",
    'the number of letters in "abcd"': "4",
    "2 * the number of firms + 1": "7",
}


class LimitCounts(unittest.TestCase):
    def says(self, source, *expected):
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, list(expected))

    def refuses(self, source, *parts):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        for part in parts:
            self.assertIn(part, caught.exception.message)
        return caught.exception

    def test_a_fixed_count_is_a_limit_on_a_continuous_range(self):
        for count, answer in FIXED.items():
            with self.subTest(count):
                self.says(find(f"n is at least {count}."), answer)

    def test_a_fixed_count_is_a_limit_in_a_wish_and_an_adaptation(self):
        for count, answer in FIXED.items():
            with self.subTest(count):
                if "floor" not in count:
                    self.says(wish(count), answer)
                self.says(adapt(count), answer)

    def test_a_count_can_be_part_of_a_goal(self):
        self.says(find("n is at least 2.", goal="Minimize n * the number of firms."), "2")
        self.says(find("n is at least 2.", "Priority load (weighted):", "  Minimize n + the number of firms (weight 2).",
                       goal="", found="a n (whole number between 0 and 10)").replace("\n\n", "\n"), "2")

    def test_a_count_is_worked_out_again_for_each_thing_gone_through(self):
        self.says(find("For each f in firms:", "  n is at least the number of firms whose size is at most f's size."), "3")

    def test_a_count_is_a_limit_under_when(self):
        self.says(find("When k is 1:", "  n is at least the number of firms.", "k is at least the number of closed firms.",
                       found="a n (number between 0 and 10) and a k (whole number between 0 and 1)"), "3")

    def test_a_count_is_worked_out_when_the_search_starts(self):
        plan = ("To plan with a floor size (number):\n  Find a n (number between 0 and 10) where:\n"
                "    n is at least the number of firms whose size is more than the floor size.\n  Minimize n.\n"
                "  If none exists:\n    End the program.\n  Say n.\n")
        self.says(f"{FIRMS}{plan}Plan with 0.\nPlan with 1.\nSet Bolt's size to 0.\nPlan with 0.\n", "3", "2", "2")

    def test_a_count_that_reads_a_whole_number_being_found_is_tried_with_each_candidate(self):
        whole = "a n (whole number between 0 and 10)"
        self.says(find("n is at least the number of firms whose size is more than n.", found=whole), "2")
        self.says(find("When the number of firms whose size is more than n is 1:", "  n is at least 5.", found=whole), "0")
        self.says(find("n * the number of firms whose size is more than n is at least 2.", found=whole), "1")

    def test_a_count_of_the_set_being_found_is_part_of_the_search(self):
        chosen = "a chosen (set of firms)"
        source = find("the number of items in chosen is at most 2.", goal="Maximize the number of items in chosen.",
                      found=chosen)
        self.says(source.replace("Say n.", "Say the number of items in chosen."), "2")
        self.refuses(find("n is at least the number of items in chosen.", found=f"a n (number between 0 and 10) and {chosen}"),
                     '"the number of items in chosen" depends on chosen')

    def test_a_count_that_reads_what_is_being_found_is_named(self):
        moving = "the number of firms whose size is more than {}"
        for source, found in (
            (find(f"n is at least {moving.format('n')}."), "n"),
            (find("n is at least 2.", goal=f"Minimize n + {moving.format('n')}."), "n"),
            (find("n is at least 2.", "Priority load (weighted):", f"  Minimize n + {moving.format('n')} (weight 2).",
                  goal="", found="a n (whole number between 0 and 10)").replace("\n\n", "\n"), "n"),
            (find(f"n is at least {moving.format('k')}.",
                  found="a n (number between 0 and 10) and a k (whole number between 0 and 3)"), "k"),
            (wish(moving.format("newer")), "newer"),
            (adapt(moving.format("actual")), "actual"),
        ):
            with self.subTest(source.splitlines()[-4:]):
                self.refuses(source, f'"{moving.format(found)}" depends on {found}, which is still being chosen here')

    def test_a_wish_refuses_a_count_of_what_it_proposes_to_change(self):
        for count in ("the number of firms whose size is more than 1", "the number of big firms"):
            with self.subTest(count):
                problem = self.refuses(wish(count, "Acme's size"), f'"{count}" depends on Acme\'s size, which this wish proposes')
                sentence = problem.hint.split(": ", 1)[1]
                self.says(wish("the current count", "Acme's size").replace("Wish for", f"{sentence}\nWish for"), "2")
        self.refuses(wish("the number of firms whose size is more than floor"), "depends on floor")

    def test_a_wish_can_read_a_worked_out_value(self):
        self.says(wish("the bar").replace("Wish for", "To work out the bar (number):\n  The answer is 2.\nWish for"), "2")

    def test_the_prover_claims_nothing_about_a_count(self):
        source = find("n is at least the number of firms whose size is more than 1.") + "In every case, n is at least 3.\n"
        results, _, _ = prove_source(source)
        self.assertNotIn("holds", [result.status for result in results])


if __name__ == "__main__":
    unittest.main()
