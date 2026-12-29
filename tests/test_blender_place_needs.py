"""What a place is given depends on nothing that is private to another place."""

import json
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from englishscript import EnglishError, compile_source
from englishscript._location_build import PlaceServerState, build_places

try:
    from test_blender_sent_values import Direct
except ImportError:
    from tests.test_blender_sent_values import Direct

SHOP = '''A gram is a unit of mass.
A grade is one of fine or plain.
A parcel is a record with a label (text) and a weight (mass).
A catalog has a stock (number) and a best grade (grade).
A catalog lives on the server.
A catalog's stock is never less than 0.
A vault has a code (number).
A vault lives on the bank.
A vault may never leave the bank.
A vault can be sealed.
A vault is heavy when its code is more than 50.
A tone is one of low or high.
A note is a record with a tone (tone) and a pitch (number).
A diary has a last note (note, if any).
A diary lives on the bank.
A diary may never leave the bank.
Let the start always be 12.
Let the greeting always be "Welcome".
There is a catalog called Main whose stock is 5 and whose best grade is fine.
There is a vault called Prime whose code is the start.
There is a diary called Blue.
# The bank changes its codes on Fridays.
To work out the surcharge (number):
  The answer is 77.
To work out the postage (number):
  The answer is 2.
To send a parcel (parcel):
  Let the status (text) be "pending".
  On the customer device:
    Try:
      On the server:
        Subtract the postage from Main's stock.
        Set the status to "sent, {the parcel's label}".
        Try:
          On the bank:
            Add the surcharge to Prime's code.
            Now Prime is sealed.
            Set Blue's last note to (a note whose tone is low and whose pitch is 5).
        If that fails because of a network outage:
          Set the status to "unpaid".
    If that fails because of a network outage:
      Set the status to "offline".
  Say "{the greeting}: {the status}".
Send (a parcel whose label is "seeds" and whose weight is 3 grams).
'''
PRIVATE_CHANGES = {
    "a starting value": ("Let the start always be 12.", "Let the start always be 13."),
    "a helper only the bank uses": ("The answer is 77.", "The answer is 987654."),
    "the name of such a helper": ("surcharge", "secret levy"),
    "a limit in an adjective": ("more than 50", "more than 51"),
    "the name of an adjective": ("heavy", "weighty"),
    "one adjective more": ("A vault can be sealed.\n", "A vault can be sealed.\nA vault can be empty.\n"),
    "the kind's word": ("vault", "coffer"),
    "the thing's name": ("Prime", "Zebra"),
    "a property's name": ("code", "cipher"),
    "one property more": ("A vault has a code (number).", "A vault has a code (number) and a box (number, if any)."),
    "a choice only the bank uses": ("low or high", "low, middle or high"),
    "the word of such a choice": ("low", "deep"),
    "a record only the bank uses": ("pitch", "loudness"),
    "one thing more": ("There is a diary called Blue.\n", "There is a diary called Blue.\nThere is a diary called Red.\n"),
    "a value written at the bank": ("whose pitch is 5", "whose pitch is 6"),
    "a comment": ("on Fridays", "on Mondays"),
    "a step at the bank": ("Now Prime is sealed.", "Now Prime is sealed.\n            Add 1 to Prime's code."),
    "one crossing more": ('          Set the status to "unpaid".\n', '''          Set the status to "unpaid".
        Try:
          On the bank:
            Add 1 to Prime's code.
        If that fails because of a network outage:
          Set the status to "unpaid".
'''),
}


def built(source):
    return build_places(source)


def of(files, place):
    return {name: data for name, data in files.items() if name.startswith(place + "/")}


