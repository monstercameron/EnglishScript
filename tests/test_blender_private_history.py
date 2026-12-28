import unittest

from englishscript import EnglishError, compile_source


WORLD = '''Use structured English.
A worker has a private historical salary (money) and a bonus (money).
There is a worker called Alice whose salary is $1 and whose bonus is $0.
Set Alice's salary to $80,000, effective on the date "2025-01-01", recorded on the date "2025-01-01".
'''


def run(source):
    output = []
    compile_source(source).run(out=output.append)
    return output


class PrivateHistoryTests(unittest.TestCase):
    def refused(self, source, words):
        with self.assertRaises(EnglishError) as caught:
            run(source)
        self.assertIn(words, caught.exception.message)

    def test_effective_dated_sets_and_corrections_work(self):
        output = run(WORLD + '''Set Alice's salary to $95,000, effective on the date "2025-07-01", recorded on the date "2025-01-10".
Correct Alice's salary to $90,000, effective on the date "2025-01-01", recorded on the date "2025-01-15".
Say Alice's salary as of the date "2025-03-01" or else $0.
''')
        self.assertEqual(output, ["$90,000"])

    def test_a_currency_property_keeps_its_type(self):
        source = WORLD.replace("(money) and a bonus", "(USD) and a bonus")
        self.assertEqual(run(source + 'Say "ok".\n'), ["ok"])

    def test_any_second_write_at_the_same_times_collides(self):
        self.refused(WORLD + WORLD.splitlines()[-1] + "\n", "collide at the same effective and recorded times")

    def test_the_value_stays_private(self):
        self.refused(WORLD + '''Let pay be Alice's salary as of the date "2025-03-01" or else $0.
If pay is more than $5:
  Fail because "x".
''', "private")
        self.refused(WORLD + '''Set Alice's bonus to Alice's salary as of the date "2025-03-01" or else $0.
''', "private")

    def test_a_write_that_depends_on_a_private_value_is_refused(self):
        self.refused(WORLD + '''If Alice's salary is more than $5:
  Set Alice's salary to $90,000, effective on the date "2025-02-01", recorded on the date "2025-02-01".
''', "private")

    def test_a_public_history_of_someone_with_a_private_property_works(self):
        output = run('''Use structured English.
A worker has a historical salary (money) and a private secret (text).
There is a worker called Alice whose salary is $1 and whose secret is "s".
Set Alice's salary to $80,000, effective on the date "2025-01-01", recorded on the date "2025-01-01".
Say Alice's salary.
''')
        self.assertEqual(output, ["$80,000"])


if __name__ == "__main__":
    unittest.main()
