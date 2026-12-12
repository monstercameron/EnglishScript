import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from englishscript.describe import semantic_diff
from englishscript._regression import check_compared_with, parse_compared_with
from englishscript.lexer import EnglishError
from englishscript.lexer import Line
from englishscript.compiler import compile_source, prove_source


class SemanticDiffTests(unittest.TestCase):
    def _compare(self, old_body, new_body, *, samples=20, seed=4):
        old = "EnglishScript 1.19.\n" + old_body
        new = "EnglishScript 1.19.\n" + new_body
        return semantic_diff(old, new, samples=samples, seed=seed)

    def test_symbolic_diff_finds_exact_threshold_boundary(self):
        result = self._compare(
            "To work out the fare (USD) of an order (USD):\n"
            "  The answer is the order.\n",
            "To work out the fare (USD) of a purchase (USD):\n"
            "  If the purchase is at least $100:\n"
            "    The answer is the purchase + $1.\n"
            "  Otherwise:\n"
            "    The answer is the purchase.\n",
        )
        fare = next(item for item in result["compared"] if item["name"] == "fare")
        self.assertEqual(fare["status"], "changed")
        self.assertEqual(fare["method"], "symbolic")
        self.assertEqual(fare["witness"]["inputs"]["order"], "$100")
        self.assertEqual(fare["witness"]["old_value"], "$100")
        self.assertEqual(fare["witness"]["new_value"], "$101")

    def test_role_rename_is_aligned_by_preposition_and_type(self):
        result = self._compare(
            "To work out the fare (USD) of an order (USD):\n"
            "  The answer is the order.\n",
            "To work out the fare (USD) of a purchase (USD):\n"
            "  The answer is the purchase.\n",
        )
        fare = next(item for item in result["compared"] if item["name"] == "fare")
        self.assertEqual(fare["status"], "equivalent")
        self.assertEqual(fare["method"], "symbolic")

    def test_new_precondition_cannot_silently_shrink_the_old_domain(self):
        result = self._compare(
            "To work out the fare (USD) of an order (USD):\n"
            "  The answer is the order.\n",
            "To work out the fare (USD) of a purchase (USD):\n"
            "  This value works only when the purchase is more than $5.\n"
            "  The answer is the purchase.\n",
        )
        fare = next(item for item in result["compared"] if item["name"] == "fare")
        self.assertEqual(fare["status"], "changed")
        self.assertEqual(fare["change"], "precondition")
        self.assertEqual(fare["witness"]["old_value"], "accepted by the previous precondition")
        self.assertEqual(fare["witness"]["new_value"], "rejected by the new precondition")

    def test_finite_samples_are_reported_as_empirical_only(self):
        result = self._compare(
            "To work out the basket total (USD) of a basket (list of USD):\n"
            "  Let subtotal be $0.\n"
            "  For each amount in the basket:\n"
            "    Set subtotal to subtotal + amount.\n"
            "  The answer is subtotal.\n",
            "To work out the basket total (USD) of a basket (list of USD):\n"
            "  Let subtotal be $0.\n"
            "  For each amount in the basket:\n"
            "    Set subtotal to subtotal + amount.\n"
            "  The answer is subtotal + $1.\n",
            samples=7,
        )
        total = next(item for item in result["compared"] if item["name"] == "basket total")
        self.assertEqual(total["method"], "empirical")
        self.assertTrue(total["empirical"])
        self.assertEqual(total["samples_run"], 1 if total["status"] == "changed" else 7)
        self.assertIn("universally proved", total["note"])

    def test_matching_procedure_signature_is_not_reported_as_behaviorally_proved(self):
        result = self._compare(
            "To greet:\n"
            "  Say \"hello\".\n",
            "To greet:\n"
            "  Say \"welcome\".\n",
        )
        greet = next(item for item in result["compared"] if item["name"] == "greet")
        self.assertEqual(greet["kind"], "verb")
        self.assertEqual(greet["status"], "skipped")
        self.assertIn("do not establish equivalence", greet["note"])

    def test_compared_with_proves_universal_numeric_compatibility(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "pricing_v1.english").write_text(
                "To work out the discount (USD) of an order (USD):\n"
                "  This value works only when the order is at least $0.\n"
                "  The answer is 10% of the order.\n",
                encoding="utf-8",
            )
            new = (
                'Compared with "pricing_v1.english":\n'
                "  For every order (USD),\n"
                "    the new discount of the order is at least the previous discount of the order.\n"
                "To work out the discount (USD) of a purchase (USD):\n"
                "  This value works only when the purchase is at least $0.\n"
                "  The answer is 15% of the purchase.\n"
            )
            results = check_compared_with(new, folder=root, name="pricing_v2.english")
        self.assertEqual(results[0]["status"], "holds")
        self.assertEqual(results[0]["method"], "symbolic")

    def test_compared_with_is_accepted_by_the_compiler_and_adds_a_proof_result(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            old_path = root / "pricing_v1.english"
            old_path.write_text(
                "To work out the discount (USD) of an order (USD):\n"
                "  This value works only when the order is at least $0.\n"
                "  The answer is 10% of the order.\n",
                encoding="utf-8",
            )
            source = (
                'Compared with "pricing_v1.english":\n'
                "  For every order (USD),\n"
                "    the new discount of the order is at least the previous discount of the order.\n"
                "To work out the discount (USD) of an order (USD):\n"
                "  This value works only when the order is at least $0.\n"
                "  The answer is 15% of the order.\n"
            )
            program = compile_source(source, folder=root, name="pricing_v2.english")
            results, _, _ = prove_source(source, folder=root, name="pricing_v2.english")
        self.assertEqual(len(program.compiler.compared_with), 1)
        claim_result = next(r for r in results if r.message.startswith("Compatibility promise"))
        self.assertEqual(claim_result.status, "holds")
        self.assertIsInstance(claim_result.line, Line)
        self.assertEqual(claim_result.line.number, 2)

    def test_compared_with_reports_exact_counterexample_to_regression_promise(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "pricing_v1.english").write_text(
                "To work out the discount (USD) of an order (USD):\n"
                "  This value works only when the order is at least $0.\n"
                "  The answer is 10% of the order.\n",
                encoding="utf-8",
            )
            new = (
                'Compared with "pricing_v1.english":\n'
                "  For every order (USD),\n"
                "    the new discount of the order is at least the previous discount of the order.\n"
                "To work out the discount (USD) of an order (USD):\n"
                "  The answer is 5% of the order.\n"
            )
            result = check_compared_with(new, folder=root, name="pricing_v2.english")[0]
        self.assertEqual(result["status"], "fails")
        self.assertEqual(result["method"], "symbolic")
        witness = result["witness"]
        self.assertLess(float(witness["new_value"].replace("$", "")),
                        float(witness["old_value"].replace("$", "")))

    def test_compared_with_refuses_a_new_precondition_that_excludes_old_inputs(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "pricing_v1.english").write_text(
                "To work out the discount (USD) of an order (USD):\n"
                "  This value works only when the order is at least $0.\n"
                "  The answer is 10% of the order.\n",
                encoding="utf-8",
            )
            new = (
                'Compared with "pricing_v1.english":\n'
                "  For every order (USD),\n"
                "    the new discount of the order is at least the previous discount of the order.\n"
                "To work out the discount (USD) of an order (USD):\n"
                "  This value works only when the order is more than $5.\n"
                "  The answer is 15% of the order.\n"
            )
            result = check_compared_with(new, folder=root, name="pricing_v2.english")[0]
        self.assertEqual(result["status"], "fails")
        self.assertIn("rejects an earlier supported input", result["note"])
        self.assertIn("order", result["witness"]["inputs"])

    def test_compared_with_aligns_every_role_in_a_multi_argument_value(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            old = (
                "A member is one of bronze or silver.\n"
                "To work out the discount (USD) of an order (USD) for a member (member):\n"
                "  This value works only when the order is at least $0.\n"
                "  The answer is 10% of the order.\n"
            )
            (root / "pricing_v1.english").write_text(old, encoding="utf-8")
            new = (
                'Compared with "pricing_v1.english":\n'
                "  For every order (USD) and member (member),\n"
                "    the new discount of the order for the member is at least the previous discount of the order for the member.\n"
                "A member is one of bronze or silver.\n"
                "To work out the discount (USD) of a purchase (USD) for a customer (member):\n"
                "  This value works only when the purchase is at least $0.\n"
                "  The answer is 15% of the purchase.\n"
            )
            result = check_compared_with(new, folder=root, name="pricing_v2.english")[0]
        self.assertEqual(result["status"], "holds")

    def test_compared_with_rejects_path_traversal_and_cycles(self):
        with self.assertRaisesRegex(EnglishError, "inside this project"):
            parse_compared_with(
                'Compared with "../private.english":\n'
                "  For every order (USD),\n"
                "    the new discount of the order is at least the previous discount of the order.\n"
            )
        with TemporaryDirectory() as directory:
            root = Path(directory)
            current = root / "new.english"
            old = root / "old.english"
            current.write_text(
                'Compared with "old.english":\n'
                "  For every order (USD),\n"
                "    the new discount of the order is at least the previous discount of the order.\n"
                "To work out the discount (USD) of an order (USD):\n"
                "  The answer is 10% of the order.\n",
                encoding="utf-8",
            )
            old.write_text('Compared with "new.english":\n  For every order (USD),\n    the new discount of the order is at least the previous discount of the order.\n',
                           encoding="utf-8")
            with self.assertRaisesRegex(EnglishError, "cycle"):
                check_compared_with(current.read_text(encoding="utf-8"), folder=root, name=current.name)

    def test_compared_with_uses_only_project_reader_and_requires_project_folder(self):
        source = (
            'Compared with "pricing_v1.english":\n'
            "  For every order (USD),\n"
            "    the new discount of the order is at least the previous discount of the order.\n"
            "To work out the discount (USD) of an order (USD):\n"
            "  This value works only when the order is at least $0.\n"
            "  The answer is 15% of the order.\n"
        )
        old = (
            "To work out the discount (USD) of an order (USD):\n"
            "  This value works only when the order is at least $0.\n"
            "  The answer is 10% of the order.\n"
        )
        with TemporaryDirectory() as directory:
            root = Path(directory)
            reads = []

            def read(path):
                reads.append(Path(path).name)
                return old if Path(path).name == "pricing_v1.english" else None

            result = check_compared_with(source, folder=root, name="pricing_v2.english", read=read)
        self.assertEqual(result[0]["status"], "holds")
        self.assertIn("pricing_v1.english", reads)
        with self.assertRaisesRegex(EnglishError, "project folder"):
            check_compared_with(source)

    def test_compared_with_requires_an_english_file_reference(self):
        with self.assertRaisesRegex(EnglishError, ".english"):
            parse_compared_with(
                'Compared with "pricing_v1.txt":\n'
                "  For every order (USD),\n"
                "    the new discount of the order is at least the previous discount of the order.\n"
            )

    def test_compatibility_roles_may_leave_the_type_to_the_signature(self):
        blocks = parse_compared_with(
            'Compared with "old.english":\n'
            "  For every order and member (customer),\n"
            "    the new discount of the order for the member is at least the previous discount of the order for the member.\n"
        )
        self.assertIsNone(blocks[0].claims[0].roles[0].type)
        self.assertEqual(blocks[0].claims[0].role_prepositions, ("of", "for"))


if __name__ == "__main__":
    unittest.main()
