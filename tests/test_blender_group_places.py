import unittest

from englishscript import EnglishError, compile_source

STALLS = ('A stall has a price (money).\nA stall can be lit.\n'
          'There is a lit stall called One whose price is $3.\n'
          'There is a stall called Two whose price is $5.\n'
          'There is a lit stall called Three whose price is $7.\n')

SHADY = ('A stall has a price (money) and a private cost (money).\nA stall is shady when its cost is more than $1.\n'
         'There is a stall called One whose price is $3 and whose cost is $2.\n'
         'There is a stall called Two whose price is $5 and whose cost is $0.\n')

SPONSORS = ('A sponsor has a balance (money).\nA customer has a balance (money) and a sponsor (sponsor, if any).\n'
            'A customer can be lit.\nThere is a sponsor called S whose balance is $2.\n'
            'There is a lit customer called One whose balance is $5 and whose sponsor is S.\n'
            'There is a customer called Two whose balance is $6.\n')

FILTERS = (
    ('where it is lit', 'that are lit', 'that is lit'),
    ('where it is not lit', 'that are not lit', 'that is not lit'),
    ('where its price is more than $4', 'whose price is more than $4', 'whose price is more than $4'),
)

SEVERAL = {
    'count': 'Say the number of stalls {f}.',
    'total': 'Say the total price of all stalls {f}.',
    'average': 'Say (the average price of all stalls {f}) or else $0.',
    'largest': 'Say (the largest price of all stalls {f}) or else $0.',
    'median': 'Say (the median price of all stalls {f}) or else $0.',
    'sorted': 'Let o be all stalls {f} in order of price.\nFor each s in o:\n  Say s.',
    'reverse': 'Let o be stalls {f} in reverse order of price.\nFor each s in o:\n  Say s.',
    'first of': 'Say the first of (all stalls {f}) or else Two.',
    'last of': 'Say the last of (all stalls {f}) or else Two.',
    'a list': 'Let o be all stalls {f}.\nFor each s in o:\n  Say s.',
    'named loop': 'For each s in stalls {f}:\n  Say s.',
    'positions': 'For each s at n in stalls {f}:\n  Say "{{n}} {{s}}".',
    'named at once': 'For each s in stalls {f} at the same time:\n  Say s.',
    'role': 'To count a group (list of stalls):\n  Say the number of items in the group.\nCount all stalls {f}.',
    'fill': 'Say "{{the number of stalls {f}}} of them".',
    'keep': ('A market has a tally (number).\nThere is a market called M whose tally is 0.\n'
             'Keep M\'s tally as the number of stalls {f}.\nSay M\'s tally.'),
    'settled': 'Whenever everything has settled:\n  Say the number of stalls {f}.\nSet One\'s price to $9.',
    'search': ('Find a spare (whole number between 0 and 9) where:\n  spare is at least the number of stalls {f}.\n'
               'Minimize spare.\nIf none exists:\n  Say "none".\nSay spare.'),
    'all of them': 'If every s in all stalls {f} is lit:\n  Say "yes".\nOtherwise:\n  Say "no".',
}

ONE = {
    'loop': 'For each stall {f}:\n  Say the stall.',
    'ordered loop': 'For each stall {f} in reverse order of price:\n  Say the stall.',
    'loop at once': 'For each stall {f} at the same time:\n  Say the stall.',
    'superlative': 'Say the stall {f} with the largest price or else Two.',
    'there is': 'If there is a stall {f}:\n  Say "yes".\nOtherwise:\n  Say "no".',
    'every': 'If every stall {f} is lit:\n  Say "yes".\nOtherwise:\n  Say "no".',
    'of each total': 'Say the total of (the price of each stall {f}).',
    'of each average': 'Say the average of (the price of each stall {f}) or else $0.',
    'of each largest': 'Say the largest of (the price of each stall {f}) or else $0.',
    'of each smallest': 'Say the smallest of (the price of each stall {f}) or else $0.',
    'of each count': 'Say the number of items in (the price of each stall {f}).',
    'of each list': 'For each x in the price of each stall {f}:\n  Say x.',
}