class Built(unittest.TestCase):
    def folder_of(self, source):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        for name, data in built(source).files.items():
            path = Path(temporary.name, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return Path(temporary.name)


class SameBytes(Built):
    def test_the_base_program_runs_the_same_whole_and_in_parts(self):
        whole = []
        compile_source(SHOP).run(whole.append)
        folder, parts = self.folder_of(SHOP), []
        bank = PlaceServerState(folder, "bank")
        server = PlaceServerState(folder, "server", peers={"bank": "http://unused"})
        server.peer_transport = server.world.places = Direct(bank)
        compile_source((folder / "customer_device" / "program.english").read_text(encoding="utf-8")).run(
            parts.append, places=Direct(server))
        self.assertEqual((whole, parts), (["Welcome: sent, seeds"], ["Welcome: sent, seeds"]))
        self.assertEqual(bank.world.named["prime"].fields["code"], 89)
        self.assertEqual(server.world.named["main"].fields["stock"], 3)

    def test_no_private_change_reaches_another_place(self):
        before = built(SHOP).files
        for what, (old, new) in PRIVATE_CHANGES.items():
            with self.subTest(what):
                self.assertIn(old, SHOP)
                after = built(SHOP.replace(old, new)).files
                if what == "one crossing more":
                    self.assertEqual(of(after, "customer_device"), of(before, "customer_device"))
                    continue
                if what not in ("a comment",):
                    self.assertNotEqual(of(after, "bank"), of(before, "bank"))
                for place in ("customer_device", "server"):
                    self.assertEqual(of(after, place), of(before, place), place)

    def test_a_public_change_does_reach_the_places_that_need_it(self):
        before = built(SHOP).files
        for old, new, places in (("The answer is 2.", "The answer is 3.", {"server"}),
                                 ('"Welcome"', '"Hello"', {"customer_device"}),
                                 ("fine or plain", "fine, plain or poor", {"server"}),
                                 ("a label (text) and", "a label (text), a size (number, if any) and",
                                  {"customer_device", "server"})):
            with self.subTest(old):
                after = built(SHOP.replace(old, new)).files
                changed = {place for place in ("bank", "customer_device", "server") if of(after, place) != of(before, place)}
                self.assertEqual(changed, places)

    def test_a_place_reads_only_its_own_crossings(self):
        files = built(SHOP).files
        manifest = json.loads(files["customer_device/manifest.json"])
        self.assertEqual([spec["to"] for spec in manifest["crossings"].values()], ["server"])
        self.assertNotIn("bank", files["customer_device/manifest.json"].decode())
        self.assertNotIn("customer device", " ".join(
            spec["from"] for spec in json.loads(files["bank/manifest.json"])["crossings"].values()))

    def test_a_place_can_be_served_from_its_own_folder_alone(self):
        folder = self.folder_of(SHOP)
        with TemporaryDirectory() as elsewhere:
            shutil.copytree(folder / "bank", Path(elsewhere, "bank"))
            for given in (elsewhere, Path(elsewhere, "bank")):
                self.assertEqual(PlaceServerState(given, "bank").place, "bank")
                with self.assertRaisesRegex(ValueError, "no part for"):
                    PlaceServerState(given, "server")


SMALL = '''A catalog has a stock (number).
A catalog lives on the server.
There is a catalog called Main whose stock is 5.
{top}
To buy a size (number):
  Let the status (text) be "pending".
  On the customer device:
    Try:
      On the server:
        Subtract the size from Main's stock.
        {server}
        Set the status to "ok".
    If that fails because of a network outage:
      Set the status to "offline".
  {device}
  Say the status.
Buy 1.
{end}
'''


def small(top="", server="Add 0 to Main's stock.", device='Say "bought".', end=""):
    return SMALL.format(top=top, server=server, device=device, end=end)


def texts(source):
    files = built(source).files
    return {place: files[f"{place}/program.english"].decode() for place in ("customer_device", "server")}


class WhereSentencesGo(Built):
    def test_what_two_places_use_goes_to_both(self):
        parts = texts(small("Let the limit be 9.", "Add the limit to Main's stock.", "Say the limit."))
        self.assertTrue(all("Let the limit be 9." in text for text in parts.values()))

    def test_what_no_place_needs_is_named(self):
        artifact = built(small("To work out the fee (number):\n  The answer is 4711."))
        self.assertFalse(any(b"4711" in data for data in artifact.files.values()))
        self.assertIn("in no part, because no place needs it: line 4", artifact.notes)

    def test_a_variable_that_changes_and_is_needed_in_two_places_is_refused(self):
        source = small("Let the count be 0.", "Add 1 to the count.", "Say the count.")
        with self.assertRaises(EnglishError) as caught:
            built(source)
        self.assertIn("customer device and server", caught.exception.message)

    def test_things_that_live_nowhere_and_change_are_refused_too(self):
        top = "A crate has a size (number).\nThere is a crate called Pine whose size is 1."
        with self.assertRaisesRegex(EnglishError, '"Pine" can change and is needed in two places'):
            built(small(top, "Add 1 to Pine's size.", "Say Pine's size."))
        parts = texts(small(top, "Add Pine's size to Main's stock.", "Say Pine's size."))
        self.assertTrue(all("called Pine" in text for text in parts.values()))

    def test_a_rule_goes_with_what_it_protects(self):
        rule = "A crate's size is never more than 9."
        top = f"A crate has a size (number).\n{rule}\nThere is a crate called Pine whose size is 1."
        parts = texts(small(top, "Add 1 to Pine's size."))
        self.assertIn(rule, parts["server"])
        self.assertNotIn("crate", parts["customer_device"])

    def test_a_rule_about_two_places_is_refused(self):
        top = ("A basket lives on the customer device.\n"
               "A basket has a source (catalog, if any).\nA catalog feeds a basket when the catalog is the basket's source.")
        with self.assertRaisesRegex(EnglishError, "customer device and server"):
            built(small(top))

    def test_an_example_does_not_take_a_helper_along(self):
        top = "To work out the fee (number):\n  The answer is 4711."
        parts = texts(small(top, "Add the fee to Main's stock.", end="For example, the fee is 4711."))
        self.assertIn("For example, the fee is 4711.", parts["server"])
        self.assertNotIn("4711", parts["customer_device"])

    def test_a_check_of_what_the_whole_program_did_is_left_out(self):
        for check in ("Expect Main's stock to be 4.", "For example, Main's stock is 4."):
            with self.subTest(check):
                artifact = built(small(end=check))
                self.assertFalse(any(check.encode() in data for data in artifact.files.values()))
                self.assertIn("in no part, because no place needs it: line 18", artifact.notes)

    def test_a_change_that_sets_up_a_place_is_made_there(self):
        top = ("A dog has an age (number).\nA dog can be tired.\nA dog lives on the server.\n"
               "There is a tired dog called Fido whose age is 2.\nThere is a dog called Rex whose age is 3.\n"
               "Now Rex is tired.\nAdd 1 to Rex's age.\nA catalog can be low.\n"
               "Keep each catalog low when its stock is less than 9.")
        source = small(top, "If Rex is tired, add Rex's age to Main's stock.")
        world = PlaceServerState(self.folder_of(source), "server").world
        self.assertEqual((world.named["rex"].fields["age"], sorted(world.named["rex"].marks)), (4, ["tired"]))
        self.assertNotIn("Rex", texts(source)["customer_device"])

    def test_a_later_use_of_another_place_is_refused_in_plain_words(self):
        for end in ("Add 1 to Main's stock.", "Say Main's stock."):
            with self.subTest(end), self.assertRaisesRegex(EnglishError, "something that lives on server"):
                built(small(end=end))

    def test_a_fact_table_goes_where_it_is_looked_up(self):
        top = 'The prices are cost and size, in that order:\n  "small" has 3 and 1.\n  "big" has 5 and 2.'
        parts = texts(small(top, 'Let the row be the prices for "big".\n        If the row is not nothing, add the row\'s cost to Main\'s stock.'))
        self.assertIn('"big" has 5 and 2.', parts["server"])
        self.assertNotIn("prices", parts["customer_device"])

    def test_a_local_name_does_not_bring_a_helper_of_the_same_word(self):
        top = "A chip is a record with a size (number).\nA crate has a chip (chip, if any).\nA crate lives on the server."
        parts = texts(small(top))
        self.assertNotIn("chip", parts["customer_device"])

    def test_a_currency_goes_where_it_is_written(self):
        top = 'BRL (written "R$") is a currency.\nA till has a sum (BRL).\nA till lives on the server.\nThere is a till called Tin whose sum is R$2.'
        parts = texts(small(top))
        self.assertIn("is a currency", parts["server"])
        self.assertNotIn("BRL", parts["customer_device"])

    def test_the_parts_of_a_try_and_an_if_stay_together(self):
        end = 'If 1 is 2:\n  Say "a".\nOtherwise:\n  Say "b".\nTry:\n  Fail because "x".\nIf that fails:\n  Say "c".'
        out, folder = [], self.folder_of(small(end=end))
        compile_source((folder / "customer_device" / "program.english").read_text(encoding="utf-8")).run(
            out.append, places=Direct(PlaceServerState(folder, "server")))
        self.assertEqual(out, ["bought", "ok", "b", "c"])

    def test_a_loop_keeps_the_things_of_a_narrower_kind(self):
        top = "A clerk has a rank (number).\nA senior clerk is a kind of clerk.\nThere is a senior clerk called Ann whose rank is 1."
        loop = "For each clerk:\n    Say the clerk's rank."
        self.assertIn("called Ann", texts(small(top, device=loop))["customer_device"])
        lives = top.replace("There is", "A senior clerk lives on the server.\nThere is")
        with self.assertRaisesRegex(EnglishError, "some clerks live elsewhere, on server"):
            built(small(lives, device=loop))

    def test_a_page_can_make_a_record(self):
        top = "A tone is one of low or high.\nA chip is a record with a tone (tone).\nTo work out the usual (chip):\n  The answer is a chip whose tone is low."
        self.assertEqual(built(small(top, device="Say the usual's tone.")).warnings, ())

    def test_the_words_of_the_page_itself_are_not_taken_for_private_ones(self):
        for word in ("box", "safe"):
            with self.subTest(word):
                top = f"A {word} has a code (number).\nA {word} lives on the bank.\nA {word} may never leave the bank.\nThere is a {word} called Deep whose code is 4711."
                files = built(small(top)).files
                self.assertIn(b"4711", files["bank/program.english"])
                self.assertFalse(any(b"4711" in data for name, data in files.items() if not name.startswith("bank/")))


if __name__ == "__main__":
    unittest.main()
