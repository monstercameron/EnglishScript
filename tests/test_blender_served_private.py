"""A served place hides the values of a private program from whoever it tells that a request failed."""

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript._location_build import _told, build_places, serve_place

VERB = '''To pay:
  Add 1 to Bob's desk.
  Fail because "Desk {Bob's desk} is shut.".

To go:
  On the customer device:
    Try:
      On the server:
        Pay.
    If that fails because of a network outage:
      Say "offline".

Go.
'''


def answered(clerk):
    built = build_places(clerk + VERB)
    with tempfile.TemporaryDirectory() as folder:
        for name, data in built.files.items():
            path = Path(folder, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        server, state = serve_place(folder, "server")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            crossing = next(iter(state.crossings))
            request = urllib.request.Request(
                f"http://127.0.0.1:{server.server_port}/cross/{crossing}",
                data=json.dumps({"idempotency_key": "one", "inputs": {}}).encode("utf-8"), method="POST")
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            try:
                opener.open(request, timeout=10)
            except urllib.error.HTTPError as error:
                return json.loads(error.read())["error"]
        finally:
            server.shutdown()
            server.server_close()


class ListedRequests(unittest.TestCase):
    def test_the_state_page_gives_nobody_the_key_to_anothers_reply(self):
        built = build_places('A clerk has a desk (number).\nA clerk lives on the server.\n'
                             'There is a clerk called Bob whose desk is 2.\n' + VERB)
        with tempfile.TemporaryDirectory() as folder:
            for name, data in built.files.items():
                path = Path(folder, name)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            server, state = serve_place(folder, "server")
            server.server_close()
            state.idempotency_store["a1b2:call:1:pay"] = {}
            self.assertNotIn("a1b2", json.dumps(state.public_state()))


class ServedErrorText(unittest.TestCase):
    def test_values_are_hidden_where_the_program_has_private_information(self):
        compiler = compile_source("A clerk has a private pin (number).\n").compiler
        said = _told(compiler, EnglishError("That would leave 4821 in it.", stage="run", recoverable=True))
        self.assertEqual(said, "That would leave (private) in it.")

    def test_a_reason_the_program_gives_is_said_since_it_may_not_hold_private_values(self):
        clerk = ('A clerk has a desk (number) and a private pin (number).\nA clerk lives on the server.\n'
                 'There is a clerk called Bob whose desk is 2 and whose pin is 4821.\n')
        self.assertEqual(answered(clerk), "Desk 3 is shut.")
        with self.assertRaisesRegex(EnglishError, "cannot send private data"):
            build_places(clerk + VERB.replace("{Bob's desk}", "{Bob's pin}"))

    def test_values_are_said_where_it_has_none(self):
        error = answered('A clerk has a desk (number).\nA clerk lives on the server.\n'
                         'There is a clerk called Bob whose desk is 2.\n')
        self.assertIn("Desk 3 is shut.", error)


if __name__ == "__main__":
    unittest.main()
