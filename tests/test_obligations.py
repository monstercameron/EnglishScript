import unittest
from fractions import Fraction

from englishscript import compile_source
from englishscript._obligations import find, items, mark_due, record, transition
from englishscript.lexer import EnglishError
from englishscript.runtime import Reaction, Thing, World


class ObligationTests(unittest.TestCase):
    def setUp(self):
        self.world = World(out=lambda text: None)
        self.debtor = Thing('party', 'Store', {})
        self.creditor = Thing('party', 'Customer', {})

    def make(self, subject=None, within=10):
        return record(self.world, self.debtor, self.creditor, 'delivery', subject, now=0, within=within)

    def test_deadline_and_reaction(self):
        heard = []
        self.world.reactions.append(Reaction('obligation', 'overdue',
            lambda world, item: 'overdue' in item.marks, True, None,
            lambda world, item: heard.append(item), 'Whenever an obligation becomes overdue'))
        item = self.make(within=Fraction(3, 2))
        mark_due(self.world, 1)
        self.assertEqual(item.fields['status'], 'pending')
        mark_due(self.world, Fraction(3, 2))
        mark_due(self.world, 4)
        self.assertEqual(heard, [item])
        transition(self.world, item, 'fulfilled')
        self.assertEqual(item.fields['status'], 'fulfilled')

    def test_identity_and_ambiguity(self):
        one, two = Thing('order', 'one', {}), Thing('order', 'two', {})
        first, second = self.make(one), self.make(two)
        self.assertIs(find(self.world, 'delivery', one), first)
        self.assertIs(find(self.world, 'delivery', two), second)
        with self.assertRaises(EnglishError) as error:
            find(self.world, 'delivery')
        self.assertEqual(error.exception.kind, 'ambiguous obligation')

    def test_transitions_and_deadline_refusals(self):
        with self.assertRaises(EnglishError):
            self.make(within=0)
        item = self.make()
        transition(self.world, item, 'waived')
        mark_due(self.world, 20)
        self.assertEqual(item.fields['status'], 'waived')
        with self.assertRaises(EnglishError):
            transition(self.world, item, 'fulfilled')

    def test_world_snapshot_restores_creation_and_status(self):
        existing = self.make()
        restore = self.world.snapshot(self.world.globals)
        transition(self.world, existing, 'fulfilled')
        created = self.make()
        restore()
        self.assertEqual(existing.fields['status'], 'pending')
        self.assertNotIn(created, self.world.things['obligation'])
        self.assertNotIn(created, items(self.world))
        mark_due(self.world, 10)
        self.assertEqual(existing.fields['status'], 'overdue')
        with self.assertRaises(EnglishError):
            transition(self.world, created, 'fulfilled')

    def test_user_obligation_kind_is_not_registered(self):
        unrelated = Thing('obligation', 'other', {'status': 'pending', 'due at': 1})
        self.world.things['obligation'] = [unrelated]
        mark_due(self.world, 2)
        self.assertEqual(unrelated.fields['status'], 'pending')
        self.assertEqual(items(self.world), ())


class ObligationSourceTests(unittest.TestCase):
    parties = ('A party has a title (text).\n'
               'There is a party called Store whose title is "Shop".\n'
               'There is a party called Alice whose title is "Alice".\n')
    create = 'Record that Store owes Alice a delivery within 2 seconds and let commitment be the obligation.\n'

    def test_record_and_discharge(self):
        output = []
        compile_source(self.parties + self.create + "Discharge commitment.\nSay commitment's status.\n").run(
            out=output.append, simulated=True)
        self.assertEqual(output, ['fulfilled'])

    ORDERS = '''An order has a buyer (party).
An order can be paid.
An order can be delivered.
There is an order called First whose buyer is Alice.
There is an order called Second whose buyer is Alice.
'''

    def test_plain_sentences_create_and_settle_the_duty_for_one_subject(self):
        source = self.parties + self.ORDERS + '''Whenever an order becomes paid:
  Store owes the order's buyer a delivery for the order within 5 days.
Whenever an order becomes delivered:
  Discharge the delivery obligation for the order.
Whenever an obligation becomes overdue:
  Say "Overdue {the obligation's kind}: {the obligation's debtor} owes {the obligation's creditor}.".
Now First is paid.
Now Second is paid.
Wait for 1 day.
Now First is delivered.
Wait for 6 days.
'''
        output = []
        world = compile_source(source).run(out=output.append, simulated=True)
        self.assertEqual(output, ['Overdue delivery: Store owes Alice.'])
        self.assertEqual([item.fields['status'] for item in items(world)], ['fulfilled', 'overdue'])

    def test_a_described_duty_must_match_exactly_one(self):
        owes = 'Store owes Alice a refund within 3 days.\n'
        for source, message in (('Waive the refund obligation.\n', 'No open obligation'),
                                (owes + owes + 'Waive the refund obligation.\n', 'More than one open obligation')):
            with self.subTest(source=source), self.assertRaisesRegex(EnglishError, message):
                compile_source(self.parties + source).run(out=lambda text: None, simulated=True)

    def test_a_duty_needs_a_deadline(self):
        with self.assertRaises(EnglishError):
            compile_source(self.parties + 'Store owes Alice a refund.\n')

    def test_try_rollback(self):
        source = (self.parties + 'Try:\n  ' + self.create + '  Fail because "cancel".\n'
                  'If that fails:\n  Say "rolled back".\n')
        output = []
        world = compile_source(source).run(out=output.append, simulated=True)
        self.assertEqual(output, ['rolled back'])
        self.assertEqual(world.things.get('obligation', []), [])

    def test_normal_verb_is_not_replaced(self):
        output = []
        compile_source('To discharge:\n  Say "ordinary".\nDischarge.\n').run(out=output.append)
        self.assertEqual(output, ['ordinary'])

    def test_normal_verb_after_opt_in(self):
        output = []
        source = self.parties + self.create + 'To discharge:\n  Say "ordinary".\nDischarge.\n'
        compile_source(source).run(out=output.append, simulated=True)
        self.assertEqual(output, ['ordinary'])

    def test_record_verb_with_owes_named_value(self):
        source = ('To record that a item (text):\n  Say the item.\n'
                  'Let owes be "Invoice".\nRecord that owes.\n')
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ['Invoice'])

    def test_record_verb_with_owes_after_opt_in(self):
        source = ('Whenever an obligation becomes overdue:\n  Say "late".\n' +
                  'To record that a item (text) with a note (text):\n'
                  '  Say "{the item}: {the note}".\n'
                  'Let owes be "Invoice".\nRecord that owes with "paid".\n')
        output = []
        compile_source(source).run(out=output.append, simulated=True)
        self.assertEqual(output, ['Invoice: paid'])

    def test_direct_mutations_and_creation_are_refused(self):
        for body in ("Set commitment's status to \"waived\".", 'Now commitment is overdue.',
                     'There is an obligation called Other.',
                     'Keep each obligation overdue when its status is "pending".'):
            with self.subTest(body=body), self.assertRaises(EnglishError):
                compile_source(self.parties + self.create + body)

    def test_removing_obligation_is_refused_through_alias(self):
        source = self.parties + self.create + 'Let alias (thing) be commitment.\nRemove alias.'
        with self.assertRaisesRegex(EnglishError, 'cannot be removed'):
            compile_source(source).run(simulated=True)


if __name__ == '__main__':
    unittest.main()
