import contextlib
import io
import json
import os
import tempfile
import unittest

from englishscript.__main__ import main
from englishscript._replay import Reports
from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError


PROGRAM = '''A delivery has a slot (number), a fee (money), a recipient (text), a due (number) and a state (text).
A depot has a stock (number).
There is a depot called North whose stock is 9.
There is a delivery called Book whose slot is 0, whose fee is $0, whose recipient is "Ada", whose due is 2 and whose state is "new".
There is a delivery called Lamp whose slot is 0, whose fee is $0, whose recipient is "Bo", whose due is 1 and whose state is "new".

To schedule a delivery (delivery) from a depot (depot):
  This verb may be rewritten.
  This verb changes only the delivery's slot, the delivery's fee, the delivery's recipient, the delivery's state and the depot's stock.
  This verb produces no external effects.
  This verb never fails.
  By the end, the delivery's fee is at least $0.
  Set the delivery's state to "packed".
  Subtract 1 from the depot's stock.
  Set the delivery's slot to 3.
  Set the delivery's fee to $5.
{revisions}
Schedule Book from North.
Schedule Lamp from North.
{between}Install the best revision of schedule only when, replaying the last 100 calls:
{block}
Schedule Book from North.
'''


def revision(name, slot="the delivery's due", fee="$5", stock="Subtract 1 from the depot's stock.",
             state='Set the delivery\'s state to "packed".', extra=""):
    lines = [stock, state, f"Set the delivery's slot to {slot}.", f"Set the delivery's fee to {fee}.", extra]
    return f"\nA revision called {name} for schedule:\n" + "".join(f"  {line}\n" for line in lines if line)


def block(extra=(), free=("slot", "fee"), deadline="The late count is at most the old late count.",
          prefer=("The smallest late count.", "The smallest spend.")):
    lines = [f"Each delivery's {name} may differ." for name in free]
    lines += ['Let the late count be the number of deliveries whose slot is more than 2.',
              "Let the spend be the total fee of all deliveries.", "No promise is broken.", deadline, *extra]
    return "\n".join(["  " + line for line in lines if line] + ["  Prefer:"] + ["    " + line for line in prefer])


def program(revisions, between="", **options):
    return PROGRAM.format(revisions="".join(revisions), between=between, block=block(**options))


def searched(source):
    said, reports = [], Reports()
    world = compile_source(source).run(out=said.append, reports=reports)
    [report] = reports
    return world, report


def verdicts(report):
    return {entry["revision"]: entry["qualified"] for entry in report["candidates"]}


def slot(world):
    return world.named["book"].fields["slot"]


def adopted(revisions, **options):
    _, report = searched(program(revisions, **options))
    extra = (*options.pop("extra", ()), f'The review digest is "{report["review"]}".')
    return searched(program(revisions, extra=extra, **options))


class PermittedVariationTests(unittest.TestCase):
    def test_the_same_packing_in_another_order_qualifies_and_changes_outside_the_permission_do_not(self):
        revisions = [
            revision("reordered", slot="3"),
            revision("early"),
            revision("rerouted", extra='Set the delivery\'s recipient to "Eve".'),
            revision("hoarding", stock=""),
            revision("skipping", state=""),
            revision("hasty", slot="3",
                     stock='If the delivery\'s state is "packed":\n    Subtract 1 from the depot\'s stock.'),
        ]
        _, report = searched(program(revisions, extra=("Consider at most 6 revisions.",)))
        self.assertEqual(verdicts(report), {"reordered": True, "early": True, "rerouted": False,
                                            "hoarding": False, "skipping": False, "hasty": False})
        self.assertEqual(report["winner"], "early")

    def test_without_a_permission_nothing_may_differ(self):
        _, report = searched(program([revision("early")], free=()))
        self.assertEqual(verdicts(report), {"early": False})
        self.assertIn("may not differ", report["candidates"][0]["problems"][0])

    def test_a_revision_cannot_tell_anybody_anything(self):
        with self.assertRaisesRegex(EnglishError, "no external effects"):
            compile_source(program([revision("loud", extra='Say "packed".')]))


class HardConstraintTests(unittest.TestCase):
    def test_a_cheap_revision_that_misses_a_deadline_is_not_ranked(self):
        world, report = adopted([revision("cheap", slot="3", fee="$0"), revision("early", fee="$4")],
                                deadline="The late count is 0.", prefer=("The smallest spend.",))
        self.assertEqual(verdicts(report), {"cheap": False, "early": True})
        self.assertEqual((report["winner"], report["accepted"], slot(world)), ("early", True, 2))

    def test_a_revision_cannot_win_by_breaking_a_promise(self):
        with self.assertRaises(EnglishError):
            compile_source(program([revision("free", fee="$0 - $1")]))


class RankingTests(unittest.TestCase):
    def test_the_first_preference_decides_before_the_second(self):
        _, report = searched(program([revision("cheap", slot="3", fee="$1"), revision("early", fee="$5"),
                                      revision("thrifty", fee="$4")]))
        self.assertEqual(report["winner"], "thrifty")
        _, report = searched(program([revision("cheap", slot="3", fee="$1"), revision("thrifty", fee="$4")],
                                     prefer=("The smallest spend.", "The smallest late count.")))
        self.assertEqual(report["winner"], "cheap")

    def test_a_tie_with_the_version_in_use_keeps_it(self):
        world, report = searched(program([revision("reordered", slot="3")]))
        self.assertEqual((report["winner"], report["tied"], verdicts(report)), (None, [], {"reordered": True}))
        self.assertEqual(slot(world), 3)

    def test_a_tie_for_best_is_reported_and_neither_is_chosen(self):
        world, report = searched(program([revision("early"), revision("twin")]))
        self.assertEqual((report["winner"], report["tied"], slot(world)), (None, ["early", "twin"], 3))

    def test_when_none_qualifies_the_version_in_use_stays(self):
        world, report = searched(program([revision("cheap", slot="3", fee="$0")], deadline="The late count is 0."))
        self.assertEqual((report["winner"], verdicts(report), slot(world)), (None, {"cheap": False}, 3))


