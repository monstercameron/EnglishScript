import unittest

from englishscript import EnglishError, compile_source

HEAD = ('A sponsor has a balance (money).\n'
        'A customer has a balance (money), a score (number) and a sponsor (sponsor, if any).\n'
        'A customer can be lit.\n'
        'There is a sponsor called S whose balance is $2.\n'
        'There is a lit customer called One whose balance is $5, whose score is 1 and whose sponsor is S.\n'
        'There is a customer called Two whose balance is $6 and whose score is 2.\n'
        'Let nums be a list of 1, 2 and 3.\n')


def run(body):
    said = []
    compile_source(HEAD + body).run(out=said.append)
    return said


class OneForm(unittest.TestCase):
    def test_a_guard_takes_is_as_well_as_to_be(self):
        for guard in ('n is more than 0', 'n to be more than 0', 'n is at least 1 and n is at most 3'):
            with self.subTest(guard=guard):
                verb = f'To check an n (number):\n  Require {guard}.\n  Say n.\n'
                self.assertEqual(run(verb + 'Check 2.\n'), ['2'])
                self.assertEqual(run(verb + 'Try:\n  Check 0.\nIf that fails:\n  Say "no".\n'), ['no'])

    def test_and_joins_that_to_any_filter(self):
        for body, said in (
                ('Say the number of customers whose score is 1 and that are lit.\n', ['1']),
                ('Say the number of customers that are lit and that are not lit.\n', ['0']),
                ('For each customer whose score is 1 and that is lit:\n  Say the customer.\n', ['One']),
                ('For each c in customers that are lit and that are lit:\n  Say c.\n', ['One']),
                ('Say the total of c\'s balance for each c in customers whose score is 1 and that are lit.\n', ['$5'])):
            with self.subTest(body=body):
                self.assertEqual(run(body), said)


