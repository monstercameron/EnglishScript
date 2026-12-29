import unittest
from fractions import Fraction

from englishscript import compile_source
from englishscript._deadlines import fire_due, next_due
from englishscript._obligations import record, transition
from englishscript.lexer import EnglishError
from englishscript.runtime import Pause, Reaction, Strands, Thing, World


class DeadlineTests(unittest.TestCase):
    def setUp(self):
        self.world = World(out=lambda text: None)
        self.debtor = Thing('party', 'Store', {})
        self.creditor = Thing('party', 'Customer', {})

    def make(self, within):
        return record(self.world, self.debtor, self.creditor, 'delivery', now=0, within=within)

    def test_due_time_is_exact_and_fires_reactions_at_the_boundary(self):
        heard = []
        self.world.reactions.append(Reaction(
            'obligation', 'overdue', lambda world, item: 'overdue' in item.marks, True,
            None, lambda world, item: heard.append(item), 'Whenever an obligation becomes overdue',
        ))
        item = self.make(Fraction(3, 2))
        self.assertEqual(next_due(self.world), Fraction(3, 2))
        self.assertEqual(fire_due(self.world, 1), 0)
        self.assertEqual(item.fields['status'], 'pending')
        self.assertEqual(fire_due(self.world, Fraction(3, 2)), 1)
        self.assertEqual(item.fields['status'], 'overdue')
        self.assertEqual(heard, [item])
        self.assertIsNone(next_due(self.world))

    def test_real_clock_float_uses_the_same_exact_boundary_as_recording(self):
        item = self.make(Fraction(1, 2))
        self.assertEqual(fire_due(self.world, 0.5), 1)
        self.assertEqual(item.fields['status'], 'overdue')

    def test_simulated_scheduler_stops_at_deadline_before_a_later_wait(self):
        heard = []
        strands = Strands(self.world, simulated=True)
        self.world.strands = strands
        self.world.reactions.append(Reaction(
            'obligation', 'overdue', lambda world, item: 'overdue' in item.marks, True,
            None, lambda world, item: heard.append(('overdue', strands.clock)),
            'Whenever an obligation becomes overdue',
        ))
        self.make(3)

        async def wait_until_five():
            await Pause(('time', Fraction(5)))
            heard.append(('finished waiting', strands.clock))

        strands.begin(wait_until_five())
        strands.drive()
        self.assertEqual(heard, [('overdue', Fraction(3)), ('finished waiting', Fraction(5))])

    def test_obligation_syntax_fires_its_reaction_during_a_virtual_wait(self):
        source = '''A party has a title (text).
There is a party called Store whose title is "Shop".
There is a party called Alice whose title is "Alice".
Whenever an obligation becomes overdue:
  Say "overdue".
Record that Store owes Alice a delivery within 2 seconds and let commitment be the obligation.
Wait for 5 seconds.
Say commitment's status.
'''
        output = []
        world = compile_source(source).run(out=output.append, simulated=True)
        self.assertEqual(output, ['overdue', 'overdue'])
        self.assertEqual(world.strands.clock, Fraction(5))

    def test_an_unattended_deadline_does_not_advance_or_keep_the_run_open(self):
        source = '''A party has a title (text).
There is a party called Store whose title is "Shop".
There is a party called Alice whose title is "Alice".
Record that Store owes Alice a delivery within 2 seconds and let commitment be the obligation.
'''
        world = compile_source(source).run(out=lambda _: None, simulated=True)
        self.assertEqual(world.strands.clock, 0)
        self.assertEqual(world.globals.vars['commitment'].fields['status'], 'pending')

    def test_status_changes_and_restore_reconcile_without_stale_deadlines(self):
        item = self.make(10)
        restore = self.world.snapshot(self.world.globals)
        transition(self.world, item, 'fulfilled')
        self.assertIsNone(next_due(self.world))
        restore()
        self.assertEqual(next_due(self.world), Fraction(10))
        self.assertEqual(fire_due(self.world, 10), 1)
        self.assertEqual(item.fields['status'], 'overdue')

    def test_rolled_back_creation_is_not_scheduled(self):
        restore = self.world.snapshot(self.world.globals)
        item = self.make(5)
        self.assertEqual(next_due(self.world), Fraction(5))
        restore()
        self.assertIsNone(next_due(self.world))
        self.assertEqual(fire_due(self.world, 5), 0)
        self.assertTrue(item.removed or item not in self.world.things.get('obligation', ()))

    def test_user_kind_named_obligation_is_not_scheduled(self):
        ordinary = Thing('obligation', 'ordinary object', {
            'status': 'pending', 'due at': Fraction(0),
        })
        self.world.things.setdefault('obligation', []).append(ordinary)
        self.assertIsNone(next_due(self.world))
        self.assertEqual(fire_due(self.world, 10), 0)
        self.assertEqual(ordinary.fields['status'], 'pending')

    def test_due_firing_is_deferred_during_an_uncommitted_world_action(self):
        item = self.make(1)
        self.world.busy = True
        try:
            self.assertEqual(fire_due(self.world, 1), 0)
        finally:
            self.world.busy = False
        self.assertEqual(item.fields['status'], 'pending')
        self.assertEqual(fire_due(self.world, 1), 1)

    def test_failed_due_reaction_rolls_back_status_and_deadline(self):
        item = self.make(1)

        def fail(world, thing):
            raise EnglishError('failed reaction')

        self.world.reactions.append(Reaction(
            'obligation', 'overdue', lambda world, thing: 'overdue' in thing.marks, True,
            None, fail, 'Whenever an obligation becomes overdue',
        ))
        with self.assertRaises(EnglishError):
            fire_due(self.world, 1)
        self.assertEqual(item.fields['status'], 'pending')
        self.assertEqual(next_due(self.world), Fraction(1))

    def test_failed_due_reaction_stops_the_scheduler_instead_of_retrying(self):
        item = self.make(1)
        strands = Strands(self.world, simulated=True)
        self.world.strands = strands

        def fail(world, thing):
            raise EnglishError('failed reaction')

        self.world.reactions.append(Reaction(
            'obligation', 'overdue', lambda world, thing: 'overdue' in thing.marks, True,
            None, fail, 'Whenever an obligation becomes overdue',
        ))

        async def wait_until_two():
            await Pause(('time', Fraction(2)))

        strands.begin(wait_until_two())
        with self.assertRaisesRegex(EnglishError, 'failed reaction'):
            strands.drive()
        self.assertEqual(strands.clock, Fraction(1))
        self.assertEqual(item.fields['status'], 'pending')
        self.assertEqual(next_due(self.world), Fraction(1))


if __name__ == '__main__':
    unittest.main()
