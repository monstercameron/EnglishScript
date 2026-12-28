"""Inside "Acting as", a step can be undone by someone who is allowed every governed call the step made."""

import unittest

from englishscript import compile_source

HEAD = '''A keeper is a kind of thing.
A keeper has a private rank (number).
A keeper starts with a rank of 0.
A visitor is a kind of thing.
A ferry has a berth (number).
A ferry can be sailing.
A ferry can be docked.
There is a keeper called Ines.
There is a visitor called Tom.
There is a ferry called Puffin whose berth is 1.
Now Puffin is docked.
'''
SEND = '''To send Puffin out as a keeper:
  Now Puffin is sailing.
  Now Puffin is not docked.
'''
ONLY_KEEPERS = "Only a keeper may send Puffin out.\n"
DONE = '''Acting as Ines:
  Do as a step called "s":
    Send Puffin out as Ines.
'''
PAY = '''A helper is a kind of thing.
There is a helper called Bo.
To pay a total (money):
  This verb spends the total.
  Now Puffin is sailing.
Only a keeper may pay.
Acting as Ines:
  Authorize Bo on behalf of Ines to pay up to $5.
Acting as Bo:
  Do as a step called "s":
    Pay $5.
'''
NO = "I can't undo the step called \"s\", because "


def attempt(who):
    return f'''Try:
  Acting as {who}:
    Undo the step called "s".
  Say "undone".
If that fails:
  Say the problem.
Say whether Puffin is sailing.
'''


def said(source):
    out = []
    compile_source(HEAD + source).run(out.append, simulated=True, seed=1)
    return out


class UndoWhileActing(unittest.TestCase):
    def test_the_one_who_did_it(self):
        self.assertEqual(said(SEND + ONLY_KEEPERS + DONE + attempt("Ines")), ["undone", "no"])

    def test_someone_who_may_not_make_the_call(self):
        self.assertEqual(said(SEND + ONLY_KEEPERS + DONE + attempt("Tom") + attempt("Ines")),
                         [NO + "Tom is not allowed to send puffin out.", "yes", "undone", "no"])

    def test_a_step_written_inside_the_governed_verb(self):
        source = '''To send Puffin out as a keeper:
  Do as a step called "s":
    Now Puffin is sailing.
Only a keeper may send Puffin out.
Acting as Ines:
  Send Puffin out as Ines.
'''
        self.assertEqual(said(source + attempt("Tom") + attempt("Ines")),
                         [NO + "Tom is not allowed to send puffin out.", "yes", "undone", "no"])

    def test_a_condition_is_asked_of_the_world_as_the_undo_leaves_it(self):
        rule = "Only a keeper may send Puffin out when Puffin is docked.\n"
        self.assertEqual(said(SEND + rule + DONE + attempt("Ines") + "Say whether Puffin is docked.\n"),
                         ["undone", "no", "yes"])

    def test_a_rule_on_the_verb_that_undoes(self):
        source = SEND + ONLY_KEEPERS + '''To call Puffin back as a keeper:
  Undo the step called "s".
Only a keeper may call Puffin back.
''' + DONE + '''Try:
  Acting as Tom:
    Call Puffin back as Ines.
If that fails:
  Say the problem.
Acting as Ines:
  Call Puffin back as Ines.
Say whether Puffin is sailing.
'''
        self.assertEqual(said(source), ["Tom is not allowed to call puffin back.", "no"])

    def test_a_change_no_rule_governs(self):
        source = '''Acting as Ines:
  Do as a step called "s":
    Now Puffin is sailing.
'''
        self.assertEqual(said(source + attempt("Tom")), ["undone", "no"])

    def test_undoing_spends_none_of_a_delegated_limit(self):
        after = "Acting as Bo:\n  Pay $5.\nSay whether Puffin is sailing.\n"
        self.assertEqual(said(PAY + attempt("Bo") + after), ["undone", "no", "yes"])

    def test_an_authorization_taken_back_since(self):
        revoke = "Acting as Ines:\n  Revoke Bo's authorization from Ines to pay.\n"
        self.assertEqual(said(PAY + revoke + attempt("Bo")), [NO + "Bo is not allowed to pay.", "yes"])

    def test_a_private_rule_is_not_asked(self):
        send = SEND.replace("as a keeper:", "as a chosen keeper (keeper):")
        rule = "Only a keeper may send Puffin out when the chosen keeper's rank is 0.\n"
        self.assertEqual(said(send + rule + DONE + attempt("Ines")),
                         [NO + "who may send puffin out depends on private information.", "yes"])


if __name__ == "__main__":
    unittest.main()
