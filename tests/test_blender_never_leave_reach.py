"""What may never leave a place can't be reached through a broader kind, nor by a sentence written before the rule."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from englishscript import EnglishError, compile_source

OFFICE = '''A clerk has a rank (number).
A senior clerk is a kind of clerk.
{rule}A desk has a keeper (clerk, if any), some helpers (list of clerks) and a tally (map from clerk to number).
A pen has an owner (clerk, if any).
A clerk holds a pen when the clerk is the pen's owner.
There is a senior clerk called Ann whose rank is 4321.
There is a clerk called Bo whose rank is 5.
There is a desk called Oak.
There is a pen called Bic whose owner is Bo.
'''
RULE = "A senior clerk may never leave the server.\n"
BROAD = {
    "each": "For each clerk:\n  Say the clerk's rank.",
    "a count": "Say the number of clerks.",
    "a total": "Say the total rank of all clerks.",
    "the largest": "Say the largest rank of all clerks.",
    "at least one": 'If at least one clerk is a senior clerk, say "yes".',
    "every": 'If every clerk\'s rank is more than 2, say "yes".',
    "there is": 'If there is a clerk whose rank is more than 9, say "yes".',
    "a list": "For each helper in Oak's helpers:\n  Say the helper's rank.",
    "a property": "If Oak's keeper is not nothing, say Oak's keeper's rank.",
    "a map": "Say the number of entries in Oak's tally.",
    "a role": "To show a clerk:\n  Say the clerk's rank.\nShow Bo.",
    "a verb's answer": "To work out the rate (number) of a clerk:\n  The answer is the clerk's rank.\nSay the rate of Bo.",
}
SEND = '''To inquire:
  Let the status (text) be "no".
  On the tablet:
    Try:
      On the server:
        {step}
          Set the status to "yes".
    If that fails because of a network outage:
      Set the status to "offline".
  Say the status.
Inquire.
'''
VAULT = '''A vault has a code (number).
{early}There is a vault called Prime whose code is 4321.
{use}{late}{end}'''
VAULT_RULE = "A vault may never leave the bank.\n"


def said(source, **options):
    out = []
    compile_source(source, **options).run(out.append)
    return out


class BroaderKinds(unittest.TestCase):
    def test_each_broader_use_is_refused_only_because_of_the_rule(self):
        for what, use in BROAD.items():
            with self.subTest(what):
                said(OFFICE.format(rule="") + use + "\n")
                with self.assertRaisesRegex(EnglishError, "never leave the server|private"):
                    said(OFFICE.format(rule=RULE) + use + "\n")

    def test_a_program_without_a_broader_use_still_runs(self):
        use = "Say Bo's rank.\nAdd 1 to Bo's rank.\nSay Bo's rank.\n"
        self.assertEqual(said(OFFICE.format(rule=RULE) + use), ["5", "6"])

    def test_the_place_itself_may_use_the_broader_kind(self):
        source = OFFICE.format(rule=RULE) + SEND.replace('          Set the status to "yes".', "          Add 1 to Ann's rank.")
        world = compile_source(source.format(step="For each clerk:")).run(lambda text: None)
        self.assertEqual([world.named[name].fields["rank"] for name in ("ann", "bo")], [4323, 5])

    def test_what_the_place_finds_out_cannot_be_sent_back(self):
        for step in ("If at least one clerk is a senior clerk:", "If every clerk's rank is more than 2:",
                     "If the number of clerks is 2:", "If there is a clerk whose rank is more than 9:"):
            with self.subTest(step):
                self.assertEqual(said(OFFICE.format(rule="") + SEND.format(step=step)), ["yes"])
                with self.assertRaises(EnglishError):
                    said(OFFICE.format(rule=RULE) + SEND.format(step=step))

    def test_a_private_value_cannot_be_stored_in_a_plain_thing_and_read_outside(self):
        step = "Set Bo's rank to Ann's rank.\n        If 1 is 1:"
        source = SEND.format(step=step) + "Say Bo's rank.\n"
        self.assertEqual(said(OFFICE.format(rule="") + source), ["yes", "4,321"])
        with self.assertRaises(EnglishError):
            said(OFFICE.format(rule=RULE) + source)


class RulesWrittenLate(unittest.TestCase):
    def test_a_rule_after_a_use_is_never_ignored(self):
        for use, end in (("Say Prime's code.\n", ""), ("To peek:\n  Say Prime's code.\n", "Peek.\n"),
                         ("To work out the key (number):\n  The answer is Prime's code.\n", "Say the key.\n"),
                         ("For each vault:\n  Say the vault's code.\n", "")):
            with self.subTest(use):
                self.assertEqual(said(VAULT.format(early="", use=use, late="", end=end)), ["4,321"])
                for early, late in (("", VAULT_RULE), (VAULT_RULE, "")):
                    with self.assertRaises(EnglishError):
                        said(VAULT.format(early=early, use=use, late=late, end=end))

    def test_the_message_says_where_the_rule_belongs(self):
        with self.assertRaises(EnglishError) as caught:
            said(VAULT.format(early="", use="Say Prime's code.\n", late=VAULT_RULE, end=""))
        self.assertIn('before line 3, which already uses "vault"', caught.exception.message)

    def test_a_rule_after_other_sentences_is_fine(self):
        self.assertEqual(said(VAULT.format(early="", use='Say "hello".\n', late=VAULT_RULE, end='Say "bye".\n')), ["hello", "bye"])

    def test_a_rule_in_a_chapter_used_later_is_never_ignored(self):
        with TemporaryDirectory() as folder:
            Path(folder, "vaults.english").write_text(
                "A vault has a code (number).\nThere is a vault called Prime whose code is 4321.\n", encoding="utf-8")
            Path(folder, "rules.english").write_text("Use the vaults chapter.\n" + VAULT_RULE, encoding="utf-8")
            first, second = "Use the vaults chapter.\nSay Prime's code.\n", "Use the rules chapter.\n"
            self.assertEqual(said(first, folder=folder), ["4,321"])
            for source in (first + second, second + first):
                with self.assertRaises(EnglishError):
                    said(source, folder=folder)


if __name__ == "__main__":
    unittest.main()
