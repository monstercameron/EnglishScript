import contextlib
import io
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from englishscript import EnglishError, compile_source, prove_source
from englishscript.__main__ import main
from englishscript._allowance import ExecutionProfile, MeteredReply


def investigation(cap="$0.02"):
    return (
        "Careful consideration is a thinking profile with:\n"
        "  at most 3 model calls.\n"
        "  at most 400 generated tokens.\n"
        "A complaint has a body (text).\n"
        'There is a complaint called C1 whose body is "The parcel is late.".\n'
        "An allowance called Monthly AI has a limit of $500.\n"
        "To refer a complaint:\n"
        '  Say "manual review".\n'
        "To investigate a complaint:\n"
        "  Try:\n"
        f"    Within an allowance of {cap} from Monthly AI:\n"
        "      With careful consideration:\n"
        "        Summarize the complaint's body in at most 80 words and let brief (text) be the result.\n"
        "        Say brief.\n"
        "  If that fails because of an exhausted allowance:\n"
        "    Refer the complaint.\n"
        "Investigate C1.\n"
    )


class Metered:
    f4_profile = ExecutionProfile(1000, 100, Fraction(3), Fraction(15))

    def __init__(self, input_tokens=1000, output_tokens=100):
        self.used = input_tokens, output_tokens
        self.calls = 0

    def __call__(self, *args):
        self.calls += 1
        return MeteredReply("late parcel", *self.used)


def run(source, model):
    output = []
    compile_source(source).run(output.append, model=model)
    return output


def prove(claim):
    return prove_source(investigation() + claim + "\n")[0][-1]


class AllowanceProofTests(unittest.TestCase):
    def test_total_spending_is_what_the_calls_cost(self):
        model = Metered(1000, 100)
        check = "If the total spending from Monthly AI is $0.0045:\n  Say \"exact\".\n"
        self.assertEqual(run(investigation() + check, model), ["late parcel", "exact"])

    def test_a_call_that_does_not_fit_is_never_made(self):
        model = Metered()
        source = investigation("$0.0001") + "Say the total spending from Monthly AI.\n"
        self.assertEqual(run(source, model), ["manual review", "$0"])
        self.assertEqual(model.calls, 0)

    def test_the_ceiling_is_proved_given_the_providers_limits(self):
        result = prove("In every case, total spending from Monthly AI never exceeds $500.")
        self.assertEqual(result.status, "holds")
        self.assertEqual(result.assumptions, frozenset({"provider limits"}))

    def test_a_lower_ceiling_is_refuted(self):
        self.assertEqual(prove("In every case, total spending from Monthly AI never exceeds $499.").status, "fails")

    def test_the_remaining_allowance_needs_no_assumption(self):
        for claim in ("is at least $0", "never exceeds $500"):
            with self.subTest(claim=claim):
                result = prove(f"In every case, Monthly AI's remaining allowance {claim}.")
                self.assertEqual((result.status, result.assumptions), ("holds", frozenset()))
        self.assertEqual(prove("In every case, Monthly AI's remaining allowance is more than $0.").status, "fails")

    def test_an_assumed_ceiling_does_not_reach_a_claim_that_names_no_assumption(self):
        result = prove("In every case, total spending from Monthly AI never exceeds $500.\n"
                       "Let spent be the total spending from Monthly AI.\n"
                       "In every case, spent is at most $500.")
        self.assertEqual((result.status, result.assumptions), ("fails", frozenset()))

    def test_the_report_names_the_assumption_and_strict_mode_refuses_it(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "spend.english"
            path.write_text(investigation() + "In every case, total spending from Monthly AI never exceeds $500.\n",
                            encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main([str(path), "--prove"]), 0)
                self.assertEqual(main([str(path), "--prove", "--strict-guarantees"]), 1)
        self.assertIn("provider limits: every model provider stays within", out.getvalue())

    def test_never_exceeds_belongs_to_a_claim(self):
        with self.assertRaises(EnglishError):
            compile_source('If 3 never exceeds 4:\n  Say "x".\n')


if __name__ == "__main__":
    unittest.main()
