import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript.native.c_program import build_c_program, emit_c_program


HAS_COMPILER = bool(shutil.which("cc") or shutil.which("clang") or shutil.which("gcc") or shutil.which("zig"))


def _run_both(source, name="prog.english"):
    with tempfile.TemporaryDirectory(prefix="es-rx-") as tmp:
        folder = Path(tmp)
        src = folder / name
        src.write_text(source.lstrip("\n"), encoding="utf-8", newline="\n")
        program = compile_source(src.read_text(encoding="utf-8"), name=str(src))
        exe = folder / "prog"
        build_c_program(program, exe, source_name=str(src), optimize="O1")
        py = subprocess.run([sys.executable, "-m", "englishscript", str(src)],
                            capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30)
        cc = subprocess.run([str(exe)],
                            capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30)
        return (py.stdout, py.stderr, py.returncode), (cc.stdout, cc.stderr, cc.returncode)


def _generate_random_program(seed):
    rng = random.Random(seed)
    lines = [
        "A mood is one of calm, alert or frantic.",
        "A unit has a score (number), a bonus (number), a tag (text, if any) and a mood (mood).",
        "A unit can be active.",
        "A unit can be marked.",
        "A unit can be guarded.",
        "Let cutoff be 5.",
        "A unit is low when its score is less than 3.",
        "A unit is weak when its score is less than cutoff.",
        "No two units may have the same tag.",
        "Let log count be 0.",
        'There is a unit called Alpha whose score is 4 and whose bonus is 0 and whose tag is "t1" and whose mood is calm.',
        'There is a unit called Beta whose score is 6 and whose bonus is 0 and whose tag is "t2" and whose mood is calm.',
        'There is a unit called Gamma whose score is 2 and whose bonus is 0 and whose mood is alert.',
    ]
    units = ["Alpha", "Beta", "Gamma"]
    moods = ["calm", "alert", "frantic"]

    if rng.random() < 0.7:
        lines += [
            "Keep each unit's bonus as its score * 2.",
        ]
    if rng.random() < 0.7:
        lines += [
            "Keep each unit guarded when the unit is not low.",
        ]

    rx_choices = [
        [
            "Whenever a unit becomes low:",
            '  Say "low:{the unit}:{the unit\'s score}".',
            "  Add 1 to log count.",
            "  If the unit's score is less than 0:",
            '    Fail because "too low".',
        ],
        [
            "Whenever a unit becomes not low:",
            '  Say "ok:{the unit}:{the unit\'s score}".',
            "  Now the unit is marked.",
        ],
        [
            "Whenever a unit becomes marked:",
            '  Say "marked:{the unit}".',
            "  Add 1 to log count.",
        ],
        [
            "Whenever a unit becomes weak:",
            '  Say "cut:{the unit}".',
            "  Now the unit is active.",
        ],
        [
            "Whenever a unit's score changes:",
            '  Say "chg:{the unit}:{the unit\'s score}".',
        ],
        [
            "Whenever Alpha becomes active or Beta becomes active:",
            '  Say "act:{the unit}".',
        ],
        [
            "Whenever a unit's mood becomes frantic:",
            '  Say "frantic:{the unit}".',
            "  Now the unit is marked.",
        ],
        [
            "Whenever a unit becomes guarded:",
            '  Say "guarded:{the unit}".',
        ],
    ]
    picked = rng.sample(rx_choices, rng.randint(3, 6))
    for block in picked:
        lines.extend(block)

    if rng.random() < 0.8:
        lines += [
            "Whenever everything has settled:",
            '  Say "settled:{log count}:{Alpha\'s bonus}:{Beta\'s bonus}".',
        ]

    def random_action(indent, allow_fail=True):
        u = rng.choice(units)
        kind = rng.choice(["score", "adj", "mood", "cutoff", "tag", "fail"])
        if kind == "score":
            delta = rng.choice([-6, -3, -1, 2, 4, 7])
            return [f"{indent}Set {u}'s score to {u}'s score + {delta}."]
        if kind == "adj":
            adj = rng.choice(["active", "marked"])
            neg = rng.choice(["", "not "])
            return [f"{indent}Now {u} is {neg}{adj}."]
        if kind == "mood":
            return [f"{indent}Set {u}'s mood to {rng.choice(moods)}."]
        if kind == "cutoff":
            return [f"{indent}Set cutoff to {rng.randint(-1, 10)}."]
        if kind == "tag":
            tag = rng.choice(['"t1"', '"t2"', '"t3"', '"t4"', "nothing"])
            return [f"{indent}Set {u}'s tag to {tag}."]
        if allow_fail and rng.random() < 0.5:
            return [f'{indent}Fail because "planned".']
        return [f"{indent}Add 1 to log count."]

    for _ in range(rng.randint(6, 12)):
        if rng.random() < 0.45:
            lines.append("Try:")
            for _ in range(rng.randint(1, 3)):
                lines.extend(random_action("  ", allow_fail=True))
            lines.append("If that fails:")
            lines.append('  Say "caught:{the problem}".')
            if rng.random() < 0.4:
                lines.append("Either way:")
                lines.append('  Say "either:{log count}".')
        else:
            lines.append("Try:")
            lines.extend(random_action("  ", allow_fail=False))
            lines.append("If that fails:")
            lines.append('  Say "err:{the problem}".')

    lines.append('Say "end:{log count}|{Alpha\'s score}|{Alpha\'s bonus}|{Beta\'s score}|{Beta\'s bonus}|{Gamma\'s score}|{Gamma\'s bonus}".')
    return "\n".join(lines) + "\n"


