import unittest

from englishscript import compile_source

PROGRAM = """A worker has a historical salary (number).
There is a worker called Alice whose salary is 0.
{top}Set Alice's salary to 80, effective on the date "2025-01-01", recorded on the date "2025-01-01".
Correct Alice's salary to 90, effective on the date "2025-01-01", recorded on the date "2025-01-15".
To check a {person} (worker) on a {day} (date) by a {size} (number):
  Say the {person}'s salary as of the {day}.
  Say (the {person}'s salary as of the {day}, as recorded on the {day}) or else 0.
  Say the {size}.
Check Alice on the date "2025-01-10" by 5.
Say Alice's salary.
"""


class DatedNames(unittest.TestCase):
    def said(self, top="", person="hand", day="day", size="count here"):
        out = []
        compile_source(PROGRAM.format(top=top, person=person, day=day, size=size)).run(out.append)
        return out

    def test_a_role_called_value(self):
        expected = self.said()
        self.assertEqual(expected, ["90", "80", "5", "90"])
        for role in ("person", "day", "size"):
            with self.subTest(role=role):
                self.assertEqual(self.said(**{role: "value"}), expected)

    def test_a_variable_called_value(self):
        self.assertEqual(self.said(top="Let the value be 3.\n"), self.said())


if __name__ == "__main__":
    unittest.main()
