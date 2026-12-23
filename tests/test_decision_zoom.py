import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from englishscript.__main__ import main
from englishscript._decision_view import render_decision
from englishscript.compiler import compile_file, compile_source


class DecisionZoomTests(unittest.TestCase):
    def run_cli_decision(self, source, verb):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "decision.english"
            path.write_text(source, encoding="utf-8")
            output = io.StringIO()
            errors = io.StringIO()
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                status = main([str(path), "--decision", verb])
            return status, output.getvalue(), errors.getvalue()

    def test_maintenance_desk_surfaces_values_kind_rule_and_recovery_blocks(self):
        root = Path(__file__).parents[1]
        page = render_decision(compile_file(root / "apps" / "maintenance" / "desk.english"), "assess a ticket")
        self.assertIn("Decision branches (in execution order)", page)
        self.assertIn("Check 1: If the ticket&#x27;s quote is more than $200: · desk.english:48", page)
        self.assertIn("Values read and changed", page)
        self.assertIn("<strong>ticket&#x27;s quote</strong>", page)
        self.assertIn("<strong>ticket&#x27;s description</strong>", page)
        self.assertIn("<strong>ticket&#x27;s reason</strong>", page)
        self.assertIn("Applicable kind rules", page)
        self.assertIn("A ticket&#x27;s quote is never less than $0.", page)
        self.assertIn('href="#source-desk.english:20"', page)
        self.assertIn("Possible failures and recovery blocks", page)
        self.assertIn('href="#source-desk.english:51"', page)

    def test_red_battle_double_knockout_surfaces_ordered_checks_and_active_dependency(self):
        root = Path(__file__).parents[1]
        page = render_decision(compile_file(root / "docs" / "red" / "battle.english"), "settle a duel")
        self.assertIn("Check 1: If the duel&#x27;s foe&#x27;s health is less than 1: · battle.english:622", page)
        self.assertIn("Check 2: If the duel&#x27;s ally&#x27;s health is less than 1 and the duel&#x27;s active is 1: · battle.english:624", page)
        self.assertIn("Requires all of: duel&#x27;s ally&#x27;s health is less than 1; duel&#x27;s active is 1.", page)
        self.assertIn("Depends on <strong>duel&#x27;s active</strong>", page)
        self.assertIn('win at <a href="#source-battle.english:597">battle.english:597</a>', page)
        self.assertIn('guarded at <a href="#source-battle.english:608">battle.english:608</a>', page)

    def test_cli_surfaces_indirect_scenario_rules_reactions_and_withholds_private_values(self):
        source = '''Use structured English.
A ticket has a quote (USD), a status (text) and a confidential note (text).
A ticket's quote is never less than $0.
There is a ticket called Order whose quote is $100, whose status is "new" and whose note is "TOP-SECRET-VALUE".
Whenever a ticket's status changes:
  Say "status updated".
To assess a ticket:
  If the ticket's quote is more than $200:
    Set the ticket's status to "escalated".
    Stop.
  If the ticket's note is "TOP-SECRET-VALUE":
    Say "checked".
  Set the ticket's status to "approved".
To process a ticket:
  Assess the ticket.
Example "indirect over threshold":
  Set Order's quote to $250.
  Process Order.
  For example, Order's status is "escalated".
'''
        status, page, errors = self.run_cli_decision(source, "assess a ticket")
        self.assertEqual(status, 0, errors)
        self.assertNotIn("TOP-SECRET-VALUE", page)
        self.assertIn("indirect over threshold", page)
        self.assertIn("Observed (indirect via process): 1 declared assertion held", page)
        self.assertIn("Check 2: Private condition (details withheld)", page)
        self.assertIn("Private or confidential data is accessed by this verb", page)
        self.assertIn("Source line withheld because it accesses a private or confidential value.", page)
        self.assertIn("Applicable kind rules", page)
        self.assertIn("Reactions on changed kinds", page)

    def test_indirect_scenario_with_private_mutation_is_withheld(self):
        source = '''Use structured English.
A ticket has a quote (USD) and a confidential note (text).
There is a ticket called Order whose quote is $100 and whose note is "sealed".
To assess a ticket:
  Say "done".
To process a ticket:
  Assess the ticket.
Example "secret setup":
  Set Order's note to "leaked-marker".
  Process Order.
  For example, 1 is 1.
'''
        status, page, errors = self.run_cli_decision(source, "assess a ticket")
        self.assertEqual(status, 0, errors)
        self.assertIn("No visible named scenario", page)
        self.assertNotIn("secret setup", page)
        self.assertNotIn("leaked-marker", page)

    def test_explicit_failure_and_never_fails_contract_are_reported(self):
        fail_source = '''To check a price (USD):
  If the price is less than $0:
    Fail because "negative".
  Say "ok".
'''
        status, page, errors = self.run_cli_decision(fail_source, "check")
        self.assertEqual(status, 0, errors)
        self.assertIn("Explicit failure in check", page)
        self.assertIn("May fail on this path.", page)

        safe_source = '''To confirm a price (USD):
  This verb never fails.
  Say "ok".
'''
        status, page, errors = self.run_cli_decision(safe_source, "confirm")
        self.assertEqual(status, 0, errors)
        self.assertIn("Declared never to fail", page)

    def test_copies_new_values_and_rules_about_private_data_are_withheld(self):
        source = '''A ticket has a quote (money), a private note (text) and a private margin (money).
A ticket's margin is never more than $777.
There is a ticket called T1 whose quote is $5, whose note is "x" and whose margin is $3.
To assess a ticket (ticket):
  Let hidden be the ticket's note.
  If hidden is "TOPSECRET":
    Set the ticket's margin to $111.
  Let copy be hidden.
  If copy is "SECONDSECRET" and the ticket's quote is more than $200:
    Set the ticket's margin to $333.
  If the ticket's quote is more than $100 or -(the ticket's quote) is less than -$30:
    Set the ticket's quote to $2.
Assess T1.
'''
        page = render_decision(compile_source(source), "assess")
        for secret in ("TOPSECRET", "SECONDSECRET", "777", "111", "333", "ticket&#x27;s margin", "ticket&#x27;s note"):
            self.assertNotIn(secret, page)
        self.assertIn("Requires any of: ticket&#x27;s quote is more than $100", page)
        self.assertIn("A rule about a private property (details withheld)", page)


if __name__ == "__main__":
    unittest.main()
