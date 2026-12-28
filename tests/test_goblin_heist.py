import re
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript.lexer import EnglishError

HEIST = (Path(__file__).resolve().parents[1] / "examples" / "goblin_heist.english").read_text(encoding="utf-8")

SAID = """\
Nib imagines 20 coins.
Nib really has 0.
Too greedy: That would break a rule: "A dragon's hoard is never less than 0."
The ruby is in Pock's pocket.
Grub reaches into the chest.
Grub reaches into the chest.
A bat hums a lullaby.
Grub reaches into the chest.
Grub has 6.
Grub has 15 and a bad feeling.
Nib: 1
Pock: 4
Grub: 6
The three carry 11. Smaug counts 9 and rolls over. Scares: 1.
"""


def changed(*pairs):
    source = HEIST
    for old, new in pairs:
        assert source.count(old) == 1, old
        source = source.replace(old, new)
    return source


def said(source):
    lines = []
    compile_source(source).run(out=lines.append)
    return "\n".join(lines).rstrip("\n") + "\n"


def refusal(source):
    try:
        compile_source(source)
    except EnglishError as error:
        return error.message
    return None


class GoblinHeist(unittest.TestCase):
    def coins(self, text):
        last = re.search(r"The three carry (\d+)\. Smaug counts (\d+)", text)
        return tuple(int(each) for each in last.groups())

    def test_it_says_exactly_this_every_time(self):
        program = compile_source(HEIST)
        for _ in range(3):
            lines = []
            program.run(out=lines.append)
            self.assertEqual("\n".join(lines).rstrip("\n") + "\n", SAID)

    def test_the_first_goblin_up_takes_the_ruby(self):
        text = said(changed(("called Nib whose loot is 0 and whose nap is 3", "called Nib whose loot is 0 and whose nap is 0")))
        self.assertEqual(text, SAID.replace("in Pock's pocket", "in Nib's pocket"))

    def test_a_late_bat_leaves_no_trace_of_the_failed_attempts(self):
        text = said(changed(("  Wait 2 seconds.\n", "  Wait 20 seconds.\n")))
        self.assertEqual(text.count("Grub reaches into the chest."), 5)
        self.assertIn("Grub gives up: Smaug is watching.\nGrub has 0.\n", text)
        self.assertEqual(self.coins(text), (5, 15))

    def test_the_grab_stays_when_nobody_undoes_it(self):
        text = said(changed(('Undo the step called "the grab".\n', "")))
        self.assertIn("Grub: 15\n", text)
        self.assertEqual(self.coins(text), (20, 0))

    def test_what_is_supposed_never_happens(self):
        imagined = 'Suppose:\n  Pinch 20 for Nib.\n  Say "Nib imagines {Nib\'s loot} coins.".\n'
        self.assertEqual(said(changed((imagined, ""))), SAID.split("\n", 1)[1])

    def test_a_goblin_can_never_leave_with_a_part_of_a_pinch(self):
        greedy = "If that fails, say \"Too greedy: {the problem}\".\n"
        start = HEIST[:HEIST.index(greedy) + len(greedy)] + 'Say "Now {Grub\'s loot} and {Smaug\'s hoard}.".\n'
        for take in (1, 20, 21, 1000):
            with self.subTest(take=take):
                text = said(start.replace("Try, pinch 21 for Grub.", f"Try, pinch {take} for Grub."))
                kept = take if take <= 20 else 0
                self.assertIn(f"Now {kept} and {20 - kept}.\n", text)
                self.assertEqual("Too greedy" in text, take > 20)

    def test_a_private_hoard_is_not_told_by_what_the_dragon_does(self):
        self.assertIsNotNone(refusal(changed(("A dragon has a hoard (number)", "A dragon has a private hoard (number)"))))


if __name__ == "__main__":
    unittest.main()
