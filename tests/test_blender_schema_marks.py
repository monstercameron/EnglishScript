import unittest

from englishscript import EnglishError, compile_source

ACCOUNT = """An account has a private balance (money).
There is an account called Main whose balance is $150.
A revision called tier field for account:
"""

PUBLIC = """An account has a balance (money) and a memo (text, if any).
There is an account called Main whose balance is $150.
"""

REQUIRED = PUBLIC + """A revision called memo field for account:
  Make memo required, starting as "none" when nothing.
Install memo field.
"""


def run(source):
    said = []
    compile_source(source).run(out=said.append)
    return said


class AStartingValueChosenByAPrivateProperty(unittest.TestCase):
    CHOSEN = '  Add a {}tier (text) starting as "vip" when its balance is at least $100, otherwise "standard".\n'

    def test_cannot_be_public(self):
        with self.assertRaisesRegex(EnglishError, "would tell what the account's balance is, which is private"):
            compile_source(ACCOUNT + self.CHOSEN.format("") + "Install tier field.\n")

    def test_may_be_private_and_then_stays_private(self):
        with self.assertRaisesRegex(EnglishError, "private tier"):
            compile_source(ACCOUNT + self.CHOSEN.format("private ") + "Install tier field.\n"
                           'Ask the model "{Main\'s tier}" and let r (text) be the reply.\n')

    def test_a_condition_that_cannot_be_read_is_refused_rather_than_taken_as_false(self):
        with self.assertRaisesRegex(EnglishError, "I can't read the condition"):
            compile_source(ACCOUNT + '  Add a tier (text) starting as "vip" when its balance is above $100, '
                           'otherwise "standard".\n')


class ASnapshotFromBeforeARevision(unittest.TestCase):
    def test_cannot_put_the_world_back_across_it(self):
        source = PUBLIC + ('A revision called tier field for account:\n  Add a tier (text) starting as "basic".\n'
                           "Let saved be a snapshot of the world.\nInstall tier field.\nRestore the world to saved.\n")
        with self.assertRaisesRegex(EnglishError, "schema revision changed which properties things have"):
            run(source)

    def test_taken_after_it_still_restores(self):
        source = PUBLIC + ('A revision called tier field for account:\n  Add a tier (text) starting as "basic".\n'
                           "Install tier field.\nLet saved be a snapshot of the world.\n"
                           'Set Main\'s tier to "vip".\nRestore the world to saved.\nSay Main\'s tier.\n')
        self.assertEqual(run(source), ["basic"])


class APropertyARevisionMadeRequired(unittest.TestCase):
    def test_cannot_be_set_to_nothing(self):
        source = REQUIRED + ('Try:\n  Set Main\'s memo to nothing.\nIf that fails:\n  Say "no".\n'
                             'Say Main\'s memo or else "EMPTY".\n')
        self.assertEqual(run(source), ["no", "none"])

    def test_is_given_to_new_things(self):
        source = REQUIRED + ('There is an account called Other whose balance is $1.\n'
                             'Say Other\'s memo or else "EMPTY".\n')
        self.assertEqual(run(source), ["none"])


class AForgettablePropertyARevisionAdds(unittest.TestCase):
    def test_can_be_installed(self):
        source = PUBLIC + ('A revision called tier field for account:\n  Add a forgettable tier (text, if any).\n'
                           'Install tier field.\nSay "ok".\n')
        self.assertEqual(run(source), ["ok"])


if __name__ == "__main__":
    unittest.main()
