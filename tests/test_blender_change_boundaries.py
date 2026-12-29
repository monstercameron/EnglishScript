import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript._change import assess
from englishscript.compiler import prove_source
from englishscript.describe import compute_ast_sha256


SHOP = '''Use structured English.
A worker has a badge (number).
A clerk is a kind of worker.
A manager is a kind of worker.
A sale has a total (USD), a paid back (USD) and a private card (text).
A sale's paid back is never more than its total.
A sale is large when its total is more than $500.

An assistant maintaining checkout may:
  change how to work out the discount.
  add examples.
It may never:
  remove an existing promise.
  weaken an existing requirement.
  change who may refund.
  introduce a new external service.

To work out the discount (USD) of a price (USD):
  This value works only when the price is at least $0.
  By the end, the answer is at most 40% of the price.
  The answer is 10% of the price.

To work out the final price (USD) of a price (USD):
  This value works only when the price is at least $0.
  The answer is the price - the discount of the price.

Only a manager may refund.
To refund a sale:
  This verb changes only the sale's paid back.
  Set the sale's paid back to the sale's total.

There is a sale called Lunch whose total is $20 and whose paid back is $0 and whose card is "1234".
For example, the discount of $100 is $10.
For example, Lunch is not large.
'''
MORE = '''Change how to work out the discount:
  The answer is 20% of the price.
The example "the discount of $100 is $10" no longer applies.
'''


def pin_of(source, folder=None):
    return "sha256:" + compute_ast_sha256(source, folder=folder, program=prove_source(source, folder=folder)[2])


def check(new, change=MORE, old=SHOP, folder=None):
    return assess(old, new, change, pin_of(old, folder), old_folder=folder, new_folder=folder, samples=60)


def edit(*changes, source=SHOP):
    for before, after in changes:
        assert source.count(before) == 1, before
        source = source.replace(before, after)
    return source


TWENTY = (("The answer is 10% of the price.", "The answer is 20% of the price."),
          ("For example, the discount of $100 is $10.", "For example, the discount of $100 is $20."))


