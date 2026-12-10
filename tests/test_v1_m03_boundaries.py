import unittest

from englishscript import EnglishError, compile_source, lint, prove_source


def run_src(src, *, judge=None, model=None, ask=None):
    said = []
    compile_source(src).run(said.append, ask=ask, judge=judge, model=model)
    return said


class FakeModel:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, question, state, shape, complaint):
        self.calls.append((question, state, shape, complaint))
        if not self.responses:
            raise AssertionError("No fake model responses left")
        return self.responses.pop(0)


class FakeJudge:
    def __init__(self, answer=0.9):
        self.answer = answer
        self.calls = []

    def __call__(self, question, state, choices, meanings):
        self.calls.append((question, state, choices, meanings))
        return self.answer


class TestMilestone03Boundaries(unittest.TestCase):
    def assertCompileFails(self, src, *, teach=None, contains=None):
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src)
        err = ctx.exception
        if teach is not None:
            self.assertEqual(err.key, teach, f"Got key={err.key!r}, message={err.message!r}")
        if contains is not None:
            self.assertIn(contains.lower(), err.message.lower(), err.message)
        return err

    def test_refinement_types_runtime_and_compile_checks(self):
        src = (
            "An age is a whole number between 0 and 150.\n"
            "A quantity is a whole number that is never negative.\n"
            "A discount is a percent between 0% and 100%.\n"
            "Let my age (age) be 30.\n"
            "Let the count (quantity) be 5.\n"
            "Let the cut (discount) be 15%.\n"
            'Say "{my age}, {the count}, {the cut}".\n'
        )
        self.assertEqual(run_src(src), ["30, 5, 15%"])

        bad_lit = (
            "An age is a whole number between 0 and 150.\n"
            "Let my age (age) be 200.\n"
        )
        self.assertCompileFails(bad_lit, teach="refinement", contains="age")

        unsat = "A broken range is a whole number between 10 and 5.\n"
        self.assertCompileFails(unsat, teach="refinement")

        runtime_fail = (
            "An age is a whole number between 0 and 150.\n"
            "Let my age (age) be 100.\n"
            "Try:\n"
            "    Add 80 to my age.\n"
            "If that fails:\n"
            "    If the problem is a broken rule:\n"
            '        Say "caught refinement".\n'
        )
        self.assertEqual(run_src(runtime_fail), ["caught refinement"])

    def test_refinement_feeds_system3_proofs_and_never_fails_check(self):
        src = (
            "An age is a whole number between 0 and 150.\n"
            "To work out the next age (number) of a current (age):\n"
            "    By the end, the answer is at least 1.\n"
            "    By the end, the answer is at most 151.\n"
            "    The answer is the current + 1.\n"
            "Let age value (age) be 25.\n"
            'Say "{the next age of age value}".\n'
        )
        proofs, _, _ = prove_source(src)
        self.assertTrue(proofs)
        self.assertTrue(all(p.status == "holds" for p in proofs), proofs)
        self.assertEqual(run_src(src), ["26"])

        unsafe_never_fails = (
            "An age is a whole number between 0 and 150.\n"
            "To accept a raw (number):\n"
            "    This verb never fails.\n"
            "    Let ageval (age) be the raw.\n"
            "    Say ageval.\n"
        )
        proofs_bad, _, _ = prove_source(unsafe_never_fails)
        self.assertTrue(any(p.status == "fails" for p in proofs_bad), proofs_bad)

    def test_refinement_container_invariance_and_pattern_and_finite_cases(self):
        invariance_src = (
            "An age is a whole number between 0 and 150.\n"
            "To accept a nums (list of numbers):\n"
            '    Say "ok".\n'
            "Let ages be an empty list of ages.\n"
            "Add 20 to ages.\n"
            "Accept ages.\n"
        )
        self.assertCompileFails(invariance_src, teach="fit", contains="ages")

        pattern_src = (
            'An email pattern looks like some letters, "@", and some letters.\n'
            "An email is text matching an email pattern.\n"
            'Let addr (email) be "alice@example".\n'
            'Say "{addr}".\n'
        )
        self.assertEqual(run_src(pattern_src), ["alice@example"])

        bad_pattern = (
            'An email pattern looks like some letters, "@", and some letters.\n'
            "An email is text matching an email pattern.\n"
            'Let addr (email) be "not-an-email".\n'
        )
        self.assertCompileFails(bad_pattern, teach="refinement")

        finite_src = (
            "A rating is a whole number between 1 and 5.\n"
            "To work out the label (text) of a score (rating):\n"
            "    Choose the answer by the score:\n"
            '        For 1 to 2, use "low".\n'
            '        For 3, use "mid".\n'
            '        For 4 to 5, use "high".\n'
            "Let r (rating) be 4.\n"
            'Say "{the label of r}".\n'
        )
        self.assertEqual(run_src(finite_src), ["high"])

        finite_missing = (
            "A rating is a whole number between 1 and 5.\n"
            "To work out the label (text) of a score (rating):\n"
            "    Choose the answer by the score:\n"
            '        For 1 to 2, use "low".\n'
            '        For 4 to 5, use "high".\n'
        )
        self.assertCompileFails(finite_missing, teach="case_form", contains="3")

    def test_permanent_fields_and_identity_vs_value_equality(self):
        src = (
            "A customer has a permanent code (text) and a tier (text).\n"
            'There is a customer called Alice whose code is "C1" and whose tier is "gold".\n'
            'There is a customer called Bob whose code is "C1" and whose tier is "gold".\n'
            "If Alice is not the same customer as Bob:\n"
            '    Say "distinct".\n'
            "If Alice has the same values as Bob:\n"
            '    Say "equal values".\n'
            'Set Bob\'s tier to "silver".\n'
            "If Alice does not have the same values as Bob:\n"
            '    Say "different values".\n'
        )
        self.assertEqual(run_src(src), ["distinct", "equal values", "different values"])

        mutate_perm = (
            "A customer has a permanent code (text).\n"
            'There is a customer called Alice whose code is "C1".\n'
            'Set Alice\'s code to "C2".\n'
        )
        self.assertCompileFails(mutate_perm, teach="permanent", contains="permanent")

        refuse_remove = (
            "A team has a title (text).\n"
            "A member has a permanent team (team, if any).\n"
            'There is a team called Alpha whose title is "Alpha".\n'
            "There is a member called Sam whose team is Alpha.\n"
            "Try:\n"
            "    Remove Alpha.\n"
            "If that fails:\n"
            "    If the problem is a refused removal:\n"
            '        Say "protected by permanent link".\n'
        )
        self.assertEqual(run_src(refuse_remove), ["protected by permanent link"])

    def test_permanent_preserved_by_system3(self):
        src = (
            "A customer has a permanent id (number) and a balance (money).\n"
            "To reward a customer:\n"
            "    This verb works only when the customer's id is 42.\n"
            "    By the end, the customer's id is 42.\n"
            "    Add $10 to the customer's balance.\n"
            "There is a customer called Alice whose id is 42 and whose balance is $0.\n"
            "Reward Alice.\n"
        )
        proofs, _, _ = prove_source(src)
        self.assertTrue(proofs)
        self.assertTrue(all(p.status == "holds" for p in proofs), proofs)

    def test_provably_invariants(self):
        good = (
            "An account has a balance (money).\n"
            "An account's balance is provably never less than $0.\n"
            "To deposit an amount (money) into an account:\n"
            "    This verb works only when the amount is at least $0.\n"
            "    Add the amount to the account's balance.\n"
            "There is an account called Checking whose balance is $10.\n"
            "Deposit $5 into Checking.\n"
            'Say "{Checking\'s balance}".\n'
        )
        self.assertEqual(run_src(good), ["$15"])

        bad = (
            "An account has a balance (money).\n"
            "An account's balance is provably never less than $0.\n"
            "To withdraw an amount (money) from an account:\n"
            "    Subtract the amount from the account's balance.\n"
            "There is an account called Checking whose balance is $10.\n"
            "Withdraw $5 from Checking.\n"
        )
        self.assertCompileFails(bad, teach="promise_rule", contains="provably never less than $0")

    def test_capabilities_and_effect_enforcement(self):
        good = (
            "To work out the double (number) of a n (number):\n"
            "    The answer is the n * 2.\n"
            "To compute a n (number), giving (number):\n"
            "    This verb produces no external effects.\n"
            "    The answer is the double of the n.\n"
            "To greet a person (text):\n"
            "    This verb uses no network.\n"
            "    This verb asks no model.\n"
            "    Compute 3 and let doubled be the result.\n"
            '    Say "Hello, {the person}! {doubled}".\n'
            'Greet "Ada".\n'
        )
        self.assertEqual(run_src(good), ["Hello, Ada! 6"])

        transitive_violation = (
            "To fetch advice:\n"
            "    This verb may ask a model.\n"
            "    This verb may talk to the user.\n"
            '    Ask the model "Hi" and let the note (text) be the reply.\n'
            '    Say "{the note}".\n'
            "To middle:\n"
            "    Fetch advice.\n"
            "To pure entry:\n"
            "    This verb asks no model.\n"
            "    Middle.\n"
            "Pure entry.\n"
        )
        self.assertCompileFails(transitive_violation, teach="capability", contains="model")

        contradiction = (
            "To bad verb:\n"
            "    This verb may contact the web.\n"
            "    This verb uses no network.\n"
            '    Say "nope".\n'
        )
        self.assertCompileFails(contradiction, teach="capability", contains="contradict")

        missing_permission = (
            "To call judge:\n"
            "    This verb produces no external effects.\n"
            '    Judge "Is it fine?" about "ok" and let the score (percent) be the chance.\n'
        )
        self.assertCompileFails(missing_permission, teach="capability", contains="judge")

    def test_constrained_model_generation_where(self):
        src = (
            "To pick a score (number), giving (number):\n"
            "    This verb may ask a model.\n"
            "    By the end, the answer is at least 1.\n"
            "    By the end, the answer is at most 10.\n"
            '    Ask the model "Pick a score" and let the pick (number) be the reply where the pick is between 1 and 10.\n'
            "    The answer is the pick.\n"
            "Pick 0 and let chosen be the result.\n"
            'Say "{chosen}".\n'
        )
        proofs, _, _ = prove_source(src)
        self.assertTrue(proofs)
        self.assertTrue(all(p.status == "holds" for p in proofs), proofs)

        fake = FakeModel(["25", "7"])
        self.assertEqual(run_src(src, model=fake), ["7"])
        self.assertEqual(len(fake.calls), 2)
        self.assertIn("where", fake.calls[0][2])
        self.assertTrue(fake.calls[1][3] and "requirement" in fake.calls[1][3])

        exhausted = FakeModel(["25", "30", "99"])
        fail_src = (
            "Try:\n"
            '    Ask the model "Pick a score" and let the pick (number) be the reply where the pick is between 1 and 10.\n'
            "If that fails:\n"
            '    Say "rejected".\n'
        )
        self.assertEqual(run_src(fail_src, model=exhausted), ["rejected"])

    def test_privacy_disclosure_boundaries_and_anti_laundering(self):
        safe_projection = (
            "A customer has a private password (text) and a tier (text).\n"
            'There is a customer called Alice whose password is "secret" and whose tier is "gold".\n'
            'Ask the model "Greet" about Alice\'s tier and let the note (text) be the reply.\n'
            'Say "{the note}".\n'
        )
        self.assertEqual(run_src(safe_projection, model=FakeModel(["Welcome gold!"])), ["Welcome gold!"])

        for label, src in [
            ("direct_leak", (
                "A customer has a private password (text).\n"
                'There is a customer called Alice whose password is "secret".\n'
                'Ask the model "Check" about Alice\'s password and let the note (text) be the reply.\n'
            )),
            ("whole_thing_leak", (
                "A customer has a confidential token (text).\n"
                'There is a customer called Alice whose token is "tok123".\n'
                'Judge "Is this user valid?" about Alice and let the score (percent) be the chance.\n'
            )),
            ("json_leak", (
                "A customer has a private password (text).\n"
                'There is a customer called Alice whose password is "secret".\n'
                "Let raw be the json of Alice.\n"
                'Say "{raw}".\n'
            )),
            ("template_launder", (
                "A customer has a private password (text).\n"
                'There is a customer called Alice whose password is "secret".\n'
                'Let msg be "pw={Alice\'s password}".\n'
                'Ask the model "Hi" about msg and let the note (text) be the reply.\n'
            )),
            ("loop_launder", (
                "A customer has a private password (text).\n"
                'There is a customer called Alice whose password is "secret".\n'
                'Let buf be "clean".\n'
                "Let step be 0.\n"
                "While step is less than 2:\n"
                "    If step is 1:\n"
                '        Ask the model "Hi" about buf and let the note (text) be the reply.\n'
                "    Set buf to Alice's password.\n"
                "    Add 1 to step.\n"
            )),
            ("store_into_public", (
                "A customer has a private password (text) and a bio (text).\n"
                'There is a customer called Alice whose password is "secret" and whose bio is "".\n'
                "Set Alice's bio to Alice's password.\n"
            )),
            ("fail_reason_leak", (
                "A customer has a private password (text).\n"
                'There is a customer called Alice whose password is "secret".\n'
                'Fail because "bad: {Alice\'s password}".\n'
            )),
            ("project_each_private", (
                "A customer has a private password (text).\n"
                'There is a customer called Alice whose password is "secret".\n'
                "Let group be a list of Alice.\n"
                "Let pws be the password of each customer in group.\n"
                'Ask the model "Summarize" about pws and let the note (text) be the reply.\n'
            )),
            ("choose_answer_global_secret", (
                "A customer has a private password (text).\n"
                'There is a customer called Alice whose password is "secret".\n'
                "To work out the pick (text) for a k (number):\n"
                "    Choose the answer by the k:\n"
                "        For 1, use Alice's password.\n"
                '        Otherwise, use "none".\n'
                'Ask the model "Hi" about (the pick for 1) and let r (text) be the reply.\n'
            )),
            ("choose_answer_role_secret", (
                "A customer has a private password (text).\n"
                'There is a customer called Alice whose password is "secret".\n'
                "To work out the echo (text) of a s (text):\n"
                "    Choose the answer by 1:\n"
                "        For 1, use the s.\n"
                '        Otherwise, use "".\n'
                'Ask the model "Hi" about (the echo of Alice\'s password) and let r (text) be the reply.\n'
            )),
            ("library_workout_base64", (
                "Use the system library.\n"
                "A customer has a private password (text).\n"
                'There is a customer called Alice whose password is "secret".\n'
                "Let enc be the base64 of Alice's password.\n"
                'Ask the model "Hi" about enc and let r (text) be the reply.\n'
            )),
            ("late_tainted_global_in_verb", (
                "A customer has a private password (text).\n"
                'There is a customer called Alice whose password is "secret".\n'
                'Let shared be "clean".\n'
                "To emit shared:\n"
                '    Ask the model "Hi" about shared and let r (text) be the reply.\n'
                "    Say r.\n"
                "Set shared to Alice's password.\n"
                "Emit shared.\n"
            )),
        ]:
            with self.subTest(label):
                self.assertCompileFails(src, teach="privacy", contains="private")

        project_each_safe = (
            "A customer has a private password (text) and a tier (text).\n"
            'There is a customer called Alice whose password is "secret" and whose tier is "gold".\n'
            "Let group be a list of Alice.\n"
            "Let tiers be the tier of each customer in group.\n"
            'Ask the model "Summarize" about tiers and let the note (text) be the reply.\n'
            'Say "{the note}".\n'
        )
        self.assertEqual(run_src(project_each_safe, model=FakeModel(["all gold"])), ["all gold"])

    def test_atomic_blocks_rollback_and_static_refusals(self):
        rollback_src = (
            "An account has a balance (money).\n"
            "There is an account called Alice whose balance is $100.\n"
            "There is an account called Bob whose balance is $20.\n"
            "Try:\n"
            "    Together as one change:\n"
            "        Subtract $50 from Alice's balance.\n"
            "        Add $50 to Bob's balance.\n"
            '        Fail because "network dropped".\n'
            "If that fails:\n"
            '    Say "{Alice\'s balance}, {Bob\'s balance}".\n'
        )
        self.assertEqual(run_src(rollback_src), ["$100, $20"])

        success_src = (
            "An account has a balance (money).\n"
            "There is an account called Alice whose balance is $100.\n"
            "There is an account called Bob whose balance is $20.\n"
            "Together as one change:\n"
            "    Subtract $30 from Alice's balance.\n"
            "    Add $30 to Bob's balance.\n"
            'Say "{Alice\'s balance}, {Bob\'s balance}".\n'
        )
        self.assertEqual(run_src(success_src), ["$70, $50"])

        refuse_model = (
            "An account has a balance (money).\n"
            "There is an account called Alice whose balance is $100.\n"
            "Together as one change:\n"
            "    Subtract $10 from Alice's balance.\n"
            '    Ask the model "Ok?" and let ans (text) be the reply.\n'
        )
        self.assertCompileFails(refuse_model, teach="atomic", contains="together as one change")

        refuse_transitive_say = (
            "To announce:\n"
            '    Say "done".\n'
            "Together as one change:\n"
            "    Announce.\n"
        )
        self.assertCompileFails(refuse_transitive_say, teach="atomic", contains="together as one change")

        allow_stop = (
            "An account has a balance (money).\n"
            "There is an account called Alice whose balance is $100.\n"
            "To adjust an account:\n"
            "    Together as one change:\n"
            "        Add $5 to the account's balance.\n"
            "        Stop.\n"
            "Adjust Alice.\n"
            'Say "{Alice\'s balance}".\n'
        )
        self.assertEqual(run_src(allow_stop), ["$105"])

    def test_lint_clean_on_m03_showcase(self):
        src = (
            "An age is a whole number between 0 and 150.\n"
            "A discount is a percent between 0% and 100%.\n"
            "A customer has a permanent code (text), a private password (text) and a balance (money).\n"
            "A customer's balance is provably never less than $0.\n"
            "To credit an amount (money) to a customer:\n"
            "    This verb works only when the amount is at least $0.\n"
            "    This verb produces no external effects.\n"
            "    Together as one change:\n"
            "        Add the amount to the customer's balance.\n"
            'There is a customer called Alice whose code is "A1", whose password is "pw", and whose balance is $50.\n'
            "Credit $25 to Alice.\n"
            'Say "{Alice\'s code}: {Alice\'s balance}".\n'
        )
        warnings = lint(src)
        self.assertEqual(warnings, [], warnings)
        self.assertEqual(run_src(src), ["A1: $75"])


if __name__ == "__main__":
    unittest.main()
