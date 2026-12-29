"""A served place with --state-file keeps what its history rules have learned across a real restart, and won't
start from a file it can't trust."""

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from englishscript import _held_state, _location_build
from englishscript._location_build import PlaceServerState
from englishscript.lexer import EnglishError

ROOT = Path(__file__).resolve().parents[1]
SHOP = '''An order has a total (number).
An order lives on the server.
An order can be shipped.
An order can be cancelled.
{rules}There is an order called First whose total is {start}.

To change an amount (number):
  Let the status (text) be "pending".
  On the customer device:
    Try:
      On the server:
        {change}
        Set the status to "ok".
    If that fails because of a network outage:
      Set the status to "offline".
  Say the status.

To act:
  Let the status (text) be "pending".
  On the customer device:
    Try:
      On the server:
        {act}
        Set the status to "ok".
    If that fails because of a network outage:
      Set the status to "offline".
  Say the status.

Change 1.
Act.
'''
SET = "Set First's total to the amount."
NOTHING_MUCH = "Add 0 to First's total."


class Served(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name).resolve()
        self.state = self.folder / "state.json"
        self.env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1")
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.sent = 0

    def build(self, rules="", start=0, change=SET, act=NOTHING_MUCH):
        source = self.folder / "shop.english"
        source.write_text(SHOP.format(rules=rules, start=start, change=change, act=act), encoding="utf-8")
        built = subprocess.run([sys.executable, "-m", "englishscript", str(source), "--build-places",
                                str(self.folder / "built")], cwd=self.folder, env=self.env, capture_output=True,
                               text=True, timeout=120)
        self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
        manifest = json.loads((self.folder / "built" / "manifest.json").read_text(encoding="utf-8"))
        self.crossings = {("change" if len(spec["inputs"]) == 2 else "act"): (name, spec)
                          for name, spec in manifest["crossings"].items()}

    def serve(self):
        command = [sys.executable, "-m", "englishscript._location_build", "serve", str(self.folder / "built"),
                   "--place", "server", "--port", "0", "--state-file", str(self.state)]
        errors = tempfile.TemporaryFile("w+", encoding="utf-8")
        self.addCleanup(errors.close)
        process = subprocess.Popen(command, cwd=self.folder, env=self.env, stdout=subprocess.PIPE, stderr=errors,
                                   text=True)
        self.addCleanup(self.stop, process)
        line = process.stdout.readline()
        return process, (line.split()[1] if line.startswith("READY ") else None), errors

    def stop(self, process):
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=30)
        process.stdout.close()

    def refused_to_start(self):
        before = self.state.read_bytes()
        process, url, errors = self.serve()
        self.assertIsNone(url)
        self.assertEqual(process.wait(timeout=60), 1)
        errors.seek(0)
        said = errors.read()
        self.assertEqual(self.state.read_bytes(), before)
        self.assertNotIn("Traceback", said)
        self.assertIn("start with another --state-file", said)
        return said

    def call(self, url, which, amount=0):
        name, spec = self.crossings[which]
        self.sent += 1
        inputs = {each["name"]: "pending" if each["type"] == "text" else amount for each in spec["inputs"]}
        request = urllib.request.Request(f"{url}/cross/{name}", json.dumps(
            {"idempotency_key": str(self.sent), "inputs": inputs}).encode(), {"Content-Type": "application/json"})
        try:
            with self.opener.open(request, timeout=60) as answer:
                return "ok" if json.loads(answer.read())["ok"] else "refused"
        except urllib.error.HTTPError as error:
            with error:
                return json.loads(error.read())["error"]

    def run_once(self, *calls):
        process, url, errors = self.serve()
        errors.seek(0)
        self.assertIsNotNone(url, errors.read())
        answers = [self.call(url, *call) for call in calls]
        self.stop(process)
        errors.seek(0)
        return answers, errors.read()


