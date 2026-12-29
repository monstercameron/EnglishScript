"""A program with chapters is built into parts, and a part shows nothing that is private to another place."""

import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from englishscript import EnglishError, compile_source
from englishscript._chapter_pin import canonical_chapter_pin
from englishscript._location_build import PlaceServerState, _assert_no_forbidden_leak, build_places

try:
    from test_blender_sent_values import Direct
except ImportError:
    from tests.test_blender_sent_values import Direct

MAIN, STOCK, VAULT, CODES, DESK = (
    "program.english", "stock.english", "vault_rules.english", "inner/codes.english", "desk.english")
SHOP = {
    "program.english": '''Use the parcels, stock and vault rules chapters.
Use the desk chapter as Desk.
Let the greeting always be "Welcome".
To send a parcel (parcel):
  Let the status (text) be "pending".
  On the customer device:
    Try:
      On the server:
        Take the parcel's label.
        Set the status to "sent, {the parcel's label}".
        Try:
          On the bank:
            Charge.
        If that fails because of a network outage:
          Set the status to "unpaid".
    If that fails because of a network outage:
      Set the status to "offline".
  Say "{the greeting}: {the status}, {Desk's tally}".
Send (a parcel whose label is "seeds" and whose weight is 3 grams).
''',
    "parcels.english": '''This chapter shares only parcel, gram and grade.
A gram is a unit of mass.
A grade is one of fine or plain.
A parcel is a record with a label (text) and a weight (mass).
''',
    "desk.english": '''This chapter shares only tally.
Let the card always be 40.
To work out the tally (number):
  The answer is the card plus 2.
''',
    "stock.english": '''This chapter shares only take and catalog.
Use the parcels chapter.
A card is a record with a face (text).
A catalog has a stock (number), a best grade (grade) and a last card (card, if any).
A catalog lives on the server.
A catalog's stock is never less than 0.
There is a catalog called Main whose stock is 5 and whose best grade is fine.
To work out the postage (number):
  The answer is 2.
To take a label (text):
  Subtract the postage from Main's stock.
  Set Main's last card to (a card whose face is the label).
''',
    "vault_rules.english": '''This chapter shares only charge.
Use the codes chapter of the inner book.
# The bank changes its codes on Fridays.
A card has a code (number), a limit (number) and a mood (tone).
A card lives on the bank.
A card may never leave the bank.
A card can be sealed.
A card is heavy when its code is more than 50.
There is a card called Prime whose code is the start, whose limit is 9 and whose mood is low.
To work out the surcharge (number):
  The answer is 77.
For example, the surcharge is 77.
To charge:
  Add the surcharge to Prime's code.
  Now Prime is sealed.
''',
    "inner/codes.english": '''This chapter shares only start, tone and pence.
A tone is one of low or high.
A pence is a unit of coinage.
Let the start always be 12.
''',
}
TWO = {
    "program.english": '''Use the till and gate chapters.
Ring.
Open up.
''',
    "till.english": '''This chapter shares only ring.
A drawer has a cash (number).
A drawer lives on the bank.
A drawer may never leave the bank.
There is a drawer called Left whose cash is 555.
To settle:
  Let the status (text) be "p".
  On the customer device:
    Try:
      On the bank:
        Add 1 to Left's cash.
        Set the status to "rung".
    If that fails because of a network outage:
      Set the status to "offline".
  Say the status.
To ring:
  Settle.
''',
    "gate.english": '''This chapter shares only open up.
A drawer has a colour (text).
A drawer lives on the server.
There is a drawer called Left whose colour is "red".
To settle:
  Let the status (text) be "q".
  On the customer device:
    Try:
      On the server:
        Set Left's colour to "blue".
        Set the status to Left's colour.
    If that fails because of a network outage:
      Set the status to "offline".
  Say the status.
To open up:
  Settle.
''',
}


def put(files, folder):
    for name, text in files.items():
        path = Path(folder, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))


def built(files, main=MAIN):
    with TemporaryDirectory() as folder:
        put(files, folder)
        return build_places(files[main], folder=folder, name=main)