@unittest.skipUnless(HAS_COMPILER, "A local C compiler is required")
class TestNativeProgramReactions(unittest.TestCase):
    def assertMatches(self, source, name="prog.english"):
        py, cc = _run_both(source, name=name)
        self.assertEqual(cc, py)

    def test_no_reaction_overhead_for_plain_programs(self):
        source = """
A box has a size (number).
There is a box called B whose size is 1.
Set B's size to 5.
Say B's size.
"""
        program = compile_source(source, name="plain.english")
        c_source = emit_c_program(program, "plain.english")
        for symbol in ("es_noting", "es_react", "es_settle", "es_changed", "es_reactions_init", "es_add_unique_rule"):
            self.assertNotIn(symbol, c_source)

    def test_whenever_kind_named_stored_worked_out_and_or(self):
        self.assertMatches("""
A knight has a purse (money).
A knight can be sworn.
A knight can be ready.
A knight can be alarmed.
A knight is broke when its purse is $0.
There is a knight called Gawain whose purse is $30.
There is a knight called Robin whose purse is $20.

Whenever a knight becomes broke:
  Say "broke:{the knight}".

Whenever a knight becomes not broke:
  Say "solvent:{it}".

Whenever Gawain becomes sworn:
  Say "gawain-sworn:{Gawain}".

Whenever Gawain becomes not sworn:
  Say "gawain-unsworn:{its name}".

Whenever a knight becomes ready or a knight becomes alarmed:
  Say "alert:{the knight}".

Whenever Gawain becomes not ready or Robin becomes not ready:
  Say "down:{it}".

Subtract $20 from Robin's purse.
Add $5 to Robin's purse.
Now Gawain is sworn.
Now Robin is sworn.
Now Gawain is not sworn.
Now Gawain is ready.
Now Robin is alarmed.
Now Gawain is not ready.
""")

    def test_order_nested_flip_back_removal_and_stop(self):
        self.assertMatches("""
Let poverty line be $10.
A knight has a purse (money).
A knight is poor when its purse is less than poverty line.
A knight can be pitied.
There is a knight called Gawain whose purse is $300.
There is a knight called Robin whose purse is $20.

Whenever a knight becomes poor:
  Say "poor1:{the knight}".
  Now the knight is pitied.
  If the knight is Robin:
    Stop.
  Say "after-stop:{the knight}".

Whenever a knight becomes pitied:
  Say "pitied:{the knight}".

Whenever a knight becomes poor:
  Say "poor2:{the knight}".

Set poverty line to $500.
""")

        self.assertMatches("""
Let line be $10.
A knight has a purse (money).
A knight is poor when its purse is less than line.
There is a knight called Gawain whose purse is $50.
There is a knight called Robin whose purse is $20.

Whenever a knight becomes poor:
  Say "poor:{the knight}".
  If the knight is Gawain:
    Remove Robin.

Set line to $100.
Say "left={the number of knights}".
""")

        self.assertMatches("""
A knight has a purse (money).
A knight is broke when its purse is $0.
There is a knight called Robin whose purse is $10.

Whenever a knight becomes broke:
  Say "first:{the knight}".
  Add $5 to the knight's purse.

Whenever a knight becomes broke:
  Say "second:{the knight}:{the knight's purse}".

Set Robin's purse to $0.
""")

    def test_property_changes_and_choice_triggers_and_subkind_focus(self):
        self.assertMatches("""
A level is one of low or high.
An order has a price (money), a tax (money) and a level (level).
Whenever an order's price changes:
  Set the order's tax to 10% of the order's price.
  Say "tax:{the order's tax}".
Whenever an order's level becomes high:
  Say "high:{the order}".
Whenever an order's level becomes not high:
  Say "not-high:{the order}".
There is an order called Alpha whose price is $10 and whose tax is $0 and whose level is low.
Add $10 to Alpha's price.
Set Alpha's level to high.
Set Alpha's level to low.
""")

        self.assertMatches("""
Let limit be 5.
An animal has an energy (number).
An animal is tired when its energy is less than 5.
An animal is weary when its energy is less than limit.
A dog is a kind of animal.
There is a dog called Fido whose energy is 10.
Whenever an animal becomes tired:
  Say "tired:{the animal}".
Whenever an animal becomes weary:
  Say "weary:{the animal}".
Set Fido's energy to 2.
""")

    def test_reaction_limit_circle_and_unrecoverable(self):
        self.assertMatches("""
A counter has a value (number).
There is a counter called Tick whose value is 0.
Whenever a counter's value changes:
  Add 1 to the counter's value.
Set Tick's value to 1.
""")

        self.assertMatches("""
A counter has a value (number).
There is a counter called Tick whose value is 0.
Whenever a counter's value changes:
  Add 1 to the counter's value.
Try:
  Set Tick's value to 1.
If that fails:
  Say "recovered".
Either way:
  Say "either".
""")

        self.assertMatches("""
A lamp has a power (number).
A lamp can be lit.
There is a lamp called Torch whose power is 1.

Whenever Torch becomes lit:
  Now Torch is not lit.

Whenever Torch becomes not lit:
  Now Torch is lit.

Now Torch is lit.
""")

        self.assertMatches("""
A lamp has a power (number).
A lamp can be lit.
There is a lamp called Torch whose power is 1.

Whenever Torch becomes lit:
  Now Torch is not lit.

Whenever Torch becomes not lit:
  Now Torch is lit.

Try:
  Now Torch is lit.
If that fails:
  Say "recovered".
Either way:
  Say "either".
""")

        self.assertMatches("""
A lamp has a power (number).
A lamp can be lit.
A lamp can be warm.
There is a lamp called Torch whose power is 1.
Whenever Torch becomes warm:
  Now Torch is lit.
Whenever Torch becomes lit:
  Now Torch is not lit.
Whenever Torch becomes not lit:
  Now Torch is lit.
Now Torch is warm.
""")

    def test_reaction_error_traces_and_try_rollback(self):
        self.assertMatches("""
A knight has a purse (money).
A knight is broke when its purse is $0.
There is a knight called Robin whose purse is $20.
There is a knight called Gawain whose purse is $300.

Whenever a knight becomes broke:
  Say "seen:{the knight}".
  If the knight is Gawain:
    Fail because "Gawain refuses.".

Try:
  Set Robin's purse to $0.
  Set Gawain's purse to $0.
  Say "unreachable".
If that fails:
  Say "caught:{the problem}".
Say "{Robin's purse}|{Gawain's purse}".
""")

        self.assertMatches("""
A card has a label (text).
A card can be flagged.
There is a card called Task whose label is "x".
Whenever a card becomes flagged:
  Fail because "rx boom".
To flag a card:
  Now the card is flagged.
Flag Task.
""")

        self.assertMatches("""
A card has a label (text).
A card can be a1.
A card can be a2.
There is a card called Task whose label is "x".
Whenever a card becomes a1:
  Now the card is a2.
Whenever a card becomes a2:
  Fail because "nested boom".
Now Task is a1.
""")

    def test_keep_properties_adjectives_chains_rules_and_rounds(self):
        self.assertMatches("""
A box has a base (number), a doubled (number) and a quad (number).
There is a box called Chest whose base is 3 and whose doubled is 0 and whose quad is 0.

Keep each box's doubled as its base * 2.
Keep each box's quad as its doubled * 2.
Say "{Chest's doubled}|{Chest's quad}".
Set Chest's base to 5.
Say "{Chest's doubled}|{Chest's quad}".

A dial has a reading (number).
There is a dial called Main whose reading is 0.
Keep Main's reading as 77.
Let ref be Main.
Set ref's reading to 1.
Say Main's reading.
""")

        self.assertMatches("""
A card has a title (text).
A card can be done.
A card can be open.
There is a card called Task whose title is "Ship".

Whenever a card becomes open:
  Say "opened:{the card}".

Whenever a card becomes not open:
  Say "closed:{the card}".

Keep each card open when the card is not done.
Say whether (Task is open).
Now Task is done.
Say whether (Task is open).
Now Task is not done.
Say whether (Task is open).
""")

        self.assertMatches("""
A meter has a raw (number) and a total (number).
A meter's total is never less than 0.
There is a meter called M whose raw is 20 and whose total is 10.
Keep each meter's total as its raw - 10.
Set M's raw to 5.
""")

        self.assertMatches("""
EnglishScript 1.13.
A box has a size (number).
There is a box called B whose size is 1.
Keep each box's size as its size + 1.
""")

        self.assertMatches("""
EnglishScript 1.13.
A dial has a reading (number).
There is a dial called Left whose reading is 0.
There is a dial called Right whose reading is 0.
Keep Left's reading as Right's reading + 1.
Keep Right's reading as Left's reading + 1.
""")

        self.assertMatches("""
A card has a label (text).
A card can be done.
A card can be open.
There is a card called Task whose label is "x".
Whenever a card becomes open:
  Fail because "boom".
Keep each card open when the card is not done.
""")

        self.assertMatches("""
A card has a label (text).
A card can be done.
A card can be open.
There is a card called Task whose label is "x".
Now Task is done.
Keep each card open when the card is not done.
Whenever a card becomes open:
  Fail because "boom".
Now Task is not done.
""")

    def test_settled_blocks_and_traces_and_try(self):
        self.assertMatches("""
A meter has a raw (number) and a total (number).
There is a meter called M whose raw is 1 and whose total is 0.

Keep each meter's total as its raw * 10.

Whenever everything has settled:
  Say "settled1:{M's total}".

Whenever everything has settled:
  Say "settled2:{M's total}".

Say "quiet".
Repeat 3 times:
  Add 1 to M's raw.
Try:
  Set M's raw to 99.
  Fail because "abort".
If that fails:
  Say "caught:{M's raw}:{M's total}".
""")

        self.assertMatches("""
A card has a label (text).
A card can be flagged.
There is a card called Task whose label is "x".
Whenever a card becomes flagged:
  Fail because "rx boom".
Whenever everything has settled:
  Now Task is flagged.
Let x be 0.
Set x to 1.
""")

        self.assertMatches("""
Let counter be 0.
Whenever everything has settled:
  Fail because "settled failure".
Try:
  Add 1 to counter.
If that fails:
  Say "should-not-catch".
""")

    def test_unique_rules_create_change_remove_subkind_and_try(self):
        self.assertMatches("""
A ticket has a code (text, if any) and a priority (number).
A ticket's priority is never less than 0.
No two tickets may have the same code.

There is a ticket called T1 whose code is "A" and whose priority is 1.
There is a ticket called T2 whose code is nothing and whose priority is 2.
There is a ticket called T3 whose code is nothing and whose priority is 3.

Try:
  There is a new ticket called "Dup" whose code is "A" and whose priority is 1.
If that fails:
  Say "create:{the problem}".

Try:
  Set T2's code to "A".
If that fails:
  Say "change:{the problem}".

Remove T1.
Set T2's code to "A".
Say "reused:{T2's code}".

Try:
  Set T3's code to "B".
  Fail because "rollback".
If that fails:
  Say "rolled:{T3's code}".

Set T2's code to "B".
Say "after-rollback:{T2's code}".
""")

        self.assertMatches("""
A badge has a code (text).
There is a badge called B1 whose code is "X".
There is a badge called B2 whose code is "X".
No two badges may have the same code.
""")

    def test_a_kept_value_keeps_a_subkinds_rule(self):
        for goal in (2, 7):
            with self.subTest(goal=goal):
                self.assertMatches(f"""
A creature has a health (number) and a goal (number).
A knight is a kind of creature.
A knight's health is never less than 5.
There is a knight called Ada whose goal is 9 and whose health is 9.
Keep each creature's health as the creature's goal.
Set Ada's goal to {goal}.
Say Ada's health.
""")

    def test_seeded_random_reactive_programs(self):
        for seed in range(1, 21):
            with self.subTest(seed=seed):
                source = _generate_random_program(seed)
                self.assertMatches(source, name=f"seed_{seed}.english")


if __name__ == "__main__":
    unittest.main()
