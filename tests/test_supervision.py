import unittest

from englishscript._supervision import Supervisor, SupervisionError, Worker
from englishscript.runtime import Strands, World


class SupervisionTests(unittest.TestCase):
    def make_supervisor(self, workers, clock, **options):
        starts, cancels, escalations = [], [], []

        def make_worker(name, dependencies=(), reset=None):
            return Worker(name, lambda generation: starts.append((name, generation)) or generation,
                          dependencies, reset)

        supervisor = Supervisor(
            workers, lambda: clock[0], cancel=lambda name, generation: cancels.append((name, generation)),
            escalate=lambda name, error, failures: escalations.append((name, error, failures)), **options,
        )
        return supervisor, starts, cancels, escalations, make_worker

    def test_window_includes_exact_boundary_and_expires_older_failures(self):
        clock = [0]
        starts, escalations = [], []
        supervisor = Supervisor([Worker('feed', lambda generation: starts.append(('feed', generation)) or generation)],
                                lambda: clock[0], max_restarts=2, window=10, backoff=2,
                                escalate=lambda name, error, count: escalations.append((name, error, count)))
        supervisor.start()
        supervisor.fail('feed', 'first', generation=1)
        clock[0] = 2
        self.assertEqual(supervisor.poll(), ['feed'])
        clock[0] = 10
        supervisor.fail('feed', 'second', generation=2)
        clock[0] = 12
        self.assertEqual(supervisor.poll(), ['feed'])
        self.assertTrue(supervisor.fail('feed', 'third', generation=3))
        self.assertEqual(list(supervisor.slots['feed'].failures), [10, 12])
        self.assertEqual(escalations, [])
        self.assertEqual(starts, [('feed', 1), ('feed', 2), ('feed', 3)])

    def test_failure_outside_sliding_window_does_not_spend_old_budget(self):
        clock = [0]
        escalations = []
        supervisor = Supervisor([Worker('feed', lambda generation: generation)], lambda: clock[0],
                                max_restarts=1, window=5, backoff=1,
                                escalate=lambda name, error, count: escalations.append((name, error, count)))
        supervisor.start()
        supervisor.fail('feed', 'old', generation=1)
        clock[0] = 1
        supervisor.poll()
        clock[0] = 7
        self.assertTrue(supervisor.fail('feed', 'new', generation=2))
        self.assertEqual(list(supervisor.slots['feed'].failures), [7])
        self.assertEqual(escalations, [])

    def test_escalation_cancels_before_reporting_and_does_not_restart(self):
        clock = [0]
        events = []
        supervisor = Supervisor(
            [Worker('feed', lambda generation: events.append(('start', generation)) or generation)],
            lambda: clock[0], max_restarts=1, window=10, backoff=1,
            cancel=lambda name, generation: events.append(('cancel', generation)),
            escalate=lambda name, error, count: events.append(('escalate', count)),
        )
        supervisor.start()
        supervisor.fail('feed', 'first', generation=1)
        clock[0] = 1
        supervisor.poll()
        supervisor.fail('feed', 'second', generation=2)
        self.assertEqual(events, [('start', 1), ('cancel', 1), ('start', 2), ('cancel', 2), ('escalate', 2)])

    def test_one_for_one_restart_leaves_dependents_running(self):
        clock = [0]
        starts, cancels = [], []
        make = lambda name, dependencies=(): Worker(
            name, lambda generation: starts.append((name, generation)) or generation, dependencies)
        supervisor = Supervisor([make('feed'), make('router', ('feed',)), make('pager', ('router',))],
                                lambda: clock[0], backoff=1,
                                cancel=lambda name, generation: cancels.append((name, generation)))
        supervisor.start()
        supervisor.fail('feed', 'broken', generation=1)
        self.assertEqual(cancels, [('feed', 1)])
        clock[0] = 1
        self.assertEqual(supervisor.poll(), ['feed'])
        self.assertEqual(starts, [('feed', 1), ('router', 1), ('pager', 1), ('feed', 2)])
        self.assertEqual(supervisor.slots['router'].state, 'running')
        self.assertEqual(supervisor.slots['pager'].state, 'running')

    def test_pause_resume_and_close_cancel_exactly_once_and_ignore_stale_failure(self):
        clock = [0]
        supervisor, _, cancels, _, _ = self.make_supervisor(
            [Worker('feed', lambda generation: generation)], clock, backoff=1,
        )
        supervisor.start()
        supervisor.pause('feed')
        self.assertFalse(supervisor.fail('feed', 'late', generation=1))
        self.assertTrue(supervisor.resume('feed'))
        supervisor.close()
        supervisor.close()
        self.assertEqual(cancels, [('feed', 1), ('feed', 2)])
        self.assertTrue(supervisor.closed)
        with self.assertRaises(SupervisionError):
            supervisor.resume('feed')

    def test_close_cancels_all_slots_and_invalidates_pending_restarts(self):
        clock = [0]
        starts, cancels = [], []
        supervisor = Supervisor(
            [Worker('feed', lambda generation: starts.append(('feed', generation)) or generation),
             Worker('router', lambda generation: starts.append(('router', generation)) or generation, ('feed',))],
            lambda: clock[0], backoff=3, cancel=lambda name, generation: cancels.append((name, generation)),
        )
        supervisor.start()
        supervisor.fail('feed', 'broken', generation=1)
        supervisor.close()
        clock[0] = 10
        self.assertEqual(supervisor.pending, [])
        self.assertEqual(cancels, [('feed', 1), ('router', 1)])
        self.assertTrue(supervisor.closed)

    def test_restart_resets_private_state_before_starting_new_generation(self):
        clock = [0]
        events = []
        supervisor = Supervisor(
            [Worker('feed', lambda generation: events.append(('start', generation)) or generation,
                    reset=lambda: events.append(('reset',)))],
            lambda: clock[0], backoff=1,
        )
        supervisor.start()
        supervisor.fail('feed', 'broken', generation=1)
        clock[0] = 1
        supervisor.poll()
        self.assertEqual(events, [('reset',), ('start', 1), ('reset',), ('start', 2)])

    def test_close_attempts_all_cancellations_when_one_callback_fails(self):
        clock = [0]
        cancelled = []

        def cancel(name, generation):
            cancelled.append(name)
            if name == 'router':
                raise RuntimeError('cancel failed')

        supervisor = Supervisor(
            [Worker('feed', lambda generation: generation),
             Worker('router', lambda generation: generation, ('feed',))],
            lambda: clock[0], cancel=cancel,
        )
        supervisor.start()
        with self.assertRaisesRegex(RuntimeError, 'cancel failed'):
            supervisor.close()
        self.assertEqual(cancelled, ['router', 'feed'])
        self.assertTrue(supervisor.closed)
        self.assertTrue(all(slot.state == 'stopped' for slot in supervisor.slots.values()))

    def test_dependency_cycles_and_unknown_dependencies_are_rejected(self):
        with self.assertRaisesRegex(SupervisionError, 'acyclic'):
            Supervisor([Worker('a', lambda _: None, ('b',)), Worker('b', lambda _: None, ('a',))], lambda: 0)
        with self.assertRaisesRegex(SupervisionError, 'unknown worker'):
            Supervisor([Worker('a', lambda _: None, ('missing',))], lambda: 0)

    def test_owner_ids_propagate_only_from_supervised_strands(self):
        strands = Strands(World(out=lambda _: None))

        async def idle():
            return None

        parent = strands.begin(idle(), alone=False, owner_id='ordinary-owner')
        strands.current = parent
        ordinary_child = strands.begin(idle(), alone=False)
        self.assertIsNone(ordinary_child.owner_id)
        parent.supervised_owner = True
        supervised_child = strands.begin(idle(), alone=False)
        self.assertEqual(supervised_child.owner_id, 'ordinary-owner')
        strands.current = None
        strands.close()

    def test_nonrecoverable_worker_bug_is_not_sent_to_the_restart_handler(self):
        strands = Strands(World(out=lambda _: None), simulated=True)
        seen = []

        async def broken_worker():
            raise RuntimeError('programming bug')

        strands.on_owner_failure('worker', seen.append)
        strands.begin(broken_worker(), alone=False, owner_id='worker', supervised_owner=True)
        with self.assertRaisesRegex(RuntimeError, 'programming bug'):
            strands.drive()
        self.assertEqual(seen, [])