def printed(files):
    out = []
    with TemporaryDirectory() as folder:
        put(files, folder)
        compile_source(files[MAIN], folder=folder).run(out.append)
    return out


def changed(files, *edits):
    files = dict(files)
    for name, old, new in edits:
        assert old in files[name], (name, old)
        files[name] = files[name].replace(old, new)
    return files


def moved(files, old, new):
    files = dict(files)
    files[new] = files.pop(old)
    return files


def part(artifact, place):
    return {name: data for name, data in artifact.files.items() if name.startswith(place + "/")}


def rules(texts):
    """The rules and reactions of some files."""
    return {line.strip() for text in texts for line in text.splitlines()
            if re.search(r"\b(?:is never|is always|may never|Whenever)\b", line)}


class Parts:
    """Carries each crossing to the part of its place."""

    def __init__(self, folder, places):
        self.states = {place: PlaceServerState(folder, place) for place in places}
        for state in self.states.values():
            state.peer_transport = state.world.places = self

    def cross(self, world, compiler, frame, *rest):
        return Direct(self.states[frame.to_place]).cross(world, compiler, frame, *rest)


def printed_by_parts(artifact, places=("bank", "server")):
    out = []
    with TemporaryDirectory() as folder:
        put(artifact.files, folder)
        own = Path(folder, "customer_device")
        program = compile_source((own / MAIN).read_text(encoding="utf-8"), folder=own)
        program.run(out.append, places=Parts(folder, places))
    return out


PRIVATE_CHANGES = {
    "a starting value": [(CODES, "be 12", "be 987654")],
    "the name of a starting value": [(CODES, "start", "origin"), (VAULT, "the start", "the origin")],
    "the word of a choice": [(CODES, "low or high", "deep or high"), (VAULT, "low", "deep")],
    "one choice more": [(CODES, "low or high", "low, middle or high")],
    "the name of the choices": [(CODES, "tone", "mode"), (VAULT, "(tone)", "(mode)")],
    "a unit": [(CODES, "pence", "shilling")],
    "a helper's value": [(VAULT, "is 77", "is 78")],
    "a helper's name": [(VAULT, "surcharge", "secret levy")],
    "the kind's word": [(VAULT, "card", "coffer")],
    "the thing's name": [(VAULT, "Prime", "Zebra")],
    "a thing called as a public one": [(VAULT, "Prime", "Main")],
    "a property's name": [(VAULT, " code ", " cipher "), (VAULT, "'s code", "'s cipher")],
    "a property called as a public one": [(VAULT, "limit", "stock")],
    "an adjective": [(VAULT, "heavy", "weighty")],
    "one adjective more": [(VAULT, "A card can be sealed.\n", "A card can be sealed.\nA card can be empty.\n")],
    "a limit in an adjective": [(VAULT, "more than 50", "more than 51")],
    "an example": [(VAULT, "For example, the surcharge is 77.\n", "")],
    "a comment": [(VAULT, "Fridays", "Mondays")],
    "a step": [(VAULT, "  Now Prime is sealed.\n", "  Now Prime is sealed.\n  Add 1 to Prime's code.\n")],
    "the name of a verb only the bank uses": [(VAULT, "harge", "ollect"), (MAIN, "Charge", "Collect")],
    "a chapter the bank's file uses": [(VAULT, "inner book.\n", "inner book.\nUse the parcels chapter.\n")],
    "a variable called as a public property": [
        (VAULT, "A card has", "Let the stock always be 987654.\nA card has"),
        (VAULT, "The answer is 77", "The answer is the stock"), (VAULT, "is 77", "is 987654")],
    "what its file shares": [(VAULT, "This chapter shares only charge.\n", "")],
    "where the program uses its file": [
        (MAIN, "Use the parcels, stock and vault rules chapters.",
         "Use the vault rules chapter.\nUse the parcels and stock chapters.")],
    "a library": [
        (VAULT, "only charge.\n", "only charge.\nUse the random library.\n"),
        (VAULT, "  Now Prime is sealed.\n", "  Now Prime is sealed.\n"
         "  Draw a whole number from 1 to 1 and let the roll be the result.\n  Set Prime's limit to the roll.\n")],
}
SAME = "Welcome: sent, seeds, 42"
RICH = changed(
    SHOP, (CODES, "only start,", "only start, vault code, jammed lock,"),
    (CODES, "A tone is", "A vault code is a whole number between 1 and 5000.\nA jammed lock is a kind of problem.\nA tone is"),
    (VAULT, "a limit (number) and a mood (tone).\n", "a limit (vault code), a mood (tone) and a memo (text).\n"
     'A card starts with a limit of 9 and a memo of "kept by Orla".\n'),
    (VAULT, ", whose limit is 9", ""),
    (VAULT, "  Now Prime is sealed.\n", "  Now Prime is sealed.\n  Try:\n"
     '    Fail because of a jammed lock, saying "bolt 7".\n  If that fails because of a jammed lock:\n'
     '    Set Prime\'s memo to "was bolt 7".\n'))
