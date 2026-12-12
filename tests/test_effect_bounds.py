import unittest

from englishscript import EnglishError, compile_source
from englishscript._effect_bounds import lower


class TestEffectBounds(unittest.TestCase):
    def test_whole_kind_targets_expand_to_each_stored_field(self):
        declarations = "A lamp has a glow (number) and a warmth (number).\n"
        source = "To brighten a lamp:\n  Change only lamp.\n  Say \\\"ready\\\".\n"
        self.assertEqual(
            lower(source, declarations),
            "To brighten a lamp:\n"
            "  This verb changes only each lamp's glow, each lamp's warmth.\n"
            "  Say \\\"ready\\\".\n",
        )

    def test_instance_target_expands_and_bound_moves_to_verb_header(self):
        declarations = (
            "A lamp has a glow (number) and a warmth (number).\n"
            "There is a lamp called Lantern whose glow is 0 and whose warmth is 0.\n"
        )
        source = "To brighten Lantern:\n  Change only Lantern.\n  Say \\\"ready\\\".\n"
        lowered = lower(source, declarations)
        self.assertIn("To brighten Lantern:\n  This verb changes only Lantern's glow, Lantern's warmth.\n", lowered)
        self.assertNotIn("Change only", lowered)

    def test_duplicate_bounds_are_rejected(self):
        source = (
            "To brighten a lamp:\n"
            "  Change only the lamp's glow.\n"
            "  Change only the lamp's warmth.\n"
        )
        with self.assertRaisesRegex(ValueError, "only one Change only"):
            lower(source, "A lamp has a glow (number) and a warmth (number).\n")

    def test_unknown_target_is_rejected_by_compiler(self):
        source = '''Use structured English.
A lamp has a glow (number).
To brighten a lamp:
  Change only the moon.
  Set the lamp's glow to 1.
'''
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_change_only_includes_called_verb_effects(self):
        source = '''Use structured English.
A lamp has a glow (number) and a warmth (number).
To warm a lamp:
  Set the lamp's warmth to 1.
To brighten a lamp:
  Change only the lamp's glow.
  Set the lamp's glow to 1.
  Warm the lamp.
'''
        with self.assertRaisesRegex(EnglishError, "warmth"):
            compile_source(source)

    def test_direct_change_only_excludes_reactions(self):
        source = '''Use structured English.
A lamp has a glow (number) and a warmth (number).
A lamp is bright when its glow is 1.
To brighten a lamp:
  Directly change only the lamp's glow.
  Set the lamp's glow to 1.
Whenever a lamp becomes bright:
  Set the lamp's warmth to 1.
'''
        compile_source(source)

    def test_change_only_includes_reaction_effects(self):
        source = '''Use structured English.
A lamp has a glow (number) and a warmth (number).
A lamp is bright when its glow is 1.
To brighten a lamp:
  Change only the lamp's glow.
  Set the lamp's glow to 1.
Whenever a lamp becomes bright:
  Set the lamp's warmth to 1.
'''
        with self.assertRaisesRegex(EnglishError, "warmth"):
            compile_source(source)

    def test_change_only_does_not_cover_an_unrelated_instance(self):
        source = '''Use structured English.
A sensor has a reading (number).
There is a sensor called North whose reading is 0.
There is a sensor called South whose reading is 0.
To reset sensors:
  Change only North.
  Set North's reading to 0.
  Set South's reading to 0.
'''
        with self.assertRaisesRegex(EnglishError, "South"):
            compile_source(source)