class PublicSupervisionSyntaxTests(unittest.TestCase):
    def test_virtual_clock_restarts_once_then_escalates(self):
        from englishscript import compile_source

        source = '''Supervise worker "feed" with up to 1 restart in 10 seconds, waiting 1 second between attempts:
  Say "attempt".
  Wait for 1 second.
  Wait for -1 seconds.
Wait for 5 seconds.
Say "done".
'''
        output = []
        world = compile_source(source).run(out=output.append, simulated=True)
        self.assertEqual(output[:2], ['attempt', 'attempt'])
        self.assertEqual(output[-1], 'done')
        self.assertTrue(any('could not be done' in line for line in output))
        self.assertEqual(sum('could not be done' in line for line in output), 1)
        self.assertEqual(world.strands.clock, 5)

    def test_handler_is_removed_when_worker_completes(self):
        from englishscript import compile_source

        source = '''Supervise worker "feed" with up to 1 restart in 10 seconds, waiting 1 second between attempts:
  Wait for 1 second.
  Say "ready".
Wait for 2 seconds.
'''
        output = []
        world = compile_source(source).run(out=output.append, simulated=True)
        self.assertEqual(output, ['ready'])
        self.assertEqual(world.strands.failure_handlers, {})


if __name__ == '__main__':
    unittest.main()