class AcrossARestart(Served):
    def test_a_total_that_may_never_decrease_or_increase(self):
        for rule, start, first, then in (("decrease", 0, 50, 30), ("increase", 20, 5, 15)):
            with self.subTest(rule=rule):
                self.state.unlink(missing_ok=True)
                self.build(f"An order's total may never {rule}.\n", start)
                self.assertEqual(self.run_once(("change", first))[0], ["ok"])
                answers, warned = self.run_once(("change", then), ("change", first))
                self.assertIn(f"may never {rule}", answers[0])
                self.assertEqual((answers[1], warned), ("ok", ""))

    def test_a_stored_adjective_is_kept(self):
        self.build("An order may never become cancelled before it is shipped.\n", act="Now First is shipped.",
                   change=SET + "\n        Now First is cancelled.")
        self.assertEqual(self.run_once(("act",))[0], ["ok"])
        self.assertEqual(self.run_once(("change", 7))[0], ["ok"])

    def test_a_once_rule_stays_switched_on(self):
        self.build("Once an order is shipped, it may never become cancelled.\n",
                   act="Now First is shipped.\n        Now First is not shipped.",
                   change=SET + "\n        Now First is cancelled.")
        self.assertEqual(self.run_once(("act",))[0], ["ok"])
        self.assertIn("may never become cancelled", self.run_once(("change", 7))[0][0])

    def test_the_file_is_readable_only_by_its_owner(self):
        self.build()
        self.run_once(("change", 3))
        self.assertEqual(stat.S_IMODE(self.state.stat().st_mode), 0o600)
        self.assertEqual(sorted(path.name for path in self.folder.glob("state.json*")), ["state.json"])


class WhatTheFileCannotKeep(Served):
    def refused(self, said, **program):
        self.build(**program)
        process, url, errors = self.serve()
        self.assertIsNone(url)
        self.assertEqual(process.wait(timeout=60), 1)
        errors.seek(0)
        message = errors.read()
        self.assertIn("--state-file can't be used with this program", message)
        self.assertIn(said, message)
        self.assertNotIn("Traceback", message)
        self.assertFalse(self.state.exists())

    def test_things_made_while_serving(self):
        self.refused("make or remove an order", act='There is a new order called "another" whose total is 1.')

    def test_things_removed_while_serving(self):
        self.refused("make or remove an order", act="Remove First.")


class SentencesAboutAKind(Served):
    def test_they_are_built_into_the_place_where_its_things_live(self):
        for sentence in ("Once an order is shipped, it may never become cancelled.",
                         "No two orders may have the same total.",
                         "Whenever an order becomes shipped:\n  Add 1 to the order's total."):
            with self.subTest(sentence):
                self.build(sentence + "\n")
                server = (self.folder / "built" / "server" / "program.english").read_text(encoding="utf-8")
                self.assertIn(sentence.split("\n")[0], server)

    def test_a_reaction_runs_in_the_served_place(self):
        self.build("Whenever an order becomes shipped:\n  Add 1 to the order's total.\n", act="Now First is shipped.")
        self.assertEqual(self.run_once(("act",))[0], ["ok"])
        saved = json.loads(self.state.read_text(encoding="utf-8"))
        self.assertEqual(saved["things"]["order"][0]["fields"]["total"], 1)


