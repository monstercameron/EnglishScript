import unittest

from englishscript._connect import connect_sources


SOURCE = '''A metre is a unit of length.
To send a distance (length):
  This verb changes nothing.
  This verb works only when the distance is at most 30 metres.
  By the end, the distance is at most 30 metres.
'''

TARGET = '''A metre is a unit of length.
A centimetre is 0.01 metres.
To receive a distance (length):
  This verb changes nothing.
  This verb works only when the distance is at most 5000 centimetres.
  By the end, the distance is at most 5000 centimetres.
'''


class UnitAdapterTests(unittest.TestCase):
    def connect(self, source=SOURCE, target=TARGET, unit_adapters=None):
        return connect_sources(source, target, unit_adapters=unit_adapters)

    def test_explicit_exact_scale_adapter_requires_compatible_contracts(self):
        report = self.connect(unit_adapters={0: ("metre", "centimetre")})
        self.assertEqual(report["status"], "compatible")
        candidate = report["candidates"][0]
        self.assertEqual(candidate["status"], "compatible")
        self.assertEqual(candidate["adapter"]["kind"], "exact linear unit conversion")
        conversion = candidate["adapter"]["parameters"][0]
        self.assertEqual(conversion["factor"], "100/1")
        self.assertEqual(conversion["formula"], "target = source * 100/1")
        self.assertTrue(conversion["exact"])
        self.assertFalse(report["code_generated"])

    def test_ambiguous_multiple_conversion_selections_are_refused(self):
        source = SOURCE.replace(
            "To send a distance (length):",
            "To send a distance (length) with a cost (length):",
        ).replace(
            "the distance is at most 30 metres.",
            "the distance is at most 30 metres and the cost is at most 30 metres.",
        )
        target = TARGET.replace(
            "To receive a distance (length):",
            "To receive a distance (length) with a cost (length):",
        ).replace(
            "the distance is at most 5000 centimetres.",
            "the distance is at most 3000 centimetres and the cost is at most 3000 centimetres.",
        )
        report = self.connect(source, target, {0: ("metre", "centimetre"), 1: ("metre", "centimetre")})
        self.assertEqual(report["status"], "refused")
        self.assertIn("Only one unit conversion", report["candidates"][0]["reason"])

    def test_unsupported_affine_units_are_refused(self):
        source = '''A kelvin is an affine unit of temperature.
To send a temperature (temperature):
  This verb changes nothing.
  This verb works only when the temperature is at most 300 kelvins.
  By the end, the temperature is at most 300 kelvins.
'''
        target = '''A kelvin is an affine unit of temperature.
A celsius is 1 kelvin with zero at 273 kelvins.
To receive a temperature (temperature):
  This verb changes nothing.
  This verb works only when the temperature is at most 30 celsius.
  By the end, the temperature is at most 30 celsius.
'''
        report = self.connect(source, target, {0: ("kelvin", "celsius")})
        self.assertEqual(report["status"], "refused")
        self.assertIn("linear measure", report["candidates"][0]["reason"])

    def test_wrong_dimensions_are_refused(self):
        target = '''A second is a unit of time.
To receive a distance (time):
  This verb changes nothing.
  This verb works only when the distance is at most 50 seconds.
  By the end, the distance is at most 50 seconds.
'''
        report = self.connect(target=target, unit_adapters={0: ("metre", "second")})
        self.assertEqual(report["status"], "refused")
        self.assertIn("Typed signatures do not match", report["candidates"][0]["reason"])

    def test_no_unit_is_inferred_from_declarations(self):
        report = self.connect()
        self.assertEqual(report["status"], "compatible")
        self.assertIsNone(report["candidates"][0]["adapter"])


if __name__ == "__main__":
    unittest.main()
