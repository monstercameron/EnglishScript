"""Every plain value crosses from one place to another and back exactly as it was."""

import json
import unittest
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

from englishscript import EnglishError, compile_source
from englishscript._location_build import HttpPlaces, PlaceServerState, build_places
from englishscript._locations import from_wire_value, to_wire_value
from englishscript._residency import TransferAdapter

HEAD = '''A gram is a unit of mass.
A mood is one of:
  glad with a size (number).
  sad.
A coin is a record with a face (text) and a worth (mass).
A crate has a weight (number).
There is a crate called Pine whose weight is 7.
A tally has a count (number).
A tally lives on the server.
There is a tally called Log whose count is 0.
'''
SENT = '''To record a given ({type}):
  Let the outcome (text) be "sent".
  Let the copy ({type}) be the given.
  On the tablet:
    Try:
      On the server:
        Add 1 to Log's count.
        Set the copy to the given.
    If that fails because of a network outage:
      Set the outcome to "lost".
  If the copy is not the given, say "changed".
  Say the outcome.
Record {value}.
'''


def said(type_, value):
    out = []
    compile_source(HEAD + SENT.format(type=type_, value=value)).run(out.append)
    return out


class SentValues(unittest.TestCase):
    def test_measures_and_exact_numbers(self):
        for type_, value in (("mass", "3 grams"), ("mass", "(1 gram / 3)"), ("number", "(1 / 3)"), ("money", "($1 / 3)")):
            with self.subTest(value):
                self.assertEqual(said(type_, value), ["sent"])

    def test_choices_records_lists_and_sets(self):
        for type_, value in (("mood", "sad"), ("mood", "(glad whose size is (1 / 3))"),
                             ("coin", '(a coin whose face is "a" and whose worth is 2 grams)'),
                             ("list of numbers", "(a list of 1 and (1 / 3))"), ("set of numbers", "(a set of 1 and 2)")):
            with self.subTest(value):
                self.assertEqual(said(type_, value), ["sent"])

    def test_things_and_maps_are_refused_before_the_program_runs(self):
        for type_, value, what in (("crate", "Pine", "a crate"),
                                   ("map from text to number", "(an empty map from text to number)", "a map")):
            with self.subTest(value), self.assertRaises(EnglishError) as caught:
                said(type_, value)
            self.assertIn(f"{what} can't be sent", caught.exception.message)

    def test_a_map_can_be_kept_in_a_state_file_in_its_order(self):
        compiler = compile_source("Let the counts be an empty map from text to number.").compiler
        type_ = compiler.globals.find("counts").type
        counts = from_wire_value(compiler, [["b", "1/3"], ["a", 2]], type_)
        self.assertEqual(counts.pairs, (("b", Fraction(1, 3)), ("a", Fraction(2))))
        kept = json.loads(json.dumps(to_wire_value(compiler, counts, type_), sort_keys=True))
        self.assertEqual(from_wire_value(compiler, kept, type_).pairs, counts.pairs)

    def test_only_a_fraction_in_its_written_form_is_taken_for_a_number(self):
        adapter = TransferAdapter("request", "tablet", "server", {"type": "number", "maximum": 1})
        self.assertEqual(adapter.decode("1/3"), "1/3")
        for text in ("4/3", "1/0", "one", "0.5", "1/-3", " 1/3", "٣/4"):
            with self.subTest(text), self.assertRaises(ValueError):
                adapter.decode(text)


class Direct(HttpPlaces):
    """A device's messages, handed to the served place as JSON without a network."""

    def __init__(self, server):
        super().__init__({})
        self.server = server

    def cross(self, world, compiler, frame, idempotency_key, encoded_request, run_local_body=None):
        reply, _, _ = self.server.handle_crossing(frame.crossing_id, idempotency_key,
                                                  json.loads(json.dumps(encoded_request)))
        return json.loads(json.dumps(reply))


class BuiltApart(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)

    def build(self, source):
        for name, data in build_places(source).files.items():
            path = self.folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.state = self.folder / "state.json"
        return PlaceServerState(self.folder, "server", state_path=self.state)

    def device(self, server):
        out = []
        compile_source((self.folder / "tablet" / "program.english").read_text(encoding="utf-8")).run(
            out.append, places=Direct(server))
        return out

    def test_two_devices_that_say_the_same_first_thing_are_both_heard(self):
        server = self.build(HEAD + SENT.format(type="number", value="3"))
        self.assertEqual([self.device(server), self.device(server)], [["sent"], ["sent"]])
        self.assertEqual(server.world.named["log"].fields["count"], 2)

    def test_every_kind_of_value_comes_back_from_a_place_built_apart(self):
        sent = [("mass", "(1 gram / 3)"), ("mood", "(glad whose size is (1 / 3))"), ("mood", "sad"),
                ("coin", '(a coin whose face is "a" and whose worth is (1 gram / 3))'), ("set of numbers", "(a set of 1 and 2)"),
                ("date", 'the date "2026-05-01"'), ("list of coins", '(a list of (a coin whose face is "b" and whose worth is 1 gram))')]
        for type_, value in sent:
            with self.subTest(value):
                self.assertEqual(self.device(self.build(HEAD + SENT.format(type=type_, value=value))), ["sent"])

    def test_a_measure_of_a_chapter_goes_to_each_place_that_receives_it(self):
        with TemporaryDirectory() as folder:
            Path(folder, "sizes.english").write_text("A gram is a unit of mass.\n", encoding="utf-8")
            source = "Use the sizes chapter.\n" + HEAD.split("\n", 1)[1] + SENT.format(type="mass", value="3 grams")
            files = build_places(source, folder=Path(folder)).files
        self.assertEqual({files[f"{place}/sizes.english"] for place in ("tablet", "server")},
                         {b"A gram is a unit of mass.\n"})


if __name__ == "__main__":
    unittest.main()