class LimitTests(unittest.TestCase):
    def test_the_search_stops_at_the_limit_and_says_what_it_left(self):
        said = []
        source = program([revision("cheap", slot="3", fee="$1"), revision("early", fee="$0")],
                         extra=("Consider at most 1 revision.",)) + (
            "Let why be the last rollback reason of schedule.\nSay why.\n")
        reports = Reports()
        compile_source(source).run(out=said.append, reports=reports)
        self.assertEqual(reports[0]["not_considered"], ["early"])
        self.assertEqual([entry["revision"] for entry in reports[0]["candidates"]], ["cheap"])
        self.assertIn('"cheap" is the best of those considered; 1 revision was not considered', said[-1])


class ReviewTests(unittest.TestCase):
    REVISIONS = [revision("early", fee="$4")]

    def test_nothing_is_installed_until_the_digest_is_written(self):
        world, report = searched(program(self.REVISIONS))
        self.assertEqual((report["winner"], report["accepted"], slot(world)), ("early", False, 3))
        world, report = adopted(self.REVISIONS)
        self.assertEqual((report["accepted"], slot(world)), (True, 2))

    def test_a_change_to_anything_reviewed_makes_the_digest_stale(self):
        _, report = searched(program(self.REVISIONS))
        digest = f'The review digest is "{report["review"]}".'
        changes = {
            "permission": dict(revisions=self.REVISIONS, free=("slot", "fee", "state")),
            "objective": dict(revisions=self.REVISIONS, prefer=("The smallest spend.",)),
            "rule": dict(revisions=self.REVISIONS, deadline="The late count is 0."),
            "workload": dict(revisions=self.REVISIONS, between="Schedule Lamp from North.\n"),
            "candidate": dict(revisions=[revision("early", fee="$3")]),
            "another candidate": dict(revisions=[*self.REVISIONS, revision("cheap", slot="3", fee="$1")]),
        }
        for what, options in changes.items():
            with self.subTest(what):
                revisions = options.pop("revisions")
                world, after = searched(program(revisions, extra=(digest,), **options))
                self.assertNotEqual(after["review"], report["review"])
                self.assertEqual((after["accepted"], slot(world)), (False, 3))

    def test_the_command_line_reports_the_same_thing_twice_and_writes_nothing(self):
        saved = os.getcwd()
        with tempfile.TemporaryDirectory() as folder:
            os.chdir(folder)
            try:
                source = program(self.REVISIONS)
                with open("plan.english", "w", encoding="utf-8") as handle:
                    handle.write(source)
                shown = []
                for mode in ("--check-revisions", "--check-revisions", "--compare-revisions"):
                    captured = io.StringIO()
                    with contextlib.redirect_stdout(captured):
                        status = main(["plan.english", mode, "--json"])
                    shown.append((status, json.loads(captured.getvalue())))
                with open("plan.english", encoding="utf-8") as handle:
                    self.assertEqual(handle.read(), source)
                self.assertEqual(os.listdir("."), ["plan.english"])
            finally:
                os.chdir(saved)
        self.assertEqual(shown[0], shown[1])
        self.assertEqual(shown[0][0], 1)
        self.assertEqual(shown[2][0], 0)
        self.assertEqual(shown[2][1]["replays"][0]["review"], shown[0][1]["replays"][0]["review"])


class RefusalTests(unittest.TestCase):
    def refused(self, source, because):
        with self.assertRaisesRegex(EnglishError, because):
            compile_source(source)

    def test_ranking_sentences_need_the_ranking_form(self):
        for line in ("Each delivery's slot may differ.", "Consider at most 2 revisions.",
                     'The review digest is "abc".'):
            with self.subTest(line):
                source = program([revision("early")]).split("Install the best")[0]
                source += f"Install early only when, replaying the last 5 calls:\n  No promise is broken.\n  {line}\n"
                self.refused(source, "Install the best revision of")

    def test_a_permission_names_something_the_verb_changes(self):
        self.refused(program([revision("early")], free=("due",)), "does not say it changes")
        self.refused(program([revision("early")], extra=("The answers may differ.",)), "gives nothing back")

    def test_the_search_needs_a_preference_over_a_measure_and_a_revision(self):
        base = program([revision("early")])
        self.refused(base.split("  Prefer:")[0], "Say which revision is best")
        self.refused(program([revision("early")], prefer=("The smallest joy.",)), 'no measure called "joy"')
        self.refused(program([]), "No revision of")

    def test_nothing_may_differ_while_a_reaction_is_in_force(self):
        log = ('A log has a count (number).\nThere is a log called Diary whose count is 0.\n'
               'Whenever a log\'s count changes:\n  Say "counted".\n')
        _, report = searched(program([revision("early")]).replace("To schedule", log + "\nTo schedule"))
        self.assertIsNone(report["winner"])
        self.assertIn("replay does not run them again", report["problems"][0])


if __name__ == "__main__":
    unittest.main()
