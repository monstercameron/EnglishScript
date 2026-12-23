import unittest

from englishscript import prove_source
from englishscript._temporal import (
    check_bounded_eventually,
    check_lifecycle_eventually,
    check_once_never,
    check_two_state_safety,
    remember_triggered,
    violates_monotonic_change,
    violates_once_never,
)


class TemporalChecksTests(unittest.TestCase):
    def test_public_once_rule_checks_the_full_lifecycle_graph(self):
        safe = '''EnglishScript 1.13.
A request status is one of draft, submitted, shipped, or cancelled.
A request status begins as draft.
A request status may move from draft to submitted.
A request status may move from submitted to shipped.
A request status may move from draft to cancelled.
A request is a kind of thing.
A request has a status (request status).
Once a request is shipped, it may never become cancelled.
'''
        unsafe = safe.replace(
            "A request status may move from draft to cancelled.",
            "A request status may move from shipped to cancelled.",
        )
        safe_results, _, _ = prove_source(safe)
        unsafe_results, _, _ = prove_source(unsafe)
        self.assertEqual(safe_results[0].status, "holds")
        self.assertEqual(unsafe_results[0].status, "fails")
        self.assertIn("shipped", unsafe_results[0].message)
        self.assertIn("cancelled", unsafe_results[0].message)
        self.assertIn("shipped → cancelled", unsafe_results[0].message)
        for name, status in ((safe, "holds"), (unsafe, "fails")):
            longer = name.replace("shipped", "sent out").replace("cancelled", "taken back")
            self.assertEqual(prove_source(longer)[0][0].status, status)

    def test_public_bounded_liveness_distinguishes_holds_fails_and_unknown(self):
        common = '''EnglishScript 1.13.
A request is a kind of thing.
A request has a status (request status).
'''
        safe = common + '''A request status is one of submitted, assigned, or escalated.
A request status begins as submitted.
A request status may move from submitted to assigned.
A request status may move from submitted to escalated.
Check the request lifecycle for up to 1 state change:
  Start from submitted.
  Reach assigned or escalated.
'''
        failing = common + '''A request status is one of submitted, assigned, or retrying.
A request status begins as submitted.
A request status may move from submitted to retrying.
A request status may move from retrying to retrying.
A request status may move from retrying to assigned.
Check the request lifecycle for up to 3 state changes:
  Start from submitted.
  Reach assigned.
'''
        unknown = common + '''A request status is one of submitted, assigned, or retrying.
A request status begins as submitted.
A request status may move from submitted to retrying.
A request status may move from retrying to assigned.
Check the request lifecycle for up to 1 state change:
  Start from submitted.
  Reach assigned.
'''
        safe_results, _, _ = prove_source(safe)
        failing_results, _, _ = prove_source(failing)
        unknown_results, _, _ = prove_source(unknown)
        self.assertEqual(safe_results[0].status, "holds")
        self.assertEqual(failing_results[0].status, "fails")
        self.assertEqual(unknown_results[0].status, "unknown")
        self.assertIn("retrying → retrying", failing_results[0].message)
        self.assertIn("step limit", unknown_results[0].message)

    def test_public_liveness_does_not_prove_a_converging_long_path_within_the_bound(self):
        statuses = ("draft, review, approved, or shipped", "draft, approved, review, or shipped")
        for choices in statuses:
            with self.subTest(choices=choices):
                source = f'''EnglishScript 1.13.
A ticket is a kind of thing.
A ticket has a status (ticket status).
A ticket status is one of {choices}.
A ticket status begins as draft.
A ticket status may move from draft to review.
A ticket status may move from draft to approved.
A ticket status may move from review to approved.
A ticket status may move from approved to shipped.
Check the ticket lifecycle for up to 2 state changes:
  Start from draft.
  Reach shipped.
'''
                results, _, _ = prove_source(source)
                self.assertEqual(results[0].status, "unknown")
                self.assertIn("step limit", results[0].message)

    def test_public_once_rule_needs_states_or_adjectives_that_exist(self):
        from englishscript import EnglishError
        source = '''EnglishScript 1.13.
A request is a kind of thing.
Once a request is shipped, it may never become cancelled.
'''
        with self.assertRaisesRegex(EnglishError, 'what "shipped" means'):
            prove_source(source)

    def test_public_liveness_rejects_an_unmapped_kind_alias(self):
        from englishscript import EnglishError
        source = '''EnglishScript 1.13.
Check the invoice lifecycle for up to 2 state changes:
  Start from submitted.
  Reach paid.
'''
        with self.assertRaises(EnglishError):
            prove_source(source)

    def test_temporal_introducers_do_not_capture_unrelated_prose(self):
        from englishscript._temporal import check_ahead, once_ahead
        from englishscript.compiler import Sentence
        from englishscript.lexer import Line, tokenize

        def sentence(text):
            line = Line(1, text, 0)
            line.tokens = tokenize(text, line, 0, len(text))
            line.terminator = text[-1]
            return Sentence(line)

        self.assertFalse(once_ahead(sentence("Once the request arrives, notify the owner.")))
        self.assertFalse(check_ahead(sentence("Check the request lifecycle before shipping.")))

    def test_once_rule_remembers_a_trigger_after_the_current_state_changes(self):
        seen = remember_triggered(False, True)
        self.assertTrue(seen)
        self.assertTrue(violates_once_never(seen, False, True))
        self.assertFalse(violates_once_never(seen, False, False))
        self.assertTrue(remember_triggered(seen, False))

    def test_once_safety_checks_every_declared_lifecycle_transition(self):
        states = ("draft", "submitted", "shipped", "cancelled")
        edges = {
            "submitted": frozenset(("draft",)),
            "shipped": frozenset(("submitted",)),
            "cancelled": frozenset(("shipped",)),
        }
        result = check_once_never(states, edges, "shipped", "cancelled")
        self.assertEqual(result.status, "disproved")
        self.assertEqual(result.trace, ("shipped", "cancelled"))

    def test_once_safety_holds_only_when_forbidden_state_is_unreachable(self):
        states = ("draft", "submitted", "shipped", "cancelled")
        edges = {
            "submitted": frozenset(("draft",)),
            "shipped": frozenset(("submitted",)),
            "cancelled": frozenset(),
        }
        self.assertEqual(check_once_never(states, edges, "shipped", "cancelled").status, "holds")

    def test_monotonic_safety_checks_both_directions(self):
        self.assertTrue(violates_monotonic_change(8, 7))
        self.assertFalse(violates_monotonic_change(8, 8))
        self.assertFalse(violates_monotonic_change(8, 9))
        self.assertTrue(violates_monotonic_change(8, 9, "not increase"))
        with self.assertRaises(ValueError):
            violates_monotonic_change(1, 2, "arbitrary")

    def test_two_state_safety_finds_the_transition_and_trace(self):
        edges = {"ready": ("paid",), "paid": ("cancelled",), "cancelled": ()}
        result = check_two_state_safety(
            ("ready",), edges.__getitem__,
            lambda before, after: before == "paid" and after == "cancelled",
        )
        self.assertEqual(result.status, "disproved")
        self.assertEqual(result.trace, ("ready", "paid", "cancelled"))

    def test_two_state_safety_reports_unknown_at_an_open_step_boundary(self):
        edges = {"one": ("two",), "two": ("three",), "three": ()}
        result = check_two_state_safety(("one",), edges.__getitem__, lambda _a, _b: False, max_steps=1)
        self.assertEqual(result.status, "unknown")
        self.assertIn("step limit", result.reason)

    def test_liveness_holds_when_every_finite_path_reaches_a_goal(self):
        edges = {"submitted": ("assigned", "escalated"), "assigned": (), "escalated": ()}
        result = check_bounded_eventually(
            ("submitted",), edges.__getitem__, lambda state: state in ("assigned", "escalated"),
        )
        self.assertEqual(result.status, "holds")

    def test_lifecycle_liveness_uses_all_allowed_edges_not_a_sample_path(self):
        states = ("submitted", "assigned", "escalated")
        edges = {
            "assigned": frozenset(("submitted",)),
            "escalated": frozenset(("submitted",)),
        }
        result = check_lifecycle_eventually(states, edges, "submitted", ("assigned", "escalated"), max_steps=1)
        self.assertEqual(result.status, "holds")

    def test_liveness_is_disproved_by_a_deadlock_before_the_goal(self):
        edges = {"submitted": ("waiting",), "waiting": ()}
        result = check_bounded_eventually(("submitted",), edges.__getitem__, lambda state: state == "assigned")
        self.assertEqual(result.status, "disproved")
        self.assertEqual(result.trace, ("submitted", "waiting"))
        self.assertIn("stop before", result.reason)

    def test_liveness_is_disproved_by_a_reachable_non_goal_cycle(self):
        edges = {"submitted": ("retrying",), "retrying": ("retrying", "assigned"), "assigned": ()}
        result = check_bounded_eventually(("submitted",), edges.__getitem__, lambda state: state == "assigned")
        self.assertEqual(result.status, "disproved")
        self.assertEqual(result.trace, ("submitted", "retrying"))
        self.assertEqual(result.cycle, ("retrying", "retrying"))

    def test_converging_paths_keep_depths_and_report_unknown_in_either_edge_order(self):
        edges = {
            "draft": ("review", "approved"),
            "review": ("approved",),
            "approved": ("shipped",),
            "shipped": (),
        }
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                result = check_bounded_eventually(
                    ("draft",),
                    lambda state, reverse=reverse: tuple(reversed(edges[state])) if reverse else edges[state],
                    lambda state: state == "shipped",
                    max_steps=2,
                )
                self.assertEqual(result.status, "unknown")
                self.assertIn("step limit", result.reason)

    def test_liveness_stays_unknown_when_the_bound_cuts_off_progress(self):
        edges = {"one": ("two",), "two": ("three",), "three": ("goal",), "goal": ()}
        result = check_bounded_eventually(("one",), edges.__getitem__, lambda state: state == "goal", max_steps=1)
        self.assertEqual(result.status, "unknown")
        self.assertIn("step limit", result.reason)

    def test_liveness_stays_unknown_when_the_state_limit_is_reached(self):
        edges = {"one": ("two",), "two": ("three",), "three": ("goal",), "goal": ()}
        result = check_bounded_eventually(
            ("one",), edges.__getitem__, lambda state: state == "goal", max_states=2,
        )
        self.assertEqual(result.status, "unknown")
        self.assertIn("state limit", result.reason)

    def test_empty_initial_states_are_unknown_not_a_vacuous_proof(self):
        result = check_bounded_eventually((), lambda _state: (), lambda _state: False)
        self.assertEqual(result.status, "unknown")
        self.assertIn("no initial", result.reason)

    def test_invalid_bounds_are_rejected(self):
        with self.assertRaises(ValueError):
            check_bounded_eventually(("start",), lambda _state: (), lambda _state: False, max_steps=-1)
        with self.assertRaises(ValueError):
            check_two_state_safety(("start",), lambda _state: (), lambda _a, _b: False, max_states=0)


if __name__ == "__main__":
    unittest.main()
