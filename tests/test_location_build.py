import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request


ROOT = Path(__file__).resolve().parents[1]

THREE_PLACE = '''A catalog has a title (text) and a stock (number).
A catalog lives on the server.
A payment credential has a card (text).
A payment credential lives on the payment service.
A payment credential may never leave the payment service.
There is a catalog called Main whose title is "Potion" and whose stock is 5.
There is a payment credential called Visa whose card is "4111-SECRET-9999".

To checkout a quantity (number):
  Let status (text) be "pending".
  Let left (number) be 0.
  On the customer device:
    Try up to 3 times:
      On the server:
        Let approved (text) be "no".
        Try up to 3 times:
          On the payment service:
            If Visa's card is "4111-SECRET-9999":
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

WEB_SHOP = '''Use the page library.
Title the page "Potion Shop".
A catalog has a title (text) and a stock (number).
A catalog lives on the server.
A payment credential has a card (text).
A payment credential lives on the payment service.
A payment credential may never leave the payment service.

There is a catalog called Main whose title is "Potion" and whose stock is 5.
There is a payment credential called Visa whose card is "4111-SECRET-9999".
There is a paragraph called StatusLine whose wording is "ready".
There is a button called BuyBtn whose label is "Buy 2".

To buy a quantity (number):
  Let status (text) be "pending".
  Let left (number) be 0.
  On the customer device:
    Try up to 3 times:
      On the server:
        Let approved (text) be "no".
        Try up to 3 times:
          On the payment service:
            If Visa's card is "4111-SECRET-9999":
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
    Set StatusLine's wording to "{status}, {left} left".

Whenever BuyBtn is pressed:
  Buy 2.
'''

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
    If that fails because of a network outage:
      Set status to "offline".
  Say status.

Buy "Potion" with 2.
'''


