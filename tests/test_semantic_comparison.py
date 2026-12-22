import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source, prove_source
from englishscript.lexer import EnglishError


class SemanticComparisonTests(unittest.TestCase):
    def test_boolean_relations_and_thresholds(self):
        relations = ('means the same as', 'discusses', 'resembles', 'is relevant to',
                     'contradicts', 'satisfies the intention of')
        for relation in relations:
            source = (f'If according to a judge, "A" {relation} "B" with at least 80% confidence:\n'
                      '  Say "yes".\nOtherwise:\n  Say "no".\n')
            for likelihood, expected in ((0.8, 'yes'), (0.7, 'no')):
                with self.subTest(relation=relation, likelihood=likelihood):
                    output = []
                    compile_source(source).run(out=output.append, judge=lambda *args: likelihood)
                    self.assertEqual(output, [expected])

    def test_preference_swaps_items(self):
        source = ('If according to a judge, "A" is preferable to "B" by "clarity" with at least 80% confidence:\n'
                  '  Say "yes".\nOtherwise:\n  Say "no".\n')
        calls = []
        def judge(question, state, choices, meanings):
            calls.append(state)
            return {'first': 0.9, 'second': 0.1} if len(calls) == 1 else {'first': 0.1, 'second': 0.9}
        output = []
        compile_source(source).run(out=output.append, judge=judge)
        self.assertEqual(output, ['yes'])
        self.assertEqual(len(calls), 2)
        self.assertNotEqual(calls[0], calls[1])

    def test_missing_prefix_or_threshold_refused(self):
        for source in ('If "A" resembles "B":\n  Say "x".',
                       'If according to a judge, "A" resembles "B":\n  Say "x".'):
            with self.subTest(source=source), self.assertRaises(EnglishError):
                compile_source(source)

    def test_pure_worked_out_value_refuses_judgement(self):
        source = ('To work out the answer (text):\n'
                  '  If according to a judge, "A" resembles "B" with at least 80% confidence:\n'
                  '    The answer is "yes".\n  The answer is "no".\n')
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_asynchronous_judge(self):
        source = ('If according to a judge, "A" resembles "B" with at least 80% confidence:\n'
                  '  Say "yes".\n')
        output = []
        async def judge(*args):
            return 0.9
        asyncio.run(compile_source(source).run_async(out=output.append, judge=judge))
        self.assertEqual(output, ['yes'])

    def test_compound_condition_fails_closed(self):
        source = ('If according to a judge, "A" resembles "B" with at least 80% confidence and 1 is 1:\n'
                  '  Say "yes".\n')
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_confidential_values_cannot_reach_judge(self):
        source = ('A patient has a confidential diagnosis (text).\n'
                  'There is a patient called Pat whose diagnosis is "secret".\n'
                  'If according to a judge, Pat\'s diagnosis resembles "x" with at least 80% confidence:\n'
                  '  Say "yes".\n')
        with self.assertRaisesRegex(EnglishError, 'private'):
            compile_source(source)

    def test_confidential_criterion_cannot_reach_judge(self):
        source = ('A patient has a confidential diagnosis (text).\n'
                  'There is a patient called Pat whose diagnosis is "secret".\n'
                  'If according to a judge, "A" is preferable to "B" by Pat\'s diagnosis with at least 80% confidence:\n'
                  '  Say "yes".\n')
        with self.assertRaisesRegex(EnglishError, 'private'):
            compile_source(source)

    def test_threshold_proof_reuses_identical_judgement_only(self):
        first = ('Let x be 0.\n'
                 'If according to a judge, "A" resembles "B" with at least 80% confidence:\n'
                 '  Set x to 1.\n')
        second = ('If according to a judge, "A" resembles "{}" with at least 80% confidence:\n'
                  '  If x is 0:\n    Set x to 2.\n'
                  'In every case, x is at most 1.\n')
        same, _, _ = prove_source(first + second.format('B'))
        different, _, _ = prove_source(first + second.format('C'))
        self.assertEqual(same[-1].status, 'holds')
        self.assertNotEqual(different[-1].status, 'holds')

    def test_semantic_similarity_does_not_imply_equality(self):
        source = ('If according to a judge, "A" means the same as "B" with at least 80% confidence:\n'
                  '  In every case, "A" is "B".\n')
        results, _, _ = prove_source(source)
        self.assertNotEqual(results[-1].status, 'holds')

    def test_untaken_branch_does_not_judge(self):
        source = ('If 1 is 1:\n  Say "first".\n'
                  'Otherwise if according to a judge, "A" resembles "B" with at least 80% confidence:\n'
                  '  Say "second".\n')
        calls, output = [], []
        def judge(*args):
            calls.append(args)
            return 0.9
        compile_source(source).run(out=output.append, judge=judge)
        self.assertEqual(output, ['first'])
        self.assertEqual(calls, [])

    def test_repeated_identical_query_uses_judge_cache(self):
        comparison = 'If according to a judge, "A" resembles "B" with at least 80% confidence:\n  Say "yes".\n'
        calls, output = [], []
        def judge(*args):
            calls.append(args)
            return 0.9
        compile_source(comparison + comparison).run(out=output.append, judge=judge)
        self.assertEqual(output, ['yes', 'yes'])
        self.assertEqual(len(calls), 1)

    def test_judge_controlled_establish_is_refused(self):
        source = ('A customer has a score (verified evidence of percent, if any).\n'
                  'There is a customer called Alice.\n'
                  'If according to a judge, "A" resembles "B" with at least 80% confidence:\n'
                  '  Establish Alice\'s score using 90%.\n')
        with self.assertRaisesRegex(EnglishError, 'opinion'):
            compile_source(source)

    def test_distinct_replay_handlers_do_not_share_proof_or_cache(self):
        with tempfile.TemporaryDirectory() as folder:
            files = [Path(folder) / name for name in ('first.jsonl', 'second.jsonl')]
            for path, answer in zip(files, (0.1, 0.9)):
                entry = {'kind': 'judge', 'question': 'Does the first item resemble the second item?',
                         'state': 'First item:\nA\n\nSecond item:\nB', 'answer': answer}
                path.write_text(json.dumps(entry) + '\n', encoding='utf-8')
            source = (f'Let x be 0.\nUsing the replay "{files[0].as_posix()}" as the judge:\n'
                      '  If according to a judge, "A" resembles "B" with at least 80% confidence:\n'
                      '    Set x to 1.\n'
                      f'Using the replay "{files[1].as_posix()}" as the judge:\n'
                      '  If according to a judge, "A" resembles "B" with at least 80% confidence:\n'
                      '    If x is 0:\n      Set x to 2.\n'
                      'In every case, x is at most 1.\nSay x.\n')
            proof, _, _ = prove_source(source)
            self.assertNotEqual(proof[-1].status, 'holds')

    def test_ordinary_judges_in_different_scopes_do_not_share_proof(self):
        source = ('Let x be 0.\n'
                  'Using the replay "one.jsonl" as the judge:\n'
                  '  Judge "Q" about "S" and let first (percent) be the chance.\n'
                  '  If first is at least 80%:\n    Set x to 1.\n'
                  'Using the replay "two.jsonl" as the judge:\n'
                  '  Judge "Q" about "S" and let second (percent) be the chance.\n'
                  '  If second is at least 80%:\n    If x is 0:\n      Set x to 2.\n'
                  'In every case, x is at most 1.\n')
        proof, _, _ = prove_source(source)
        self.assertNotEqual(proof[-1].status, 'holds')

    def test_repeated_judge_within_one_scope_retains_proof_reuse(self):
        source = ('Let x be 0.\n'
                  'Using the replay "one.jsonl" as the judge:\n'
                  '  Judge "Q" about "S" and let first (percent) be the chance.\n'
                  '  If first is at least 80%:\n    Set x to 1.\n'
                  '  Judge "Q" about "S" and let second (percent) be the chance.\n'
                  '  If second is at least 80%:\n    If x is 0:\n      Set x to 2.\n'
                  'In every case, x is at most 1.\n')
        proof, _, _ = prove_source(source)
        self.assertEqual(proof[-1].status, 'holds')

    def test_nested_judge_scope_clears_outer_cache(self):
        source = ('Let x be 0.\n'
                  'Using the replay "one.jsonl" as the judge:\n'
                  '  Judge "Q" about "S" and let first (percent) be the chance.\n'
                  '  If first is at least 80%:\n    Set x to 1.\n'
                  '  Using the replay "two.jsonl" as the judge:\n'
                  '    Judge "Q" about "S" and let inner (percent) be the chance.\n'
                  '  Judge "Q" about "S" and let second (percent) be the chance.\n'
                  '  If second is at least 80%:\n    If x is 0:\n      Set x to 2.\n'
                  'In every case, x is at most 1.\n')
        proof, _, _ = prove_source(source)
        self.assertNotEqual(proof[-1].status, 'holds')

    def together(self, source, answer=lambda request: 0.95, asynchronous=False):
        batches, lines = [], []

        def judges(requests):
            batches.append([request['question'] for request in requests])
            return [answer(request) for request in requests]

        async def judges_later(requests):
            return judges(requests)

        program = compile_source(source)
        if asynchronous:
            asyncio.run(program.run_async(lines.append, judges=judges_later))
        else:
            program.run(lines.append, judges=judges)
        return batches, lines

    DRAFTS = 'Let first draft be "Cats purr.".\nLet second draft be "Felines purr.".\n'

    @staticmethod
    def comparison(relation, says, body=''):
        return (f'If according to a judge, first draft {relation} second draft with at least 80% confidence:\n'
                f'  Say "{says}".\n{body}')

    def test_consecutive_comparisons_of_the_same_items_are_asked_together(self):
        source = self.DRAFTS + self.comparison('discusses', 'one') + self.comparison('contradicts', 'two') \
            + self.comparison('means the same as', 'three')
        for asynchronous in (False, True):
            with self.subTest(asynchronous=asynchronous):
                batches, lines = self.together(source, asynchronous=asynchronous)
                self.assertEqual([len(batch) for batch in batches], [3])
                self.assertEqual(lines, ['one', 'two', 'three'])

    def test_a_changed_item_is_judged_again(self):
        source = self.DRAFTS + self.comparison('discusses', 'one', '  Set second draft to "Dogs bark.".\n') \
            + self.comparison('contradicts', 'two')
        batches, lines = self.together(source, lambda request: 0.1 if 'Dogs' in request['state'] else 0.95)
        self.assertEqual([len(batch) for batch in batches], [2, 1])
        self.assertEqual(lines, ['one'])

    def test_a_comparison_after_a_possible_stop_is_not_asked_early(self):
        body = self.comparison('discusses', 'one', '  Stop.\n') + self.comparison('contradicts', 'two')
        source = ('To review a first draft (text) with a second draft (text):\n'
                  + ''.join(f'  {line}\n' for line in body.replace('first draft', 'the first draft')
                            .replace('second draft', 'the second draft').splitlines())
                  + 'Review "Cats purr." with "Felines purr.".\n')
        batches, lines = self.together(source)
        self.assertEqual([len(batch) for batch in batches], [1])
        self.assertEqual(lines, ['one'])

    def test_both_orders_of_a_preference_are_asked_together(self):
        source = self.DRAFTS + ('If according to a judge, first draft is preferable to second draft by "clarity" '
                                'with at least 80% confidence:\n  Say "yes".\n')

        def prefer_cats(request):
            first = request['state'].split('\n')[1] == 'Cats purr.'
            return dict(zip(request['choices'], (1, 0) if first else (0, 1)))

        batches, lines = self.together(source, prefer_cats)
        self.assertEqual([len(batch) for batch in batches], [2])
        self.assertEqual(lines, ['yes'])

    def test_an_unusable_answer_is_a_problem_at_its_own_comparison(self):
        source = self.DRAFTS + self.comparison('discusses', 'one') + self.comparison('contradicts', 'two')
        lines = []

        def judges(requests):
            return [7 if 'contradict' in request['question'] else 0.95 for request in requests]

        with self.assertRaisesRegex(EnglishError, 'chance is a number') as caught:
            compile_source(source).run(lines.append, judges=judges)
        self.assertEqual(lines, ['one'])
        self.assertEqual(caught.exception.line.number, 5)


if __name__ == '__main__':
    unittest.main()
