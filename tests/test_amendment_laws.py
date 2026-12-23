import unittest
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from englishscript import EnglishError, _constitution, compile_source


def amendment(old, new):
    return _constitution.check_constitution_non_weakening(old, new)


def check_amendment_cli(old, new):
    with tempfile.TemporaryDirectory() as folder:
        old_path = Path(folder, "current.english")
        new_path = Path(folder, "proposed.english")
        old_path.write_text(old, encoding="utf-8")
        new_path.write_text(new, encoding="utf-8")
        return subprocess.run(
            [sys.executable, "-m", "englishscript", "--check-amendment", str(old_path), str(new_path), "--json"],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            check=False,
        )


class AmendmentLawTests(unittest.TestCase):
    def test_removing_an_effect_permission_is_a_safe_attenuation(self):
        old = (
            "To publish:\n"
            "    This verb may contact the web.\n"
            "    This verb may talk to the user.\n"
            "    Stop.\n"
        )
        new = (
            "To publish:\n"
            "    This verb may talk to the user.\n"
            "    Stop.\n"
        )

        accepted, reasons = amendment(old, new)

        self.assertTrue(accepted, reasons)

    def test_new_effect_permission_is_rejected(self):
        old = "To publish:\n    Stop.\n"
        new = (
            "To publish:\n"
            "    This verb may contact the web.\n"
            "    Stop.\n"
        )

        accepted, reasons = amendment(old, new)

        self.assertFalse(accepted)
        self.assertTrue(any("gains permission to use the web effect" in reason for reason in reasons), reasons)

    def test_removing_an_effect_prohibition_is_rejected(self):
        old = (
            "To publish:\n"
            "    This verb uses no network.\n"
            "    Stop.\n"
        )
        new = "To publish:\n    Stop.\n"

        accepted, reasons = amendment(old, new)

        self.assertFalse(accepted)
        self.assertTrue(any("no longer forbids the web effect" in reason for reason in reasons), reasons)

    def test_removing_the_no_external_effects_law_is_rejected(self):
        old = (
            "To publish:\n"
            "    This verb produces no external effects.\n"
            "    Stop.\n"
        )
        new = "To publish:\n    Stop.\n"

        accepted, reasons = amendment(old, new)

        self.assertFalse(accepted)
        self.assertTrue(any("no longer forbids" in reason for reason in reasons), reasons)

    def test_contract_law_removal_is_rejected(self):
        old = (
            "A person is a kind of thing.\n"
            "To transfer a n (number)\n"
            "    for a recipient (person), giving (number):\n"
            "    This verb works only when the n is more than 0.\n"
            "    The answer is the n.\n"
        )
        new = (
            "A person is a kind of thing.\n"
            "To transfer a n (number)\n"
            "    for a recipient (person), giving (number):\n"
            "    The answer is the n.\n"
        )

        accepted, reasons = amendment(old, new)

        self.assertFalse(accepted)
        self.assertTrue(any("cannot be proved to preserve the contract law" in reason for reason in reasons), reasons)

    def test_stronger_contract_law_can_be_added_without_changing_the_old_law(self):
        old = (
            "A person is a kind of thing.\n"
            "To transfer a n (number)\n"
            "    for a recipient (person), giving (number):\n"
            "    This verb works only when the n is more than 0.\n"
            "    The answer is the n.\n"
        )
        new = (
            "A person is a kind of thing.\n"
            "To transfer a n (number)\n"
            "    for a recipient (person), giving (number):\n"
            "    This verb works only when the n is more than 0.\n"
            "    By the end, the n is more than 0.\n"
            "    The answer is the n.\n"
        )

        accepted, reasons = amendment(old, new)

        self.assertTrue(accepted, reasons)

    def test_unchecked_law_prose_fails_closed(self):
        accepted, reasons = amendment(
            "This sentence is not a supported constitutional law.\n",
            "This sentence is not a supported constitutional law.\n",
        )

        self.assertFalse(accepted)
        self.assertTrue(reasons)

    def test_cli_rejects_new_allow_rule_that_uses_a_new_subkind_under_old_ceiling(self):
        old = (
            "A record is a kind of thing.\n"
            "A admin is a kind of thing.\n"
            "A guest is a kind of thing.\n"
            "To delete a record:\n"
            "    Stop.\n"
            "Only an admin may delete a record.\n"
        )
        new = (
            "A record is a kind of thing.\n"
            "A admin is a kind of thing.\n"
            "A guest is a kind of admin.\n"
            "To delete a record:\n"
            "    Stop.\n"
            "Only an admin may delete a record.\n"
            "A guest may delete a record.\n"
        )

        result = check_amendment_cli(old, new)
        report = json.loads(result.stdout)

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertFalse(report["accepted"])
        self.assertTrue(any("makes them eligible" in reason for reason in report["reasons"]), report)

    def test_cli_accepts_unrelated_allow_rule_that_only_tightens_old_ceiling(self):
        old = (
            "A record is a kind of thing.\n"
            "A admin is a kind of thing.\n"
            "A guest is a kind of thing.\n"
            "To delete a record:\n"
            "    Stop.\n"
            "Only an admin may delete a record.\n"
        )
        new = old + "A guest may delete a record.\n"

        result = check_amendment_cli(old, new)
        report = json.loads(result.stdout)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(report["accepted"], report)

    def test_cli_rejects_named_actor_that_becomes_eligible_under_old_ceiling(self):
        old = (
            "A record is a kind of thing.\n"
            "A admin is a kind of thing.\n"
            "A guest is a kind of thing.\n"
            "There is a guest called Bob.\n"
            "To delete a record:\n"
            "    Stop.\n"
            "Only an admin may delete a record.\n"
        )
        new = (
            "A record is a kind of thing.\n"
            "A admin is a kind of thing.\n"
            "A guest is a kind of admin.\n"
            "There is a guest called Bob.\n"
            "To delete a record:\n"
            "    Stop.\n"
            "Only an admin may delete a record.\n"
            "Bob may delete a record.\n"
        )

        result = check_amendment_cli(old, new)
        report = json.loads(result.stdout)

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertFalse(report["accepted"])
        self.assertTrue(any("makes them eligible" in reason for reason in report["reasons"]), report)

    def test_runtime_confirms_the_newly_eligible_named_actor_can_call_the_verb(self):
        old = (
            "EnglishScript 1.9.\n"
            "A record is a kind of thing.\n"
            "A admin is a kind of thing.\n"
            "A guest is a kind of thing.\n"
            "There is a guest called Bob.\n"
            "There is a record called File.\n"
            "To delete a record:\n"
            '    Say "deleted".\n'
            "Only an admin may delete a record.\n"
            "Acting as Bob:\n"
            "    Delete File.\n"
        )
        new = old.replace("A guest is a kind of thing.", "A guest is a kind of admin.")
        new = new.replace(
            "Only an admin may delete a record.\n",
            "Only an admin may delete a record.\nBob may delete a record.\n",
        )

        with self.assertRaises(EnglishError) as denied:
            compile_source(old).run(out=lambda _: None)
        self.assertEqual(denied.exception.key, "unauthorized_action")

        output = []
        compile_source(new).run(out=output.append)
        self.assertEqual(output, ["deleted"])


class RetentionAmendmentTests(unittest.TestCase):
    def reasons(self, old, new):
        source = "Use structured English.\nA person has a {}note (text, if any){}.\n"
        from englishscript._constitution import check_constitution_non_weakening
        return check_constitution_non_weakening(source.format(*old), source.format(*new))

    def test_a_forgettable_field_stays_forgettable(self):
        accepted, reasons = self.reasons(("forgettable ", ""), ("", ""))
        self.assertFalse(accepted)
        self.assertIn("can no longer be forgotten", reasons[0])
        self.assertTrue(self.reasons(("", ""), ("forgettable ", ""))[0])

    def test_an_expiry_can_be_shortened_but_not_lengthened(self):
        day, week = (("forgettable ", f", expiring after {days} days") for days in (1, 7))
        self.assertTrue(self.reasons(week, day)[0])
        accepted, reasons = self.reasons(day, week)
        self.assertFalse(accepted)
        self.assertIn("kept for longer", reasons[0])
        self.assertFalse(self.reasons(day, ("forgettable ", ""))[0])


if __name__ == "__main__":
    unittest.main()
