import itertools
import unittest

from englishscript.compiler import Compiler, compile_source
from englishscript.lexer import EnglishError


HEADER = "EnglishScript 1.24.\n"


def outcome(source):
    try:
        compile_source(HEADER + source)
    except EnglishError as error:
        return error.message
    return "compiles"


class LibraryOrderTests(unittest.TestCase):
    def test_every_pair_of_libraries_gives_one_answer_in_either_order(self):
        refused = {}
        for first, second in itertools.combinations(Compiler.library_names(), 2):
            with self.subTest(first=first, second=second):
                answers = {outcome(source) for a, b in ((first, second), (second, first))
                           for source in (f"Use the {a} library.\nUse the {b} library.\n",
                                          f"Use the {a} and {b} libraries.\n")}
                self.assertEqual(len(answers), 1, answers)
                if answers != {"compiles"}:
                    refused[first, second] = answers.pop()
        self.assertEqual(refused, {("page", "vulkan"): "The page and vulkan libraries can't be used in one program."})

    def test_the_page_and_system_libraries_each_keep_their_own_path(self):
        program = ('There is a router called Site whose path is "/home".\n'
                   'Say the path of "leaf" under "folder".\nSay Site\'s path.\n')
        for order in ("page and system", "system and page"):
            with self.subTest(order):
                said = []
                compile_source(f"Use the {order} libraries.\n" + program).run(out=said.append)
                self.assertEqual(said[:2], ["folder/leaf", "/home"])

    def test_a_program_still_cannot_give_one_name_both_meanings(self):
        own = "A crumb has a path (text).\n"
        for source in (own + "Use the system library.\n", "Use the system library.\n" + own):
            with self.subTest(source):
                self.assertNotEqual(outcome(source), "compiles")


if __name__ == "__main__":
    unittest.main()