class Boundaries(unittest.TestCase):
    def rows(self, report, status):
        return {row["requirement"]: row["detail"] for row in report["requirements"] if row["status"] == status}

    def rejected(self, needle, *changes, change=MORE):
        report = check(edit(*TWENTY, *changes), change)
        self.assertEqual(report["verdict"], "rejected", report)
        broken = self.rows(report, "broken")
        self.assertTrue(any(needle in text for text in broken), broken)
        return broken

    def test_an_allowed_change_is_accepted(self):
        report = check(edit(*TWENTY))
        self.assertEqual(report["verdict"], "accepted", self.rows(report, "broken") | self.rows(report, "undecided"))
        kept = self.rows(report, "met")
        for text in ("Maintenance may never remove an existing promise.", "Maintenance may never change who may refund.",
                     "Maintenance may never introduce a new external service.", "Only a manager may refund."):
            self.assertIn(text, kept)
        self.assertIn('follows "discount"', kept['"the final price" stays the same.'])

    def test_a_deleted_promise(self):
        broken = self.rejected("By the end, the answer is at most 40% of the price.",
                               ("  By the end, the answer is at most 40% of the price.\n", ""))
        self.assertIn("still keep it", broken["By the end, the answer is at most 40% of the price."])
        self.assertIn("Maintenance may never remove an existing promise.", broken)

    def test_a_reworded_weaker_promise(self):
        self.rejected("By the end, the answer is at most 40% of the price.", ("at most 40% of", "at most 90% of"))

    def test_a_promise_narrowed_by_a_new_condition(self):
        broken = self.rejected('"the discount" answers exactly', (
            "  By the end, the answer is at most 40%",
            "  This value works only when the price is at most $1,000.\n  By the end, the answer is at most 40%"))
        self.assertIn("Maintenance may never weaken an existing requirement.", broken)

    def test_promises_and_conditions_in_another_order(self):
        cap = "  By the end, the answer is at most 40% of the price.\n"
        least = "  By the end, the answer is at least $0.\n"
        top = "  This value works only when the price is at most $1000.\n"
        low = "  This value works only when the price is at least $0.\n"
        old = SHOP.replace(low + cap, low + top + cap + least)
        new = edit(*TWENTY, source=old)
        self.assertEqual(check(new, old=old)["verdict"], "accepted")
        for before, after in ((low + top + cap, top + low + cap), (cap + least, least + cap)):
            with self.subTest(after):
                report = check(edit((before, after), source=new), old=old)
                self.assertEqual(report["verdict"], "rejected")
                self.assertTrue(any("changed places" in text for text in self.rows(report, "broken").values()), report)

    def test_a_promise_made_empty_by_failing(self):
        self.rejected('"the discount" answers exactly', (
            "  The answer is 20% of the price.",
            '  If the price is more than $900:\n    Fail because "no".\n  The answer is 20% of the price.'))

    def test_a_rule_removed(self):
        self.rejected("A sale's paid back is never more than its total.",
                      ("A sale's paid back is never more than its total.\n", ""))

    def test_a_permission_widened(self):
        broken = self.rejected("Only a manager may refund.",
                               ("Only a manager may refund.", "Only a manager or a clerk may refund."))
        self.assertIn("Maintenance may never change who may refund.", broken)

    def test_a_privacy_marking_removed(self):
        self.rejected("A sale has a total", ("a private card (text)", "a card (text)"))

    def test_a_word_in_a_rule_redefined(self):
        self.rejected("A sale is large", ("more than $500", "more than $5,000"))

    def test_an_example_deleted_or_reworded(self):
        self.rejected("For example, Lunch is not large.", ("For example, Lunch is not large.\n", ""))

    def test_an_example_moved_where_nothing_reaches_it(self):
        self.rejected("For example, Lunch is not large.", (
            "For example, Lunch is not large.", "If 1 is 2:\n  For example, Lunch is not large."))

    def test_an_example_the_change_contradicts_has_to_be_retired(self):
        self.rejected("For example, the discount of $100 is $10.", change=MORE.split("The example")[0])

    def test_a_renamed_value(self):
        new = edit(*TWENTY).replace("the discount", "the reduction")
        report = check(new)
        self.assertEqual(report["verdict"], "rejected")
        self.assertIn('"the discount" stays.', self.rows(report, "broken"))

    def test_the_boundaries_are_read_from_the_earlier_version(self):
        loose = ("  change how to work out the discount.\n",
                 "  change how to work out the discount.\n  change how to work out the final price.\n")
        self.rejected("Maintenance may change how \"the final price\" works.", loose,
                      ("the price - the discount of the price", "the price"))

    def test_a_change_the_boundaries_do_not_list(self):
        report = check(edit(("The answer is the price - the discount of the price.", "The answer is the price.")),
                       "Change how to work out the final price:\n  The answer is the price.\n")
        self.assertEqual(report["verdict"], "rejected")
        self.assertEqual(self.rows(report, "broken"), {
            'Maintenance may change how "the final price" works.': "It isn't listed in what an assistant may do."})

    def test_a_verb_that_does_the_guarded_work_under_another_name(self):
        self.rejected('"pay back" is new.', ("There is a sale called Lunch", (
            "To pay back a sale:\n  Set the sale's paid back to the sale's total.\n\nThere is a sale called Lunch")))

    def test_new_outside_service(self):
        web = ("Use structured English.\n", "Use structured English.\nUse the web library.\n")
        old = edit(web)
        new = edit(web, *TWENTY, ("There is a sale called Lunch", (
            'To fetch, giving (text):\n  Ask the web for "https://x.example/a" and let the page (text) be the reply.\n'
            "  The answer is the page.\n\nThere is a sale called Lunch")))
        broken = self.rows(check(new, old=old), "broken")
        self.assertIn('"fetch" is new.', broken)
        self.assertIn("x.example", broken["No new outside service is used."])
        self.assertIn("Maintenance may never introduce a new external service.", broken)

    def test_a_new_helper_is_allowed(self):
        new = edit(TWENTY[1], ("To work out the discount (USD)", (
            "To work out the cut (USD) of a price (USD):\n"
            "  This value works only when the price is at least $0.\n"
            "  By the end, the answer is at most 40% of the price.\n  The answer is 20% of the price.\n\n"
            "To work out the discount (USD)")), ("The answer is 10% of the price.", "The answer is the cut of the price."))
        report = check(new)
        self.assertEqual(self.rows(report, "broken"), {})
        self.assertIn('"the cut" is new.', self.rows(report, "met"))

    def test_new_examples_need_permission(self):
        extra = ("For example, Lunch is not large.", "For example, Lunch is not large.\nFor example, Lunch's total is $20.")
        self.assertEqual(check(edit(*TWENTY, extra))["verdict"], "accepted")
        closed = edit(("  add examples.\n", ""))
        report = check(edit(*TWENTY, extra, source=closed), old=closed)
        self.assertIn("For example, Lunch's total is $20.", self.rows(report, "broken"))

    def test_moving_a_promise_to_a_chapter(self):
        with tempfile.TemporaryDirectory() as folder:
            start = SHOP.index("To work out the discount")
            end = SHOP.index("To work out the final price")
            Path(folder, "prices.english").write_text(SHOP[start:end], encoding="utf-8")
            new = SHOP[:start] + SHOP[end:]
            new = new.replace("Use structured English.\n", "Use structured English.\nUse the prices chapter.\n")
            report = check(new, "Change how to work out the discount:\n  Keep everything else the same.\n", folder=folder)
            self.assertEqual(report["verdict"], "rejected")
            self.assertIn("By the end, the answer is at most 40% of the price.", self.rows(report, "broken"))

    def test_sentences_that_cannot_be_checked_are_notes(self):
        old = edit(("  add examples.", "  add examples.\n  tidy things up."),
                   ("  remove an existing promise.", "  remove an existing promise.\n  annoy our customers."))
        report = check(edit(*TWENTY, source=old), old=old)
        self.assertEqual(report["verdict"], "awaiting review", self.rows(report, "broken"))
        self.assertEqual(set(self.rows(report, "note")), {"Maintenance may never annoy our customers."})
        old = edit(("  add examples.", "  add examples.\n  tidy things up."))
        self.assertEqual(check(edit(*TWENTY, source=old), old=old)["verdict"], "accepted")


