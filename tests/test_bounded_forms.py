import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError

from englishscript._bounded_forms import lower, validate
from englishscript.lexer import EnglishError
from englishscript.runtime import RecordValue


class BoundedForms(unittest.TestCase):
    def test_bounded_property_becomes_plain_list_and_checks_replacements(self):
        bounds = {}
        source = (
            "A holder has its own identity.\n"
            "A holder has:\n"
            "  Some components (list of at most 4 components).\n"
        )
        result = lower(source, bounds)
        self.assertNotIn("has its own identity", result)
        self.assertNotIn("A holder is a kind", result)
        self.assertIn("Some components (list of components).", result)
        self.assertEqual(bounds[("holder", "components")], ("max", 4))
        validate(bounds, "holder", "components", (), (1, 2, 3, 4))
        with self.assertRaises(EnglishError):
            validate(bounds, "holder", "components", (), (1, 2, 3, 4, 5))

    def test_distinct_bounded_property_checks_identity_values_and_limit(self):
        bounds = {}
        source = "A group has some members (list of at most 6 distinct units).\n"
        result = lower(source, bounds)
        self.assertIn("A group has some members (list of units).", result)
        self.assertEqual(bounds[("group", "members")], ("distinct_max", 6))
        validate(bounds, "group", "members", (), ("one", "two"))
        with self.assertRaises(EnglishError):
            validate(bounds, "group", "members", (), ("one", "one"))
        with self.assertRaises(EnglishError):
            validate(bounds, "group", "members", (), tuple(range(7)))

    def test_append_only_list_checks_prefix_and_unique_record_key(self):
        bounds = {}
        source = "A catalog has some entries (append-only list of entries, unique by sequence).\n"
        result = lower(source, bounds)
        self.assertIn("A catalog has some entries (list of entries).", result)
        self.assertEqual(bounds[("catalog", "entries")], ("append_unique", "sequence"))
        first = RecordValue("entry", (("sequence", 1),))
        second = RecordValue("entry", (("sequence", 2),))
        validate(bounds, "catalog", "entries", (first,), (first, second))
        with self.assertRaises(EnglishError):
            validate(bounds, "catalog", "entries", (first,), (first, RecordValue("entry", (("sequence", 1),))))
        with self.assertRaises(EnglishError):
            validate(bounds, "catalog", "entries", (first,), (second,))


class BoundedProgramTests(unittest.TestCase):
    def test_bounds_hold_with_and_without_the_header(self):
        source = ("A component is a record with a label (text).\n"
                  "A kit has:\n  Some parts (list of at most 1 distinct components).\n"
                  "There is a kit called Box.\nLet radio be a component whose label is \"Radio\".\n"
                  "Add radio to Box's parts.\nSay the number of items in Box's parts.\nAdd radio to Box's parts.\n")
        for header in ("", "Use structured English.\n"):
            with self.subTest(header=header):
                output = []
                with self.assertRaisesRegex(EnglishError, "at most 1 items"):
                    compile_source(header + source).run(output.append)
                self.assertEqual(output, ["1"])


if __name__ == "__main__":
    unittest.main()
