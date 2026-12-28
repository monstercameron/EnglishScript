import unittest
from pathlib import Path

from englishscript import compile_source


ROOT = Path(__file__).resolve().parents[1]


class RefinedExamples(unittest.TestCase):
    def check_example(self, name, expected):
        path = ROOT / "examples" / name
        program = compile_source(path.read_text(encoding="utf-8"), name=str(path))
        self.assertTrue(all(example.held for outcomes in program.test_examples().values() for example in outcomes))
        output = []
        program.run(output.append)
        self.assertEqual(output, expected)

    def test_state_machine_keeps_reservation_and_failure_behavior(self):
        self.check_example("state_machine.english", [
            "Packing 3 boxes via NorthPost.",
            "Checked lantern.",
            "Checked compass.",
            "Cancelled: only 2 left in stock for compass.",
            "Lanterns: 3 (in stock).",
            "Tags: fragile, insured, priority.",
            'Stock JSON: {"lantern": 3, "compass": 2}',
        ])

    def test_release_calendar_keeps_order_and_date_results(self):
        self.check_example("release_calendar.english", [
            "Kickoff: 2026-03-01 (Sunday).",
            "Timeline: Private Beta -> Code Freeze -> Public Launch.",
            "Span: 28 days.",
            "Freeze arrives 3 days before launch.",
            "Readiness: lowest 70, highest 95, average 81.6667.",
        ])

    def test_invoice_reminders_keep_effects_and_skip_grace(self):
        self.check_example("invoices.english", [
            "  Hosting: $200 was due on day 5.",
            "  Design: $1,500 was due on day 18.",
            "To ada@example.com: you now owe $85 in late fees.",
        ])


if __name__ == "__main__":
    unittest.main()
