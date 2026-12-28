import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source


VAULT = '''A token is a single-use record with:
  a code (text).
To spend a token (consuming token):
  Say the token's code.
'''

WASTEFUL = '''This chapter shares only hello.
A token is a single-use record with:
  a code (text).
To waste:
  Let spare be a token whose code is "B".
  Say "kept".
To hello:
  Say "hello".
'''


class SingleUseAcrossChaptersTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name

    def compile(self, chapter, source):
        Path(self.folder, "vault.english").write_text(chapter, encoding="utf-8")
        return compile_source(source, folder=self.folder, name="main.english")

    def test_a_record_used_through_a_chapter_alias_counts_as_used(self):
        output = []
        self.compile(VAULT, '''Use the vault chapter as Vault.
Let ticket be a token whose code is "A".
In Vault, spend ticket.
''').run(output.append)
        self.assertEqual(output, ["A"])

    def test_it_cannot_be_used_again_through_the_alias(self):
        with self.assertRaises(EnglishError) as caught:
            self.compile(VAULT, '''Use the vault chapter as Vault.
Let ticket be a token whose code is "A".
In Vault, spend ticket.
In Vault, spend ticket.
''')
        self.assertIn("used after consumption", caught.exception.message)

    def test_a_private_verb_of_a_chapter_is_checked_too(self):
        with self.assertRaises(EnglishError) as caught:
            self.compile(WASTEFUL, "Use the vault chapter.\nHello.\n")
        self.assertIn('"spare"', caught.exception.message)


if __name__ == "__main__":
    unittest.main()
