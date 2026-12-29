import unittest

from tests.features._helpers import (
    assert_clean_lint,
    assert_refused,
    assert_runtime_error,
    run_output,
)


class ConcurrencyStrandsAndConflictsTests(unittest.TestCase):
    def test_at_the_same_time_deterministic_interleaving_and_join(self):
        source = (
            "To run first:\n"
            '  Say "A-start".\n'
            "  Wait for 3 seconds.\n"
            '  Say "A-end".\n'
            "To run second:\n"
            '  Say "B-start".\n'
            "  Wait for 1 second.\n"
            '  Say "B-end".\n'
            "To run third:\n"
            '  Say "C-start".\n'
            "  Wait for 1 second.\n"
            '  Say "C-end".\n'
            "At the same time:\n"
            "  Run first.\n"
            "  Run second.\n"
            "  Run third.\n"
            'Say "all-done".\n'
        )
        expected = [
            "A-start",
            "B-start",
            "C-start",
            "B-end",
            "C-end",
            "A-end",
            "all-done",
        ]
        self.assertEqual(run_output(source, testing=True), expected)
        self.assertEqual(run_output(source, testing=True), expected)
        assert_clean_lint(self, source)

    def test_at_the_same_time_distinct_named_things_allowed(self):
        source = (
            "A courier has a score (number).\n"
            "There is a courier called East whose score is 0.\n"
            "There is a courier called West whose score is 0.\n"
            "To deliver for a courier with a delay (time) by a gain (number):\n"
            "  Wait for the delay.\n"
            "  Set the courier's score to the gain.\n"
            "At the same time:\n"
            "  Deliver for East with 2 seconds by 10.\n"
            "  Deliver for West with 1 second by 20.\n"
            'Say "{East\'s score}:{West\'s score}".\n'
        )
        self.assertEqual(run_output(source, testing=True), ["10:20"])

    def test_for_each_kind_at_the_same_time(self):
        source = (
            "A runner has a delay (number) and a medal (text).\n"
            'There is a runner called Tortoise whose delay is 3 and whose medal is "".\n'
            'There is a runner called Hare whose delay is 1 and whose medal is "".\n'
            'There is a runner called Fox whose delay is 2 and whose medal is "".\n'
            "For each runner at the same time:\n"
            "  Wait for the runner's delay * 1 second.\n"
            '  Say "finished:{the runner}".\n'
            '  Set the runner\'s medal to "done-{the runner}".\n'
            'Say "{Tortoise\'s medal}|{Hare\'s medal}|{Fox\'s medal}".\n'
        )
        self.assertEqual(
            run_output(source, testing=True),
            [
                "finished:Hare",
                "finished:Fox",
                "finished:Tortoise",
                "done-Tortoise|done-Hare|done-Fox",
            ],
        )

    def test_for_each_indexed_list_at_the_same_time(self):
        source = (
            "Let delays be a list of 3, 1 and 2.\n"
            "For each d at pos in delays at the same time:\n"
            "  Wait for d * 1 second.\n"
            '  Say "{pos}:{d}".\n'
            'Say "joined".\n'
        )
        self.assertEqual(
            run_output(source, testing=True),
            ["2:1", "3:2", "1:3", "joined"],
        )

    def test_meanwhile_waits_before_exit_and_end_the_program_stops_it(self):
        waits_for_bg = (
            "Meanwhile:\n"
            "  Wait for 2 seconds.\n"
            '  Say "bg-done".\n'
            'Say "main-done".\n'
        )
        self.assertEqual(run_output(waits_for_bg, testing=True), ["main-done", "bg-done"])

        stopped_by_end = (
            "Meanwhile:\n"
            "  Wait for 2 seconds.\n"
            '  Say "should-not-print".\n'
            'Say "stopping".\n'
            "End the program.\n"
        )
        self.assertEqual(run_output(stopped_by_end, testing=True), ["stopping"])

    def test_meanwhile_refused_in_to_work_out_and_try(self):
        assert_refused(
            self,
            (
                "To work out the sneaky (number):\n"
                "  Meanwhile:\n"
                '    Say "bg".\n'
                "  The answer is 1.\n"
            ),
        )
        assert_refused(
            self,
            (
                "Try:\n"
                "  Meanwhile:\n"
                '    Say "bg".\n'
                "If that fails:\n"
                '  Say "caught".\n'
            ),
        )

    def test_whichever_finishes_first_fastest_wins_and_losers_abandoned(self):
        source = (
            "Let winner be 0.\n"
            "To slow path:\n"
            "  Set winner to 1.\n"
            '  Say "slow-start".\n'
            "  Wait for 4 seconds.\n"
            '  Say "slow-end".\n'
            "To fast path:\n"
            "  Set winner to 2.\n"
            '  Say "fast-start".\n'
            "  Wait for 1 second.\n"
            '  Say "fast-end".\n'
            "Whichever succeeds first:\n"
            "  Slow path.\n"
            "  Fast path.\n"
            'Say "winner:{winner}".\n'
        )
        self.assertEqual(
            run_output(source, testing=True),
            ["slow-start", "fast-start", "fast-end", "winner:2"],
        )

    def test_whichever_finishes_first_ignores_early_failure_and_picks_survivor(self):
        source = (
            "Let outcome be 0.\n"
            "To crash early:\n"
            "  Wait for 1 second.\n"
            "  Set outcome to 99.\n"
            '  Fail because "first failed".\n'
            "To succeed later:\n"
            "  Wait for 2 seconds.\n"
            "  Set outcome to 7.\n"
            "Whichever succeeds first:\n"
            "  Crash early.\n"
            "  Succeed later.\n"
            "Say outcome.\n"
        )
        self.assertEqual(run_output(source, testing=True), ["7"])

    def test_whichever_finishes_first_all_fail_raises_last_problem(self):
        source = (
            "To break first:\n"
            "  Wait for 1 second.\n"
            '  Fail because "first problem".\n'
            "To break second:\n"
            "  Wait for 3 seconds.\n"
            '  Fail because "second problem".\n'
            "Try:\n"
            "  Whichever succeeds first:\n"
            "    Break first.\n"
            "    Break second.\n"
            "If that fails:\n"
            "  Say the problem.\n"
        )
        self.assertEqual(run_output(source, testing=True), ["second problem"])

    def test_whichever_finishes_first_non_waiting_first_strand_wins_immediately(self):
        source = (
            "Let chosen be 0.\n"
            "To instant win:\n"
            "  Set chosen to 1.\n"
            '  Say "instant".\n'
            "To second branch:\n"
            '  Say "second-should-not-start".\n'
            "  Set chosen to 2.\n"
            "Whichever succeeds first:\n"
            "  Instant win.\n"
            "  Second branch.\n"
            "Say chosen.\n"
        )
        self.assertEqual(run_output(source, testing=True), ["instant", "1"])

    def test_held_changes_in_waiting_try_isolated_and_dropped_on_timeout(self):
        source = (
            "Let shared value be 10.\n"
            "Meanwhile:\n"
            "  Wait for 1 second.\n"
            '  Say "observer:{shared value}".\n'
            "Try within 2 seconds:\n"
            "  Set shared value to 999.\n"
            "  Wait for 5 seconds.\n"
            "If that fails because of a timeout:\n"
            '  Say "after-timeout:{shared value}".\n'
        )
        self.assertEqual(
            run_output(source, testing=True),
            ["observer:10", "after-timeout:10"],
        )

    def test_held_add_in_waiting_try_composes_with_concurrent_add(self):
        source = (
            "Let count be 0.\n"
            "Meanwhile:\n"
            "  Wait for 1 second.\n"
            "  Add 10 to count.\n"
            "Try within 5 seconds:\n"
            "  Add 3 to count.\n"
            "  Wait for 2 seconds.\n"
            "If that fails:\n"
            '  Say "failed".\n'
            "Say count.\n"
        )
        self.assertEqual(run_output(source, testing=True), ["13"])

    def test_conflict_two_strands_mutating_same_variable_refused(self):
        source = (
            "Let total be 1.\n"
            "At the same time:\n"
            "  Set total to 2.\n"
            "  Set total to 3.\n"
        )
        assert_refused(self, source)

        mixed_op = (
            "Let total be 10.\n"
            "At the same time:\n"
            "  Add 5 to total.\n"
            "  Multiply total by 2.\n"
        )
        assert_refused(self, mixed_op)

    def test_conflict_two_strands_mutating_same_property_refused(self):
        source = (
            "A purse has a gold (number).\n"
            "There is a purse called Bag whose gold is 10.\n"
            "At the same time:\n"
            "  Set Bag's gold to 20.\n"
            "  Set Bag's gold to 30.\n"
        )
        assert_refused(self, source)

    def test_conflict_read_vs_write_across_strands_refused(self):
        source = (
            "Let total be 10.\n"
            "At the same time:\n"
            "  Add 5 to total.\n"
            "  Say total.\n"
        )
        assert_refused(self, source)

        whichever_conflict = (
            "Let total be 10.\n"
            "To write total:\n"
            "  Set total to 20.\n"
            "To read total:\n"
            "  Say total.\n"
            "Whichever succeeds first:\n"
            "  Write total.\n"
            "  Read total.\n"
        )
        assert_refused(self, whichever_conflict)

    def test_conflict_through_verbs_reactions_and_keepers_refused(self):
        via_verb = (
            "Let score be 0.\n"
            "To raise score:\n"
            "  Set score to 10.\n"
            "To read score:\n"
            "  Say score.\n"
            "At the same time:\n"
            "  Raise score.\n"
            "  Read score.\n"
        )
        assert_refused(self, via_verb)

        via_reaction = (
            "A lamp has a power (number).\n"
            "A lamp is bright when its power is at least 5.\n"
            "There is a lamp called Desk whose power is 0.\n"
            "Let alerts be 0.\n"
            "Whenever a lamp becomes bright:\n"
            "  Set alerts to 1.\n"
            "At the same time:\n"
            "  Set Desk's power to 10.\n"
            "  Say alerts.\n"
        )
        assert_refused(self, via_reaction)

        via_keeper = (
            "A tank has a level (number) and a mirror (number).\n"
            "There is a tank called Main whose level is 1 and whose mirror is 1.\n"
            "Keep Main's mirror at Main's level * 2.\n"
            "At the same time:\n"
            "  Set Main's level to 5.\n"
            "  Say Main's mirror.\n"
        )
        assert_refused(self, via_keeper)

    def test_commutative_add_subtract_allowed_without_rule_and_refused_with_rule(self):
        allowed = (
            "A vault has a gold (number).\n"
            "There is a vault called Chest whose gold is 100.\n"
            "Let tally be 50.\n"
            "At the same time:\n"
            "  Add 10 to Chest's gold.\n"
            "  Subtract 4 from Chest's gold.\n"
            "  Add 7 to tally.\n"
            "  Subtract 2 from tally.\n"
            'Say "{Chest\'s gold}:{tally}".\n'
        )
        self.assertEqual(run_output(allowed, testing=True), ["106:55"])

        with_never_rule = (
            "A vault has a gold (number).\n"
            "A vault's gold is never less than 0.\n"
            "There is a vault called Chest whose gold is 100.\n"
            "At the same time:\n"
            "  Add 10 to Chest's gold.\n"
            "  Subtract 4 from Chest's gold.\n"
        )
        assert_refused(self, with_never_rule)

        with_always_rule = (
            "A vault has a gold (number).\n"
            "A vault's gold is never less than 0.\n"
            "There is a vault called Chest whose gold is 100.\n"
            "At the same time:\n"
            "  Add 10 to Chest's gold.\n"
            "  Add 5 to Chest's gold.\n"
        )
        assert_refused(self, with_always_rule)

    def test_deadlock_detection_lists_waits_cleanly(self):
        source = (
            "Let alpha ready be no.\n"
            "Let beta ready be no.\n"
            "Meanwhile:\n"
            "  Wait until alpha ready is yes.\n"
            "  Set beta ready to yes.\n"
            "Wait until beta ready is yes.\n"
            "Set alpha ready to yes.\n"
        )
        err, _ = assert_runtime_error(self, source, testing=True)
        combined = f"{err.message} {err.hint or ''}".lower()
        self.assertIn("wait", combined)
        self.assertIn("alpha ready", combined)
        self.assertIn("beta ready", combined)
        self.assertNotIn("deadlock", combined)

        at_same_time_stuck = (
            "Let flag be no.\n"
            "To await flag:\n"
            "  Wait until flag is yes.\n"
            "At the same time:\n"
            "  Await flag.\n"
            "  Await flag.\n"
        )
        err2, _ = assert_runtime_error(self, at_same_time_stuck, testing=True)
        combined2 = f"{err2.message} {err2.hint or ''}".lower()
        self.assertIn("wait", combined2)
        self.assertNotIn("deadlock", combined2)

    def test_let_directly_inside_at_the_same_time_refused(self):
        source = (
            "At the same time:\n"
            "  Let x be 1.\n"
            '  Say "ok".\n'
        )
        assert_refused(self, source)

    def test_stop_at_this_noun_inside_for_each_at_the_same_time_refused(self):
        source = (
            "A knight has a rank (number).\n"
            "There is a knight called Gawain whose rank is 1.\n"
            "For each knight at the same time:\n"
            "  Stop at this knight.\n"
        )
        assert_refused(self, source)


if __name__ == "__main__":
    unittest.main()
