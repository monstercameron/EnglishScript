import unittest

from englishscript import EnglishError, compile_source

GROUP = """Let count (number) be 0.
Supervise workers with up to 1 restart in 10 seconds, waiting 1 second between attempts, restarting only the failed worker:
  Worker "feed":
    Say "feed".
    Set the count to the count + 1.
    Wait for 1 second.
    Set the count to 100.
    Wait for -1 seconds.
  Worker "pager" depending on "feed":
    Repeat 4 times:
      Say "page".
      Wait for 2 seconds.
  If the restarts run out:
"""
FAILED = "That could not be done: I can't wait for -1 seconds."


def run(source):
    output = []
    compile_source(source).run(out=output.append, simulated=True)
    return output


class SupervisionRecoveryTests(unittest.TestCase):
    def test_a_failing_worker_leaves_no_half_made_change(self):
        output = run(GROUP + '    Say "The count is {count}.".\n')
        self.assertIn("The count is 2.", output)

    def test_what_happened_before_the_last_wait_is_kept(self):
        self.assertEqual(run("""Let count (number) be 0.
Supervise worker "feed" with up to 1 restart in 10 seconds, waiting 1 second between attempts:
  Let step (number) be 1.
  Set the count to the count + the step.
  Wait for 1 second.
  Set the count to the count + 10.
  Wait for 1 second.
  Set the count to 1000.
  Wait for -1 seconds.
Wait for 20 seconds.
Say count.
"""), [FAILED, "22"])

    def test_a_dependent_is_paused_when_the_restarts_run_out_and_resumed_later(self):
        output = run(GROUP + """    Pause worker "pager".
    Say "paused".
Wait for 20 seconds.
Say "resuming".
Resume worker "pager".
""")
        self.assertEqual(output, ["feed", "page", "page", "feed", FAILED, "paused", "resuming"] + ["page"] * 4)

    def test_a_worker_cannot_be_resumed_because_the_restarts_ran_out(self):
        output = run(GROUP + '    Resume worker "feed".\n')
        self.assertIn("could fail and be resumed for ever", " ".join(output))
        self.assertEqual(output.count("feed"), 2)

    def test_a_reaction_and_a_verb_can_pause_a_worker(self):
        output = run("""A hospital has a ward (text).
A hospital can be critical.
There is a hospital called Mercy whose ward is "A".
To hush the pager:
  Pause worker "pager".
Whenever a hospital becomes critical:
  Hush the pager.
Supervise worker "pager" with up to 1 restart in 10 seconds, waiting 1 second between attempts:
  Repeat 4 times:
    Say "page".
    Wait for 2 seconds.
Wait for 3 seconds.
Now Mercy is critical.
Wait for 20 seconds.
Say "quiet".
""")
        self.assertEqual(output, ["page", "page", "quiet"])

    def test_a_paused_worker_stays_paused_when_every_worker_restarts(self):
        output = run("""Supervise workers with up to 2 restarts in 1 minute, waiting 2 seconds between attempts, restarting every worker together:
  Worker "feed":
    Say "feed".
    Wait for 3 seconds.
    Wait for -1 seconds.
  Worker "pager" depending on "feed":
    Say "page".
    Wait for 30 seconds.
Wait for 1 second.
Pause worker "pager".
""")
        self.assertEqual(output, ["feed", "page", "feed", "feed", FAILED])

    def test_pausing_one_worker_while_a_group_waits_to_restart_keeps_the_others(self):
        output = run("""Supervise workers with up to 1 restart in 1 minute, waiting 4 seconds between attempts, restarting every worker together:
  Worker "feed":
    Say "feed".
    Wait for 1 second.
    Wait for -1 seconds.
  Worker "pager":
    Say "page".
    Wait for 30 seconds.
Wait for 2 seconds.
Pause worker "pager".
""")
        self.assertEqual(output, ["feed", "page", "feed", FAILED])

    def test_a_worker_cannot_pause_itself(self):
        output = run("""Supervise worker "feed" with up to 1 restart in 10 seconds, waiting 1 second between attempts:
  Pause worker "feed".
""")
        self.assertIn("can't pause itself", output[-1])

    def test_worker_names_are_checked_before_running(self):
        for source, message in (
            ('Pause worker "feed".\n', 'No worker is called "feed"'),
            (GROUP + '    Say "x".\n' + GROUP.partition("\n")[2] + '    Say "x".\n', "is supervised already"),
            (GROUP + '    Say "x".\nTogether as one change:\n  Pause worker "feed".\n', "Together as one change"),
        ):
            with self.subTest(message), self.assertRaisesRegex(EnglishError, message):
                compile_source(source)


if __name__ == "__main__":
    unittest.main()
