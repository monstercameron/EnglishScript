import asyncio
import unittest

from englishscript import compile_source
from englishscript import _patches
from englishscript._causal_repair import TraceObserver


def allow(world, target, key, action, change):
    return True


class TraceRepairTests(unittest.TestCase):
    def run_with_observer(self, source):
        observer = TraceObserver(classify_internal=lambda item: item.sentence.startswith(('Now ', 'Set ')))
        program = compile_source(source)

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

    def test_runtime_reaction_links_matching_mark_write_to_its_actual_consequence(self):
        world, observer, observations = self.run_with_observer(
            'A lamp has a power (number).\n'
            'A lamp can be lit.\n'
            'There is a lamp called Torch whose power is 1.\n'
            'There is a lamp called Bell whose power is 0.\n'
            'Whenever Torch becomes lit:\n'
            "  Set Bell's power to 1.\n"
            'Now Torch is lit.'
        )
        edge = observer.causal_edges[0]
        trigger = next(item for item in observations if item.sentence == 'Now Torch is lit.')
        consequence = next(item for item in observations if item.sentence == "Set Bell's power to 1.")
        self.assertEqual((edge.cause_id, edge.consequence_id), (trigger.event_id, consequence.event_id))
        self.assertIn('runtime reaction', edge.evidence)
        self.assertTrue(consequence.state_changed)
        self.assertIsNone(observer._matching_mark_cause(trigger, 'Torch became lit'))
        refused = observer.plan_repair(trigger.event_id)
        self.assertEqual(refused.status, 'provenance_incomplete')
        self.assertEqual(refused.inverse_actions, ())
        preview = observer.plan_repair(trigger.event_id, caller_asserts_complete=True)
        self.assertEqual(preview.status, 'unverified_preview')
        self.assertEqual([action.event_id for action in preview.inverse_actions],
                         [consequence.event_id, trigger.event_id])
        for action in preview.inverse_actions:
            _patches.apply(world, action.patch, authorize=allow, allow_callbacks=True)
        self.assertNotIn('lit', world.named['torch'].marks)
        self.assertEqual(world.named['bell'].fields['power'], 0)

    def test_trace_order_alone_does_not_create_edges_or_enable_repair(self):
        world, observer, observations = self.run_with_observer(
            'A lamp is a kind of thing.\n'
            'A lamp can be lit.\n'
            'There is a lamp called Torch.\n'
            'Now Torch is lit.'
        )
        target = next(item for item in observations if item.sentence == 'Now Torch is lit.')
        self.assertEqual(observer.causal_edges, ())
        refused = observer.plan_repair(target.event_id)
        self.assertEqual(refused.status, 'provenance_incomplete')
        self.assertEqual(refused.inverse_actions, ())
        preview = observer.plan_repair(target.event_id, caller_asserts_complete=True)
        self.assertEqual(preview.status, 'unverified_preview')
        self.assertEqual(len(preview.inverse_actions), 1)
        _patches.apply(world, preview.inverse_actions[0].patch, authorize=allow)
        self.assertNotIn('lit', world.named['torch'].marks)


if __name__ == '__main__':
    unittest.main()
