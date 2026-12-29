import unittest

from englishscript._supervision import Supervisor, Worker


class SupervisionGroupTests(unittest.TestCase):
    def worker(self, name, dependencies, starts):
        return Worker(name, lambda generation: starts.append((name, generation)) or generation, dependencies)

    def test_rest_for_one_restarts_transitive_dependents_in_start_order(self):
        clock = [0]
        starts = []
        cancels = []
        workers = [
            self.worker('feed', (), starts),
            self.worker('router', ('feed',), starts),
            self.worker('pager', ('router',), starts),
            self.worker('audit', (), starts),
        ]
        supervisor = Supervisor(workers, lambda: clock[0], strategy='rest_for_one', backoff=1,
                                cancel=lambda name, generation: cancels.append((name, generation)))
        supervisor.start()
        supervisor.fail('feed', 'failed', generation=1)
        self.assertEqual(cancels, [('pager', 1), ('router', 1), ('feed', 1)])
        clock[0] = 1
        self.assertEqual(supervisor.poll(), ['feed', 'router', 'pager'])
        self.assertEqual(starts[-3:], [('feed', 2), ('router', 2), ('pager', 2)])
        self.assertEqual(supervisor.slots['audit'].generation, 1)

    def test_one_for_all_restarts_every_worker_in_dependency_order(self):
        clock = [0]
        starts = []
        workers = [self.worker('router', ('feed',), starts), self.worker('feed', (), starts)]
        supervisor = Supervisor(workers, lambda: clock[0], strategy='one_for_all', backoff=1)
        supervisor.start()
        supervisor.fail('feed', 'failed', generation=1)
        clock[0] = 1
        self.assertEqual(supervisor.poll(), ['feed', 'router'])
        self.assertEqual(starts, [('feed', 1), ('router', 1), ('feed', 2), ('router', 2)])

    def test_restart_budget_is_shared_across_workers_in_the_sliding_window(self):
        clock = [0]
        starts = []
        escalations = []
        workers = [self.worker('feed', (), starts), self.worker('router', (), starts)]
        supervisor = Supervisor(workers, lambda: clock[0], max_restarts=1, window=10, backoff=1,
                                escalate=lambda name, error, count: escalations.append((name, count)))
        supervisor.start()
        self.assertTrue(supervisor.fail('feed', 'first', generation=1))
        clock[0] = 1
        supervisor.poll()
        self.assertFalse(supervisor.fail('router', 'second', generation=1))
        self.assertEqual(escalations, [('router', 2)])
        self.assertEqual(supervisor.slots['router'].state, 'stopped')

    def test_budget_expires_failures_at_the_same_boundary_as_worker_windows(self):
        clock = [0]
        starts = []
        escalations = []
        supervisor = Supervisor([self.worker('feed', (), starts)], lambda: clock[0], max_restarts=1,
                                window=5, backoff=1,
                                escalate=lambda name, error, count: escalations.append(count))
        supervisor.start()
        supervisor.fail('feed', 'first', generation=1)
        clock[0] = 1
        supervisor.poll()
        clock[0] = 6
        self.assertTrue(supervisor.fail('feed', 'second', generation=2))
        self.assertEqual(escalations, [])
        self.assertEqual(list(supervisor.failures), [6])


class PublicSupervisionGroupTests(unittest.IsolatedAsyncioTestCase):
    async def test_async_group_syntax_runs_named_workers(self):
        from englishscript import compile_source

        source = '''Supervise workers with up to 1 restart in 10 seconds, waiting 1 second between attempts, restarting only the failed worker:
  Worker "feed":
    Say "feed".
    Wait for 2 seconds.
  Worker "router" depending on "feed":
    Say "router".
    Wait for 2 seconds.
Wait for 3 seconds.
Say "done".
'''
        output = []
        await compile_source(source).run_async(out=output.append, simulated=True)
        self.assertEqual(output, ['feed', 'router', 'done'])

    def test_group_syntax_restarts_all_workers_together(self):
        from englishscript import compile_source

        source = '''Supervise workers with up to 1 restart in 10 seconds, waiting 1 second between attempts, restarting every worker together:
  Worker "feed":
    Say "feed".
    Wait for 1 second.
    Wait for -1 seconds.
  Worker "router" depending on "feed":
    Say "router".
    Wait for 5 seconds.
Wait for 4 seconds.
Say "done".
'''
        output = []
        compile_source(source).run(out=output.append, simulated=True)
        self.assertGreaterEqual(output.count('feed'), 2)
        self.assertGreaterEqual(output.count('router'), 2)
        self.assertEqual(output[-1], 'done')

    def test_group_syntax_restarts_the_failed_worker_and_its_dependents(self):
        from englishscript import compile_source

        source = '''Supervise workers with up to 1 restart in 10 seconds, waiting 1 second between attempts, restarting the failed worker and every worker depending on it:
  Worker "feed":
    Say "feed".
    Wait for 1 second.
    Wait for -1 seconds.
  Worker "router" depending on "feed":
    Say "router".
    Wait for 5 seconds.
  Worker "audit":
    Say "audit".
    Wait for 5 seconds.
Wait for 4 seconds.
Say "done".
'''
        output = []
        compile_source(source).run(out=output.append, simulated=True)
        self.assertGreaterEqual(output.count('feed'), 2)
        self.assertGreaterEqual(output.count('router'), 2)
        self.assertEqual(output.count('audit'), 1)
        self.assertEqual(output[-1], 'done')


if __name__ == '__main__':
    unittest.main()
