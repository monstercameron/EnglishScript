"""What a program forgets stays forgotten when it is carried out in several places."""

import json
from pathlib import Path
import tempfile
import unittest

from englishscript import EnglishError, compile_source
from englishscript._location_build import HttpPlaces, PlaceServerState, build_places
from englishscript.web_targets import build_web_app

HEADERS = ("", "Use structured English.\n")
SALE = '''A bidder has a paddle (number), a forgettable title (text, if any), and a private forgettable note (text, if any).
A bidder lives on the house.
Anyone who reaches the house may act there.
There is a bidder called One whose paddle is 1, whose title is "Ada Lovelace", and whose note is "deaf".
There is a bidder called Two whose paddle is 2, whose title is nothing, and whose note is nothing.

To call the house for a task (text) with a wording (text):
  Let the outcome be "done".
  On the phone:
    Try:
      On the house:
        If the task is "enlist":
          Set One's title to the wording.
        If the task is "copy":
          Set Two's title to One's title.
        If the task is "forget":
          Forget One's title.
        If the task is "forget and fail":
          Forget One's title.
          Set One's paddle to 99.
          Let the share (number) be 1 divided by (One's paddle - 99).
          Set the outcome to "{the share}".
    If that fails because of a network outage:
      Set the outcome to "the house wasn't reached".
  Say the outcome.

'''


class ToTheHouse(HttpPlaces):
    def __init__(self, house, manifest):
        super().__init__({}, manifest=manifest)
        self.house = house

    def cross(self, world, compiler, frame, key, request, run_local_body=None):
        if self.house is None:
            return super().cross(world, compiler, frame, key, request)
        try:
            reply = self.house.handle_crossing(frame.crossing_id, key, json.loads(json.dumps(request)))[0]
        except Exception as error:
            raise EnglishError(str(error), stage="run", recoverable=True, problem="network outage") from error
        return frame.reply_adapter.decode(reply)


class PlaceRetention(unittest.TestCase):
    def setUp(self):
        kept = tempfile.TemporaryDirectory()
        self.addCleanup(kept.cleanup)
        self.root = Path(kept.name)

    def built(self, tasks, header=""):
        calls = "".join(f'Call the house for "{task}" with "Grace Hopper".\n' for task in tasks)
        folder = self.root / "-".join((*tasks, str(len(header)))).replace(" ", "_")
        for name, data in build_places(header + SALE + calls).files.items():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_bytes(data)
        return folder

    def house(self, folder):
        return PlaceServerState(folder, "house", state_path=self.root / "state.json", log_path=self.root / "log")

    def phone(self, folder, house):
        out = []
        part = folder / "phone"
        places = ToTheHouse(house, json.loads((part / "manifest.json").read_text()))
        compile_source((part / "program.english").read_text()).run(out=out.append, places=places)
        return out

    def carried_out(self, *tasks, header=""):
        folder = self.built(tasks, header)
        house = self.house(folder)
        return self.phone(folder, house), house

    def titles(self, house):
        return [thing.fields["title"] for thing in house.world.things["bidder"]]

    def test_a_copy_made_at_the_house_is_forgotten_with_it(self):
        for header in HEADERS:
            with self.subTest(header=header):
                said, house = self.carried_out("enlist", "copy", "forget", header=header)
                self.assertEqual(said, ["done", "done", "done"])
                self.assertEqual(self.titles(house), [None, None])
                (self.root / "state.json").unlink()

    def test_a_copy_is_still_known_after_the_house_starts_again(self):
        _, house = self.carried_out("enlist", "copy")
        self.assertEqual(self.titles(house), ["Grace Hopper"] * 2)
        _, house = self.carried_out("forget")
        self.assertEqual(self.titles(house), [None, None])
        self.assertNotIn("Grace", (self.root / "state.json").read_text())

    def test_a_forgotten_property_stays_so_after_the_house_starts_again(self):
        self.carried_out("forget")
        said, house = self.carried_out("look", "enlist")
        self.assertEqual(said, ["done", "the house wasn't reached"])
        self.assertEqual(self.titles(house), [None, None])

    def test_a_request_that_fails_still_forgets(self):
        said, house = self.carried_out("forget and fail")
        self.assertEqual(said, ["the house wasn't reached"])
        self.assertEqual(house.world.things["bidder"][0].fields["paddle"], 1)
        _, house = self.carried_out("look")
        self.assertEqual(self.titles(house), [None, None])
        self.assertNotIn("Ada", (self.root / "state.json").read_text())

    def test_no_log_and_no_page_shows_what_can_be_forgotten(self):
        _, house = self.carried_out("enlist")
        logged = [json.loads(line) for line in (self.root / "log").read_text().splitlines()]
        self.assertEqual([(entry["executions"], "request" in entry, "reply" in entry) for entry in logged],
                         [(1, False, False)])
        self.assertNotIn("Grace", json.dumps(house.public_state()))

    def test_a_house_that_is_not_reached_is_said(self):
        folder = self.built(["forget"])
        self.assertEqual(self.phone(folder, None), ["the house wasn't reached"])

    def test_the_part_keeps_the_promise_in_its_words(self):
        for header in HEADERS:
            files = build_places(header + SALE).files
            self.assertIn("a forgettable title (text, if any)", files["house/program.english"].decode())
            self.assertIn("a private forgettable note (text, if any)", files["house/program.english"].decode())

    def test_an_expiring_property_stops_the_build(self):
        for header in HEADERS:
            source = header + SALE.replace(
                "a forgettable title (text, if any), and a private forgettable note (text, if any).",
                "a private note (text, if any), and a forgettable title (text, if any), expiring after 5 minutes.")
            with self.subTest(header=header), self.assertRaises(EnglishError) as raised:
                build_places(source)
            self.assertIn("a bidder's title is expiring", raised.exception.message)

    def test_a_page_that_could_not_forget_is_not_built(self):
        source = 'A bidder has a forgettable title (text, if any).\nThere is a bidder called One whose title is "Ada".\n'
        with self.assertRaises(EnglishError) as raised:
            build_web_app(source + "Forget One's title.\n")
        self.assertIn("can't keep the promise to forget a bidder's title", raised.exception.message)


if __name__ == "__main__":
    unittest.main()
