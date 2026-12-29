import itertools
import unittest
from fractions import Fraction

from englishscript import _accessibility, _exact, compile_source
from englishscript.lexer import EnglishError
from englishscript.libraries import page
from englishscript.runtime import remainder

NUMBERS = [Fraction(top, bottom) for top in (-7, -2, -1, 0, 1, 3, 6, 10 ** 30) for bottom in (1, 2, 3, 4, 6)]


def said(source, **given):
    out = []
    compile_source(source).run(out=out.append, **given)
    return out


class ExactNumberTests(unittest.TestCase):
    def test_the_answers_are_those_of_fraction(self):
        for a, b in itertools.product(NUMBERS, repeat=2):
            left, right = (lambda env, a=a: a), (lambda env, b=b: b)
            pairs = [(_exact.adding(left, right)(None), a + b), (_exact.subtracting(left, right)(None), a - b),
                     (_exact.multiplying(left, right)(None), a * b)]
            if b:
                pairs += [(_exact.quotient(a, b), a / b), (remainder(a, b), a - b * (a // b))]
                self.assertIs(_exact.divides(a, b), (a / b).denominator == 1)
            for found, expected in pairs:
                self.assertIs(type(found), Fraction)
                self.assertEqual((found.numerator, found.denominator, hash(found)),
                                 (expected.numerator, expected.denominator, hash(expected)))
            self.assertEqual([_exact.equal(a, b), _exact.less(a, b), _exact.at_most(a, b), _exact.more(a, b),
                              _exact.at_least(a, b)], [a == b, a < b, a <= b, a > b, a >= b])
            self.assertIs(_exact.is_zero(b), b == 0)

    def test_other_values_keep_their_own_operators(self):
        self.assertEqual(_exact.adding(lambda env: (1,), lambda env: (2,))(None), (1, 2))
        self.assertTrue(_exact.equal("a", "a") and _exact.equal(None, None) and not _exact.equal(None, Fraction(0)))
        self.assertTrue(_exact.less("a", "b") and _exact.at_most(1.5, Fraction(2)) and _exact.is_zero(0.0))


class RunningTests(unittest.TestCase):
    def test_removing_a_thing_still_looks_at_everything_that_can_hold_it(self):
        self.assertEqual(said('''A dog has a size (number).
An owner has a pet (dog, if any) and some friends (list of dogs).
There is a dog called Rex whose size is 1.
There is a dog called Fido whose size is 2.
There is an owner called Ann whose pet is Rex and whose friends is a list of Rex and Fido.
Remove Rex.
Say Ann's pet.
Say the number of items in Ann's friends.
Say the number of dogs.
'''), ["nothing", "1", "1"])
        with self.assertRaisesRegex(EnglishError, "I can't remove Rex while"):
            said('''A dog has a size (number).
An owner has a pet (dog).
There is a dog called Rex whose size is 1.
There is an owner called Ann whose pet is Rex.
Remove Rex.
''')

    def test_a_failed_try_puts_back_things_marks_and_answers(self):
        self.assertEqual(said('''A dog has a size (number).
A dog can be fed.
There is a dog called Rex whose size is 1.
Try:
  Now Rex is fed.
  Set Rex's size to 9.
  There is a new dog whose size is 4.
  Fail because "no".
If that fails:
  Say the problem.
Say "{Rex's size}, {the number of fed dogs}, {the number of dogs}".
'''), ["no", "1, 0, 1"])

    def test_a_rule_of_a_wider_kind_still_holds(self):
        with self.assertRaisesRegex(EnglishError, "That would break a rule"):
            said('''An animal has a size (number).
A dog is a kind of animal.
An animal's size is never less than 0.
There is a dog called Rex whose size is 1.
Subtract 2 from Rex's size.
''')

    def test_strands_go_on_in_the_order_they_come_due(self):
        self.assertEqual(said('''At the same time:
  Repeat 3 times:
    Wait for 2 seconds.
    Say "two".
  Repeat 2 times:
    Wait for 3 seconds.
    Say "three".
''', simulated=True), ["two", "three", "two", "three", "two"])


class PageTests(unittest.TestCase):
    def test_what_is_omitted_with_its_holder(self):
        world = compile_source('''Use the page library.
There is a panel called Outer.
There is a panel called Middle whose panel is Outer.
There is a note called Deep whose panel is Middle.
There is a note called Free.
There is a note called Gone.
Now Gone is omitted.
Now Middle is omitted.
''').run(out=lambda text: None)
        things = [thing for kind in ("note", "panel") for thing in world.things[kind]]
        for order in itertools.permutations(things):
            self.assertEqual(page._omitted_serials(world, order),
                             {thing.serial for thing in things if page._omitted_in_tree(world, thing)})
        self.assertEqual({thing.name for thing in things if thing.serial in page._omitted_serials(world, things)},
                         {"Middle", "Deep", "Gone"})

    def test_elements_dressed_alike_get_the_colors_each_would_get_alone(self):
        looks = {"loud": {"name": "Loud", "base": [("color", "#777777"), ("font-size", "30px")]},
                 "dark": {"name": "Dark", "base": [("background-color", "#111111")]}}
        palette = {"light": {"page": "#ffffff", "ink": "#000000"}, "dark": {}}
        items = [{"id": "dark", "kind": "panel", "look": "dark"}, {"id": "plain", "kind": "panel"}]
        for n, (parent, look) in enumerate(itertools.product(("dark", "plain", None), ("loud", None) * 2)):
            items.append({"id": n, "kind": "note", "parent": parent, "look": look})
        together = _accessibility.resolve_element_colors(items, looks, palette)
        for item in items:
            above = [one for one in items if one["id"] == item.get("parent")]
            alone = _accessibility.resolve_element_colors([*above, item], looks, palette)
            self.assertEqual(together[item["id"]], alone[item["id"]])
        self.assertGreater(len({repr(one) for one in together.values()}), 4)


if __name__ == "__main__":
    unittest.main()
