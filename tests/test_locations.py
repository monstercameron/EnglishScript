from fractions import Fraction
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from englishscript import EnglishError, compile_source
from englishscript._locations import SimulatedPlaces


ROOT = Path(__file__).resolve().parents[1]

SHOP = '''A catalog has a title (text) and a stock (number).
A catalog lives on the server.
A payment credential has a card token (text).
A payment credential lives on the payment service.
A payment credential may never leave the payment service.
A shopping cart has an item (text).
A shopping cart lives on the customer device.

There is a catalog called Main whose title is "Potion" and whose stock is 5.
There is a payment credential called Vault whose card token is "CARD-SECRET-9999".
There is a shopping cart called Basket whose item is "Potion".

To buy an item (text) with a quantity (number):
  Let status (text) be "pending".
  On the customer device:
    Set Basket's item to the item.
    Try up to 3 times:
      On the server:
        Subtract the quantity from Main's stock.
        Set status to "reserved".
    If that fails because of a network outage or a timeout:
      Set status to "offline".
  Say status.

Buy "Potion" with 2.
'''


class LocationSyntaxAndRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)

    def run_cli(self, source: str, *extra):
        path = self.folder / "prog.english"
        path.write_text(source, encoding="utf-8")
        return subprocess.run(
            [sys.executable, "-m", "englishscript", str(path), *extra],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
            timeout=30,
        )

    def test_existing_uses_of_lives_on_and_on_return_still_work(self):
        source = '''Use structured English.
A player has a lives count (number) and a note (text).
There is a player called Ada whose lives count is 3 and whose note is "".

To leave a player:
  On return:
    Expect the player to be unchanged except for its note.
  Set the player's note to "left".
  Say "leaving with {the player's lives count}".

Leave Ada.
'''
        res = self.run_cli(source)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.splitlines(), ["leaving with 3"])

    def test_refuses_direct_use_of_remote_and_never_leave_data(self):
        direct_remote = '''A catalog has a stock (number).
A catalog lives on the server.
There is a catalog called Main whose stock is 5.

To peek:
  On the customer device:
    Say Main's stock.
'''
        res = self.run_cli(direct_remote, "--check")
        self.assertEqual(res.returncode, 1)
        self.assertIn("lives on the server", res.stderr)

        direct_never = '''A payment credential has a card token (text).
A payment credential lives on the payment service.
A payment credential may never leave the payment service.
There is a payment credential called Vault whose card token is "SECRET-111".

To peek:
  On the server:
    Say Vault's card token.
'''
        res2 = self.run_cli(direct_never, "--check")
        self.assertEqual(res2.returncode, 1)
        self.assertIn("may never leave the payment service", res2.stderr)

    def test_refuses_indirect_access_through_variable_verb_and_workout(self):
        via_variable = '''A payment credential has a card token (text).
A payment credential lives on the payment service.
A payment credential may never leave the payment service.
There is a payment credential called Vault whose card token is "SECRET-222".

To leak:
  Let copied (text) be "".
  On the payment service:
    Set copied to Vault's card token.
  Try:
    On the customer device:
      Say copied.
  If that fails because of a network outage:
    Say "offline".
'''
        r_var = self.run_cli(via_variable, "--check")
        self.assertEqual(r_var.returncode, 1)
        self.assertIn("may never leave the payment service", r_var.stderr)

        via_verb = '''A catalog has a stock (number).
A catalog lives on the server.
There is a catalog called Main whose stock is 5.

To read stock:
  Say Main's stock.

To show:
  On the customer device:
    Read stock.
'''
        r_verb = self.run_cli(via_verb, "--check")
        self.assertEqual(r_verb.returncode, 1)
        self.assertIn("read stock", r_verb.stderr)
        self.assertIn("lives on the server", r_verb.stderr)

        via_workout = '''A catalog has a stock (number).
A catalog lives on the server.
There is a catalog called Main whose stock is 5.

To work out the current stock (number):
  The answer is Main's stock.

To show:
  On the customer device:
    Say the current stock.
'''
        r_wo = self.run_cli(via_workout, "--check")
        self.assertEqual(r_wo.returncode, 1)
        self.assertIn("current stock", r_wo.stderr)
        self.assertIn("lives on the server", r_wo.stderr)

    def test_refuses_uncovered_crossing_and_wrong_try_handler(self):
        no_try = '''A catalog has a stock (number).
A catalog lives on the server.
There is a catalog called Main whose stock is 5.

To buy:
  On the customer device:
    On the server:
      Subtract 1 from Main's stock.
'''
        r1 = self.run_cli(no_try, "--check")
        self.assertEqual(r1.returncode, 1)
        self.assertIn("network outage", r1.stderr)

        wrong_try = '''A catalog has a stock (number).
A catalog lives on the server.
There is a catalog called Main whose stock is 5.

To buy:
  On the customer device:
    Try:
      On the server:
        Subtract 1 from Main's stock.
    If that fails because of a division by zero:
      Say "math".
'''
        r2 = self.run_cli(wrong_try, "--check")
        self.assertEqual(r2.returncode, 1)
        self.assertIn("network outage", r2.stderr)

        sequential_no_try = '''A catalog has a stock (number).
A catalog lives on the server.
A shopping cart has an item (text).
A shopping cart lives on the customer device.
There is a catalog called Main whose stock is 5.
There is a shopping cart called Basket whose item is "Potion".

To buy:
  On the customer device:
    Set Basket's item to "Potion".
  On the server:
    Subtract 1 from Main's stock.
'''
        r3 = self.run_cli(sequential_no_try, "--check")
        self.assertEqual(r3.returncode, 1)
        self.assertIn("network outage", r3.stderr)

    def test_single_machine_run_and_fault_simulation_with_idempotent_retry(self):
        cli_ok = self.run_cli(SHOP)
        self.assertEqual(cli_ok.returncode, 0, cli_ok.stderr)
        self.assertEqual(cli_ok.stdout.strip(), "reserved")

        program = compile_source(SHOP)
        out_lines = []
        transport = SimulatedPlaces(faults={("customer device", "server"): ["lost reply"]})
        world = program.run(out=out_lines.append, places=transport)
        self.assertEqual(out_lines, ["reserved"])
        main_thing = world.things["catalog"][0]
        self.assertEqual(main_thing.fields["stock"], Fraction(3))
        self.assertEqual(len(transport.messages), 2)
        self.assertEqual(transport.messages[0]["fault"], "lost reply")
        self.assertIsNone(transport.messages[1]["fault"])
        self.assertTrue(transport.messages[1]["cached"])
        self.assertEqual(
            transport.messages[0]["idempotency_key"],
            transport.messages[1]["idempotency_key"],
        )
        self.assertEqual(sum(transport.executions.values()), 1)
        self.assertNotIn("CARD-SECRET-9999", str(transport.messages))

        out_timeout = []
        t_timeout = SimulatedPlaces(faults={("customer device", "server"): ["timeout", "timeout", "timeout"]})
        world_to = program.run(out=out_timeout.append, places=t_timeout)
        self.assertEqual(out_timeout, ["offline"])
        self.assertEqual(world_to.things["catalog"][0].fields["stock"], Fraction(5))

        out_fail_before = []
        t_before = SimulatedPlaces(faults={("customer device", "server"): ["network outage"]})
        world_fb = program.run(out=out_fail_before.append, places=t_before)
        self.assertEqual(out_fail_before, ["reserved"])
        self.assertEqual(world_fb.things["catalog"][0].fields["stock"], Fraction(3))
        self.assertEqual(sum(t_before.executions.values()), 1)

    def test_explicit_keyed_by_prevents_double_effect_across_manual_retries(self):
        source = '''A ledger has a balance (money).
A ledger lives on the server.
There is a ledger called Account whose balance is $100.

To charge a key (text) with an amount (money):
  Let done (yes or no) be no.
  Let attempts (number) be 0.
  On the client:
    While done is no and attempts is less than 3:
      Add 1 to attempts.
      Try:
        On the server, keyed by key:
          Add the amount to Account's balance.
          Set done to yes.
      If that fails because of a network outage:
        Set done to no.
  Say Account's balance if done is no else "charged".
'''
        source = source.replace(
            'Say Account\'s balance if done is no else "charged".',
            'If done is yes:\n    Say "charged".',
        ) + '\nCharge "order-42" with $25.\nCharge "order-43" with $10.\n'
        program = compile_source(source)
        out = []
        transport = SimulatedPlaces(faults={("client", "server"): ["lost reply", None, "lost reply"]})
        world = program.run(out=out.append, places=transport)
        self.assertEqual(out, ["charged", "charged"])
        self.assertEqual(world.things["ledger"][0].fields["balance"], Fraction(135))
        self.assertEqual(sum(transport.executions.values()), 2)

    def test_refuses_never_leave_outside_place_across_all_routes(self):
        prelude = '''A catalog has a title (text) and a stock (number).
A catalog lives on the server.
A payment credential has a card (text) and a digits (number).
A payment credential lives on the payment service.
A payment credential may never leave the payment service.
There is a catalog called Main whose title is "Potion" and whose stock is 5.
There is a payment credential called Visa whose card is "4111" and whose digits is 4.
'''
        routes = {
            "top_say": prelude + '\nSay Visa\'s card.\n',
            "top_let": prelude + '\nLet x (text) be Visa\'s card.\n',
            "verb_no_place": prelude + '\nTo helper:\n  Let x (text) be Visa\'s card.\n\nHelper.\n',
            "workout_no_place": prelude + '\nTo work out the peek (text):\n  The answer is Visa\'s card.\n\nLet x (text) be the peek.\n',
            "reaction_direct": prelude + '\nWhenever Main\'s stock changes:\n  Let x (text) be Visa\'s card.\n',
            "reaction_via_verb": prelude + '\nTo helper:\n  Let x (text) be Visa\'s card.\n\nWhenever Main\'s stock changes:\n  Helper.\n',
            "keep_rhs": prelude + '\nKeep Main\'s title as Visa\'s card.\n',
            "keep_lhs": prelude + '\nKeep Visa\'s card as "0000".\n',
            "list_of_thing": prelude + '\nLet xs (list of payment credentials) be a list of Visa.\n',
            "all_things": prelude + '\nLet xs (list of payment credentials) be all payment credentials.\n',
            "for_each_no_place": prelude + '\nFor each payment credential:\n  Say "hi".\n',
            "for_each_implicit_crossing": prelude + '''
To count creds:
  Let n (number) be 0.
  On the customer device:
    Try:
      On the payment service:
        For each payment credential:
          Add 1 to n.
    If that fails because of a network outage:
      Set n to 0.
  Say n.

Count creds.
''',
            "file_write": prelude + '\nTo dump:\n  On the payment service:\n    Write Visa\'s card to the file "leak.txt".\n',
            "json_field": prelude + '\nTo dump:\n  On the payment service:\n    Let j (text) be the json of Visa\'s card.\n',
            "json_thing": prelude + '\nTo dump:\n  On the payment service:\n    Let j (text) be the json of Visa.\n',
            "model_question": prelude + '\nTo check:\n  On the payment service:\n    Ask the model "Card is {Visa\'s card}" and let reply (text) be the reply.\n',
            "judge_question": prelude + '\nTo check:\n  On the payment service:\n    Judge "Valid?" about Visa\'s card and let score (percent) be the chance.\n',
            "error_direct": prelude + '\nTo check:\n  On the payment service:\n    Fail because "bad {Visa\'s card}".\n',
            "error_pc": prelude + '\nTo check:\n  On the payment service:\n    If Visa\'s card is "4111":\n      Fail because "bad".\n',
            "helper_say": prelude + '''
To expose an outcome (text):
  Say outcome.

To buy:
  On the customer device:
    Try:
      On the payment service:
        Expose Visa's card.
    If that fails because of a network outage:
      Say "offline".

Buy.
''',
        }
        for label, src in routes.items():
            with self.subTest(route=label):
                with self.assertRaises(EnglishError) as ctx:
                    compile_source(src)
                msg = str(ctx.exception).lower()
                self.assertTrue(
                    any(k in msg for k in ("never leave", "private", "cannot")),
                    f"{label}: unexpected error {ctx.exception}",
                )

    def test_refuses_implicit_flows_from_never_leave_data_and_allows_explicit_release(self):
        prelude = '''A catalog has a stock (number).
A catalog lives on the server.
A payment credential has a card (text) and a digits (number).
A payment credential lives on the payment service.
A payment credential may never leave the payment service.
There is a catalog called Main whose stock is 5.
There is a payment credential called Visa whose card is "4111" and whose digits is 4.
'''
        branch_and_loop_leak = prelude + '''
To verify:
  Let status (text) be "none".
  Let safe (number) be 0.
  On the customer device:
    Try:
      On the payment service:
        If Visa's card is "4111":
          Set status to "matches".
        Repeat Visa's digits times:
          Add 1 to safe.
    If that fails because of a network outage:
      Set status to "offline".
  Say "{status} {safe}".

Verify.
'''
        res_leak = self.run_cli(branch_and_loop_leak, "--check")
        self.assertEqual(res_leak.returncode, 1)
        self.assertIn("from the payment service to the customer device", res_leak.stderr)
        self.assertIn("may never leave the payment service", res_leak.stderr)

        for label, extra in (
            (
                "early_stop",
                '''
To check:
  Let status (text) be "init".
  On the customer device:
    Try:
      On the payment service:
        If Visa's card is "4111":
          Stop.
        Set status to "other".
    If that fails because of a network outage:
      Set status to "offline".
  Say status.
''',
            ),
            (
                "crossing_under_secret",
                '''
To check:
  On the payment service:
    If Visa's card is "4111":
      Try:
        On the server:
          Add 1 to Main's stock.
      If that fails because of a network outage:
        Say "offline".
''',
            ),
            (
                "catch_all_exception_channel",
                '''
To check:
  Let status (text) be "none".
  On the customer device:
    Try:
      On the payment service:
        If Visa's card is "4111":
          Set status to "ok".
        Release status as public because "ok".
    If that fails:
      Set status to "failed".
  Say status.
''',
            ),
            (
                "release_outside_place",
                '''
To check:
  Let status (text) be "none".
  On the customer device:
    Try:
      On the payment service:
        If Visa's card is "4111":
          Set status to "matches".
    If that fails because of a network outage:
      Set status to "offline".
  Release status as public because "outside".
''',
            ),
            (
                "release_thing_itself",
                '''
To check:
  On the payment service:
    Let c (payment credential) be Visa.
    Release c as public because "thing".
''',
            ),
        ):
            with self.subTest(case=label):
                with self.assertRaises(EnglishError):
                    compile_source(prelude + extra)

        explicit_release = prelude + '''
To verify:
  Let status (text) be "none".
  On the customer device:
    Try:
      On the payment service:
        If Visa's card is "4111":
          Set status to "matches".
        Release status as public because "explicit verification decision".
    If that fails because of a network outage:
      Set status to "offline".
  Say status.

Verify.
'''
        res_ok = self.run_cli(explicit_release)
        self.assertEqual(res_ok.returncode, 0, res_ok.stderr)
        self.assertEqual(res_ok.stdout.splitlines(), ["matches"])

    def test_lives_on_allows_derived_plain_values_but_forbids_sending_thing_itself(self):
        derived_scalar = '''A catalog has a title (text) and a stock (number).
A catalog lives on the server.
There is a catalog called Main whose title is "Potion" and whose stock is 5.

To buy a quantity (number):
  Let status (text) be "pending".
  Let left (number) be 0.
  On the customer device:
    Try:
      On the server:
        Subtract the quantity from Main's stock.
        Set left to Main's stock.
        Set status to "reserved".
    If that fails because of a network outage:
      Set status to "offline".
  Say "{status}, {left} left".

Buy 2.
Buy 1.
'''
        res = self.run_cli(derived_scalar)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.splitlines(), ["reserved, 3 left", "reserved, 2 left"])

        send_thing_itself = '''A catalog has a stock (number).
A catalog lives on the server.
There is a catalog called Main whose stock is 5.

To grab:
  Let chosen (catalog) be Main.
  On the customer device:
    Try:
      On the server:
        Set chosen to Main.
    If that fails because of a network outage:
      Say "offline".
'''
        r_thing = self.run_cli(send_thing_itself, "--check")
        self.assertEqual(r_thing.returncode, 1)
        self.assertIn("lives on the server", r_thing.stderr)

    def test_crossing_waits_non_blocking_under_concurrent_strands_and_timeouts(self):
        concurrent_src = '''A catalog has a stock (number).
A catalog lives on the server.
There is a catalog called Main whose stock is 5.

To reserve:
  Let left (number) be 0.
  On the customer device:
    Try:
      On the server:
        Subtract 2 from Main's stock.
        Set left to Main's stock.
    If that fails because of a network outage:
      Set left to -1.
  Say "crossing finished: {left}".

To background work:
  Wait for 1 second.
  Say "other strand ran".

At the same time:
  Reserve.
  Background work.
'''
        out = []
        compile_source(concurrent_src).run(out=out.append, places=SimulatedPlaces(latency=3))
        self.assertEqual(out, ["other strand ran", "crossing finished: 3"])

        timeout_src = '''A catalog has a stock (number).
A catalog lives on the server.
There is a catalog called Main whose stock is 5.

To reserve:
  Let status (text) be "ok".
  On the customer device:
    Try within 1 second:
      On the server:
        Subtract 2 from Main's stock.
    If that fails because of a timeout:
      Set status to "timed out".
    If that fails because of a network outage:
      Set status to "offline".
  Say status.

Reserve.
'''
        out_to = []
        w_to = compile_source(timeout_src).run(out=out_to.append, places=SimulatedPlaces(latency=3))
        self.assertEqual(out_to, ["timed out"])
        self.assertEqual(w_to.things["catalog"][0].fields["stock"], Fraction(5))

    def test_nested_three_place_crossings_preserve_idempotency_at_each_hop(self):
        nested = '''A catalog has a stock (number).
A catalog lives on the server.
A payment credential has a card (text).
A payment credential lives on the payment service.
A payment credential may never leave the payment service.
There is a catalog called Main whose stock is 5.
There is a payment credential called Visa whose card is "4111-SECRET".

To checkout a quantity (number):
  Let status (text) be "pending".
  Let left (number) be 0.
  On the customer device:
    Try up to 3 times:
      On the server:
        Let approved (text) be "no".
        Try up to 3 times:
          On the payment service:
            If Visa's card is "4111-SECRET":
              Set approved to "yes".
            Release approved as public because "payment approval decision".
        If that fails because of a network outage:
          Set approved to "offline".
        If approved is "yes":
          Subtract the quantity from Main's stock.
          Set left to Main's stock.
          Set status to "paid".
    If that fails because of a network outage:
      Set status to "offline".
  Say "{status}, {left} left".

Checkout 2.
'''
        out = []
        places = SimulatedPlaces(faults={
            ("customer device", "server"): ["lost reply"],
            ("server", "payment service"): ["lost reply"],
        })
        w = compile_source(nested).run(out=out.append, places=places)
        self.assertEqual(out, ["paid, 3 left"])
        self.assertEqual(w.things["catalog"][0].fields["stock"], Fraction(3))
        self.assertEqual(len(places.executions), 2)
        self.assertTrue(all(v == 1 for v in places.executions.values()))
        self.assertNotIn("4111-SECRET", str(places.messages))


if __name__ == "__main__":
    unittest.main()
