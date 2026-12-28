import unittest

from englishscript import compile_source

HEAD = "EnglishScript 1.0.\nLet ticks be 0.\nLet hits be 0.\n"
PROGRAMS = {
    "every": "Repeat 2 times:\n  Meanwhile:\n    Every 1 second until ticks is 10:\n      Add 1 to ticks.\n",
    "nested": ("Repeat 2 times:\n  Repeat 2 times:\n    Meanwhile:\n      Try:\n        Add 1 to ticks.\n"
               "      If that fails:\n        Add 1 to hits.\n        Meanwhile:\n          Add ticks to hits.\n"),
    "two strands": ("Repeat 2 times:\n  Meanwhile:\n    Every 1 second until ticks is 10:\n      Add 1 to ticks.\n"
                    "  Meanwhile:\n    Every 1 second until hits is 10:\n      Add 1 to hits.\n"),
}


class StrandsStartedInALoop(unittest.TestCase):
    def test_each_reading_of_the_loop_sees_the_same_strand(self):
        for name, body in PROGRAMS.items():
            with self.subTest(name):
                compile_source(HEAD + body)


if __name__ == "__main__":
    unittest.main()
