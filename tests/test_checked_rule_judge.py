import unittest

from englishscript import EnglishError, compile_source, prove_source
from englishscript._checked_rules import CheckedRuleEvidence
from englishscript._distill import (
    ConfirmationAuthority,
    DistillationDriftPolicy,
    DistillationPolicy,
    FieldCondition,
    RuleProposal,
)

KEY = {"reviewer": b"r" * 32}
CLASSIFY = """A department is one of billing, engineering or support.
To classify a subject (text), giving (department):
  This verb may use checked rules.
  This verb changes nothing.
  This verb may ask a judge.
  Try:
    Judge "Which department?" about the subject and let verdict (department) be the verdict.
    The answer is verdict.
  If that fails:
    The answer is support.
"""
ADMIT = 'Admit the checked rule "invoice route" for classify.\n'


def evidence(source=CLASSIFY, answer="The answer is billing.", sample_every=2):
    slot = compile_source(source).run(out=lambda _: None)._checked_rule_fallback_slots["classify"]
    authority = ConfirmationAuthority("reviewer", KEY["reviewer"])

    def rows(kind, count):
        return [authority.confirm(f"{kind}-{at}", {"subject": f"{kind} invoice {at}"}, "billing") for at in range(count)]

    proposal = RuleProposal(answer, FieldCondition("subject", "contains", "invoice"))
    return CheckedRuleEvidence(
        authority.seal_dataset(slot, "training", rows("seen", 3)),
        authority.seal_dataset(slot, "holdout", rows("held", 2), proposal=proposal),
        proposal,
        DistillationPolicy(minimum_support=3, minimum_held_out_matches=2, maximum_latency_ms=1000),
        DistillationDriftPolicy(sample_every=sample_every, maximum_samples=8, maximum_disagreements=0),
        dict(KEY),
    )


def classify(*subjects):
    lines = []
    for at, subject in enumerate(subjects):
        name = ("first", "second", "third", "fourth")[at]
        lines.append(f'Classify "{subject}" and let {name} be the result.\nSay {name}.\n')
    return "".join(lines)


class JudgeFallbackTests(unittest.TestCase):
    def run_program(self, source, verdict, **options):
        output, asked = [], []

        def judge(_question, subject, choices, _meanings):
            asked.append(subject)
            return {choice: float(choice == verdict) for choice in choices}

        world = compile_source(source).run(out=output.append, judge=judge, **options)
        return world, output, asked

    def test_without_an_admitted_rule_the_judge_is_asked(self):
        _, output, asked = self.run_program(CLASSIFY + classify("Invoice 7"), "engineering")
        self.assertEqual(output, ["engineering"])
        self.assertEqual(len(asked), 1)

    def test_a_rule_answers_what_fits_and_the_judge_answers_the_rest(self):
        world, output, asked = self.run_program(
            CLASSIFY + ADMIT + classify("Invoice 7", "The site is down"), "engineering",
            checked_rules={"invoice route": evidence()})
        self.assertEqual(output, ["billing", "engineering"])
        self.assertEqual(len(asked), 1)
        self.assertIn("The site is down", str(asked[0]))
        self.assertEqual(getattr(world, "distillation_audit", []), [])

    def test_a_sample_that_disagrees_withdraws_the_rule(self):
        world, output, asked = self.run_program(
            CLASSIFY + ADMIT + classify("Invoice 7", "Invoice 8", "Invoice 9"), "engineering",
            checked_rules={"invoice route": evidence()})
        self.assertEqual(output, ["billing", "engineering", "engineering"])
        self.assertEqual(len(asked), 2)
        self.assertEqual([row.decision for row in world.distillation_audit], ["disagreement", "deactivated"])
        self.assertTrue(world.distillation_audit[0].provenance.startswith("distilled_rule("))
        self.assertEqual(world._checked_rules_active, {})

    def test_a_rule_works_where_the_verb_waits_for_its_judge(self):
        source = CLASSIFY + ADMIT + """Meanwhile:
  Classify "Invoice 7" and let first be the result.
  Say first.
Meanwhile:
  Classify "The site is down" and let second be the result.
  Say second.
"""
        _, output, asked = self.run_program(source, "engineering", checked_rules={"invoice route": evidence()})
        self.assertEqual(sorted(output), ["billing", "engineering"])
        self.assertEqual(len(asked), 1)

    def test_a_rule_that_could_break_the_promises_of_the_verb_is_refused(self):
        source = CLASSIFY.replace("  Try:", "  By the end, if the subject is \"OUTAGE\", the answer is engineering.\n"
                                            "  If the subject is \"OUTAGE\":\n    The answer is engineering.\n  Try:")
        with self.assertRaisesRegex(EnglishError, "proof gate refused"):
            self.run_program(source + ADMIT, "support", checked_rules={"invoice route": evidence(source)})

    def test_the_prover_relies_only_on_what_the_verb_promises(self):
        source = CLASSIFY.replace("  Try:", "  If the subject is \"Invoice\":\n    The answer is engineering.\n  Try:")
        results = prove_source(source + """Classify "Invoice" and let first be the result.
In every case, first is engineering.
""")[0]
        self.assertNotEqual(results[-1].status, "holds")

    def test_the_verb_has_to_ask_and_change_nothing(self):
        for source, message in (
            (CLASSIFY.replace("  This verb changes nothing.\n", ""), "This verb changes nothing."),
            ("To double an amount (money), giving (money):\n  This verb may use checked rules.\n"
             "  This verb changes nothing.\n  The answer is the amount * 2.\n", "asks a judge or a model"),
            ("To greet a guest (text):\n  This verb may use checked rules.\n  Say the guest.\n", "give a value back"),
        ):
            with self.subTest(message), self.assertRaisesRegex(EnglishError, message):
                compile_source(source)


if __name__ == "__main__":
    unittest.main()
