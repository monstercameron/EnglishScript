import gc
import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError
from englishscript.runtime import COMPILING_COLLECTION, unhurried_collection


class CollectionWhileCompiling(unittest.TestCase):
    def setUp(self):
        self.addCleanup(gc.set_threshold, *gc.get_threshold())

    def test_the_setting_is_put_back_after_a_program_is_read_or_refused(self):
        gc.set_threshold(701, 9, 8)
        compile_source('Say "hello".\n')
        self.assertEqual(gc.get_threshold(), (701, 9, 8))
        with self.assertRaises(EnglishError):
            compile_source("Say nonsense words here.\n")
        self.assertEqual(gc.get_threshold(), (701, 9, 8))

    def test_it_collects_less_often_inside(self):
        gc.set_threshold(701, 9, 8)
        with unhurried_collection():
            self.assertEqual(gc.get_threshold()[0], COMPILING_COLLECTION)

    def test_a_setting_that_is_off_or_already_slower_is_left_alone(self):
        for chosen in (0, COMPILING_COLLECTION * 5):
            gc.set_threshold(chosen, 9, 8)
            with unhurried_collection():
                self.assertEqual(gc.get_threshold()[0], chosen)


if __name__ == "__main__":
    unittest.main()
