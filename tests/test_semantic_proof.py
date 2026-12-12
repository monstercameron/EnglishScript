import unittest

from englishscript import compile_source, prove_source
from englishscript._semantic_proof import SSemanticFilter
from englishscript.prover import PathState, SAssign, SBool, SInColl, Verifier


class SemanticFilterProofTests(unittest.TestCase):
    def test_proves_top_k_upper_bound_without_claiming_judge_acceptance(self):
        source = '''EnglishScript 1.13.
An article has a status (text) and a score (number).
There is an article called Alpha whose status is "published" and whose score is 0.
There is an article called Beta whose status is "published" and whose score is 100.
Let candidates be a list of Alpha and Beta.
Let matches be candidates where:
  The article's status is "published".
  According to a judge, the article is useful with at least 80% confidence.
  Judge at most 2 articles.
  Keep the 1 most relevant.
In every case, the number of items in matches is at most 1.
Let wider be candidates where:
  The article's status is "published".
  According to a judge, the article is useful with at least 80% confidence.
  Judge at most 2 articles.
  Keep the 5 most relevant.
In every case, the number of items in wider is at most the number of items in candidates.
'''
        program = compile_source(source)
        verifier = Verifier(program.compiler)
        state = PathState()
        verifier._preload_world(state)
        states = [state]
        semantic_info = None
        for step in program.steps:
            if isinstance(step.sym, SAssign) and isinstance(step.sym.expr, SSemanticFilter):
                branches = verifier._eval_expr_branches(step.sym.expr, states[0])
                result_state, value = branches[0]
                semantic_info = result_state.colls[value[1]]
                break
            states = verifier._exec_one(step.sym, states, None, ())

        self.assertIsNotNone(semantic_info)
        self.assertIsNotNone(semantic_info.elem_cond)
        _slot, predicate = semantic_info.elem_cond
        parts = predicate.parts if isinstance(predicate, SBool) else (predicate,)
        self.assertIn(step.sym.expr.pure_conds[0], parts)
        self.assertTrue(any(isinstance(part, SInColl) for part in parts))

        results, _, _ = prove_source(source)
        by_text = {result.line.text.strip(): result for result in results if result.line is not None}

        self.assertEqual(by_text['In every case, the number of items in matches is at most 1.'].status, "holds")
        self.assertEqual(by_text['In every case, the number of items in wider is at most the number of items in candidates.'].status, "holds")

    def test_proves_pushed_predicate_but_not_judge_truth(self):
        source = '''EnglishScript 1.13.
An article has a status (text) and a score (number).
There is an article called Alpha whose status is "published" and whose score is 0.
There is an article called Beta whose status is "published" and whose score is 100.
Let matches be all articles where:
  The article's status is "published".
  According to a judge, the article is useful with at least 80% confidence.
  Judge at most 2 articles.
  Keep the 1 most relevant.
In every case, for every candidate in matches, candidate's status is "published".
In every case, for every candidate in matches, candidate's score is more than 50.
'''
        results, _, _ = prove_source(source)
        by_text = {result.line.text.strip(): result for result in results if result.line is not None}

        self.assertEqual(by_text['In every case, for every candidate in matches, candidate\'s status is "published".'].status, "holds")
        self.assertNotEqual(by_text['In every case, for every candidate in matches, candidate\'s score is more than 50.'].status, "holds")

    def test_does_not_infer_a_nonempty_or_exact_top_k_result(self):
        source = '''EnglishScript 1.13.
An article has a status (text).
There is an article called Alpha whose status is "published".
There is an article called Beta whose status is "published".
Let matches be all articles where:
  The article's status is "published".
  According to a judge, the article is useful with at least 80% confidence.
  Judge at most 2 articles.
  Keep the 1 most relevant.
In every case, the number of items in matches is 1.
'''
        results, _, _ = prove_source(source)
        exact_count = next(result for result in results if result.line is not None
                           and result.line.text.strip() == "In every case, the number of items in matches is 1.")

        self.assertNotEqual(exact_count.status, "holds")


if __name__ == "__main__":
    unittest.main()