def run(source):
    out = []
    compile_source(source).run(out=out.append)
    return out


class EveryPlaceTakesTheSameFilters(unittest.TestCase):
    def same(self, places, column):
        for name, body in places.items():
            for spellings in FILTERS:
                long, short = spellings[0], spellings[column]
                with self.subTest(place=name, filter=short):
                    head = ('EnglishScript 1.31.\n' if name == 'search' else '') + STALLS
                    expected = run(head + body.format(f=long) + '\n')
                    self.assertTrue(expected)
                    self.assertEqual(run(head + body.format(f=short) + '\n'), expected)

    def test_where_several_are_meant(self):
        self.same(SEVERAL, 1)

    def test_where_one_is_meant(self):
        self.same(ONE, 2)

    def test_the_filter_is_applied(self):
        self.assertEqual(run(STALLS + 'Say the total price of all stalls that are lit.\n'), ['$10'])
        self.assertEqual(run(STALLS + 'Say the total of (the price of each stall that is not lit).\n'), ['$5'])
        self.assertEqual(run(STALLS + 'For each s in stalls where it is lit:\n  Say s.\n'), ['One', 'Three'])

    def test_a_value_for_each_keeps_its_own_where(self):
        for filtered in ('where s is lit', 'that are lit', 'that are lit where s\'s price is more than $1'):
            with self.subTest(filter=filtered):
                self.assertEqual(run(STALLS + f'Say the total of the price of s for each s in stalls {filtered}.\n'), ['$10'])

    def test_a_filtered_loop_hands_on_what_it_checked(self):
        note = 'To note a price (money):\n  This verb works only when the price is more than $4.\n  Say the price.\n'
        for head, item in (('For each stall where its price is more than $4:', 'the stall'),
                           ('For each stall whose price is more than $4:', 'the stall'),
                           ('For each s in stalls where s\'s price is more than $4:', 's')):
            with self.subTest(head=head):
                self.assertEqual(run(STALLS + note + f'{head}\n  Note {item}\'s price.\n'), ['$5', '$7'])

    def test_a_value_for_each_knows_what_the_group_checked(self):
        for group in ('customers whose sponsor is not nothing', 'customers that are lit whose sponsor is not nothing',
                      'lit customers whose sponsor is not nothing',
                      'customers whose sponsor is not nothing and whose balance is more than $1',
                      'all customers that are lit whose sponsor is not nothing where c\'s balance is more than $1'):
            with self.subTest(group=group):
                self.assertEqual(run(SPONSORS + f'Say the total of c\'s sponsor\'s balance for each c in {group}.\n'), ['$2'])

    def test_a_group_checking_something_else_or_kept_earlier_teaches_nothing(self):
        for lines in ('Say the total of c\'s sponsor\'s balance for each c in customers whose balance is more than $1.\n',
                      'Say the total of c\'s sponsor\'s balance for each c in customers whose sponsor is nothing.\n',
                      'Let known be customers whose sponsor is not nothing.\n'
                      'Say the total of c\'s sponsor\'s balance for each c in known.\n'):
            with self.subTest(lines=lines):
                with self.assertRaises(EnglishError) as caught:
                    compile_source(SPONSORS + lines)
                self.assertIn('may be nothing', caught.exception.message)

    def test_of_each_takes_every_one_of_the_kind(self):
        self.assertEqual(run(STALLS + 'Say the total of the price of each stall.\n'), ['$15'])

    def test_example_cases(self):
        body = 'Example "a" for each stall {f}:\n  Expect the stall\'s price to be more than $0.\n'
        for spellings in FILTERS:
            for form in (spellings[0], spellings[2]):
                with self.subTest(filter=form):
                    compile_source(STALLS + body.format(f=form))