RICH_CHANGES = {
    "a limit of a type": [(CODES, "5000", "4999")],
    "the name of such a type": [(CODES, "vault code", "lock size"), (VAULT, "(vault code)", "(lock size)")],
    "a number every card starts with": [(VAULT, "limit of 9", "limit of 10")],
    "a text every card starts with": [(VAULT, "Orla", "Pim")],
    "no such text": [(VAULT, ' and a memo of "kept by Orla"', ""),
                     (VAULT, "mood is low", 'mood is low and whose memo is "none"')],
    "a message": [(VAULT, "bolt 7", "bolt 8")],
    "a message with public words": [(VAULT, "bolt 7", "seeds in the stock, 987654")],
    "a kind of problem": [(CODES, "jammed lock", "stuck bolt"), (VAULT, "jammed lock", "stuck bolt")],
}
SHELF = {**changed(SHOP, (VAULT, "Use the codes", "Use the shelf chapter.\nUse the codes")),
         "shelf.english": "This chapter shares nothing.\nA shelf has a height (number).\nA shelf lives on the server.\n"
                          "There is a shelf called Top whose height is 4.\nA shelf's height is never less than 1.\n"}


class SameBytes(unittest.TestCase):
    def the_others_are_the_same(self, before, files):
        after = built(files)
        for place in ("server", "customer_device"):
            self.assertEqual(part(after, place), part(before, place), place)
        return after

    def test_no_private_change_reaches_another_place(self):
        before = built(SHOP)
        for what, edits in PRIVATE_CHANGES.items():
            with self.subTest(what):
                files = changed(SHOP, *edits)
                self.assertEqual(printed(files), [SAME])
                self.the_others_are_the_same(before, files)

    def test_a_private_name_of_one_letter_is_looked_for_as_a_word(self):
        self.the_others_are_the_same(built(SHOP), changed(SHOP, (VAULT, "Prime", "S")))
        _assert_no_forbidden_leak("Set Status as S2S", "a page", "server", {"bank": {"Sx", "at"}})
        for text in ("Say S's code.", '{"S": 1}', '"\\nS owes"', "loc_S = 1"):
            with self.subTest(text), self.assertRaisesRegex(EnglishError, "check failed"):
                _assert_no_forbidden_leak(text, "a page", "server", {"bank": {"S"}})

    def test_no_private_type_starting_value_or_message_does(self):
        before = built(RICH)
        self.assertEqual((printed(RICH), printed_by_parts(before)), ([SAME], [SAME]))
        for what, edits in RICH_CHANGES.items():
            with self.subTest(what):
                files = changed(RICH, *edits)
                self.assertEqual(printed(files), [SAME])
                after = self.the_others_are_the_same(before, files)
                self.assertNotEqual(part(after, "bank"), part(before, "bank"))

    def test_the_names_of_private_files_do_not_either(self):
        before = built(SHOP)
        for files in (moved(changed(SHOP, (MAIN, "vault rules", "payday secrets")), VAULT, "payday_secrets.english"),
                      moved(changed(SHOP, (VAULT, "inner book", "hidden book")), CODES, "hidden/codes.english"),
                      {**changed(SHOP, (VAULT, "inner book.\n", "inner book.\nUse the extra chapter.\n"),
                                 (VAULT, "is 77", "is 5"), (VAULT, "answer is 5", "answer is the bonus")),
                       "extra.english": "This chapter shares only bonus.\nLet the bonus always be 5.\n"}):
            self.assertEqual(printed(files), [SAME])
            self.the_others_are_the_same(before, files)

    def test_a_part_does_not_show_which_file_led_to_a_chapter(self):
        before = built(SHELF)
        self.assertIn("server/shelf.english", before.files)
        together = "Use the parcels, stock and vault rules chapters."
        for files in (moved(changed(SHELF, (MAIN, "vault rules", "payday")), VAULT, "payday.english"),
                      changed(SHELF, (MAIN, together, "Use the parcels, stock, vault rules and shelf chapters.")),
                      changed(SHELF, (MAIN, together, "Use the vault rules, parcels and stock chapters."))):
            self.the_others_are_the_same(before, files)

    def test_a_public_change_does_reach_the_places_that_need_it(self):
        before = built(SHOP)
        for name, old, new, places in ((STOCK, "answer is 2", "answer is 3", {"server"}),
                                       (DESK, "be 40", "be 41", {"customer_device"}),
                                       ("parcels.english", "label (text)", "label (text) and a note (text, if any)",
                                        {"server", "customer_device"}),
                                       (CODES, "be 12", "be 13", {"bank"})):
            with self.subTest(new):
                after = built(changed(SHOP, (name, old, new)))
                self.assertEqual({place for place in ("bank", "server", "customer_device")
                                  if part(after, place) != part(before, place)}, places)

    def test_the_same_program_gives_the_same_page_twice(self):
        self.assertEqual(built(SHOP).files, built(SHOP).files)


