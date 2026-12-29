import unittest

from englishscript import compile_source
from englishscript import EnglishError

WORKER = 'Supervise worker "w" with up to 2 restarts in 1 minute, waiting 1 second between attempts:\n'
GROUP = ('Supervise workers with up to 1 restart in 10 seconds, waiting 1 second between attempts, '
         'restarting only the failed worker:\n  Worker "a":\n    Say "a".\n  Worker "b":\n')
START = '''A lamp has an oil (number).
A lamp's oil is never less than 0.
There is a lamp called Rock whose oil is 5.
To halve a size (number):
  This verb works only when the size is at least 0.
  Say the size / 2.
To light a lamp:
  This verb works only when the lamp's oil is at least 3.
  Subtract 3 from the lamp's oil.
Let the tries be 0.
'''


def run(source):
    said = []
    compile_source(START + source).run(said.append, simulated=True, seed=1)
    return said


class WorkersAndPromises(unittest.TestCase):
    def refused(self, source, words):
        with self.assertRaises(EnglishError) as caught:
            compile_source(START + source)
        self.assertIn(words, caught.exception.render())

    def test_a_worker_leaves_the_promises_beside_it_provable(self):
        self.assertEqual(run(WORKER + '  Say "x".\nHalve 4.\n'), ["2", "x"])

    def test_a_guard_inside_a_worker_counts(self):
        run(WORKER + "  If Rock's oil is at least 3:\n    Light Rock.\n")
        run(GROUP + "    If Rock's oil is at least 3:\n      Light Rock.\n")

    def test_a_worker_must_show_what_a_verb_needs(self):
        self.refused(WORKER + "  Light Rock.\n", "Light works only when")
        self.refused(GROUP + "    Light Rock.\n", "Light works only when")

    def test_a_worker_may_find_what_its_last_attempt_left(self):
        self.refused(WORKER + '  Halve 0 - the tries.\n  Add 1 to the tries.\n  Wait for 1 second.\n  Fail because "x".\n',
                     "Halve works only when")

    def test_a_fact_is_lost_over_a_wait_that_a_worker_uses(self):
        change = WORKER + "  Set the tries to -1.\n"
        self.assertEqual(run(change + "Halve the tries.\nWait for 1 second.\n"), ["0"])
        self.refused(change + "Wait for 1 second.\nHalve the tries.\n", "Halve works only when")

    def test_the_block_for_spent_restarts_is_checked(self):
        spent = WORKER + '  Fail because "x".\n  If the restarts run out:\n'
        self.refused(spent + "    Light Rock.\n", "Light works only when")
        run(spent + "    If Rock's oil is at least 3:\n      Light Rock.\n")


if __name__ == "__main__":
    unittest.main()
