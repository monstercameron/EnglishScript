import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError


class BoundedForms(unittest.TestCase):
    def accepts(self, source):
        compile_source(source).run(lambda _: None)

    def stops(self, source):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source).run(lambda _: None)
        self.assertEqual(caught.exception.stage, "run", caught.exception.message)

    def test_a_bounded_property_checks_replacements(self):
        source = ("A holder has its own identity.\n"
                  "A holder has:\n  Some sizes (list of at most 4 numbers).\n"
                  "There is a holder called Box.\nSet Box's sizes to a list of {}.\n")
        self.accepts(source.format("1, 2, 3 and 4"))
        self.stops(source.format("1, 2, 3, 4 and 5"))

    def test_a_distinct_bounded_property_checks_values_and_limit(self):
        source = ("A group has some members (list of at most 6 distinct numbers).\n"
                  "There is a group called Band.\nSet Band's members to a list of {}.\n")
        self.accepts(source.format("1 and 2"))
        self.stops(source.format("1 and 1"))
        self.stops(source.format("1, 2, 3, 4, 5, 6 and 7"))

    def test_an_append_only_list_checks_prefix_and_unique_record_key(self):
        source = ("An entry is a record with a sequence (number).\n"
                  "A catalog has some entries (append-only list of entries, unique by sequence).\n"
                  "There is a catalog called Index.\n"
                  "Let first be an entry whose sequence is 1.\nLet second be an entry whose sequence is {}.\n"
                  "Add first to Index's entries.\n{}\n")
        self.accepts(source.format(2, "Add second to Index's entries."))
        self.stops(source.format(1, "Add second to Index's entries."))
        self.stops(source.format(2, "Set Index's entries to a list of second."))


class BoundedProgramTests(unittest.TestCase):
    def test_bounds_hold_with_and_without_the_header(self):
        source = ("A component is a record with a label (text).\n"
                  "A kit has:\n  Some parts (list of at most 1 distinct components).\n"
                  "There is a kit called Box.\nLet radio be a component whose label is \"Radio\".\n"
                  "Add radio to Box's parts.\nSay the number of items in Box's parts.\nAdd radio to Box's parts.\n")
        for header in ("", "Use structured English.\n"):
            with self.subTest(header=header):
                output = []
                with self.assertRaisesRegex(EnglishError, "at most 1 item"):
                    compile_source(header + source).run(output.append)
                self.assertEqual(output, ["1"])


if __name__ == "__main__":
    unittest.main()