class WhatEachPlaceGets(unittest.TestCase):
    def test_the_parts_print_what_the_whole_prints(self):
        self.assertEqual((printed(SHOP), printed_by_parts(built(SHOP))), ([SAME], [SAME]))

    def test_a_file_is_only_where_something_in_it_is_needed(self):
        names = {name for name in built(SHOP).files if name.endswith(".english")}
        self.assertEqual(names, {
            "bank/program.english", "bank/vault_rules.english", "bank/inner/codes.english",
            "server/program.english", "server/parcels.english", "server/stock.english",
            "customer_device/program.english", "customer_device/parcels.english", "customer_device/desk.english"})

    def test_a_file_shares_only_what_is_left_of_it(self):
        files = built(SHOP).files
        self.assertTrue(files["customer_device/parcels.english"].startswith(b"This chapter shares only parcel and gram.\n"))
        self.assertTrue(files["bank/inner/codes.english"].startswith(b"This chapter shares only start and tone.\n"))

    def test_two_files_may_use_one_word_for_different_things(self):
        artifact = built(TWO)
        self.assertEqual((printed(TWO), printed_by_parts(artifact)), (["rung", "blue"], ["rung", "blue"]))
        self.assertNotIn(b"cash", b"".join(part(artifact, "server").values()))
        self.assertNotIn(b"colour", b"".join(part(artifact, "bank").values()))

    def test_no_rule_is_lost(self):
        files = changed(SHELF, (MAIN, "Let the greeting", "A catalog's stock is never more than 900.\n"
                                "Whenever a catalog's stock becomes less than 1:\n  Say \"empty\".\nLet the greeting"))
        artifact = built(files)
        parts = [data.decode() for name, data in artifact.files.items() if name.endswith(".english")]
        self.assertEqual(len(rules(files.values())), 5)
        self.assertEqual(rules(parts), rules(files.values()))
        self.assertEqual(printed_by_parts(artifact), [SAME])

    def test_a_rule_about_the_past_goes_with_its_kind(self):
        rule = "A catalog's stock may never increase.\n"
        where = "stock.english"
        files = changed(SHOP, (where, "There is a catalog called Main", rule + "There is a catalog called Main"))
        artifact = built(files)
        having = {name.split("/")[0] for name, data in artifact.files.items() if rule.encode() in data}
        self.assertEqual(having, {"server"})
        self.assertEqual(printed_by_parts(artifact), printed(files))
        broken = changed(files, (where, "Subtract the postage from", "Add the postage to"))
        message = f'That would break a rule: "{rule.strip()}"'
        for run in (lambda: printed(broken), lambda: printed_by_parts(built(broken))):
            with self.assertRaises(EnglishError) as caught:
                run()
            self.assertIn(message, str(caught.exception))

    def test_an_alias_is_kept(self):
        files = changed(SHOP, (DESK, "only tally", "only tally, badge, level and best badge"), (
            DESK, "Let the card", "A level is one of gold or tin.\nA badge is a record with a title (text) and a level (level).\n"
            'Let the best badge always be (a badge whose title is "best" and whose level is gold).\nLet the card'), (
            MAIN, "Let the greeting", "To pin a badge (Desk's badge):\n  If the badge's level is gold:\n"
            "    Say the badge's title.\nPin Desk's best badge.\nLet the greeting"))
        self.assertEqual((printed(files), printed_by_parts(built(files))), (["best", SAME], ["best", SAME]))

    def test_a_library_goes_where_its_words_are_said(self):
        files = changed(SHOP, *PRIVATE_CHANGES["a library"])
        self.assertEqual([name for name, data in built(files).files.items()
                          if name.endswith(".english") and b"random library" in data], ["bank/vault_rules.english"])

    def test_a_chapter_can_be_used_with_an_alias_and_share_a_kind(self):
        files = {MAIN: "Use the boxes chapter as Store.\nSay Store's Red's size.\n",
                 "boxes.english": "This chapter shares only box and Red.\nA box has a size (number).\n"
                                  "There is a box called Red whose size is 3.\n"}
        self.assertEqual(printed(files), ["3"])

    def test_the_build_says_which_lines_of_which_file_went_where(self):
        notes = built(SHOP).notes
        self.assertIn("desk.english, lines 1 to 3", notes[1])
        self.assertEqual(notes[-1], "in no part, because no place needs it: inner/codes.english, line 3")


