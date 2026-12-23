import re
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript.lexer import RULES

SOURCES = Path(__file__).resolve().parents[1] / "englishscript"


class ErrorRules(unittest.TestCase):
    def test_every_message_names_a_rule_that_exists(self):
        missing = []
        for path in sorted(SOURCES.rglob("*.py")):
            for name in re.findall(r"""teach=["'](\w+)["']""", path.read_text(encoding="utf-8")):
                if name not in RULES:
                    missing.append((path.name, name))
        self.assertEqual(missing, [])

    def test_a_view_without_its_lines_is_explained(self):
        source = (
            "A customer is a kind of thing.\nAn order has a total (money).\n"
            "A customer view of an order shows:\n  The total.\n"
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("A view lists properties as", str(caught.exception))
        self.assertEqual(caught.exception.rule, RULES["role_view"][1])


if __name__ == "__main__":
    unittest.main()
