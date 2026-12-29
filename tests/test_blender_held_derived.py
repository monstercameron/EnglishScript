"""What a waiting "Try" worked out from how things stood cannot be laid over what others did meanwhile."""
import unittest

from englishscript import compile_source

CLASH = ('This "Try" could clash over "T\'s level": something else changed it while the "Try" waited, and the two '
         "changes can't both be kept.")
TANK = ("Use the dynamics library.\nA tank has a level (approximate length) and a flow (approximate speed).\n"
        "Continuously for each tank:\n  Its level changes at its flow.\n"
        "There is a tank called T whose level is 0 metres and whose flow is 1 metre per second.\n")
SIMULATE = "Simulate every tank for 5 seconds with a step of 0.1 seconds."
SHOW = "Wait for 3 seconds.\nSay T's level.\n"


def run(source):
    out = []
    compile_source(source).run(out=out.append, simulated=True)
    return out


def meanwhile(other, held):
    return run(TANK + f"Meanwhile:\n  Wait for 0.5 seconds.\n  {other}\nTry:\n  {held}\n  Wait for 1 second.\n"
               "If that fails:\n  Say the problem.\n" + SHOW)


class Simulated(unittest.TestCase):
    def test_a_level_others_changed_meanwhile_clashes(self):
        for other in ("Set T's level to 100 metres.", "Add 100 metres to T's level.", SIMULATE):
            with self.subTest(other=other):
                alone = run(TANK + other + "\n" + SHOW)
                self.assertEqual(meanwhile(other, SIMULATE), [CLASH, *alone])

    def test_a_level_nobody_else_touched_is_kept(self):
        self.assertEqual(meanwhile("Say 1.", SIMULATE), ["1", *run(TANK + SIMULATE + "\nSay T's level.\n")])

    def test_a_simulation_taken_back_leaves_a_later_set_alone(self):
        held = ("Try:\n    " + SIMULATE + "\n    Fail because \"no\".\n  If that fails:\n    Say the problem.\n"
                "  Set T's level to 7 metres.")
        self.assertEqual(meanwhile("Set T's level to 100 metres.", held),
                         ["no", *run(TANK + "Set T's level to 7 metres.\nSay T's level.\n")])


if __name__ == "__main__":
    unittest.main()
