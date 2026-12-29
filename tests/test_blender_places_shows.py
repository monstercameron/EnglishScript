"""examples/auction.english, clinic.english and tool_shed.english, as one program and built into a part for each place."""
import unittest
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

from englishscript import EnglishError, compile_source
from englishscript._location_build import PlaceServerState, build_places
from englishscript._locations import to_wire_value
from tests.test_blender_place_chapters import Parts, put

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"

EVENING = """Paddle 7, Harbour Clock: your bid is in the box.
Paddle 12, Harbour Clock: your bid is in the box.
Paddle 7, Tin Whale: your bid is in the box.
Paddle 12, Blue Teapot: your bid is in the box.
Paddle 12, Pewter Spoon: there is no such lot.
Harbour Clock: sold to paddle 12 for $155.
Tin Whale: sold to paddle 7 for $45.
Blue Teapot: goes back to its owner.
Taken this evening: $200.
Bess still has to wrap Harbour Clock, then wrap Tin Whale, then give Blue Teapot back.
Ines: your address is forgotten, on every label too.
Paddle 12, Blue Teapot: yours for the price on the ticket.
Paddle 7, Blue Teapot: somebody was quicker.""".splitlines()

WEEK = """The week: Ivo has 2 nights and Tove has 1.
Ivo is away: Tuesday belongs to Maren.
Ivo feels better: Tuesday belongs to Ivo.
Ivo is away: Tuesday belongs to Maren.
At noon: Tove is in charge now.
Ivo feels better: I can't undo the step called "Tuesday moves", because Maren is not allowed to give.""".splitlines()

SUNDAY = """Olu takes Ladder.
Pia takes Drill.
Drill is out already.
Olu brings Ladder back 30 days late and pays $30.
On the board (1): Ladder is back.
Pia brings Drill back 30 days late and pays $9.
On the board (2): Drill is back.""".splitlines()

SHOWS = {"auction": ("telephone", "auction house", EVENING), "clinic": ("ward tablet", "front desk", WEEK),
         "tool_shed": ("shed", "village hall", SUNDAY)}
BOOKS = {"auction_house": 15, "clinic": 12, "tool_shed": 5}


def read(path):
    return compile_source(path.read_text(encoding="utf-8"), folder=path.parent, name=str(path))


def built(name):
    path = EXAMPLES / f"{name}.english"
    return build_places(path.read_text(encoding="utf-8"), folder=EXAMPLES, name=path.name).files


def text_of(files, place):
    return "\n".join(data.decode("utf-8") for name, data in files.items() if name.startswith(place))


class Shows(unittest.TestCase):
    def test_each_as_one_program(self):
        for name, (_, _, expected) in SHOWS.items():
            with self.subTest(name):
                said = []
                read(EXAMPLES / f"{name}.english").run(said.append)
                self.assertEqual(said, expected)

    def test_each_in_parts(self):
        for name, (begins, other, expected) in SHOWS.items():
            with self.subTest(name), TemporaryDirectory() as folder:
                put(built(name), folder)
                said = []
                part = Path(folder, begins.replace(" ", "_"), "program.english")
                read(part).run(said.append, places=Parts(folder, (other,)))
                self.assertEqual(said, expected)

    def test_every_check_holds(self):
        for book, count in BOOKS.items():
            with self.subTest(book):
                found = read(EXAMPLES / book / "checks.english").test_examples()
                self.assertEqual([outcome.sentence for held in found.values() for outcome in held if not outcome.held], [])
                self.assertEqual(sum(map(len, found.values())), count)

    def test_the_telephone_knows_nothing_of_how_bids_are_kept(self):
        telephone = text_of(built("auction"), "telephone").lower()
        for word in ("sealed", "serious", "reserve", "$120", "lighthouse", "parcel", "errands"):
            self.assertNotIn(word, telephone)

    def test_the_auction_house_forgets_an_address_and_the_label_written_from_it(self):
        with TemporaryDirectory() as folder:
            put(built("auction"), folder)
            parts = Parts(folder, ("auction house",))
            read(Path(folder, "telephone", "program.english")).run(lambda _: None, places=parts)
            things = parts.states["auction house"].world.things
        self.assertEqual({bidder.name: bidder.fields["address"] for bidder in things["bidder"]},
                         {"Ines": None, "Rolf": "The Old Lighthouse"})
        self.assertEqual({parcel.fields["lot"].name: parcel.fields["label"] for parcel in things["parcel"]},
                         {"Harbour Clock": None, "Tin Whale": "The Old Lighthouse"})

    def test_the_ward_tablet_knows_neither_absences_nor_who_is_senior(self):
        tablet = text_of(built("clinic"), "ward_tablet").lower()
        for word in ("absence", "senior", "limit"):
            self.assertNotIn(word, tablet)

    def test_the_auction_house_refuses_a_bid_the_telephone_would_never_send(self):
        with TemporaryDirectory() as folder:
            put(built("auction"), folder)
            house = PlaceServerState(folder, "auction house")
            offer = next(name for name in house.crossings if "offer" in name)
            spec, _, request, _ = house.crossings[offer]
            forged = {"amount": Fraction(-5), "paddle": Fraction(1), "title": "Tin Whale", "news": ""}
            sent = request.encode({each["name"]: to_wire_value(house.compiler, forged[each["name"]], each["type"])
                                   for each in spec["inputs"]})
            with self.assertRaisesRegex(EnglishError, "the amount is more than"):
                house.handle_crossing(offer, "forged", sent)
            self.assertFalse(any(house.world.things.get("sealed bid", ())))


if __name__ == "__main__":
    unittest.main()