class LocationBuildAndHttpTests(unittest.TestCase):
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
            timeout=30,
        )

    def test_build_places_splits_programs_strips_never_leave_data_and_checks_each_place(self):
        src = self.folder / "shop.english"
        src.write_text(SHOP, encoding="utf-8")
        out_dir = self.folder / "built"

        built = self.run_cli(str(src), "--build-places", str(out_dir))
        self.assertEqual(built.returncode, 0, built.stderr + built.stdout)
        self.assertIn("3 places", built.stdout)

        manifest_path = out_dir / "manifest.json"
        self.assertTrue(manifest_path.is_file())
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["places"], ["customer device", "payment service", "server"])
        self.assertEqual(len(manifest["crossings"]), 1)

        crossing = next(iter(manifest["crossings"].values()))
        self.assertFalse(crossing["request_schema"]["additionalProperties"])
        self.assertFalse(crossing["reply_schema"]["additionalProperties"])

        forbidden = ("CARD-SECRET-9999", "payment credential", "Vault", "card token")
        for rel in ("customer_device/program.english", "server/program.english", "manifest.json"):
            text = (out_dir / rel).read_text(encoding="utf-8")
            for marker in forbidden:
                self.assertNotIn(marker, text, f"{marker} leaked into {rel}")

        payment_text = (out_dir / "payment_service/program.english").read_text(encoding="utf-8")
        self.assertIn("CARD-SECRET-9999", payment_text)

        for rel in manifest["place_files"].values():
            check = self.run_cli(str(out_dir / rel), "--check")
            self.assertEqual(check.returncode, 0, check.stderr)

    def test_two_real_processes_over_http_retry_lost_reply_without_double_effect(self):
        src = self.folder / "shop.english"
        src.write_text(SHOP, encoding="utf-8")
        out_dir = self.folder / "built"
        built = self.run_cli(str(src), "--build-places", str(out_dir))
        self.assertEqual(built.returncode, 0, built.stderr + built.stdout)

        manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
        crossing_id = next(iter(manifest["crossings"]))
        server_log = self.folder / "server_wire.jsonl"
        client_log = self.folder / "client_wire.jsonl"

        server_proc, server_url = self._start_server(
            out_dir,
            "server",
            "--drop-reply-once", crossing_id,
            "--log", str(server_log),
        )
        try:
            client_res = subprocess.run(
                [
                    sys.executable, "-m", "englishscript._location_build",
                    "run", str(out_dir),
                    "--place", "customer_device",
                    "--peer", f"server={server_url}",
                    "--log", str(client_log),
                ],
                cwd=ROOT,
                env=self._clean_env(),
                text=True,
                capture_output=True,
                check=False,
                timeout=20,
            )
            self.assertEqual(client_res.returncode, 0, client_res.stderr + client_res.stdout)
            self.assertEqual(client_res.stdout.strip(), "reserved")

            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(f"{server_url}/state", timeout=5) as resp:
                state = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(state["execution_counts"], {crossing_id: 1})
            self.assertEqual(state["things"]["catalog"][0]["fields"]["stock"], 3)

            bad_payload = json.dumps({
                "idempotency_key": "bad-schema-check",
                "inputs": {"quantity": 1, "status": "pending", "extra": "not-allowed"},
            }).encode("utf-8")
            bad_req = urllib.request.Request(
                f"{server_url}/cross/{crossing_id}",
                data=bad_payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as caught:
                opener.open(bad_req, timeout=5)
            self.assertEqual(caught.exception.code, 400)
        finally:
            self._stop_server(server_proc)

        client_entries = [json.loads(line) for line in client_log.read_text(encoding="utf-8").splitlines()]
        server_entries = [json.loads(line) for line in server_log.read_text(encoding="utf-8").splitlines()]

        self.assertEqual(len(client_entries), 2)
        self.assertEqual(client_entries[0]["fault"], "network outage")
        self.assertIsNone(client_entries[1]["fault"])
        self.assertTrue(client_entries[1]["cached"])
        self.assertEqual(client_entries[0]["idempotency_key"], client_entries[1]["idempotency_key"])

        self.assertEqual(len(server_entries), 2)
        self.assertTrue(server_entries[0]["dropped_reply"])
        self.assertFalse(server_entries[0]["cached"])
        self.assertEqual(server_entries[0]["executions"], 1)
        self.assertFalse(server_entries[1]["dropped_reply"])
        self.assertTrue(server_entries[1]["cached"])
        self.assertEqual(server_entries[1]["executions"], 1)

        all_wire_text = client_log.read_text(encoding="utf-8") + server_log.read_text(encoding="utf-8")
        for marker in ("CARD-SECRET-9999", "payment credential", "Vault", "card token"):
            self.assertNotIn(marker, all_wire_text)

    def test_client_process_handles_unreachable_peer_gracefully(self):
        src = self.folder / "shop.english"
        src.write_text(SHOP, encoding="utf-8")
        out_dir = self.folder / "built"
        self.assertEqual(self.run_cli(str(src), "--build-places", str(out_dir)).returncode, 0)

        client_res = subprocess.run(
            [
                sys.executable, "-m", "englishscript._location_build",
                "run", str(out_dir),
                "--place", "customer_device",
                "--peer", "server=http://127.0.0.1:1",
                "--timeout", "1",
            ],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
            timeout=15,
        )
        self.assertEqual(client_res.returncode, 0, client_res.stderr + client_res.stdout)
        self.assertEqual(client_res.stdout.strip(), "offline")

    def _clean_env(self):
        env = dict(os.environ)
        for key in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
            env.pop(key, None)
        return env

    def _stop_server(self, proc: subprocess.Popen):
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        for stream in (proc.stdout, proc.stderr):
            if stream is not None and not stream.closed:
                stream.close()

    def _start_server(self, out_dir: Path, place: str, *extra, timeout: float = 15.0):
        proc = subprocess.Popen(
            [
                sys.executable, "-m", "englishscript._location_build",
                "serve", str(out_dir),
                "--place", place,
                "--port", "0",
                *extra,
            ],
            cwd=ROOT,
            env=self._clean_env(),
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.addCleanup(self._stop_server, proc)
        deadline = time.monotonic() + timeout
        ready = ""
        while time.monotonic() < deadline:
            remaining = max(0.05, deadline - time.monotonic())
            readable, _, _ = select.select([proc.stdout], [], [], min(0.5, remaining))
            if readable:
                ready = proc.stdout.readline().strip()
                break
            if proc.poll() is not None:
                break
        if not ready.startswith("READY http://127.0.0.1:"):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
            err_text = proc.stderr.read() if proc.stderr is not None and not proc.stderr.closed else ""
            self.fail(f"{place} server failed to start within {timeout}s: ready={ready!r}, stderr={err_text!r}")
        return proc, ready.split(" ", 1)[1]

    def test_three_place_nested_crossings_over_http_with_lost_replies_at_both_hops(self):
        src = self.folder / "three.english"
        src.write_text(THREE_PLACE, encoding="utf-8")
        out_dir = self.folder / "built_three"
        built = self.run_cli(str(src), "--build-places", str(out_dir))
        self.assertEqual(built.returncode, 0, built.stderr + built.stdout)

        manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
        srv_cid = next(cid for cid, meta in manifest["crossings"].items() if meta["to"] == "server")
        pay_cid = next(cid for cid, meta in manifest["crossings"].items() if meta["to"] == "payment service")

        for rel in (
            "customer_device/program.english",
            "customer_device/web/app.js",
            "server/program.english",
            "manifest.json",
        ):
            text = (out_dir / rel).read_text(encoding="utf-8")
            self.assertNotIn("4111-SECRET-9999", text)
            self.assertNotIn("payment credential", text)

        pay_proc, pay_url = self._start_server(out_dir, "payment service", "--drop-reply-once", pay_cid)
        srv_proc, srv_url = self._start_server(
            out_dir, "server", "--peer", f"payment service={pay_url}", "--drop-reply-once", srv_cid
        )
        try:
            res = subprocess.run(
                [
                    sys.executable, "-m", "englishscript._location_build",
                    "run", str(out_dir),
                    "--place", "customer device",
                    "--peer", f"server={srv_url}",
                ],
                cwd=ROOT,
                env=self._clean_env(),
                text=True,
                capture_output=True,
                check=False,
                timeout=20,
            )
            self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
            self.assertEqual(res.stdout.strip(), "paid, 3 left")

            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(f"{srv_url}/state", timeout=5) as resp:
                srv_state = json.loads(resp.read().decode("utf-8"))
            with opener.open(f"{pay_url}/state", timeout=5) as resp:
                pay_state = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(srv_state["execution_counts"], {srv_cid: 1})
            self.assertEqual(srv_state["things"]["catalog"][0]["fields"]["stock"], 3)
            self.assertEqual(pay_state["execution_counts"], {pay_cid: 1})
            self.assertNotIn("4111-SECRET-9999", json.dumps(pay_state))
        finally:
            self._stop_server(srv_proc)
            self._stop_server(pay_proc)

    def test_customer_device_browser_build_uses_fetch_against_place_servers(self):
        src = self.folder / "web_shop.english"
        src.write_text(WEB_SHOP, encoding="utf-8")
        out_dir = self.folder / "built_web"
        built = self.run_cli(str(src), "--build-places", str(out_dir))
        self.assertEqual(built.returncode, 0, built.stderr + built.stdout)

        web_dir = out_dir / "customer_device" / "web"
        for fname in ("index.html", "style.css", "app.js"):
            fpath = web_dir / fname
            self.assertTrue(fpath.is_file(), f"missing {fpath}")
            content = fpath.read_text(encoding="utf-8")
            self.assertNotIn("4111-SECRET-9999", content)
            self.assertNotIn("payment credential", content)

        app_js = (web_dir / "app.js").read_text(encoding="utf-8")
        self.assertIn("crossPlace(", app_js)
        self.assertIn("fetch(", app_js)
        self.assertIn("Idempotency-Key", app_js)

        node_bin = shutil.which("node")
        if node_bin is None:
            return

        manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
        srv_cid = next(cid for cid, meta in manifest["crossings"].items() if meta["to"] == "server")
        pay_cid = next(cid for cid, meta in manifest["crossings"].items() if meta["to"] == "payment service")

        pay_proc, pay_url = self._start_server(out_dir, "payment service", "--drop-reply-once", pay_cid)
        srv_proc, srv_url = self._start_server(
            out_dir, "server", "--peer", f"payment service={pay_url}", "--drop-reply-once", srv_cid
        )
        try:
            node_code = (
                f'globalThis.__PLACE_PEERS__ = {{"server": {json.dumps(srv_url)}}};\n'
                f'const mod = await import({json.dumps((web_dir / "app.js").as_uri())});\n'
                f'const w = mod.boot(undefined);\n'
                f'await mod.proc_buy(w, new mod.Rat(2n, 1n));\n'
                f'const p = w.resolveTarget("statusline");\n'
                f'console.log(JSON.stringify({{wording: p.fields.wording}}));\n'
            )
            node_res = subprocess.run(
                [node_bin, "--input-type=module", "-e", node_code],
                env=self._clean_env(),
                text=True,
                capture_output=True,
                check=False,
                timeout=20,
            )
            self.assertEqual(node_res.returncode, 0, node_res.stderr + node_res.stdout)
            self.assertEqual(json.loads(node_res.stdout.strip()), {"wording": "paid, 3 left"})

            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(f"{srv_url}/state", timeout=5) as resp:
                srv_state = json.loads(resp.read().decode("utf-8"))
            with opener.open(f"{pay_url}/state", timeout=5) as resp:
                pay_state = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(srv_state["execution_counts"], {srv_cid: 1})
            self.assertEqual(pay_state["execution_counts"], {pay_cid: 1})
        finally:
            self._stop_server(srv_proc)
            self._stop_server(pay_proc)

    def test_server_idempotency_persists_on_disk_across_restart(self):
        src = self.folder / "three.english"
        src.write_text(THREE_PLACE, encoding="utf-8")
        out_dir = self.folder / "built_persist"
        built = self.run_cli(str(src), "--build-places", str(out_dir))
        self.assertEqual(built.returncode, 0, built.stderr + built.stdout)

        manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
        srv_cid = next(cid for cid, meta in manifest["crossings"].items() if meta["to"] == "server")
        state_file = self.folder / "server_state.json"

        pay_proc, pay_url = self._start_server(out_dir, "payment service")
        srv1, srv1_url = self._start_server(
            out_dir,
            "server",
            "--peer", f"payment service={pay_url}",
            "--drop-reply-once", srv_cid,
            "--state-file", str(state_file),
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        payload = json.dumps({
            "idempotency_key": "restart-idem-1",
            "inputs": {"left": 0, "quantity": 2, "status": "pending"},
        }).encode("utf-8")
        try:
            req = urllib.request.Request(
                f"{srv1_url}/cross/{srv_cid}",
                data=payload,
                headers={"Content-Type": "application/json", "Idempotency-Key": "restart-idem-1"},
                method="POST",
            )
            with self.assertRaises(Exception):
                opener.open(req, timeout=5)
            self.assertTrue(state_file.is_file())
        finally:
            self._stop_server(srv1)

        srv2, srv2_url = self._start_server(
            out_dir,
            "server",
            "--peer", f"payment service={pay_url}",
            "--state-file", str(state_file),
        )
        try:
            req_retry = urllib.request.Request(
                f"{srv2_url}/cross/{srv_cid}",
                data=payload,
                headers={"Content-Type": "application/json", "Idempotency-Key": "restart-idem-1"},
                method="POST",
            )
            with opener.open(req_retry, timeout=5) as resp:
                retry_data = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(retry_data["cached"])
            self.assertEqual(retry_data["outputs"], {"left": 3, "status": "paid"})

            with opener.open(f"{srv2_url}/state", timeout=5) as resp:
                restarted_state = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(restarted_state["execution_counts"], {srv_cid: 1})
            self.assertEqual(restarted_state["things"]["catalog"][0]["fields"]["stock"], 3)

            req_new = urllib.request.Request(
                f"{srv2_url}/cross/{srv_cid}",
                data=json.dumps({
                    "idempotency_key": "restart-idem-2",
                    "inputs": {"left": 0, "quantity": 1, "status": "pending"},
                }).encode("utf-8"),
                headers={"Content-Type": "application/json", "Idempotency-Key": "restart-idem-2"},
                method="POST",
            )
            with opener.open(req_new, timeout=5) as resp:
                new_data = json.loads(resp.read().decode("utf-8"))
            self.assertFalse(new_data["cached"])
            self.assertEqual(new_data["outputs"], {"left": 2, "status": "paid"})
        finally:
            self._stop_server(srv2)
            self._stop_server(pay_proc)


if __name__ == "__main__":
    unittest.main()