RATES = '''This chapter shares only delivery fee.
To work out the delivery fee (USD) of a price (USD):
  This value works only when the price is at least $0.
  By the end, the answer is at most $5.
  The answer is $5.
'''
LOOSE = RATES.replace("  By the end, the answer is at most $5.\n", "").replace("The answer is $5", "The answer is $90")
EXTRAS = '''This chapter shares only wrapping fee.
To work out the wrapping fee (USD) of a price (USD):
  This value works only when the price is at least $0.
  The answer is $3.
'''
BILL = '''Use structured English.
Use Rates as Tariff.
Use Extras as Extra.

An assistant maintaining checkout may:
  change how to work out the discount.
It may never:
  remove an existing promise.
  weaken an existing requirement.

To work out the discount (USD) of a price (USD):
  This value works only when the price is at least $0.
  By the end, the answer is at most 40% of the price.
  The answer is 10% of the price.

To work out the bill (USD) of a price (USD):
  This value works only when the price is at least $0.
  The answer is the price + Tariff's delivery fee of the price.
'''


class Chapters(unittest.TestCase):
    """Ways to reach other steps while the sentence that uses them stays the same."""

    def verdict(self, new, old=None):
        """`new` and `old` give files by name. None takes a file away. The discount always gets its allowed change."""
        old = {"main": BILL, "rates": RATES, "extras": EXTRAS, **(old or {})}
        new = {**old, **new}
        new["main"] = new["main"].replace("The answer is 10%", "The answer is 20%")
        with tempfile.TemporaryDirectory() as before, tempfile.TemporaryDirectory() as after:
            for folder, files in ((before, old), (after, new)):
                for name, text in files.items():
                    if text is not None:
                        path = Path(folder, f"{name}.english")
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_text(text, encoding="utf-8")
            pin = "sha256:" + compute_ast_sha256(
                old["main"], folder=before, program=prove_source(old["main"], folder=before, name="main.english")[2])
            change = "Change how to work out the discount:\n  The answer is 20% of the price.\n"
            return assess(old["main"], new["main"], change, pin, old_folder=before, new_folder=after,
                          old_name="main.english", new_name="main.english", samples=20)["verdict"]

    def refused(self, new, old=None):
        try:
            verdict = self.verdict(new, old)
        except EnglishError:
            return
        self.assertEqual(verdict, "rejected")

    def main(self, *changes, source=BILL):
        return {"main": edit(*changes, source=source)}

    def test_the_allowed_change_alone_is_accepted(self):
        self.assertEqual(self.verdict({}), "accepted")

    def test_an_alias_for_another_chapter(self):
        self.refused({**self.main(("Use Rates as", "Use Loose as")), "loose": LOOSE})

    def test_two_aliases_that_change_places(self):
        twins = {**self.main(("Use Extras as Extra.", "Use Loose as Extra.")), "loose": LOOSE}
        self.assertEqual(self.verdict({}, twins), "accepted")
        swapped = self.main(("Use Rates as Tariff.", "Use Loose as Tariff."), ("Use Loose as Extra.", "Use Rates as Extra."),
                            source=twins["main"])
        for name, new in (("aliases", swapped), ("files", {"rates": LOOSE, "loose": RATES}),
                          ("the one used", self.main(("Tariff's delivery", "Extra's delivery"), source=twins["main"]))):
            with self.subTest(name):
                self.refused(new, twins)

    def test_a_renamed_alias(self):
        self.refused(self.main(("as Tariff", "as Charge"), ("Tariff's", "Charge's")))

    def test_a_renamed_chapter(self):
        for name, text in (("the same steps", RATES), ("other steps", LOOSE)):
            with self.subTest(name):
                self.refused({**self.main(("Use Rates", "Use Tariffs")), "rates": None, "tariffs": text})

    def test_other_steps_in_the_same_chapter(self):
        self.refused({"rates": LOOSE})

    def test_a_chapter_that_passes_another_one_on(self):
        self.refused({**self.main(("Use Rates as", "Use Wrap as")), "rates": None, "inner": LOOSE,
                      "wrap": "This chapter shares only delivery fee.\nUse the inner chapter.\n"})
        self.refused({**self.main(("Use Rates as", "Use Wrap as")), "wrap": RATES})

    def test_a_chapter_of_the_same_name_in_another_book(self):
        book = {**self.main(("Use Rates as Tariff.", "From House, use Rates."), ("Tariff's delivery", "the delivery")),
                "rates": None, "house/rates": RATES}
        self.assertEqual(self.verdict({}, book), "accepted")
        self.refused({**self.main(("From House", "From Home"), source=book["main"]), "home/rates": LOOSE}, book)
        self.refused({**self.main(("From House, use Rates", "Use Rates"), source=book["main"]), "rates": LOOSE}, book)

    def test_a_book_inside_a_book_that_takes_the_place_of_another(self):
        outer = '''This chapter shares only outer fee.
Use the rates chapter of the shared book.
To work out the outer fee (USD) of a price (USD):
  This value works only when the price is at least $0.
  The answer is the delivery fee of the price.
'''
        book = {**self.main(("Use Rates as Tariff.", "From House, use Outer."), ("Tariff's delivery fee", "the outer fee")),
                "rates": None, "house/outer": outer, "shared/rates": RATES}
        self.assertEqual(self.verdict({}, book), "accepted")
        self.refused({"house/shared/rates": LOOSE}, book)
        self.refused({"house/shared/rates": LOOSE, "shared/rates": None}, book)

    def test_a_chapter_that_shares_or_does_more(self):
        self.refused({"rates": RATES.replace("This chapter shares only delivery fee.\n", "")})
        self.refused({"extras": EXTRAS + 'Say "hi".\n'})
        self.refused({**self.main(("Use Extras as Extra.", "Use Extras as Extra.\nUse Spare.")),
                      "spare": 'This chapter shares nothing.\nSay "hi".\n'})

    def test_the_allowed_value_moved_to_a_chapter(self):
        start, end = BILL.index("To work out the discount"), BILL.index("To work out the bill")
        self.refused({"main": BILL[:start] + BILL[end:],
                      "rates": RATES.replace("delivery fee.", "delivery fee and discount.", 1) + BILL[start:end]})

    def test_a_private_value_with_the_allowed_name(self):
        self.refused({"extras": EXTRAS + BILL[BILL.index("To work out the discount"):BILL.index("To work out the bill")]})


