"""A snapshot is a picture of the world, so it is private only if something in the world is."""

import unittest

from englishscript import EnglishError, _shown, compile_source

PATH = "/no/such/3m/none/big.csv"
HIDDEN = "/no/such/(private)m/none/big.csv"

SNAPSHOT = "Let saved world be a snapshot of the world.\n"

WRITE = f'''Let the source be "{PATH}".
Try:
  Write "more" to the file the source.
If that fails:
  Say the problem.
'''

PUBLIC = '''A hero has a score (number).
There is a hero called Ann whose score is 1.
'''

PRIVATE_WORLDS = {
    "a private property": '''A patient has a private ailment (text).
There is a patient called Ann whose ailment is "gout".
''',
    "a nested record": '''A file has a private ailment (text).
A patient has a record (file).
There is a file called Chart whose ailment is "gout".
There is a patient called Ann whose record is Chart.
''',
    "a private variable": '''A patient has a private ailment (text).
There is a patient called Ann whose ailment is "gout".
Let held be Ann's ailment.
''',
    "what may never leave": '''A bidder has a code (text).
A bidder may never leave the server.
There is a bidder called Ann whose code is "x".
''',
}


def run(source):
    program = compile_source(source)
    said = []
    program.run(out=said.append, simulated=True)
    return program, said


class NothingPrivate(unittest.TestCase):
    def test_a_message_is_whole_with_a_snapshot(self):
        for world in ("", PUBLIC):
            program, said = run(world + SNAPSHOT + WRITE)
            self.assertFalse(_shown.holds_private(program.compiler))
            self.assertIn(PATH, said[0])

    def test_nor_do_patches_or_two_snapshots_make_it_private(self):
        for more in ("Let change be the differences from saved world to the world.\n",
                     "Let later be a snapshot of the world.\n",
                     "Let same be whether the world is the same as saved world.\n"):
            program, said = run(PUBLIC + SNAPSHOT + more + WRITE)
            self.assertFalse(_shown.holds_private(program.compiler), more)
            self.assertIn(PATH, said[0])

    def test_the_snapshot_is_not_a_private_name(self):
        program, _ = run(PUBLIC + SNAPSHOT)
        self.assertFalse(_shown.names_private_value(program.compiler, "saved world"))


class SomethingPrivate(unittest.TestCase):
    def test_a_message_hides_its_values(self):
        for what, world in PRIVATE_WORLDS.items():
            program, said = run(world + SNAPSHOT + WRITE)
            self.assertTrue(_shown.holds_private(program.compiler), what)
            self.assertIn(HIDDEN, said[0], what)
            self.assertTrue(_shown.names_private_value(program.compiler, "saved world"), what)

    def test_a_forgettable_property_still_refuses_the_snapshot(self):
        world = '''A patient has a forgettable ailment (text, if any).
There is a patient called Ann whose ailment is "gout".
'''
        with self.assertRaisesRegex(EnglishError, "snapshots are unavailable"):
            run(world + SNAPSHOT)


if __name__ == "__main__":
    unittest.main()
