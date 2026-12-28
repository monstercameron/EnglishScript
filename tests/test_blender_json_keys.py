import unittest

from englishscript import EnglishError, compile_source


def run(source):
    output = []
    compile_source(source).run(out=output.append)
    return output


def round_trip(header, key, kind):
    return run(f'''{header}Let entries be an empty map from text to text.
Set the entry for "{key}" in entries to "x".
Let back be (the json of entries) from json as (map from {kind} to text).
Say back.
''')


class JsonMapKeyTests(unittest.TestCase):
    def test_keys_of_a_restricted_type_are_read_and_checked(self):
        header = "A score is a number that is at least 0.\n"
        self.assertEqual(round_trip(header, "3", "score"), ["{3: x}"])
        self.assertEqual(round_trip(header, "-3", "score"), ["nothing"])

    def test_keys_in_a_currency_are_read_back(self):
        output = run('''Let entries be an empty map from EUR to text.
Set the entry for €3 in entries to "x".
Let back be (the json of entries) from json as (map from EUR to text).
Say back.
''')
        self.assertEqual(output, ["{€3: x}"])

    def test_keys_matching_a_text_pattern_are_read_and_checked(self):
        header = "A code pattern looks like 2 letters and 2 digits.\nA code is text matching a code pattern.\n"
        self.assertEqual(round_trip(header, "ab12", "code"), ["{ab12: x}"])
        self.assertEqual(round_trip(header, "zz", "code"), ["nothing"])

    def test_two_keys_that_read_as_one_give_nothing(self):
        output = run('''Let entries be an empty map from text to text.
Set the entry for "3" in entries to "x".
Set the entry for "3.0" in entries to "y".
Say (the json of entries) from json as (map from number to text).
''')
        self.assertEqual(output, ["nothing"])

    def test_a_key_type_json_cannot_hold_is_refused_before_running(self):
        with self.assertRaises(EnglishError) as caught:
            round_trip("", "yes", "yes or no")
        self.assertIn("because a json key is only text", caught.exception.message)


if __name__ == "__main__":
    unittest.main()
