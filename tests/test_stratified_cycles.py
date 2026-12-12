import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError


class RecursiveRelationSafetyTests(unittest.TestCase):
    def test_unbound_negation_is_rejected_in_both_literal_forms(self):
        for blocked_literal in (
            "blocked from person to role",
            "blocked(person, role)",
        ):
            source = f'''A finite relation named blocked from text to text has facts:
    "Lin" and "ICU".
A finite relation named domain from text to text has facts:
    "Maya" and "ICU".
A finite relation named allowed from text to text has facts:
    A rule says allowed from person to role when there is no {blocked_literal} and domain from person to role.
'''
            with self.subTest(literal=blocked_literal):
                with self.assertRaisesRegex(EnglishError, "already be bound"):
                    compile_source(source)

    def test_recursive_closure_reaches_through_a_real_cycle(self):
        source = '''A finite relation named edge from text to text has facts:
    "A" and "B".
    "B" and "C".
    "C" and "A".
A finite relation named reaches from text to text has facts:
    A rule says reaches from origin to destination when edge from origin to destination.
    A rule says reaches from origin to destination when reaches from origin to middle and edge from middle to destination.
A finite relation named blocked from text to text has facts:
    "A" and "B".
A finite relation named clear from text to text has facts:
    A rule says clear from origin to destination when reaches from origin to destination and there is no blocked from origin to destination.
If the clear relation contains ("A", "C"):
    Say "A can reach C without a blocked edge".
If the clear relation contains ("A", "B"):
    Say "A to B is blocked".
'''
        output = []
        compile_source(source).run(out=output.append, testing=True)
        self.assertEqual(output, ["A can reach C without a blocked edge"])


if __name__ == "__main__":
    unittest.main()
