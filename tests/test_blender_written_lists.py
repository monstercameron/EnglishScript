import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from englishscript import _project_inputs, compile_file, compile_source, prove_source, run_source
from englishscript.lexer import EnglishError


DRAGONS = """A dragon has a hoard (money).
There is a dragon called Ash whose hoard is $5.
There is a dragon called Bo whose hoard is $9.
Let the extras be a list of 1 and 2.
"""


def said(source):
    out = []
    run_source(source, out=out.append)
    return out


def loop(heading):
    return f"{DRAGONS}For each {heading}:\n  Say the {heading.split()[0]}.\n"


class WrittenListsInLoops(unittest.TestCase):
    def test_a_written_list_can_be_all_that_a_loop_goes_through(self):
        for heading, expected in (
            ("size in a list of 101 and 300", ["101", "300"]),
            ('word in a list of "a", "b" and "c"', ["a", "b", "c"]),
            ("size in an empty list of numbers", []),
            ("beast in a list of Ash and Bo", ["Ash", "Bo"]),
            ("size at place in a list of 4 and 5", ["4", "5"]),
            ("size in a set of 1, 2 and 2", ["1", "2"]),
            ("size in a list of 1 and 2 at the same time", ["1", "2"]),
            ("size in a list of 1, 2 and 3, at most 2 at a time", ["1", "2", "3"]),
            ("size in (a list of 3, 5 and 8) in reverse order", ["8", "5", "3"]),
        ):
            with self.subTest(heading=heading):
                self.assertEqual(said(loop(heading)), expected)

    def test_more_after_an_unbracketed_list_is_refused_with_the_brackets_to_add(self):
        for rest in ("where the size is more than 1", "in order", "in reverse order"):
            with self.subTest(rest=rest):
                source = loop(f"size in a list of 1, 2 and 3 {rest}")
                with self.assertRaises(EnglishError) as caught:
                    compile_source(source)
                self.assertIn("Put this list in brackets", caught.exception.message)
                said(source.replace("a list of 1, 2 and 3", "(a list of 1, 2 and 3)"))

    def test_a_mistake_in_a_written_list_is_the_one_reported(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(loop('size in a list of 1 and "a"'))
        self.assertIn("all of one kind", caught.exception.message)

    def test_the_prover_reads_it_as_it_reads_a_bracketed_one(self):
        for least, status in ((0, "holds"), (1, "fails")):
            for written in ("a list of 1 and 2", "(a list of 1 and 2)"):
                with self.subTest(least=least, written=written):
                    results = prove_source(
                        f"To check the sizes:\n  Let the tries be 0.\n  For each size in {written}:\n"
                        f"    Each time round, the tries is at least {least}.\n    Add 1 to the tries.\n"
                        "Check the sizes.\n")[0]
                    self.assertEqual([result.status for result in results], [status])


class ProjectTables(unittest.TestCase):
    def test_a_table_read_from_a_resource_is_recorded_and_read_once(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "project.english").write_text(
                "Project Shop.\nVersion 1.0.0.\nThe main program is Main.\nUse the glossary.\n"
                'The offers come from "offers.json".\n', encoding="utf-8")
            (root / "glossary.english").write_text("Glossary.\nA supply is one of paper or pen.\n", encoding="utf-8")
            (root / "offers.json").write_text(json.dumps({"paper": {"price": 3}, "pen": {"price": 2}}), encoding="utf-8")
            table = "The {} give a price (number) for a supply (text):\n  Read from offers.\n"
            (root / "main.english").write_text(
                "Use structured English.\n" + table.format("costs") + table.format("fees")
                + 'Let the fee be the fees for "pen".\nSay the fee\'s price or else 0.\n', encoding="utf-8")
            with patch.object(_project_inputs, "resource", wraps=_project_inputs.resource) as read:
                program = compile_file(root / "main.english")
            self.assertEqual(set(program.compiler.structured.resources), {"offers"})
            self.assertEqual(read.call_count, 1)
            out = []
            program.run(out=out.append)
            self.assertEqual(out, ["2"])


if __name__ == "__main__":
    unittest.main()