class Refused(unittest.TestCase):
    def refusal(self, files, words, main=MAIN):
        with self.assertRaises(EnglishError) as raised:
            built(files, main)
        self.assertIn(words, raised.exception.message)
        return raised.exception

    def test_a_rule_about_two_places(self):
        files = changed(SHELF, ("shelf.english", "This chapter shares nothing.\n",
                                "This chapter shares only shelf.\nUse the lockers chapter.\n"),
                        ("shelf.english", "A shelf's height is never less than 1.\n",
                         "A locker feeds a shelf when the locker is the shelf's door.\n"),
                        ("shelf.english", "a height (number)", "a height (number) and a door (locker, if any)"))
        files["lockers.english"] = ("This chapter shares only locker.\nA locker has a width (number).\n"
                                    "A locker lives on the bank.\n")
        self.refusal(files, "different places")

    def test_a_variable_that_changes_in_two_places(self):
        files = changed(SHOP, ("parcels.english", "only parcel,", "only counter, parcel,"),
                        ("parcels.english", "A gram is", "Let the counter be 0.\nA gram is"),
                        (MAIN, "      On the server:\n", "      On the server:\n        Add 1 to the counter.\n"),
                        (MAIN, '  Say "{the greeting}', '  Add 1 to the counter.\n  Say "{the counter} {the greeting}'))
        self.assertEqual(self.refusal(files, "needed in two places").line.unit.name, "parcels")

    def test_a_sentence_that_would_be_carried_out_earlier(self):
        files = changed(SHELF, ("shelf.english", "height is 4", "height is Main's stock"),
                        ("shelf.english", "A shelf has", "Use the stock chapter.\nA shelf has"),
                        (STOCK, "only take", "only Main, take"))
        self.refusal(files, "earlier than the whole program")

    def test_a_kind_known_by_two_names(self):
        files = changed(SHOP, (STOCK, "Use the parcels", "Use the racks chapter as Rack.\nUse the parcels"),
                        (STOCK, "  Subtract", "  Let the item be Rack's top rack.\n  Subtract"),
                        (MAIN, "Use the parcels,", "Use the racks, parcels,"))
        files["racks.english"] = ("This chapter shares only rack and top rack.\nA rack is a record with a height (number).\n"
                                  "Let the top rack always be (a rack whose height is 4).\n")
        self.assertEqual(printed(files), [SAME])
        self.refusal(files, "by another name")

    def test_chapters_whose_parts_were_not_shown_to_be_safe(self):
        pin = canonical_chapter_pin(SHOP[DESK])
        self.refusal(changed(SHOP, (MAIN, "as Desk", f'as Desk (pinned "{pin}")')), "is pinned")
        self.refusal(changed(SHOP, (DESK, "This chapter", "Use structured English.\nThis chapter")), "ordinary EnglishScript")
        self.refusal({**SHOP, DESK: "Este capítulo está escrito en español.\nEste capítulo comparte solo tally.\n"
                                    "Sea tally (número) igual a 42.\n"}, "ordinary EnglishScript")
        other = changed(SHOP, (MAIN, "stock and", "program and"))
        files = moved(moved(other, MAIN, "main.english"), STOCK, MAIN)
        self.refusal(files, "where its file is", main="main.english")


    def test_a_limit_in_one_file_around_a_charge_in_another(self):
        files = changed(SHOP, (STOCK, "To take a label (text):\n", "To take a label (text):\n  This verb spends $40.\n"),
                        (MAIN, "Send (a parcel", "Within an allowance of $50:\n  Send (a parcel"))
        self.assertIn('"take" declares a charge (stock.english, line 10)',
                      self.refusal(files, "limits what is charged").message)


