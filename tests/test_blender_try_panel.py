import json
import os
import unittest
from pathlib import Path

from englishscript import _try_verb, compile_file, compile_source
from englishscript.libraries import page

MAIN = Path(os.environ.get("ENGLISHSCRIPT_SITE", Path(__file__).resolve().parent.parent / "site")) / "main.english"
DESK = '''Let the cap always be $13.
Say "hello".
To budget a surplus (USD), giving (USD):
  This verb works only when the surplus is at least -$100.
  If the surplus is less than $0:
    The answer is $0.
  If the surplus is more than the cap:
    The answer is the cap.
  The answer is the surplus.
To rate a mood (text) with a weight (number) as a share (percent), giving (text):
  If the weight is more than 2:
    The answer is "heavy {the mood}".
  The answer is "light {the mood} {the share}".
To greet a visitor (text):
  Say the visitor.
'''
STOPS = 'Ask "Who?" and let the caller (text) be the reply.\n'
FOCUSABLE = ("input", "button", "select", "textarea")


class TryPanel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.program = compile_file(MAIN)

    def setUp(self):
        kept = dict(page.STORE)
        page.STORE.clear()
        self.addCleanup(lambda: (page.STORE.clear(), page.STORE.update(kept)))
        self.said = []
        self.world = self.program.run(out=self.said.append)
        page.navigate(self.world, "/playground")
        self.type("Play Editor", DESK)

    def node(self, name):
        return page.element(self.world, name).node

    def text(self, name):
        return self.node(name).textContent

    def type(self, name, words, enter=False):
        page.type_in(self.world, name, words, enter=enter)

    def press(self, name):
        page.press(self.world, name)

    def live(self, kind):
        return [thing for thing in self.world.things.get(kind, ()) if not thing.removed]

    def pick(self, kind, wording):
        page.pick(self.world, next(one for one in self.live(kind) if wording in one.fields["wording"]))

    def open(self, verb="budget"):
        self.press("Trial Find Button")
        self.pick("offered verb", verb)

    def give(self, *words):
        boxes = self.live("trial box")
        for box, said in zip(boxes, words, strict=True):
            self.type(box, said)
        page.type_in(self.world, boxes[-1], words[-1], enter=True)

    def rows(self):
        return [thing.fields["words"] for thing in self.live("row")
                if thing.fields["table"].name == "Trial Table" and "leading" not in thing.marks]

    def reachable(self):
        found = []

        def walk(node):
            if node.hidden:
                return
            if node.tag in FOCUSABLE and not node.disabled:
                found.append(node)
            for child in node.children:
                walk(child)
        walk(self.node("Playground View"))
        return found

    def test_the_sample_inputs_give_the_same_answers_as_the_command(self):
        self.open()
        given = ("−$1", "$0", "$13", "$14")
        for words in given:
            self.give(words)
        self.assertEqual([row[1] for row in self.rows()], ["$0", "$0", "$13", "$13"])
        self.assertIn('line 6, under "If the surplus is less than $0"', self.rows()[0])
        told = _try_verb.attempt(DESK, "budget", [{"surplus": words} for words in given], prove=False)["rows"]
        self.assertEqual([row[1] for row in self.rows()], [row["answer"]["shown"] for row in told])

    def test_a_wrong_currency_and_an_unmet_precondition_are_told_apart_and_leave_other_rows(self):
        self.open()
        for words in ("$5", "€5", "-$200"):
            self.give(words)
        good, currency, unmet = self.rows()
        self.assertEqual(good[1], "$5")
        self.assertIn("invalid input", currency[1])
        self.assertIn("dollars", currency[2])
        self.assertIn("precondition not met", unmet[1])
        self.assertIn("at least -$100", unmet[2])

    def test_a_change_to_the_program_marks_the_rows_and_a_new_try_uses_it(self):
        self.open()
        self.give("$14")
        self.type("Play Editor", DESK.replace("$13", "$12"))
        self.assertEqual(self.rows()[0][1:2] + self.rows()[0][3:], ("$13", "changed since, so try again"))
        self.assertIn("out of date", self.text("Trial Status"))
        self.press("Trial Again Button")
        self.assertEqual(self.rows()[0][1:2] + self.rows()[0][3:], ("$12", "as it is now"))

    def test_loading_another_example_marks_the_rows_too(self):
        self.open()
        self.give("$14")
        page.pick(self.world, next(one for one in self.live("option") if one.fields["wording"] == "Hello, world"))
        self.assertEqual(self.rows()[0][3], "changed since, so try again")

    def test_the_draft_shows_the_change_and_cancel_leaves_the_program(self):
        self.open()
        self.give("$14")
        self.pick("offered row", "$14")
        self.assertIn("line 8: The answer is the cap.", self.text("Trial Path"))
        self.press("Trial Draft Button")
        self.assertIn("expected answer", self.text("Trial Status"))
        self.assertTrue(self.node("Trial Draft").hidden)
        self.type("Trial Expected", "$13", enter=True)
        self.assertFalse(self.node("Trial Draft").hidden)
        self.assertIn("+  For example, the given result is $13.", self.text("Trial Draft"))
        self.press("Trial Cancel Button")
        self.assertEqual(self.node("Play Editor").value, DESK)
        self.assertTrue(self.node("Trial Draft Controls").hidden)

    def test_an_accepted_draft_is_a_test_that_catches_a_later_mistake(self):
        self.open()
        self.give("$14")
        self.pick("offered row", "$14")
        self.type("Trial Expected", "$13", enter=True)
        self.press("Trial Accept Button")
        kept = self.node("Play Editor").value
        self.assertTrue(kept.startswith(DESK))
        self.assertFalse(compile_source(kept, prove=False).test_report(0).failed)
        wrong = kept.replace("The answer is the cap.", "The answer is $12.")
        self.assertTrue(compile_source(wrong, prove=False).test_report(0).failed)

    def test_a_changed_expectation_or_program_puts_the_draft_away(self):
        self.open()
        self.give("$14")
        self.pick("offered row", "$14")
        for change in (("Trial Expected", "$12"), ("Play Editor", DESK + 'Say "more".\n')):
            with self.subTest(change[0]):
                self.type("Trial Expected", "$13", enter=True)
                self.assertFalse(self.node("Trial Draft").hidden)
                self.type(*change)
                self.assertTrue(self.node("Trial Draft").hidden)
                self.assertTrue(self.node("Trial Draft Controls").hidden)

    def test_a_disagreeing_expectation_says_that_the_example_fails_for_now(self):
        self.open()
        self.give("$14")
        self.pick("offered row", "$14")
        self.type("Trial Expected", "$12", enter=True)
        self.assertIn("this example fails for now", self.text("Trial Draft"))

    def test_the_rest_of_the_program_is_not_carried_out(self):
        self.type("Play Editor", STOPS + DESK)
        before = list(self.said)
        self.open()
        self.give("$14")
        self.assertEqual(self.rows()[0][1], "$13")
        self.assertEqual(self.said, before)

    def test_only_what_can_be_tried_is_offered(self):
        self.press("Trial Find Button")
        self.assertEqual([one.fields["wording"] for one in self.live("offered verb")], ["budget", "rate"])
        self.type("Play Editor", 'Say "nothing here".\n')
        self.press("Trial Find Button")
        self.assertEqual(self.live("offered verb"), [])
        self.assertIn("Nothing here can be tried", self.text("Trial Status"))

    def test_a_program_that_cant_be_read_gives_its_message(self):
        self.type("Play Editor", "Say")
        self.press("Trial Find Button")
        self.assertIn("no period", self.text("Trial Status"))
        self.assertTrue(self.node("Trial Form").hidden)

    def test_words_are_read_by_the_type_of_each_role(self):
        self.open("rate")
        self.give("7", "3", "5%")
        self.give("7", "1", "5%")
        self.give("7", "many", "5%")
        self.assertEqual([row[1] for row in self.rows()], ["heavy 7", "light 7 5%", "No answer: invalid input"])
        self.assertIn('The weight should be a plain number, not "many".', self.rows()[2][2])

    def test_a_removed_verb_says_so(self):
        self.open()
        self.type("Play Editor", 'Say "hi".\n')
        self.give("$1")
        self.assertIn('no verb or worked-out value called "budget"', self.text("Trial Status"))
        self.assertEqual(self.rows(), [])

    def test_every_control_is_reached_in_order_from_the_keyboard_and_has_a_name(self):
        self.open()
        self.give("$14")
        self.pick("offered row", "$14")
        self.type("Trial Expected", "$13", enter=True)
        order = [self.node(name) for name in (
            "Trial Find Button", "Trial Verb Menu", self.live("trial box")[0], "Trial Run Button", "Trial Again Button",
            "Trial Clear Button", "Trial Row Menu", "Trial Expected", "Trial Draft Button", "Trial Accept Button",
            "Trial Cancel Button")]
        reached = [node for node in self.reachable() if any(node is one for one in order)]
        self.assertEqual([id(node) for node in reached], [id(node) for node in order])
        for node in order:
            self.assertNotIn("tabindex", node.attributes)
            self.assertTrue(node.textContent.strip() if node.tag == "button" else node.attributes.get("aria-label"), node.tag)

    def test_each_input_keeps_a_label_in_sight_that_matches_its_spoken_name(self):
        self.open("rate")
        self.assertEqual([one.fields["wording"] for one in self.live("trial label")],
                         [page.element(self.world, box).node.attributes["aria-label"] for box in self.live("trial box")])
        self.open("budget")
        self.assertEqual(len(self.live("trial label")), 1)
        self.assertIn("dollars", self.live("trial label")[0].fields["wording"])

    def test_the_keyboard_is_not_left_on_a_button_that_went_away(self):
        document = page._state(self.world)["backend"].document
        self.open()
        self.give("$14")
        self.pick("offered row", "$14")
        for button, after in (("Trial Cancel Button", "Trial Draft Button"), ("Trial Accept Button", "Play Run Button")):
            with self.subTest(button):
                self.type("Trial Expected", "$13", enter=True)
                self.press(button)
                self.assertIs(document.activeElement, self.node(after))

    def test_the_panel_says_that_an_answer_is_not_a_proof(self):
        self.assertIn("does not prove what other inputs give", self.text("Trial Intro"))


class TriedWords(unittest.TestCase):
    def test_an_expected_text_made_of_digits_is_text(self):
        source = 'To label a count (number), giving (text):\n  The answer is "{the count}".\n'
        self.assertTrue(_try_verb.draft(source, "label", {"count": 5}, expected="5")["agrees"])

    def test_the_trial_library_gives_the_same_reading_without_the_page(self):
        said = []
        inner = json.dumps("To double a count (number), giving (number):").strip('"')
        compile_source(f'Use the sandbox library.\nLet src be these lines:\n  "{inner}"\n  "  The answer is the count + the count."\n'
                       'Let given be a list of "4".\nSay the trial result of "double" with given from src.\n').run(said.append)
        self.assertEqual(json.loads(said[0])["result"], "8")


if __name__ == "__main__":
    unittest.main()
