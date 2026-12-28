import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source

CRATE = """A crate has a weight (number), a mass (number) and a verified heft (verified evidence of number, if any).
There is a crate called Amber whose weight is 1 and whose mass is 2.
"""
IMAGINED = "Imagine guess (number):\n  The answer is 9.\nLet the gist be guess.\n"
JUDGED = ('Judge "Is it heavy?" about "stone" and let the hunch (percent) be the chance.\n'
          "Let the gist be the hunch / 10%.\n")
REPORTED = 'Ask "Size?" and let the gist (self-reported evidence of number) be the reply.\n'
CUP = """A cup has a depth (number).
A cup can be full.
There is a cup called Red whose depth is 1.
"""
FAILS = "Let the spare be 5 / (the gist - 9)."
TRIED = "Try:\n  " + FAILS + "\n"
FILL = "To fill:\n  Set the copy to 9.\n"
NOTED = 'If that fails:\n  Say "n".\n'
FULL = "If Red is full:\n  Set the copy to 9.\n"
FAILURES = {
    "in the handler": TRIED + "If that fails:\n  Set the copy to 9.\n",
    "after the check": TRIED + "  Set the copy to 9.\n" + NOTED,
    "a requirement": "Try:\n  Require the gist to be 1.\nIf that fails:\n  Set the copy to 9.\n",
    "a failure under a condition": 'Try:\n  If the gist is 9:\n    Fail because "x".\nIf that fails:\n'
                                   "  Set the copy to 9.\n",
    "a check in a verb": "To see a part (number):\n  Let the spare be 5 / (the part - 9).\nTry:\n  See the gist.\n"
                         "If that fails:\n  Set the copy to 9.\n",
    "a try in a verb": "To see a part (number):\n  Try:\n    Let the spare be 5 / (the part - 9).\n"
                       "  If that fails:\n    Set the copy to 9.\nSee the gist.\n",
    "a value worked out": "To work out the odd (number):\n  The answer is 5 / (the gist - 9).\n"
                          "To work out the even (number):\n  The answer is the odd.\nTry:\n  Let the spare be the even.\n"
                          "If that fails:\n  Set the copy to 9.\n",
    "together": "Try:\n  Together as one change:\n    " + FAILS + "\nIf that fails:\n  Set the copy to 9.\n",
    "a verb in the handler": FILL + TRIED + "If that fails:\n  Fill.\n",
    "a verb after the check": FILL + TRIED + "  Fill.\n" + NOTED,
    "put back": "Try:\n  Set the copy to 9.\n  " + FAILS + "\n" + NOTED,
    "put back from a verb": FILL + "Try:\n  Fill.\n  " + FAILS + "\n" + NOTED,
    "an adjective put back": CUP + "Try:\n  Now Red is full.\n  " + FAILS + "\n" + NOTED + FULL,
    "an adjective": CUP + TRIED + "If that fails:\n  Now Red is full.\n" + FULL,
    "something made": CUP + TRIED + "If that fails:\n  There is a new cup whose depth is 2.\n"
                      "If the number of cups is 2:\n  Set the copy to 9.\n",
    "a reaction to it": CUP + "Whenever a cup becomes full:\n  Set the copy to 9.\n" + TRIED
                        + "If that fails:\n  Now Red is full.\n",
    "a reaction that fails": CUP + "Whenever a cup becomes full:\n  " + FAILS + "\nTry:\n  Now Red is full.\n"
                             "If that fails:\n  Set the copy to 9.\n",
    "leaving in the handler": "To fill:\n  Try:\n    " + FAILS + "\n  If that fails:\n    Stop.\n"
                              "  Set the copy to 9.\nFill.\n",
    "trying again": "Try up to 3 times:\n  " + FAILS + "\n  Set the copy to 9.\n" + NOTED,
}
HANDLED = {
    "nothing kept": "Set the copy to 9.\n" + TRIED + NOTED,
    "handled within a reaction": CUP + "Whenever a cup becomes full:\n  Try:\n    " + FAILS + '\n  If that fails:\n'
                                 '    Say "n".\nTry:\n  Now Red is full.\nIf that fails:\n  Set the copy to 9.\n',
    "handled within": "Try:\n  Try:\n    " + FAILS + '\n  If that fails:\n    Say "n".\nIf that fails:\n'
                      "  Set the copy to 9.\n",
}
HEFT = "Establish Amber's verified heft using the copy.\n"
WEIGHT = "Set Amber's weight to the copy.\n"
OF_FAILURES = {
    "report": (REPORTED, "", HEFT, "self-reported"),
    "opinion": (JUDGED, "No model's opinion alone may establish a crate's weight.\n", WEIGHT, "opinion"),
    "imagined": (IMAGINED, "", WEIGHT, "imagined"),
}


def indented(text):
    return "".join(f"  {line}\n" for line in text.splitlines())