class StateFile(unittest.TestCase):
    def test_a_part_with_chapters_goes_on_after_a_restart(self):
        with TemporaryDirectory() as folder:
            put(built(TWO).files, folder)
            state = Path(folder, "gate.json")
            before = PlaceServerState(folder, "server", state_path=state)
            crossing = next(iter(before.crossings))
            before.handle_crossing(crossing, "first", {"status": "q"})
            again = PlaceServerState(folder, "server", state_path=state)
            self.assertEqual([thing.fields for things in again.world.things.values() for thing in things], [{"colour": "blue"}])

    def test_a_variable_of_a_chapter_is_named_with_its_chapter(self):
        files = changed(TWO, ("gate.english", "To settle:", "Let the count be 1.\nTo settle:"),
                        ("gate.english", "        Set Left's", "        Add 1 to the count.\n        Set Left's"))
        with TemporaryDirectory() as folder:
            put(built(files).files, folder)
            self.assertEqual(list(PlaceServerState(folder, "server")._public_variables().values()),
                             ["count of the gate chapter"])


class OneFile(unittest.TestCase):
    PAY = """A shop has a rate (number).
A shop lives on the server.
There is a shop called Corner whose rate is 5.
A vault has a code (number).
A vault lives on the bank.
A vault may never leave the bank.
There is a vault called Prime whose code is 9.
Let the rate always be 987654.
To pay:
  Let the status (text) be "pending".
  On the customer device:
    Try:
      On the server:
        Add 1 to Corner's rate.
        Try:
          On the bank:
            Draw a whole number from 1 to 6 and let the roll be the result.
            Add the rate plus the roll to Prime's code.
        If that fails because of a network outage:
          Set the status to "unpaid".
    If that fails because of a network outage:
      Set the status to "offline".
  Say the status.
Pay.
"""

    def test_a_constant_named_as_a_property_stays_where_it_is_used(self):
        files = build_places("Use the random library.\n" + self.PAY).files
        self.assertEqual({name for name, data in files.items() if b"987654" in data}, {"bank/program.english"})
        self.assertEqual({name for name, data in files.items() if b"random library" in data}, {"bank/program.english"})

    def test_a_version_header_goes_to_each_part(self):
        files = build_places("EnglishScript 1.24.\nUse the random library.\n" + self.PAY).files
        for place in ("bank", "server", "customer_device"):
            self.assertTrue(files[f"{place}/program.english"].startswith(b"EnglishScript 1.24.\n"), place)


if __name__ == "__main__":
    unittest.main()
