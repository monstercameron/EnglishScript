"""A reaction to a kept value runs just after that value is worked out, so it can read it."""

import unittest

from englishscript import EnglishError, compile_source
from englishscript.libraries import page

LAMPS = '''A lamp has a glow (number), a twice (number), a tint (text) and a late (number).
A lamp can be bright.
Keep each lamp's twice as its glow * 2.
Keep each lamp's tint as "warm" if its glow is less than 3, otherwise "cool".
Keep each lamp's late as its glow * 3.
Keep each lamp bright when its twice is more than 5.
There is a lamp called Desk whose glow is 1, whose twice is 2, whose tint is "warm" and whose late is 3.
There is a lamp called Floor whose glow is 1, whose twice is 2, whose tint is "warm" and whose late is 3.
'''
OLD = "has just made out of date"
TINT = "Whenever a lamp's tint changes:\n"
ALLOWED = (
    ("the value itself", TINT, "{the lamp's tint}", "cool"),
    ("what it reads", TINT, "{the lamp's glow}", "6"),
    ("one worked out before it", TINT, "{the lamp's twice}", "12"),
    ("the value and one before it", TINT, "{the lamp's tint} {the lamp's twice}", "cool 12"),
    ("another thing's", TINT, "{Desk's tint}", "cool"),
    ("a kept adjective", "Whenever a lamp becomes bright:\n", "{whether (the lamp is bright)}", "yes"),
    ("what a kept adjective reads", "Whenever a lamp becomes bright:\n", "{the lamp's twice}", "12"),
    ("a later one", "Whenever a lamp's late changes:\n", "{the lamp's late} {the lamp's tint}", "18 cool"),
)
REFUSED = (
    ("one worked out after it", TINT, '  Say "{the lamp\'s late}".\n'),
    ("an adjective worked out after it", TINT, "  If the lamp is bright:\n    Say \"bright\".\n"),
    ("after changing a source", TINT, '  Set the lamp\'s glow to 0.\n  Say "{the lamp\'s tint}".\n'),
    ("another after changing a source", TINT, '  Set the lamp\'s glow to 0.\n  Say "{the lamp\'s twice}".\n'),
    ("a reaction to the source", "Whenever a lamp's glow changes:\n", '  Say "{the lamp\'s tint}".\n'),
    ("a reaction to either", "Whenever a lamp's tint changes or a lamp's glow changes:\n",
     '  Say "{the lamp\'s tint}".\n'),
    ("another reaction changed a source", TINT,
     "  Add 1 to the lamp's glow.\n" + TINT + '  Say "{the lamp\'s tint}".\n'),
    ("an adjective's reaction changed a source",
     "A lamp is dazzling when its twice is greater than 4.\nWhenever a lamp becomes dazzling:\n",
     "  Add 1 to the lamp's glow.\n" + TINT + '  Say "{the lamp\'s twice}".\n'),
    ("a verb in another reaction changed a source",
     "To bump a lamp:\n  Add 1 to the lamp's glow.\nWhenever a lamp's twice changes:\n",
     "  Bump the lamp.\n" + TINT + '  Say "{the lamp\'s twice}".\n'),
)
PRESS = '''Use the page library.
There is a button called Go whose label is "Go".
'''


def printed(source):
    out = []
    compile_source(source).run(out=out.append, simulated=True)
    return out


def pressed(source):
    out = []
    world = compile_source(source).run(out=out.append, simulated=True)
    shown = len(out)
    page.press(world, page.element(world, "Go").thing)
    return out[shown:]


class KeptReactions(unittest.TestCase):
    def test_an_allowed_read_prints_the_value_as_it_now_is(self):
        for name, heading, read, said in ALLOWED:
            reaction = f'{heading}  Say "{read}".\n'
            with self.subTest(name):
                self.assertEqual(printed(LAMPS + reaction + "Add 5 to Desk's glow.\n"), [said])
            with self.subTest(name, where="page"):
                self.assertEqual(pressed(PRESS + LAMPS + reaction + "Whenever Go is pressed:\n  Add 5 to Desk's glow.\n"),
                                 [said])

    def test_a_value_not_yet_worked_out_is_refused(self):
        for name, heading, body in REFUSED:
            for source in (LAMPS + heading + body + "Add 5 to Desk's glow.\n",
                           PRESS + LAMPS + heading + body + "Whenever Go is pressed:\n  Add 5 to Desk's glow.\n"):
                with self.subTest(name), self.assertRaises(EnglishError) as raised:
                    compile_source(source)
                self.assertIn(OLD, raised.exception.message)

    def test_a_value_worked_out_from_a_later_one_is_still_old(self):
        with self.assertRaises(EnglishError) as raised:
            compile_source('''A lamp has a glow (number), a wide (number) and a narrow (number).
Keep each lamp's wide as its narrow + 1.
Keep each lamp's narrow as its glow * 2.
There is a lamp called Desk whose glow is 1, whose wide is 3 and whose narrow is 2.
Whenever a lamp's narrow changes:
  Say "{the lamp's wide}".
Add 5 to Desk's glow.
''')
        self.assertIn(OLD, raised.exception.message)


if __name__ == "__main__":
    unittest.main()