class PlanningAndOpenQuestions(unittest.TestCase):
    def test_a_comparison_says_largest_and_smallest(self):
        forecast = ('Imagine {name} the upgrade over 90 days:\n  Spend {spend} today.\n'
                    '  Within 90 days, a return contributes $50.\n  Consider these outcomes:\n'
                    '    {chance} have a return.\n    {rest} have nothing.\n  Call the forecast {label}.\n')
        both = (forecast.format(name='declining', spend='$0', chance='60%', rest='40%', label='standard service')
                + forecast.format(name='granting', spend='$8', chance='80%', rest='20%', label='express service'))
        for most, least in (('largest', 'smallest'), ('greatest', 'lower')):
            with self.subTest(most=most):
                said = []
                compile_source(both + 'Compare standard service and express service over 90 days:\n'
                                      f'  Prefer the {most} expected contribution.\n'
                                      f'  When tied, prefer the {least} cost today.\n'
                                      '  Call the recommendation the preferred service.\n'
                                      'Say the choice of the preferred service or else "review".\n').run(out=said.append)
                self.assertEqual(said, ['express service'])

    def test_if_inside_find_names_when(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source('Find a k (whole number between 0 and 9) where:\n  k is at most 2.\n'
                           '  If k is 1:\n    k is at most 0.\nMaximize k.\nSay k.\n')
        self.assertEqual(caught.exception.hint, 'Write: When k is 1:')

    def test_an_open_question_elsewhere_names_if(self):
        head = 'It is undecided whether:\n  Weekends count.\nUntil decided:\n  Say "wait".\n'
        for body in ('Say whether weekends count.\n', 'Let x be weekends count.\n'):
            with self.subTest(body=body):
                with self.assertRaises(EnglishError) as caught:
                    compile_source(head + body)
                self.assertEqual(caught.exception.hint, 'Write: If weekends count:')


class OneWayToNameWhatASentenceGives(unittest.TestCase):
    def test_a_queue_gives_the_item(self):
        queue = 'Let waiting be an empty queue of text.\nAdd "Ada" to the back of waiting.\n'
        for take in ('and let person be the item.', 'and let person be the result.', 'as person.'):
            with self.subTest(take=take):
                said = []
                compile_source(queue + f'Take the first of waiting {take}\nSay person.\n').run(out=said.append)
                self.assertEqual(said, ['Ada'])

    def test_an_agreement_reads_every_kind_of_name(self):
        source = ('Find agreement for price from 1 through 9 and day from 1 through 14:\n'
                  '  Alice wants the price to be at most 5.\n  Bob wants the price to be at least 3.\n'
                  '  Alice prefers the smallest day.\n  Bob prefers the largest price.\n'
                  '  Let {} be the result for price.\n  Let {} be the result for day.\n'
                  '  Let the conflicts be the conflicts.\nSay {}.\nSay {}.\n')
        for price, day in (('agreed price', 'agreed day'), ('price', 'day'), ('theory', 'result'),
                           ('the price', 'the day')):
            with self.subTest(price=price, day=day):
                said = []
                compile_source(source.format(price, day, price, day)).run(out=said.append)
                self.assertEqual(said, ['5', '1'])

    def test_a_queue_item_takes_the_same_names_and_refusals_either_way(self):
        queue = 'Let waiting be an empty queue of text.\nAdd "Ada" to the back of waiting.\n'
        for name in ('item', 'the next person', 'theory', 'last in waiting line'.split()[0]):
            for take in (f'as {name}.', f'and let {name} be the item.'):
                with self.subTest(take=take):
                    said = []
                    compile_source(queue + f'Take the first of waiting {take}\nSay {name}.\n').run(out=said.append)
                    self.assertEqual(said, ['Ada'])
        for name in ('item', 'waiting'):
            refused = []
            for take in (f'as {name}.', f'and let {name} be the item.'):
                with self.assertRaises(EnglishError) as caught:
                    compile_source(queue + f'Let item be 1.\nTake the first of waiting {take}\n')
                refused.append((caught.exception.message, caught.exception.line.number, caught.exception.col))
            with self.subTest(name=name):
                self.assertEqual(refused[0], refused[1])

    def test_a_forecast_and_a_recommendation_are_named_with_let(self):
        forecast = ('Imagine a plan over 90 days:\n  Spend $1 today.\n  Within 90 days, a return contributes $50.\n'
                    '  Consider these outcomes:\n    60% have a return.\n    40% have nothing.\n  Let {} be the {}.\n')
        said = []
        compile_source(forecast.format('one', 'forecast') + forecast.format('two', 'result')
                       + 'Compare one and two over 90 days:\n  Prefer the largest expected contribution.\n'
                         '  Let the pick be the recommendation.\nSay the pick\'s choice or else "neither".\n'
                         'Say two\'s expected contribution.\n').run(out=said.append)
        self.assertEqual(said, ['neither', '$29'])

    def test_an_agreement_names_its_result_and_conflicts_with_let(self):
        said = []
        compile_source('Find agreement for day from 1 through 14:\n  Alice wants the day to be at most 9.\n'
                       '  Bob wants the day to be at least 7.\n  Alice prefers the smallest day.\n'
                       '  Balance everyone\'s preferences.\n  Let chosen day be the result.\n'
                       '  Let the objections be the conflicts.\nSay chosen day.\n'
                       'Say the number of items in objections.\n').run(out=said.append)
        self.assertEqual(said, ['7', '0'])


class RefusalsNameTheForm(unittest.TestCase):
    def test_each_shows_what_to_write(self):
        for body, words in (
                ('Say the number of customers whose sponsor\'s balance is more than $1.\n', 'write "where"'),
                ('Say the number of customers who are lit.\n', '... that are lit'),
                ('Say the number of customers with balance more than $5.\n', '... whose balance is'),
                ('Say the number of customers whose score is 1 or 2.\n', 'its score is 1 or its score is 2'),
                ('Say the customer with the largest balance where it is lit.\n', 'goes before "with"'),
                ('Say the customer with the largest balance that is lit.\n', 'goes before "with"'),
                ('If no customers are lit:\n  Say "a".\n', 'write "no customer"'),
                ('If every customers are lit:\n  Say "a".\n', 'write "every customer"'),
                ('Say the number of items in the list of x + 1 for each x at n in nums.\n', 'For each x at n'),
                ('Let o be the list of x for each x in nums with their positions.\n', 'For each x at n')):
            with self.subTest(body=body):
                with self.assertRaises(EnglishError) as caught:
                    compile_source(HEAD + body)
                self.assertIn(words, f'{caught.exception.message} {caught.exception.hint}')


class OlderFormsBesideTheNewOnes(unittest.TestCase):
    def test_expect_takes_is_as_require_does(self):
        source = HEAD + 'Example "a":\n  Expect One\'s score is 1.\n  Expect Two is not lit.\n  Expect One is not lit.\n'
        report = compile_source(source).test_report()
        self.assertEqual([outcome.held for run in report.runs for outcome in run.outcomes], [True, True, False])

    def test_refusals_name_the_form(self):
        for body, words in (
                ('Example "a":\n  For example, One\'s score to be 1.\n', 'written "is"'),
                ('Wait 1 second.\n', 'Wait for 1 second.'),
                ('After 1 second:\n  Say "x".\n', 'Wait for 1 second.'),
                ('Within 1 second:\n  Say "x".\n', 'Try within 1 second:'),
                ('When One is lit:\n  Say "x".\n', 'begins with "Whenever"'),
                ('Once One is lit:\n  Say "x".\n', 'begins with "Whenever"'),
                ('Every time One\'s score changes:\n  Say "x".\n', 'not "Every time"')):
            with self.subTest(body=body):
                with self.assertRaises(EnglishError) as caught:
                    compile_source(HEAD + body)
                self.assertIn(words, f'{caught.exception.message} {caught.exception.hint}')


if __name__ == "__main__":
    unittest.main()
