"""What happens in an imagined block says nothing about the real values it borrowed."""
import unittest

from englishscript import EnglishError, compile_source


class ImaginedMarks(unittest.TestCase):
    def said(self, source):
        out = []
        compile_source(source).run(out.append)
        return out

    def test_a_real_value_changed_in_the_block_is_real_again_after_it(self):
        source = '''Let fuse be 3.
Let best be 0.
Imagine rest (number):
  Set fuse to 1.
  The answer is fuse.
Set best to fuse.
Say "{best}, {rest}".
'''
        self.assertEqual(self.said(source), ["3, 1"])

    def test_an_imagined_loop_can_go_by_what_it_changes(self):
        source = '''Let fuse be 3.
Imagine rounds (number):
  Let done be 0.
  While fuse is more than 0:
    Subtract 1 from fuse.
    Add 1 to done.
  The answer is done.
Say "{fuse}, {rounds}".
'''
        self.assertEqual(self.said(source), ["3, 3"])

    def test_a_supposed_change_does_not_make_an_imagined_value_real(self):
        source = '''Let guess be 0.
Imagine ideal (number):
  The answer is 5.
Let hope be ideal.
Suppose:
  Set hope to 3.
Set guess to hope.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("An imagined", caught.exception.message)


if __name__ == "__main__":
    unittest.main()