def program(mark, way, marked):
    reads, rule, sink, _ = OF_FAILURES[mark]
    if not marked:
        reads = reads.replace("the gist", "the marked") + "Let the gist be 9.\n"
    return CRATE + reads + rule + "Let the copy be 1.\n" + way + sink


class WhetherItFailed(unittest.TestCase):
    """That a sentence failed, or didn't, tells about what it read. Whoever goes on after that knows it too."""

    def runs(self, source):
        out = []
        compile_source(source).run(out.append, simulated=True, seed=1, ask=lambda question: "9",
                                   judge=lambda *asked: 0.9)
        return out

    def test_it_is_followed(self):
        for mark, (_, _, _, says) in OF_FAILURES.items():
            for name, way in FAILURES.items():
                with self.subTest(name, mark=mark):
                    with self.assertRaisesRegex(EnglishError, says):
                        compile_source(program(mark, way, True))
                    self.runs(program(mark, way, False))

    def test_a_failure_that_tells_nobody_is_no_mark(self):
        for mark in ("report", "opinion"):
            for name, way in HANDLED.items():
                with self.subTest(name, mark=mark):
                    compile_source(program(mark, way, True))

    def test_the_claim_itself(self):
        certify = "  Establish Amber's verified heft using 9.\n"
        verb = "To certify:\n" + certify
        ways = {
            "handler": TRIED + "If that fails:\n" + certify,
            "after": TRIED + certify + NOTED,
            "verb": verb + TRIED + "If that fails:\n  Certify.\n",
            "verb after": verb + TRIED + "  Certify.\n" + NOTED,
            "held verb": verb + "Let the job be the verb certify.\n" + TRIED + "If that fails:\n  Perform the job.\n",
            "reaction": CUP + "Whenever a cup becomes full:\n" + certify + TRIED + "If that fails:\n  Now Red is full.\n",
            "reaction in a branch": CUP + "Whenever a cup becomes full:\n" + certify
                                    + "If the gist is 9:\n  Now Red is full.\n",
            "reaction to a value": CUP + "Whenever a cup's depth changes:\n" + certify + "Set Red's depth to the gist.\n",
        }
        for name, way in ways.items():
            for reads, says in ((REPORTED, "self-reported"), (JUDGED, "opinion|a judge")):
                with self.subTest(name, says=says):
                    with self.assertRaisesRegex(EnglishError, says):
                        compile_source(CRATE + reads + way)
                    self.runs(CRATE + "Let the gist be 9.\n" + way)

    def test_a_person_can_stand_behind_it(self):
        people = "A reviewer is a kind of thing.\nThere is a reviewer called Sam.\n"
        way = ("Acting as Sam:\n" + indented(TRIED + "If that fails:\n  Establish Amber's verified heft using 9{}.\n"))
        for reads in (REPORTED, JUDGED):
            with self.subTest(reads):
                with self.assertRaises(EnglishError):
                    compile_source(people + CRATE + reads + way.format(""))
                self.runs(people + CRATE + reads + way.format(", confirmed by Sam"))

SPANISH = {
    "worked out": "  La respuesta es numero.\n",
    "a condition": "  Si numero es 9:\n    La respuesta es 9.\n  Si no:\n    La respuesta es 1.\n",
    "a failure": '  Sea copia (número) igual a 1.\n  Intente:\n    Si numero es 9:\n      Falle porque "x".\n'
                 "  Si eso falla:\n    Fije copia a 9.\n  La respuesta es copia.\n",
    "a loop": "  Sea copia (número) igual a 0.\n  Sea bolsa (lista de números) igual a una lista de numero.\n"
              "  Para cada parte en bolsa:\n    Fije copia a parte.\n  La respuesta es copia.\n",
    "a map": "  Sea mapa (mapa de texto a número) igual a un mapa vacío de texto a número.\n"
             '  Fije la entrada para "a" en mapa a numero.\n  La respuesta es la entrada para "a" en mapa o si no 1.\n',
}


class ASpanishChapter(unittest.TestCase):
    """A chapter in Spanish hands a mark on like any other."""

    def test_it_is_followed(self):
        way = "Set the copy to the doble of the gist.\n"
        with tempfile.TemporaryDirectory() as folder:
            for name, body in SPANISH.items():
                Path(folder, "doble.english").write_text(
                    "Este capítulo está escrito en español.\nPara calcular el doble (número) de un numero (número):\n"
                    + body, encoding="utf-8")
                for mark, (_, _, _, says) in OF_FAILURES.items():
                    with self.subTest(name, mark=mark):
                        with self.assertRaisesRegex(EnglishError, says):
                            compile_source("Use the doble chapter.\n" + program(mark, way, True), folder=folder)
                        if mark == "report" and name not in ("a condition", "a failure"):
                            continue
                        compile_source("Use the doble chapter.\n" + program(mark, way, False), folder=folder).run(
                            [].append, simulated=True, seed=1, ask=lambda question: "9", judge=lambda *asked: 0.9)


if __name__ == "__main__":
    unittest.main()