class FilesItCannotTrust(Served):
    def saved(self, rules, value=50):
        self.build(rules)
        self.assertEqual(self.run_once(("change", value))[0], ["ok"])

    def rewrite(self, change):
        data = json.loads(self.state.read_text(encoding="utf-8"))
        change(data)
        self.state.write_text(json.dumps(data), encoding="utf-8")

    def test_a_damaged_file(self):
        self.saved("")
        whole = self.state.read_bytes()
        for damaged in (whole[:len(whole) // 2], b"", b"[1]", b'{"things": {"order": [3]}}'):
            with self.subTest(damaged=damaged[:20]):
                self.state.write_bytes(damaged)
                self.assertIn("damaged or only partly written", self.refused_to_start())

    def test_values_that_break_a_rule(self):
        self.saved("An order's total is never more than 100.\n")
        self.rewrite(lambda data: data["things"]["order"][0]["fields"].update(total=500))
        said = self.refused_to_start()
        for part in ("Thing: First", "never more than 100", "total: 500", "change the rule"):
            self.assertIn(part, said)

    def test_a_file_without_a_record_of_the_rules_starts_from_its_values(self):
        self.saved("An order's total may never decrease.\n")

        def forget(data):
            del data["rules"]
            del data["things"]["order"][0]["remembered"], data["things"]["order"][0]["marks"]
        self.rewrite(forget)
        answers, warned = self.run_once(("change", 30), ("change", 60))
        self.assertIn("may never decrease", answers[0])
        self.assertEqual(answers[1], "ok")
        self.assertIn("has no record for the rule", warned)


SHIPPED_FIRST = "An order may never become cancelled before it is shipped.\n"
CANCEL = SET + "\n        Now First is cancelled."


class RefusedRequests(Served):
    def total(self, url):
        with self.opener.open(url + "/state", timeout=60) as answer:
            return json.loads(answer.read())["things"]["order"][0]["fields"]["total"]

    def test_a_refused_request_changes_nothing(self):
        cases = (("a rule", SHIPPED_FIRST, CANCEL, "cancelled before it is shipped"),
                 ("after a wait", SHIPPED_FIRST, SET + "\n        Wait for 1 second.\n        Now First is cancelled.",
                  "cancelled before it is shipped"),
                 ("a history rule learns nothing", SHIPPED_FIRST + "An order's total may never decrease.\n", CANCEL,
                  "cancelled before it is shipped"),
                 ("End the program", "", SET + "\n        End the program.", "nothing was changed"),
                 ("Stop", "", SET + "\n        Stop.", "nothing was changed"))
        for name, rules, change, said in cases:
            with self.subTest(name):
                self.state.unlink(missing_ok=True)
                self.build(rules, 0, change, "Set First's total to 5.")
                process, url, errors = self.serve()
                self.assertIn(said, self.call(url, "change", 50))
                self.assertEqual(self.total(url), 0)
                self.assertFalse(self.state.exists())
                self.assertEqual(self.call(url, "act"), "ok")
                self.assertEqual(self.total(url), 5)
                self.stop(process)

    def place(self, rules="", change=SET):
        self.build(rules, 0, change)
        return PlaceServerState(self.folder / "built", "server", state_path=self.state)

    def ask(self, place, key, amount):
        name, spec = self.crossings["change"]
        inputs = {each["name"]: "pending" if each["type"] == "text" else amount for each in spec["inputs"]}
        return place.handle_crossing(name, key, inputs)

    def test_the_whole_world_is_as_it_was(self):
        place = self.place(SHIPPED_FIRST + "An order's total may never decrease.\n", CANCEL)
        before = _held_state.taken(place.world)
        with self.assertRaisesRegex(EnglishError, "cancelled before it is shipped"):
            self.ask(place, "one", 7)
        self.assertEqual(_held_state.differences(before, place.world), [])
        self.assertEqual((place.idempotency_store, place.execution_counts), ({}, {}))

    def test_a_request_that_cannot_be_saved_is_not_kept(self):
        place = self.place()
        before = _held_state.taken(place.world)
        with mock.patch.object(place, "_save_state", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                self.ask(place, "one", 7)
        self.assertEqual(_held_state.differences(before, place.world), [])
        self.assertFalse(self.ask(place, "one", 7)[1])
        self.assertEqual(place.public_state()["things"]["order"][0]["fields"]["total"], 7)

    def test_only_one_request_is_carried_out_at_a_time(self):
        place = self.place()
        place.turn.acquire()
        self.addCleanup(place.turn.release)
        with mock.patch.object(_location_build, "SECONDS_TO_WAIT_FOR_A_TURN", 0.1):
            with self.assertRaisesRegex(RuntimeError, "still carrying out another request"):
                self.ask(place, "one", 7)


if __name__ == "__main__":
    unittest.main()
