"""examples/seed_library.english with the chapters of its book, and examples/seed_desk.english built into two places.

The weights were added up by hand.
"""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from englishscript import EnglishError, compile_source
from englishscript._location_build import HttpPlaces, PlaceServerState, build_places

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"

SATURDAY = """On the shelf: Runner Bean, Poppy, Leek.
Dry seed: 2,090 grams.
Wren hands Fern 40 grams of Runner Bean.
Wren hands Moss 5 grams of Poppy.
The calendar and the damp cloth disagree about Leek, so it waits for the Monday meeting.
Leek still holds 60 grams.
I can't undo the step called "Fern's beans", because Moss is not allowed to lend.
40 grams go back into Runner Bean.
Runner Bean holds 2 kilograms.
Poppy, 5 grams, fair: written in the loan book.
Lent today: 5 grams.""".splitlines()


def read(path):
    return compile_source(path.read_text(encoding="utf-8"), folder=path.parent, name=str(path))


class SeedLibrary(unittest.TestCase):
    def test_the_whole_saturday(self):
        said = []
        read(EXAMPLES / "seed_library.english").run(said.append)
        self.assertEqual(said, SATURDAY)

    def test_every_check_holds(self):
        found = read(EXAMPLES / "seed_library" / "checks.english").test_examples()
        self.assertEqual(len(found), 8)
        for title, outcomes in found.items():
            with self.subTest(title):
                self.assertTrue(outcomes)
                self.assertEqual([outcome.sentence for outcome in outcomes if not outcome.held], [])


class Tablet(HttpPlaces):
    def __init__(self, server=None):
        super().__init__({})
        self.server = server

    def cross(self, world, compiler, frame, idempotency_key, encoded_request, run_local_body=None):
        if self.server is None:
            raise EnglishError("No answer.", stage="run", recoverable=True, problem="network outage")
        reply, _, _ = self.server.handle_crossing(frame.crossing_id, idempotency_key,
                                                  json.loads(json.dumps(encoded_request)))
        return json.loads(json.dumps(reply))


class SeedDesk(unittest.TestCase):
    def test_two_tablets_write_in_one_book_that_outlasts_the_server(self):
        path = EXAMPLES / "seed_desk.english"
        with TemporaryDirectory() as folder:
            for name, data in build_places(path.read_text(encoding="utf-8"), folder=EXAMPLES).files.items():
                file = Path(folder, name)
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(data)
            state = Path(folder, "loans.json")

            def tablet(server):
                said = []
                read(Path(folder, "counter_tablet", "program.english")).run(said.append, places=Tablet(server))
                return said

            server = PlaceServerState(folder, "library server", state_path=state)
            self.assertEqual(tablet(server), ["40 grams of Runner Bean: written down, 40 grams lent so far.",
                                              "2.5 grams of Poppy: written down, 42.5 grams lent so far."])
            server = PlaceServerState(folder, "library server", state_path=state)
            self.assertEqual(tablet(server), ["40 grams of Runner Bean: written down, 82.5 grams lent so far.",
                                              "2.5 grams of Poppy: written down, 85 grams lent so far."])
            self.assertEqual(tablet(None), ["40 grams of Runner Bean: kept on a paper slip.",
                                            "2.5 grams of Poppy: kept on a paper slip."])
            self.assertEqual(len(server.world.named["loan book"].fields["loans"]), 4)


if __name__ == "__main__":
    unittest.main()
