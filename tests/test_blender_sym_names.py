import dataclasses
import importlib
import pkgutil
import re
import sys
import unittest

import englishscript
from englishscript import _sym_names
from englishscript.compiler import prove_source
from englishscript.prover import SOpaque, SVar, rename_sym_roles


def node_classes():
    for module in pkgutil.iter_modules(englishscript.__path__):
        if module.name.startswith("_") and module.name != "__main__" or module.name in ("compiler", "prover"):
            importlib.import_module("englishscript." + module.name)
    found = {}
    for name, module in list(sys.modules.items()):
        if name.startswith("englishscript"):
            for word, value in vars(module).items():
                if (isinstance(value, type) and dataclasses.is_dataclass(value) and value.__module__ == name
                        and re.match(r"S[A-Z]", word)):
                    found[word] = value
    return found


def built(kind, **given):
    node = object.__new__(kind)
    for field in dataclasses.fields(kind):
        object.__setattr__(node, field.name, given.get(field.name))
    return node


class EveryNodeSaysWhatItHolds(unittest.TestCase):
    def test_every_node_and_field_is_declared(self):
        classes = node_classes()
        self.assertEqual(sorted(classes), sorted(_sym_names.NODES))
        for name, kind in classes.items():
            with self.subTest(name):
                self.assertEqual({field.name for field in dataclasses.fields(kind)}, set(_sym_names.NODES[name]))

    def test_every_place_that_holds_a_name_is_renamed(self):
        for word, kind in node_classes().items():
            for field, how in _sym_names.NODES[word].items():
                before, after = {
                    "name": ("ship", "other"),
                    "names": (("ship", "crew"), ("other", "crew")),
                    "aim": (("var", "ship", "number"), ("var", "other", "number")),
                    "first": ((("ship", "number"),), (("other", "number"),)),
                    "part": ((SVar("ship", "ship", "number"),), (SVar("other", "other", "number"),)),
                }.get(how, (None, None))
                if how in ("part", "name", "names", "aim", "first"):
                    with self.subTest(node=word, field=field):
                        made = rename_sym_roles(built(kind, **{field: before}), {"ship": "other"})
                        self.assertEqual(getattr(made, field), after)

    def test_what_is_not_declared_cannot_be_told(self):
        @dataclasses.dataclass(frozen=True)
        class SNewThing:
            slot: str

        made = rename_sym_roles((SNewThing("ship"),), {"ship": "other"})
        self.assertIsInstance(made, SOpaque)


CARRIED = """Use the random library.
Let score be 0.
Consider these possibilities:
  Possibility "One":
    Draw a whole number from 1 to 1 and let pick be the result.
    Set score to pick.
  Possibility "Two":
    Draw a whole number from 9 to 9 and let pick be the result.
    Set score to pick.
Carry out the possibility with the smallest pick.
Say score.
In every case, score is at most 0.
"""

WAYS = """It is undecided how to work out the pause (number) for a ship (number):
  By the end, the answer is the ship.
  By the bell, use the ship.
  By the swell, use the ship + 1.
Until decided, if they disagree:
  Say "ask".
Let the ship be 1.
Say the pause for 9.
"""

PASSED = """To note a part (number):
  By the end, the part is at most 5.
  Say the part.
Let the part be 3.
Let act be the verb note.
Perform act with 9.
"""

STRANDS = """To lower a ship (number):
  This verb works only when the ship is at least 0.
  Say the ship.
Let the ship be 3.
At the same time:
  Lower -1.
  Lower 2.
"""


class ARoleWithTheNameOfAVariable(unittest.TestCase):
    def test_a_false_promise_is_not_accepted(self):
        for name, source in (("consider", CARRIED), ("ways", WAYS), ("passed verb", PASSED), ("strands", STRANDS)):
            with self.subTest(name):
                self.assertIn("fails", {result.status for result in prove_source(source)[0]})


if __name__ == "__main__":
    unittest.main()
