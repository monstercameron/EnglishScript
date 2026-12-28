import asyncio
from dataclasses import replace
import unittest

from englishscript import compile_source
from englishscript._causal_repair import TraceObserver


SOURCE = (
    'A lamp is a kind of thing.\n'
    'A lamp can be lit.\n'
    'A lamp can be warm.\n'
    'A lamp can be humming.\n'
    'There is a lamp called Torch.\n'
    'There is a lamp called Bell.\n'
    'There is a lamp called Desk.\n'
    'There is a lamp called Alarm.\n'
    'There is a lamp called Siren.\n'
    'There is a lamp called Solo.\n'
    'Whenever Torch becomes lit:\n'
    '  Now Bell is lit.\n'
    '  Now Desk is warm.\n'
    'Whenever Torch becomes not lit:\n'
    '  Now Bell is not lit.\n'
    '  Now Alarm is not humming.\n'
    '  Now Siren is not warm.\n'
    '  Now Desk is not warm.\n'
    'Whenever Bell becomes lit:\n'
    '  Now Alarm is humming.\n'
    'Whenever Alarm becomes humming:\n'
    '  Now Siren is warm.\n'
    'Now Torch is lit.\n'
    'Now Torch is not lit.\n'
    'Now Torch is lit.\n'
    'Now Solo is lit.'
)


class TransitiveCauseTests(unittest.TestCase):
    def run_program(self):
        observer = TraceObserver(classify_internal=lambda item: True)
        program = compile_source(SOURCE)

        async def run():
            world = await program.run_async(
                trace=observer,
                on_world=observer.bind_world,
                out=lambda text: None,
                simulated=True,
            )
            return world, observer.finish(world)

        world, observations = asyncio.run(run())
        return world, observer, observations

    def test_nested_reactions_restore_outer_cause_for_siblings(self):
        _, observer, observations = self.run_program()
        first_trigger = next(item for item in observations if item.sentence == 'Now Torch is lit.')
        bell_changes = [item for item in observations if item.sentence == 'Now Bell is lit.']
        alarm_changes = [item for item in observations if item.sentence == 'Now Alarm is humming.']
        siren_changes = [item for item in observations if item.sentence == 'Now Siren is warm.']
        desk_changes = [item for item in observations if item.sentence == 'Now Desk is warm.']

        edges = {(edge.cause_id, edge.consequence_id) for edge in observer.causal_edges}
        self.assertEqual(len(bell_changes), 2)
        self.assertEqual(len(alarm_changes), 2)
        self.assertEqual(len(siren_changes), 2)
        self.assertEqual(len(desk_changes), 2)
        self.assertIn((first_trigger.event_id, bell_changes[0].event_id), edges)
        self.assertIn((bell_changes[0].event_id, alarm_changes[0].event_id), edges)
        self.assertIn((alarm_changes[0].event_id, siren_changes[0].event_id), edges)
        self.assertIn((first_trigger.event_id, desk_changes[0].event_id), edges)

    def test_repeated_toggle_keeps_each_causal_chain_separate(self):
        _, observer, observations = self.run_program()
        torch_changes = [item for item in observations if item.sentence in (
            'Now Torch is lit.', 'Now Torch is not lit.')]
        bell_changes = [item for item in observations if item.sentence == 'Now Bell is lit.']
        alarm_changes = [item for item in observations if item.sentence == 'Now Alarm is humming.']
        siren_changes = [item for item in observations if item.sentence == 'Now Siren is warm.']
        edges = {(edge.cause_id, edge.consequence_id) for edge in observer.causal_edges}

        self.assertEqual(len(torch_changes), 3)
        self.assertEqual(len(bell_changes), 2)
        self.assertEqual(len(alarm_changes), 2)
        self.assertEqual(len(siren_changes), 2)
        self.assertIn((torch_changes[0].event_id, bell_changes[0].event_id), edges)
        self.assertIn((torch_changes[2].event_id, bell_changes[1].event_id), edges)
        self.assertIn((bell_changes[1].event_id, alarm_changes[1].event_id), edges)
        self.assertIn((alarm_changes[1].event_id, siren_changes[1].event_id), edges)
        self.assertNotIn((torch_changes[0].event_id, bell_changes[1].event_id), edges)

    def test_disconnected_activity_and_mismatched_signals_do_not_create_edges(self):
        world, observer, observations = self.run_program()
        solo = next(item for item in observations if item.sentence == 'Now Solo is lit.')
        self.assertFalse(any(edge.consequence_id == solo.event_id for edge in observer.causal_edges))

        trigger = next(item for item in observations if item.sentence == 'Now Torch is lit.')
        serial = world.named['torch'].serial
        self.assertIsNone(observer._matching_mark_cause(trigger, (serial, 'warm', True)))
        self.assertIsNone(observer._matching_mark_cause(trigger, (serial + 1000, 'lit', True)))
        self.assertIsNone(observer._matching_mark_cause(trigger, (serial, 'lit', False)))
        self.assertIsNone(observer._matching_mark_cause(trigger, 'Torch became lit'))

        ambiguous = replace(trigger, mark_changes=trigger.mark_changes * 2)
        self.assertIsNone(observer._matching_mark_cause(ambiguous, (serial, 'lit', True)))

    def test_runtime_signals_that_do_not_match_the_transition_create_no_edges(self):
        observer = TraceObserver(classify_internal=lambda item: True)

        class MismatchingSignals:
            def observe_cause(self, signal):
                serial, mark, desired = signal
                observer.observe_cause((serial, mark, not desired))

            def __call__(self, *args):
                observer(*args)

        async def run():
            world = await compile_source(SOURCE).run_async(
                trace=MismatchingSignals(),
                on_world=lambda world: observer.bind_world(world),
                out=lambda text: None,
                simulated=True,
            )
            observer.finish(world)

        asyncio.run(run())
        self.assertEqual(observer.causal_edges, ())


class CreditTests(unittest.TestCase):
    """The first two cases of Recording in test_blender_compare_runs.py, asked of `causes`."""

    def observe(self, source):
        program, observer = compile_source(source), TraceObserver()

        async def run():
            observer.finish(await program.run_async(
                out=observer.observe_output, err=lambda *_: None, trace=observer, on_world=observer.bind_world,
                simulated=True))

        asyncio.run(run())
        lines = {each.event_id: each.line for each in observer.observations}
        return ([each.line for each in observer.observations if each.state_changed],
                [(lines[edge.cause_id], lines[edge.consequence_id]) for edge in observer.causal_edges])

    def test_a_change_belongs_to_the_sentence_that_made_it_and_not_to_the_answer_it_used(self):
        changed, edges = self.observe('''Let the count be 0.
To work out the fee (number) of a size (number):
  If the size is more than 3:
    The answer is 7.
  The answer is the size.
To tally a size (number), giving (number):
  Add 1 to the count.
  The answer is the count.
Set the count to the fee of 5.
Let the other be 0.
Tally 3 and set the other to the result.
''')
        self.assertEqual(changed, [1, 9, 10, 7, 11])
        self.assertEqual(edges, [(11, 7)])

    def test_a_sentence_after_a_reaction_is_not_part_of_it(self):
        changed, edges = self.observe('''A door has a tint (text).
A door can be open.
There is a door called Front whose tint is "red".
Let the count be 0.
Whenever a door becomes open:
  Add 1 to the count.
If the count is 0:
  Now Front is open.
  Add 10 to the count.
''')
        self.assertEqual(changed, [3, 4, 8, 6, 9])
        self.assertEqual(edges, [(7, 8), (8, 6)])


if __name__ == '__main__':
    unittest.main()
