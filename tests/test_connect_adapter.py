import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class ConnectAdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "englishscript", *args],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )

    def write(self, name: str, content: str) -> Path:
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")
        return path

    def test_record_adapter_written_proved_and_runnable(self):
        src = self.write(
            "warehouse.english",
            """A metre is a unit of length.
A parcel is a record with a weight (length) and a label (text).
To dispatch a parcel (parcel):
  This verb changes nothing.
  This verb works only when the parcel's weight is at most 30 metres.
  By the end, the parcel's weight is at most 30 metres.
""",
        )
        dst = self.write(
            "delivery.english",
            """A metre is a unit of length.
A centimetre is 0.01 metres.
A shipment is a record with a length (length) and a label (text).
To receive a shipment (shipment):
  This verb changes nothing.
  This verb works only when the shipment's length is at most 5000 centimetres.
  By the end, the shipment's length is at most 5000 centimetres.
""",
        )
        bridge = self.folder / "bridge.english"
        res = self.run_cli("--connect", str(src), str(dst), "--adapter", str(bridge), "--json")
        self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
        report = json.loads(res.stdout)
        self.assertEqual(report["status"], "compatible")
        self.assertTrue(report["code_generated"])
        self.assertFalse(report["read_only"])
        self.assertTrue(bridge.is_file())

        check = self.run_cli(str(bridge), "--check")
        self.assertEqual(check.returncode, 0, check.stderr)
        prove = self.run_cli(str(bridge), "--prove")
        self.assertEqual(prove.returncode, 0, prove.stderr)
        self.assertIn("0 did not hold, 0 couldn't tell", prove.stdout)

        caller = self.write(
            "runner.english",
            """A metre is a unit of length.
Use the warehouse chapter as Source.
Use the bridge chapter.
Let box (Source's parcel) be a Source's parcel whose weight is 12 metres and whose label is "Fragile".
Bridge dispatch receive box.
Say "bridged".
""",
        )
        run = self.run_cli(str(caller))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.strip(), "bridged")

    def test_proof_failure_writes_nothing_and_names_reason(self):
        src = self.write(
            "warehouse.english",
            """A metre is a unit of length.
A parcel is a record with a weight (length) and a label (text).
To dispatch a parcel (parcel):
  This verb changes nothing.
  This verb works only when the parcel's weight is at most 30 metres.
  By the end, the parcel's weight is at most 30 metres.
""",
        )
        dst = self.write(
            "delivery.english",
            """A metre is a unit of length.
A centimetre is 0.01 metres.
A shipment is a record with a length (length) and a label (text).
To receive a shipment (shipment):
  This verb changes nothing.
  This verb works only when the shipment's length is at most 2000 centimetres.
  By the end, the shipment's length is at most 2000 centimetres.
""",
        )
        bridge = self.folder / "bridge.english"
        res = self.run_cli("--connect", str(src), str(dst), "--adapter", str(bridge), "--json")
        self.assertEqual(res.returncode, 1)
        report = json.loads(res.stdout)
        self.assertEqual(report["status"], "refused")
        self.assertFalse(report["code_generated"])
        self.assertFalse(bridge.exists())
        self.assertIn("Adapter proof failed", report["candidates"][0]["reason"])
        self.assertIn("2000 centimetres", report["candidates"][0]["reason"])

    def test_determinism_same_inputs_produce_identical_bytes_and_no_overwrite(self):
        src = self.write(
            "alpha.english",
            """To dispatch a weight (number):
  This verb changes nothing.
  This verb works only when the weight is at most 30.
  By the end, the weight is at most 30.
""",
        )
        dst = self.write(
            "beta.english",
            """To receive a weight (number):
  This verb changes nothing.
  This verb works only when the weight is at most 50.
  By the end, the weight is at most 50.
""",
        )
        one = self.folder / "bridge_one.english"
        two = self.folder / "bridge_two.english"
        r1 = self.run_cli("--connect", str(src), str(dst), "--adapter", str(one))
        r2 = self.run_cli("--connect", str(src), str(dst), "--adapter", str(two))
        self.assertEqual(r1.returncode, 0, r1.stderr + r1.stdout)
        self.assertEqual(r2.returncode, 0, r2.stderr + r2.stdout)
        self.assertEqual(one.read_bytes(), two.read_bytes())

        original = one.read_bytes()
        r3 = self.run_cli("--connect", str(src), str(dst), "--adapter", str(one), "--json")
        self.assertEqual(r3.returncode, 1)
        self.assertIn("Refused to overwrite", json.loads(r3.stdout)["reason"])
        self.assertEqual(one.read_bytes(), original)

    def test_ambiguous_money_properties_refused_and_resolved_with_choices_file(self):
        src = self.write(
            "invoice.english",
            """An invoice is a record with a subtotal (money), a tax (money) and a label (text).
To issue an invoice (invoice):
  This verb changes nothing.
  This verb works only when the invoice's subtotal is at most $500 and the invoice's tax is at most $100.
  By the end, the invoice's subtotal is at most $500 and the invoice's tax is at most $100.
""",
        )
        dst = self.write(
            "ledger.english",
            """A posting is a record with an amount (money) and a label (text).
To record a posting (posting):
  This verb changes nothing.
  This verb works only when the posting's amount is at most $1,000.
  By the end, the posting's amount is at most $1,000.
""",
        )
        bridge = self.folder / "bridge.english"
        refused = self.run_cli("--connect", str(src), str(dst), "--adapter", str(bridge), "--json")
        self.assertEqual(refused.returncode, 1)
        self.assertFalse(bridge.exists())
        report = json.loads(refused.stdout)
        cand = report["candidates"][0]
        self.assertIn("Match subtotal to amount.", cand["choices_needed"])
        self.assertIn("Match tax to amount.", cand["choices_needed"])

        partial = self.run_cli(
            "--connect", str(src), str(dst), "--adapter", str(bridge),
            "--choice", "Match subtotal to amount.", "--json",
        )
        self.assertEqual(partial.returncode, 1)
        self.assertFalse(bridge.exists())
        self.assertIn("Omit tax.", json.loads(partial.stdout)["candidates"][0]["choices_needed"])

        choices_file = self.write("choices.txt", "Match subtotal to amount.\nOmit tax.\n")
        ok1 = self.run_cli(
            "--connect", str(src), str(dst), "--adapter", str(bridge),
            "--choices", str(choices_file),
        )
        self.assertEqual(ok1.returncode, 0, ok1.stderr + ok1.stdout)
        self.assertTrue(bridge.is_file())
        prove = self.run_cli(str(bridge), "--prove")
        self.assertEqual(prove.returncode, 0, prove.stderr)

        bridge2 = self.folder / "bridge_repeat.english"
        ok2 = self.run_cli(
            "--connect", str(src), str(dst), "--adapter", str(bridge2),
            "--choices", str(choices_file),
        )
        self.assertEqual(ok2.returncode, 0, ok2.stderr + ok2.stdout)
        self.assertEqual(bridge.read_bytes(), bridge2.read_bytes())

    def test_multiple_operation_pairs_require_explicit_connect_choice(self):
        src = self.write(
            "left.english",
            """To dispatch a weight (number):
  This verb changes nothing.
  This verb works only when the weight is at most 20.
  By the end, the weight is at most 20.

To send a weight (number):
  This verb changes nothing.
  This verb works only when the weight is at most 10.
  By the end, the weight is at most 10.
""",
        )
        dst = self.write(
            "right.english",
            """To receive a weight (number):
  This verb changes nothing.
  This verb works only when the weight is at most 50.
  By the end, the weight is at most 50.
""",
        )
        bridge = self.folder / "bridge.english"
        amb = self.run_cli("--connect", str(src), str(dst), "--adapter", str(bridge), "--json")
        self.assertEqual(amb.returncode, 1)
        self.assertFalse(bridge.exists())
        report = json.loads(amb.stdout)
        self.assertIn("Connect dispatch to receive.", report["choices_needed"])
        self.assertIn("Connect send to receive.", report["choices_needed"])

        chosen = self.run_cli(
            "--connect", str(src), str(dst), "--adapter", str(bridge),
            "--choice", "Connect dispatch to receive.",
        )
        self.assertEqual(chosen.returncode, 0, chosen.stderr + chosen.stdout)
        self.assertEqual(self.run_cli(str(bridge), "--prove").returncode, 0)

    def test_swapped_units_undeclared_scales_and_contradictory_units_refused(self):
        src = self.write(
            "warehouse.english",
            """A kilogram is a unit of mass.
To dispatch a weight (mass):
  This verb changes nothing.
  This verb works only when the weight is at most 30 kilograms.
  By the end, the weight is at most 30 kilograms.
""",
        )
        dst = self.write(
            "delivery.english",
            """A gram is a unit of mass.
To receive a weight (mass):
  This verb changes nothing.
  This verb works only when the weight is at most 50000 grams.
  By the end, the weight is at most 50000 grams.
""",
        )
        bridge = self.folder / "bridge.english"
        no_choice = self.run_cli("--connect", str(src), str(dst), "--adapter", str(bridge), "--json")
        self.assertEqual(no_choice.returncode, 1)
        self.assertFalse(bridge.exists())
        self.assertIn("Convert kilogram to gram by", json.loads(no_choice.stdout)["candidates"][0]["reason"])

        swapped = self.run_cli(
            "--connect", str(src), str(dst), "--adapter", str(bridge),
            "--choice", "Convert gram to kilogram by 1000.", "--json",
        )
        self.assertEqual(swapped.returncode, 1)
        self.assertFalse(bridge.exists())
        self.assertIn("swapped units", json.loads(swapped.stdout)["candidates"][0]["reason"])

        ok = self.run_cli(
            "--connect", str(src), str(dst), "--adapter", str(bridge),
            "--choice", "Convert kilogram to gram by 1000.",
        )
        self.assertEqual(ok.returncode, 0, ok.stderr + ok.stdout)
        self.assertEqual(self.run_cli(str(bridge), "--prove").returncode, 0)

        narrow_dst = self.write(
            "narrow.english",
            """A gram is a unit of mass.
To receive a weight (mass):
  This verb changes nothing.
  This verb works only when the weight is at most 20000 grams.
  By the end, the weight is at most 20000 grams.
""",
        )
        bridge_bad = self.folder / "bridge_bad.english"
        too_narrow = self.run_cli(
            "--connect", str(src), str(narrow_dst), "--adapter", str(bridge_bad),
            "--choice", "Convert kilogram to gram by 1000.", "--json",
        )
        self.assertEqual(too_narrow.returncode, 1)
        self.assertFalse(bridge_bad.exists())
        self.assertIn("Adapter proof failed", json.loads(too_narrow.stdout)["candidates"][0]["reason"])

        swap_a = self.write(
            "swap_a.english",
            """A kilogram is a unit of mass.
A metre is a unit of length.
A load is a record with a weight (mass) and a distance (length).
To ship a load (load):
  This verb changes nothing.
  This verb works only when the load's weight is at most 10 kilograms.
  By the end, the load's weight is at most 10 kilograms.
""",
        )
        swap_b = self.write(
            "swap_b.english",
            """A kilogram is a unit of mass.
A metre is a unit of length.
A haul is a record with a weight (length) and a distance (mass).
To haul a haul (haul):
  This verb changes nothing.
  This verb works only when the haul's distance is at most 20 kilograms.
  By the end, the haul's distance is at most 20 kilograms.
""",
        )
        swap_res = self.run_cli(
            "--connect", str(swap_a), str(swap_b), "--adapter", str(self.folder / "swap_bridge.english"), "--json"
        )
        self.assertEqual(swap_res.returncode, 1)
        self.assertFalse((self.folder / "swap_bridge.english").exists())
        self.assertIn("incompatible types or units", json.loads(swap_res.stdout)["candidates"][0]["reason"])

        contra_a = self.write(
            "contra_a.english",
            """A kilogram is a unit of mass.
A pound is 0.45 kilograms.
To dispatch a weight (mass):
  This verb changes nothing.
  This verb works only when the weight is at most 10 pounds.
  By the end, the weight is at most 10 pounds.
""",
        )
        contra_b = self.write(
            "contra_b.english",
            """A kilogram is a unit of mass.
A pound is 0.5 kilograms.
To receive a weight (mass):
  This verb changes nothing.
  This verb works only when the weight is at most 20 pounds.
  By the end, the weight is at most 20 pounds.
""",
        )
        contra_res = self.run_cli("--connect", str(contra_a), str(contra_b), "--json")
        self.assertEqual(contra_res.returncode, 1)
        self.assertIn("disagree on the scale", json.loads(contra_res.stdout)["candidates"][0]["reason"])

    def test_lossy_conversions_and_refinement_narrowing_refused(self):
        frac_src = self.write(
            "frac.english",
            """To send a count (number):
  This verb changes nothing.
  This verb works only when the count is between 1 and 10.
  By the end, the count is between 1 and 10.
""",
        )
        whole_dst = self.write(
            "whole.english",
            """A whole count is a whole number that is at least 1.
To take a count (whole count):
  This verb changes nothing.
  This verb works only when the count is at most 20.
  By the end, the count is at most 20.
""",
        )
        r_whole = self.run_cli(
            "--connect", str(frac_src), str(whole_dst), "--adapter", str(self.folder / "b_whole.english"), "--json"
        )
        self.assertEqual(r_whole.returncode, 1)
        self.assertFalse((self.folder / "b_whole.english").exists())
        self.assertIn("lossy", json.loads(r_whole.stdout)["candidates"][0]["reason"])

        usd_src = self.write(
            "usd.english",
            """To charge a price (money):
  This verb changes nothing.
  This verb works only when the price is at most $100.
  By the end, the price is at most $100.
""",
        )
        jpy_dst = self.write(
            "jpy.english",
            """To settle a price (JPY):
  This verb changes nothing.
  This verb works only when the price is at most ¥20,000.
  By the end, the price is at most ¥20,000.
""",
        )
        r_jpy = self.run_cli(
            "--connect", str(usd_src), str(jpy_dst), "--adapter", str(self.folder / "b_jpy.english"),
            "--choice", "Convert USD to JPY at 150.", "--json",
        )
        self.assertEqual(r_jpy.returncode, 1)
        self.assertFalse((self.folder / "b_jpy.english").exists())
        self.assertIn("lossy", json.loads(r_jpy.stdout)["candidates"][0]["reason"])

        eur_dst = self.write(
            "eur.english",
            """To settle a price (EUR):
  This verb changes nothing.
  This verb works only when the price is at most €200.
  By the end, the price is at most €200.
""",
        )
        r_eur_lossy = self.run_cli(
            "--connect", str(usd_src), str(eur_dst), "--adapter", str(self.folder / "b_eur_bad.english"),
            "--choice", "Convert USD to EUR at 1/3.", "--json",
        )
        self.assertEqual(r_eur_lossy.returncode, 1)
        self.assertIn("lossy", json.loads(r_eur_lossy.stdout)["candidates"][0]["reason"])

        r_round = self.run_cli(
            "--connect", str(usd_src), str(eur_dst), "--adapter", str(self.folder / "b_round.english"),
            "--choice", "Convert USD to EUR at round 1.1.",
        )
        self.assertEqual(r_round.returncode, 1)
        self.assertIn("lossy", r_round.stderr.lower())

        b_eur = self.folder / "b_eur.english"
        r_eur_ok = self.run_cli(
            "--connect", str(usd_src), str(eur_dst), "--adapter", str(b_eur),
            "--choice", "Convert USD to EUR at 2.",
        )
        self.assertEqual(r_eur_ok.returncode, 0, r_eur_ok.stderr + r_eur_ok.stdout)
        self.assertEqual(self.run_cli(str(b_eur), "--prove").returncode, 0)

        ref_src = self.write(
            "ref_src.english",
            """A small weight is a number that is at most 30.
To dispatch a weight (small weight):
  This verb changes nothing.
  This verb works only when the weight is at least 1.
  By the end, the weight is at least 1.
""",
        )
        ref_narrow = self.write(
            "ref_narrow.english",
            """A tiny weight is a number that is at most 20.
To receive a weight (tiny weight):
  This verb changes nothing.
  This verb works only when the weight is at least 1.
  By the end, the weight is at least 1.
""",
        )
        r_ref_bad = self.run_cli(
            "--connect", str(ref_src), str(ref_narrow), "--adapter", str(self.folder / "b_ref_bad.english"), "--json"
        )
        self.assertEqual(r_ref_bad.returncode, 1)
        self.assertFalse((self.folder / "b_ref_bad.english").exists())
        self.assertIn("Adapter proof failed", json.loads(r_ref_bad.stdout)["candidates"][0]["reason"])

        ref_wide = self.write(
            "ref_wide.english",
            """A limit weight is a number that is at most 50.
To receive a weight (limit weight):
  This verb changes nothing.
  This verb works only when the weight is at least 1.
  By the end, the weight is at least 1.
""",
        )
        b_ref_ok = self.folder / "b_ref_ok.english"
        r_ref_ok = self.run_cli("--connect", str(ref_src), str(ref_wide), "--adapter", str(b_ref_ok))
        self.assertEqual(r_ref_ok.returncode, 0, r_ref_ok.stderr + r_ref_ok.stdout)
        self.assertEqual(self.run_cli(str(b_ref_ok), "--prove").returncode, 0)

    def test_optional_values_handled_safely_and_proved(self):
        src = self.write(
            "opt_src.english",
            """A parcel is a record with a weight (number, if any) and a note (text, if any).
To dispatch a parcel (parcel):
  This verb changes nothing.
  This verb works only when the parcel's weight is nothing or the parcel's weight is at most 30.
  By the end, the parcel's weight is nothing or the parcel's weight is at most 30.
""",
        )
        dst = self.write(
            "req_dst.english",
            """A shipment is a record with a weight (number), a note (text) and a tag (text, if any).
To receive a shipment (shipment):
  This verb changes nothing.
  This verb works only when the shipment's weight is at most 50.
  By the end, the shipment's weight is at most 50.
""",
        )
        b_opt = self.folder / "b_opt.english"
        refused = self.run_cli("--connect", str(src), str(dst), "--adapter", str(b_opt), "--json")
        self.assertEqual(refused.returncode, 1)
        self.assertFalse(b_opt.exists())
        self.assertIn("When weight is nothing", json.loads(refused.stdout)["candidates"][0]["reason"])

        bad_default = self.run_cli(
            "--connect", str(src), str(dst), "--adapter", str(b_opt),
            "--choice", "When weight is nothing, use 100 for weight.",
            "--choice", 'When note is nothing, use "none" for note.',
            "--choice", "For missing tag, use nothing.",
            "--json",
        )
        self.assertEqual(bad_default.returncode, 1)
        self.assertFalse(b_opt.exists())
        self.assertIn("Adapter proof failed", json.loads(bad_default.stdout)["candidates"][0]["reason"])

        ok = self.run_cli(
            "--connect", str(src), str(dst), "--adapter", str(b_opt),
            "--choice", "When weight is nothing, use 10 for weight.",
            "--choice", 'When note is nothing, use "none" for note.',
            "--choice", "For missing tag, use nothing.",
        )
        self.assertEqual(ok.returncode, 0, ok.stderr + ok.stdout)
        self.assertEqual(self.run_cli(str(b_opt), "--prove").returncode, 0)

        req_src = self.write(
            "req_src.english",
            """A parcel is a record with a weight (number) and a note (text).
To dispatch a parcel (parcel):
  This verb changes nothing.
  This verb works only when the parcel's weight is at most 30.
  By the end, the parcel's weight is at most 30.
""",
        )
        opt_dst = self.write(
            "opt_dst.english",
            """A shipment is a record with a weight (number) and a note (text, if any).
To receive a shipment (shipment):
  This verb changes nothing.
  This verb works only when the shipment's weight is at most 50.
  By the end, the shipment's weight is at most 50.
""",
        )
        b_lift = self.folder / "b_lift.english"
        lift = self.run_cli("--connect", str(req_src), str(opt_dst), "--adapter", str(b_lift))
        self.assertEqual(lift.returncode, 0, lift.stderr + lift.stdout)
        self.assertEqual(self.run_cli(str(b_lift), "--prove").returncode, 0)

    def test_private_properties_refused_and_never_leak_into_reports_or_errors(self):
        secret = "SUPER-SECRET-TOKEN-9876"
        src = self.write(
            "priv_src.english",
            f'''A parcel is a record with a weight (number) and a private token (text).
To dispatch a parcel (parcel):
  This verb changes nothing.
  This verb works only when the parcel's weight is at most 30 and the parcel's token is "{secret}".
  By the end, the parcel's weight is at most 30.
''',
        )
        dst = self.write(
            "pub_dst.english",
            """A shipment is a record with a weight (number) and a token (text).
To receive a shipment (shipment):
  This verb changes nothing.
  This verb works only when the shipment's weight is at most 50.
  By the end, the shipment's weight is at most 50.
""",
        )
        bridge = self.folder / "b_priv.english"
        for extra in ((), ("--choice", "Match token to token."), ("--choice", "Omit token.")):
            res = self.run_cli("--connect", str(src), str(dst), "--adapter", str(bridge), "--json", *extra)
            self.assertEqual(res.returncode, 1)
            self.assertFalse(bridge.exists())
            self.assertNotIn(secret, res.stdout)
            self.assertNotIn(secret, res.stderr)
            report = json.loads(res.stdout)
            self.assertEqual(report["candidates"][0]["guarantees"], [])
            self.assertIsNone(report["candidates"][0]["counterexample"])
            self.assertTrue(report["candidates"][0]["privacy"]["source"])

        broken_secret = "HIDDEN-SECRET-4242"
        broken_priv = self.write(
            "broken_priv.english",
            f'''A vault has a private code (text) and a level (number).
There is a vault called Main whose code is "{broken_secret}" and whose level is 10.
To check a level (number):
  This verb changes nothing.
  This verb works only when the level is at most 40.
  By the end, the level is at most 10.
''',
        )
        res_broken = self.run_cli("--connect", str(broken_priv), str(dst), "--adapter", str(bridge))
        self.assertEqual(res_broken.returncode, 1)
        self.assertFalse(bridge.exists())
        self.assertNotIn(broken_secret, res_broken.stdout)
        self.assertNotIn(broken_secret, res_broken.stderr)

    def test_name_clashes_between_chapters_resolved_by_aliases(self):
        src = self.write(
            "warehouse.english",
            """A kilogram is a unit of mass.
A parcel is a record with a weight (mass), a label (text) and a note (text, if any).
To dispatch a parcel (parcel):
  This verb changes nothing.
  This verb works only when the parcel's weight is at most 30 kilograms.
  By the end, the parcel's weight is at most 30 kilograms.
""",
        )
        dst = self.write(
            "delivery.english",
            """A gram is a unit of mass.
A parcel is a record with a mass (mass), a label (text) and a note (text).
To dispatch a parcel (parcel):
  This verb changes nothing.
  This verb works only when the parcel's mass is at most 50000 grams.
  By the end, the parcel's mass is at most 50000 grams.
""",
        )
        bridge = self.folder / "bridge.english"
        res = self.run_cli(
            "--connect", str(src), str(dst), "--adapter", str(bridge),
            "--choice", "Convert kilogram to gram by 1000.",
            "--choice", 'When note is nothing, use "none" for note.',
        )
        self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
        self.assertEqual(self.run_cli(str(bridge), "--prove").returncode, 0)

        caller = self.write(
            "run_clash.english",
            """A kilogram is a unit of mass.
Use the warehouse chapter as W.
Use the bridge chapter.
Let item (W's parcel) be a W's parcel whose weight is 5 kilograms, label is "Books", and note is nothing.
Bridge dispatch item.
Say "clash-ok".
""",
        )
        run = self.run_cli(str(caller))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.strip(), "clash-ok")

    def test_contract_change_after_adapter_written_fails_pin_check(self):
        src_text = """A metre is a unit of length.
To dispatch a distance (length):
  This verb changes nothing.
  This verb works only when the distance is at most 30 metres.
  By the end, the distance is at most 30 metres.
"""
        dst_text = """A metre is a unit of length.
To receive a distance (length):
  This verb changes nothing.
  This verb works only when the distance is at most 50 metres.
  By the end, the distance is at most 50 metres.
"""
        src = self.write("sender.english", src_text)
        dst = self.write("receiver.english", dst_text)
        bridge = self.folder / "bridge.english"
        res = self.run_cli("--connect", str(src), str(dst), "--adapter", str(bridge))
        self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
        self.assertEqual(self.run_cli(str(bridge), "--check").returncode, 0)
        self.assertEqual(self.run_cli(str(bridge), "--prove").returncode, 0)

        src.write_text(src_text.replace("30 metres", "90 metres"), encoding="utf-8")
        stale_src = self.run_cli(str(bridge), "--prove")
        self.assertEqual(stale_src.returncode, 1)
        self.assertIn("pinned content hash", stale_src.stderr)

        src.write_text(src_text, encoding="utf-8")
        dst.write_text(dst_text.replace("50 metres", "20 metres"), encoding="utf-8")
        stale_dst = self.run_cli(str(bridge), "--check")
        self.assertEqual(stale_dst.returncode, 1)
        self.assertIn("pinned content hash", stale_dst.stderr)

    def test_swapped_flat_parameters_and_workout_to_verb(self):
        src = self.write(
            "sender.english",
            """To send a weight (number) with a fee (number):
  This verb changes nothing.
  This verb works only when the weight is at most 20 and the fee is at most 100.
  By the end, the weight is at most 20 and the fee is at most 100.
""",
        )
        dst = self.write(
            "receiver.english",
            """To receive a fee (number) with a weight (number):
  This verb changes nothing.
  This verb works only when the weight is at most 30 and the fee is at most 150.
  By the end, the weight is at most 30 and the fee is at most 150.
""",
        )
        bridge = self.folder / "b_swap_params.english"
        amb = self.run_cli("--connect", str(src), str(dst), "--adapter", str(bridge), "--json")
        self.assertEqual(amb.returncode, 1)
        self.assertFalse(bridge.exists())
        self.assertIn("Match weight to weight.", json.loads(amb.stdout)["candidates"][0]["choices_needed"])

        ok = self.run_cli(
            "--connect", str(src), str(dst), "--adapter", str(bridge),
            "--choice", "Match weight to weight.",
            "--choice", "Match fee to fee.",
        )
        self.assertEqual(ok.returncode, 0, ok.stderr + ok.stdout)
        self.assertEqual(self.run_cli(str(bridge), "--prove").returncode, 0)

        w_src = self.write(
            "quote.english",
            """To work out the shipping cost (money) for a weight (number):
  This value works only when the weight is between 1 and 30.
  By the end, the answer is at most $60.
  The answer is $2 * the weight.
""",
        )
        v_dst = self.write(
            "billing.english",
            """To bill an amount (money):
  This verb changes nothing.
  This verb works only when the amount is at most $100.
  By the end, the amount is at most $100.
""",
        )
        b_wv = self.folder / "b_wv.english"
        ok_wv = self.run_cli("--connect", str(w_src), str(v_dst), "--adapter", str(b_wv))
        self.assertEqual(ok_wv.returncode, 0, ok_wv.stderr + ok_wv.stdout)
        self.assertEqual(self.run_cli(str(b_wv), "--prove").returncode, 0)


if __name__ == "__main__":
    unittest.main()
