import random
import unittest
from fractions import Fraction

from englishscript import compile_source
from englishscript.compiler import prove_source

HEADER = 'EnglishScript 1.41.\n'
NAMES = ('the first', 'the second', 'the third')
CLAIMS = {'is at least': lambda a, b: a >= b, 'is at most': lambda a, b: a <= b, 'is more than': lambda a, b: a > b,
          'is less than': lambda a, b: a < b, 'is': lambda a, b: a == b}
BOX = 'the first is at least 2 and the first is at most 3 and the second is at least -5 and the second is at most 4'


def verb(body, only_when=None):
    allowed = f'  This verb works only when {only_when}.\n' if only_when else ''
    return (f'{HEADER}To mix a first (number) with a second (number) by a third (number), giving (number):\n{allowed}'
            + ''.join(f'  {line}\n' for line in body))


def claimed(source):
    return next(one for one in prove_source(source)[0] if one.line.text.strip().startswith('In every case'))


def about(claim, only_when=None):
    return claimed(verb([f'In every case, {claim}.', 'The answer is 1.'], only_when))


class Products(unittest.TestCase):
    def test_the_same_factors_are_the_same_product_however_they_are_written(self):
        for claim in ('the first * the second is the second * the first',
                      'the first * (the second + 1) is the first * the second + the first',
                      '(the first * the second) * the third is the third * (the second * the first)'):
            self.assertEqual(about(claim).status, 'holds', claim)

    def test_what_the_factors_say_of_a_product(self):
        for claim, only_when in (
                ('the first * the first is at least 0', None),
                ('(the first - the second) * (the first - the second) is at least 0', None),
                ('the first * the second is less than 0', 'the first is more than 0 and the second is less than 0'),
                ('the first * the second is 0', 'the first is 0'),
                ('the first * the second is at least -15 and the first * the second is at most 12', BOX),
                ('the first * the second is at least 1', 'the first is a whole number and the second is a whole number '
                                                         'and the first is more than 0 and the second is more than 0')):
            self.assertEqual(about(claim, only_when).status, 'holds', claim)

    def test_a_bound_found_after_the_product_was_made(self):
        found = claimed(verb(['Let p be the first * the second.', 'If the first is more than 0 and the second is more than 0:',
                              '  In every case, p is more than 0.', 'The answer is p.']))
        self.assertEqual(found.status, 'holds')

    def test_a_false_claim_comes_with_factors_that_really_multiply_to_it(self):
        found = about('the first * the second is at most 11', BOX)
        self.assertEqual(found.status, 'fails')
        self.assertIn('the first is 3 and the second is 4', found.message)
        self.assertEqual(about('the first * the second is at least 0').status, 'fails')

    def test_a_product_elsewhere_does_not_hide_a_failure(self):
        found = claimed(verb(['Let p be the first * the second.', 'In every case, the third is at least 0.', 'The answer is p.']))
        self.assertEqual(found.status, 'fails')

    def test_what_the_bounds_do_not_settle_is_not_claimed(self):
        found = about('the first * the first + the second * the second is at least the first * the second')
        self.assertEqual(found.status, 'unknown')
        found = claimed(verb(['Let p be the first / the second.', 'In every case, p * the second is the first.', 'The answer is p.'],
                             'the second is more than 0'))
        self.assertEqual(found.status, 'unknown')

    def test_a_product_keeps_its_factors_when_a_name_or_a_property_changes(self):
        for body in (['Let p be the first * the second.', 'Let n be the first.', 'Set n to 1.', 'In every case, p is n * the second.'],
                     ['Let p be the first * the second.', 'If the third is more than 0:', '  Set p to the first * the third.',
                      'In every case, p is the first * the second.'],
                     ['Let p be 0.', 'If the third is more than 0:', '  Set p to the first * the third.', 'Otherwise:',
                      '  Set p to the second * the third.', 'In every case, p is the first * the third.']):
            self.assertEqual(claimed(verb([*body, 'The answer is p.'])).status, 'fails', body)
        box = HEADER + ("A box has a width (number) and a depth (number).\nTo widen a box:\n  Let area be the box's width * the box's depth.\n"
                        "  Set the box's width to 7.\n  In every case, area is the box's width * the box's depth.\n")
        self.assertEqual(claimed(box).status, 'fails')

    def test_random_claims_agree_with_what_the_program_does(self):
        chance, seen = random.Random(178), {'holds': 0, 'fails': 0, 'unknown': 0}
        for _ in range(150):
            limits = [tuple(sorted((chance.randint(-4, 4), chance.randint(-4, 4)))) for _ in NAMES]
            open_ends = [(low if chance.random() < .7 else None, high if chance.random() < .7 else None) for low, high in limits]
            allowed = ' and '.join(f'{name} is {word} {end}' for name, ends in zip(NAMES, open_ends)
                                   for word, end in zip(('at least', 'at most'), ends) if end is not None)
            left, right, word = made(chance, 2), made(chance, 1), chance.choice(list(CLAIMS))
            if chance.random() < .3 and isinstance(left, tuple) and left[0] in '+*':
                right = left[0], left[2], left[1]
            source = verb([f'Let p be {written(left)}.', f'In every case, p {word} {written(right)}.', 'The answer is p.'], allowed or None)
            found = claimed(source)
            seen[found.status] += 1
            if found.status == 'fails':
                state, model = found.witness.state, found.witness.model
                case = [state.env[name.removeprefix('the ')][1].eval(model) for name in NAMES]
                self.assertTrue(inside(case, open_ends), source)
                self.assertFalse(CLAIMS[word](worth(left, case), worth(right, case)), source)
            for _ in range(60 if found.status == 'holds' else 0):
                case = [Fraction(chance.randint(-12, 12), chance.choice((1, 2, 3))) for _ in NAMES]
                if inside(case, open_ends):
                    self.assertTrue(CLAIMS[word](worth(left, case), worth(right, case)), f'{source}{case}')
            case = [chance.randint(*limit) for limit in limits]
            if seen[found.status] % 10 == 1:
                said = []
                compile_source(f'{source}Mix {case[0]} with {case[1]} by {case[2]} and let outcome be the result.\nSay "{{outcome}}".\n',
                               prove=False).run(said.append)
                self.assertEqual(Fraction(said[0].replace(',', '').replace('\N{MINUS SIGN}', '-')), worth(left, case), source)
        self.assertGreater(min(seen['holds'], seen['fails']), 10)


def made(chance, depth):
    if depth == 0 or chance.random() < .2:
        return chance.randrange(3) if chance.random() < .8 else str(chance.randint(1, 4))
    return chance.choice('+-***'), made(chance, depth - 1), made(chance, depth - 1)


def written(term, inside=False):
    if not isinstance(term, tuple):
        return NAMES[term] if isinstance(term, int) else term
    said = f'{written(term[1], True)} {term[0]} {written(term[2], True)}'
    return f'({said})' if inside else said


def worth(term, case):
    if not isinstance(term, tuple):
        return Fraction(case[term]) if isinstance(term, int) else Fraction(term)
    one, other = worth(term[1], case), worth(term[2], case)
    return one + other if term[0] == '+' else one - other if term[0] == '-' else one * other


def inside(case, ends):
    return all((low is None or value >= low) and (high is None or value <= high) for value, (low, high) in zip(case, ends))


if __name__ == '__main__':
    unittest.main()
