import unittest
from dataclasses import replace
from decimal import Decimal
from fractions import Fraction

from englishscript import compile_source
from englishscript._realities import (
    CandidateAction, Evidence, FieldIs, NoSurvivingReality,
    appropriate_in_all, create, prune,
)
from englishscript._snapshots import capture
from englishscript.lexer import EnglishError


class RealitySetTests(unittest.TestCase):
    def setUp(self):
        program = compile_source(
            "A parcel has a status (text).\n"
            'There is a parcel called Order whose status is "pending".\n'
        )
        self.world = program.run(out=lambda _: None, testing=True)
        self.world._forgettable_fields = frozenset()
        self.world.history_slots = frozenset()
        self.world._snapshot_public_fields = frozenset({("parcel", "status")})
        self.serial = self.world.named["order"].serial
        self.base = capture(self.world)

    def state(self, status, *, removed=False, marks=None):
        things = []
        for thing in self.base.things:
            if thing.serial == self.serial:
                fields = tuple((name, status if name == "status" else value) for name, value in thing.fields)
                thing = replace(thing, fields=fields, removed=removed,
                                marks=frozenset(marks if marks is not None else thing.marks))
            things.append(thing)
        return replace(self.base, things=tuple(things))

    def test_pruning_keeps_evidence_provenance_and_recoverably_rejects_empty(self):
        candidates = create((
            ("delivered", self.state("porch")),
            ("wrong address", self.state("wrong door")),
            ("stolen", self.state("stolen")),
        ))
        remaining = prune(candidates, Evidence("GPS confirms porch drop-off", FieldIs(self.serial, "status", "porch")))
        self.assertEqual(tuple(item.label for item in remaining.realities), ("delivered",))
        self.assertEqual(tuple((item.reality, item.retained) for item in remaining.provenance),
                         (("delivered", True), ("wrong address", False), ("stolen", False)))
        with self.assertRaises(NoSurvivingReality) as caught:
            prune(candidates, Evidence("photo rules out all listed locations", FieldIs(self.serial, "status", "warehouse")))
        self.assertTrue(caught.exception.recoverable)
        self.assertEqual(len(caught.exception.decisions), 3)

    def test_actions_are_returned_only_when_all_surviving_reality_conditions_hold(self):
        candidates = create((("delivered", self.state("porch")), ("stolen", self.state("stolen"))))
        actions = (
            CandidateAction("contact customer", ()),
            CandidateAction("close as delivered", (FieldIs(self.serial, "status", "porch"),)),
        )
        self.assertEqual(tuple(action.label for action in appropriate_in_all(candidates, actions)),
                         ("contact customer",))
        same = create((("one", self.state("stolen")), ("two", self.state("stolen"))))
        accepted = appropriate_in_all(same, (CandidateAction("issue replacement", (FieldIs(self.serial, "status", "stolen"),)),))
        self.assertEqual(tuple(action.label for action in accepted), ("issue replacement",))

    def test_predicates_are_typed_and_validated_before_any_short_circuit(self):
        candidates = create((("one", self.state("pending")),))
        malformed = CandidateAction("malformed", (
            FieldIs(self.serial, "status", "impossible"),
            object(),
        ))
        with self.assertRaises(EnglishError):
            appropriate_in_all(candidates, (malformed,))
        for invalid in (Decimal("NaN"), Decimal("Infinity"), Decimal("-Infinity")):
            with self.assertRaises(EnglishError):
                prune(candidates, Evidence("non-finite decimal", FieldIs(self.serial, "status", invalid)))

    def test_boolean_does_not_match_numeric_one(self):
        program = compile_source(
            "A parcel has a quantity (number).\n"
            "There is a parcel called Order whose quantity is 1.\n"
        )
        world = program.run(out=lambda _: None, testing=True)
        world._snapshot_public_fields = frozenset({("parcel", "quantity")})
        snapshot = capture(world)
        parcel = world.named["order"]
        realities = create((("numeric one", snapshot),))
        matches_number = appropriate_in_all(realities, (CandidateAction("numeric", (
            FieldIs(parcel.serial, "quantity", Fraction(1)),
        )),))
        matches_boolean = appropriate_in_all(realities, (CandidateAction("Boolean", (
            FieldIs(parcel.serial, "quantity", True),
        )),))
        matches_host_integer = appropriate_in_all(realities, (CandidateAction("integer", (
            FieldIs(parcel.serial, "quantity", 1),
        )),))
        self.assertEqual(len(matches_number), 1)
        self.assertEqual(len(matches_host_integer), 1)
        self.assertEqual(matches_boolean, ())

    def test_bounds_same_world_identity_and_untrusted_predicates_are_checked(self):
        with self.assertRaisesRegex(EnglishError, "16"):
            create(tuple((str(index), self.base) for index in range(17)))
        candidates = create((("one", self.base),))
        with self.assertRaisesRegex(EnglishError, "32"):
            appropriate_in_all(candidates, tuple(CandidateAction(str(index), ()) for index in range(33)))
        other = compile_source("A parcel has a status (text).\n").run(out=lambda _: None, testing=True)
        other._forgettable_fields = frozenset()
        other.history_slots = frozenset()
        other._snapshot_public_fields = frozenset()
        with self.assertRaisesRegex(EnglishError, "same source world"):
            create((("one", self.base), ("other", capture(other))))
        with self.assertRaises(EnglishError):
            prune(candidates, Evidence("untrusted", lambda snapshot: True))
        with self.assertRaises(EnglishError):
            prune(candidates, Evidence("untrusted value", FieldIs(self.serial, "status", object())))

    def test_no_candidate_actions_is_an_explicit_empty_result(self):
        candidates = create((("one", self.base),))
        self.assertEqual(appropriate_in_all(candidates, ()), ())

    def test_representation_and_equality_expose_only_caller_labels(self):
        source = '''A parcel has a private secret (text).
There is a parcel called Order whose secret is "first secret".
'''
        world = compile_source(source).run(out=lambda _: None, testing=True)
        before = capture(world)
        world.named["order"].fields["secret"] = "second secret"
        after = capture(world)
        left = create((("Possible", before),))
        right = create((("Possible", after),))
        self.assertEqual(left, right)
        self.assertEqual(hash(left), hash(right))
        self.assertEqual(repr(left), "RealitySet('Possible')")
        self.assertEqual(repr(before), "WorldSnapshot()")

    def test_refresh_after_forgetting_invalidates_prior_reality_snapshots(self):
        realities = create((("one", self.base),))
        from englishscript._retention import mark_forgotten
        mark_forgotten(self.world, self.world.named["order"], "status")
        with self.assertRaisesRegex(EnglishError, "predates forgetting"):
            appropriate_in_all(realities, (CandidateAction("contact", ()),))


if __name__ == "__main__":
    unittest.main()