class Refusals(unittest.TestCase):
    def refused(self, body, words, head=STALLS):
        with self.assertRaises(EnglishError) as caught:
            compile_source(head + body + '\n')
        self.assertIn(words, f'{caught.exception.message} {caught.exception.hint}')

    def test_the_verb_agrees_with_how_many_are_meant(self):
        self.refused('If every stall that are lit is lit:\n  Say "y".', 'write "that is"')
        self.refused('Say the number of stalls that is lit.', 'write "that are"')

    def test_a_pick_without_of_says_what_to_write(self):
        for words in ('the first stall that is lit', 'the last stall where it is lit', 'the first 2 stalls'):
            with self.subTest(words=words):
                self.refused(f'Say {words}.', 'of all stalls')

    def test_a_random_one_says_what_to_write(self):
        self.refused('Say a random stall that is lit.', 'Pick from all stalls')

    def test_a_reaction_takes_no_filter(self):
        for form in ('where it is lit', 'that is lit', 'whose price is $3'):
            with self.subTest(form=form):
                self.refused(f'Whenever a stall {form} becomes lit:\n  Say "on".', 'takes no filter')

    def test_what_is_wrong_in_brackets_is_what_is_said(self):
        self.refused('Say the total of (the colour of each stall).', '"colour" is not a property')

    def test_a_value_that_is_never_nothing_suggests_brackets(self):
        self.refused('Say the average price of all stalls where its price is more than $4 or else $0.', 'in brackets')


class PrivateFiltersStayPrivate(unittest.TestCase):
    ASK = 'Ask the model "What?" about {value} and let the answer (text) be the reply.'

    def test_neither_spelling_reaches_a_model(self):
        ask = lambda value: self.ASK.format(value=value)
        places = {
            'count': ask('"{{the number of stalls {many}}}"'),
            'total': ask('"{{the total price of all stalls {many}}}"'),
            'superlative': ask('"{{the stall {one} with the largest price or else Two}}"'),
            'first of': ask('"{{the first of all stalls {many} or else Two}}"'),
            'loop': 'For each stall {one}:\n  ' + ask('"{{the stall}}"'),
            'positions': 'For each s at n in stalls {many}:\n  ' + ask('"{{n}}"'),
            'at once': 'For each stall {one} at the same time:\n  ' + ask('"{{the stall}}"'),
            'of each': ask('"{{the total of (the price of each stall {one})}}"'),
            'there is': 'If there is a stall {one}:\n  ' + ask('"x"'),
        }
        for name, body in places.items():
            for one, many in (('where it is shady', 'where it is shady'), ('that is shady', 'that are shady')):
                with self.subTest(place=name, filter=one):
                    with self.assertRaises(EnglishError) as caught:
                        compile_source(SHADY + body.format(one=one, many=many) + '\n')
                    self.assertIn('private', caught.exception.message)


class RelationshipPhrasesTakeTheSameFilters(unittest.TestCase):
    DEVICES = ('Use structured English.\nA person has a label (text).\nA device has an owner (person) and a price (money).\n'
               'A device can be lit.\nA person owns a device when the person is the device\'s owner.\n'
               'There is a person called Alice whose label is "Alex".\n'
               'There is a lit device called Tablet whose owner is Alice and whose price is $3.\n'
               'There is a device called Phone whose owner is Alice and whose price is $5.\n')

    def test_counts_and_loops(self):
        for body, expected in (
            ('Say the number of devices Alice owns that are lit.', ['1']),
            ('Say the number of devices Alice owns where it is lit.', ['1']),
            ('Say the number of devices Alice owns whose price is more than $4.', ['1']),
            ('For each device Alice owns that is lit:\n  Say the device.', ['Tablet']),
            ('For each device that Alice owns whose price is more than $4:\n  Say the device.', ['Phone']),
        ):
            with self.subTest(body=body):
                self.assertEqual(run(self.DEVICES + body + '\n'), expected)


if __name__ == "__main__":
    unittest.main()