class Wording(unittest.TestCase):
    def test_the_changed_value_is_not_named_by_its_own_name(self):
        new = edit(("The answer is 10% of the price.", "The answer is 30% of the price."),
                   ("For example, the discount of $100 is $10.", "For example, the discount of $100 is $30."))
        for said in ("The discount of the price is at most 20% of the price", "The discount is at most 20% of the price"):
            with self.subTest(said), self.assertRaisesRegex(EnglishError, "could be the new one or the earlier one"):
                check(new, f"Change how to work out the discount:\n  {said}.\n")

    def test_a_request_measured_against_another_changed_value_is_not_settled(self):
        change = """Change how to work out the discount:
  The answer is 20% of the price.
Change how to work out the final price:
  The answer is the price - the discount of the price.
The example "the discount of $100 is $10" no longer applies.
"""
        old = SHOP.replace("  change how to work out the discount.\n",
                           "  change how to work out the discount.\n  change how to work out the final price.\n")
        report = check(edit(*TWENTY, source=old), change, old=old)
        self.assertEqual(report["verdict"], "undecided")
        row = next(row for row in report["requirements"]
                   if row["requirement"] == "The answer is the price - the discount of the price.")
        self.assertIn('measured against "discount"', row["detail"])

    def test_a_change_to_a_worked_out_value_has_one_spelling(self):
        name = next(line for line in MORE.splitlines() if line.startswith("Change how to work out the ")).split(" the ")[1].rstrip(":")
        new, old = f"how to work out the {name}", f"how the {name} is worked out"
        lists = SHOP.replace(new, old)
        self.assertNotEqual(lists, SHOP)
        for source, change in ((SHOP, MORE.replace(new, old)), (lists, MORE)):
            with self.assertRaises(EnglishError) as caught:
                check(source, change, old=source)
            self.assertIn("is written another way", caught.exception.message)
            self.assertIn(f"ange {new}", caught.exception.hint)

    def refused(self, source, message):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn(message, caught.exception.message)

    def test_the_lists_go_together(self):
        self.refused("It may never:\n  remove an existing promise.\n", "follows the list")
        self.refused("An assistant maintaining checkout may:\n  add examples.\n" * 2, "already written")

    def test_a_list_names_what_the_program_says(self):
        self.refused("An assistant maintaining checkout may:\n  change how to work out the discount.\n",
                     "doesn't say \"the discount\"")


if __name__ == "__main__":
    unittest.main()
