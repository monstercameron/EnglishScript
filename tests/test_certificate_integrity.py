import unittest
from dataclasses import replace
from englishscript.native.lean import _certificate, verify_lean_certificate


class LeanCertificateBinding(unittest.TestCase):
    def test_certificate_rejects_tampered_input_and_assumptions(self):
        main = "def sourceCommand := Command.skip\n"
        core = b"namespace EnglishScriptCore\nend EnglishScriptCore\n"
        assumptions = ("balance is nonnegative",)
        certificate = _certificate(main, core, assumptions)

        self.assertTrue(verify_lean_certificate(certificate, main, core, assumptions))
        self.assertFalse(verify_lean_certificate(certificate, main + "-- changed\n", core, assumptions))
        self.assertFalse(verify_lean_certificate(certificate, main, core + b"-- changed\n", assumptions))
        self.assertFalse(verify_lean_certificate(certificate, main, core, ("balance is positive",)))
        self.assertFalse(verify_lean_certificate(replace(certificate, assumptions_sha256="0" * 64), main, core, assumptions))


if __name__ == "__main__":
    unittest.main()
