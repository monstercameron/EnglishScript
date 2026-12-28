"""Fast proofs: bulk reasoning gives the verdicts of step-by-step reasoning, and reused proofs those of new ones."""
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from englishscript import EnglishError, _proof_cache, _proof_key, prove_source, prover
from englishscript._proof_cache import Memory, Store, explained, kept_proofs, remembered_proofs
from englishscript._recheck import Session, watch
from englishscript.compiler import View
from englishscript.solver import SimplexSolver

ROOT = Path(__file__).resolve().parent.parent
MAIN = """Use the limits chapter.
A box has a size (number) and a label (text).
A box can be packed.
A box's size is never less than 0.

A fee engine must know how to:
  work out the fee (money) for an amount (money).
A fee engine must promise that:
  For the fee:
    This value works only when the amount is at least $0.
    By the end, the answer is at least $0.
Flat Fee is a fee engine:
  To work out the fee (money) for an amount (money):
    The answer is $2.

To rank a word (text):
  Let the grade be 5.
  If the word is \"first\":
    Set the grade to 1.
  In every case, the grade is at most 5.

To store a count (number) for a box:
  This verb works only when the count is at least 0.
  By the end, the box's size is the count.
  Set the box's size to the count.

To fill a box:
  Store 4 for the box.
  In every case, the box's size is 4.

To weigh a box:
  Let the weight be the ceiling of the box's size.
  In every case, the weight is at most 10.

Whenever a box becomes packed:
  Set the box's label to \"packed\".

There is a box called Crate whose size is 1 and whose label is \"new\".
Rank \"zebra\".
Fill Crate.
Weigh Crate.
Now Crate is packed.
Say \"Done.\".
"""
LIMITS = """To work out the ceiling (number) of a count (number):
  This value never fails.
  By the end, the answer is at most 10.
  If the count is more than 10:
    The answer is 10.
  Otherwise:
    The answer is the count.
"""

EDITS = {
    "a comment": ("main", "To rank a word (text):", "# A comment.\n\nTo rank a word (text):"),
    "a rule": ("main", "size is never less than 0.", "size is never less than 2."),
    "a tighter rule": ("main", "size is never less than 0.", "size is never more than 3."),
    "one more rule": ("main", "size is never less than 0.", "size is never less than 0.\nA box's size is never more than 3."),
    "a kind": ("main", "and a label (text).", "and a label (text) and a depth (number)."),
    "a choice of kind": ("main", "a size (number)", "a size (whole number)"),
    "a verb that breaks its own promise": ("main", "Let the grade be 5.", "Let the grade be 6."),
    "a verb that keeps its own promise": ("main", "Let the grade be 5.", "Let the grade be 4."),
    "the body of a called verb": ("main", "Set the box's size to the count.", "Set the box's size to the count + 1."),
    "what a called verb promises": ("main", "By the end, the box's size is the count.",
                                    "By the end, the box's size is at least the count."),
    "what a called verb needs": ("main", "only when the count is at least 0.", "only when the count is at least 5."),
    "a dropped need": ("main", "  This verb works only when the count is at least 0.\n", ""),
    "a contract": ("main", "By the end, the answer is at least $0.", "By the end, the answer is at least $3."),
    "what a contract needs": ("main", "This value works only when the amount is at least $0.",
                              "This value works only when the amount is at least $9."),
    "a provider": ("main", "The answer is $2.", "The answer is -$2."),
    "a chapter": ("limits", "count is more than 10:\n    The answer is 10.", "count is more than 12:\n    The answer is 12."),
    "a chapter's promise": ("limits", "the answer is at most 10.", "the answer is at most 11."),
    "an alias": ("main", "Use the limits chapter.", "Use the limits chapter as Limits."),
    "a reaction": ("main", "Set the box's label to \"packed\".", "Set the box's size to 0 - 1."),
    "a new reaction": ("main", "Whenever a box becomes packed:",
                       "Whenever a box's size changes:\n  Set the box's size to 3.\n\nWhenever a box becomes packed:"),
    "a dropped reaction": ("main", "Whenever a box becomes packed:\n  Set the box's label to \"packed\".\n", ""),
    "what a verb calls": ("main", "Store 4 for the box.", "Store 4 for the box.\n  Weigh the box."),
    "a recursion": ("main", "Let the weight be the ceiling of the box's size.",
                    "Fill the box.\n  Let the weight be the ceiling of the box's size."),
    "the starting values": ("main", "whose size is 1 and", "whose size is -1 and"),
}


class Project:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.write()

    def write(self, main=MAIN, limits=LIMITS):
        self.main = main
        (self.folder / "main.english").write_text(main, encoding="utf-8")
        (self.folder / "limits.english").write_text(limits, encoding="utf-8")

    def edit(self, name):
        which, old, new = EDITS[name]
        source = MAIN if which == "main" else LIMITS
        if old not in source:
            raise AssertionError(name)
        self.write(**{which: source.replace(old, new, 1)})

    def verdicts(self):
        return verdicts(self.main, self.folder, str(self.folder / "main.english"))


def verdicts(source, folder, name):
    try:
        results, rules, compiler = prove_source(source, folder=folder, name=name)
    except EnglishError as error:
        return "refused", error.message, getattr(error.line, "number", None), error.hint
    said = [(one.status, getattr(one.line, "number", None), getattr(one.line, "text", None), one.message, one.hint,
             one.teach, one.rule_text, one.is_top_level, repr(one.counterexample), repr(one.transcript),
             sorted(map(str, one.assumptions or ()))) for one in results]
    return said, sorted(rules), sorted(compiler.unsettled_rules)


class ProofCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        base = Path(folder.name)
        (base / "project").mkdir()
        self.project = Project(base / "project")
        self.store = base / "proofs"
        own = mock.patch.dict(os.environ, {"XDG_CACHE_HOME": str(base / "own"), "LOCALAPPDATA": str(base / "own")})
        own.start()
        self.addCleanup(own.stop)
        os.environ.pop(_proof_cache.FOLDER, None)
        os.environ.pop(_proof_cache.SECRET, None)
        for name, value in (("_loaded_at", 1 << 62),):
            patch = mock.patch.object(_proof_cache, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def prove(self, folder=None):
        with kept_proofs(folder or self.store) as kept:
            found = self.project.verdicts()
        return found, kept.reports[0] if kept.reports else None, explained(kept)


class ReuseTests(ProofCase):
    def test_every_part_of_an_unchanged_program_is_reused(self):
        cold = self.project.verdicts()
        first, made, _ = self.prove()
        again, report, _ = self.prove()
        self.assertEqual(cold, first)
        self.assertEqual(cold, again)
        self.assertEqual(report.proved, [])
        self.assertEqual(len(report.reused), len(made.proved))

    def test_each_kind_of_edit_gives_the_verdicts_of_a_new_proof(self):
        self.prove()
        for name in EDITS:
            with self.subTest(name):
                self.project.edit(name)
                cold = self.project.verdicts()
                self.assertEqual(self.prove()[0], cold)
                self.assertEqual(self.prove()[0], cold)
                self.project.write()
                self.assertEqual(self.prove()[0], self.project.verdicts())

    def test_the_edits_reach_verdicts_of_every_sort(self):
        seen = set()
        for name in EDITS:
            self.project.edit(name)
            found = self.project.verdicts()
            seen.update(["refused"] if found[0] == "refused" else [one[0] for one in found[0]])
        self.assertLessEqual({"holds", "fails"}, seen)

    def test_a_comment_loses_nothing_and_moves_the_lines(self):
        self.prove()
        self.project.edit("a comment")
        found, report, _ = self.prove()
        self.assertEqual(report.proved, [])
        self.assertEqual(found, self.project.verdicts())

    def test_an_edit_of_a_verb_that_nothing_uses_proves_only_that_verb(self):
        self.prove()
        self.project.edit("a verb that keeps its own promise")
        _, report, said = self.prove()
        self.assertIn("rank", [name for _, name, _ in report.proved])
        self.assertLessEqual({"store", "fill", "weigh", "ceiling"}, {name for _, name, _ in report.reused})
        self.assertIn("rank, line 16: proved again, because it changed.", said)

    def test_an_edit_of_a_called_verb_proves_its_callers_again(self):
        self.prove()
        self.project.edit("what a called verb promises")
        _, report, said = self.prove()
        self.assertLessEqual({"store", "fill"}, {name for _, name, _ in report.proved})
        self.assertIn("rank", {name for _, name, _ in report.reused})
        self.assertTrue(any(line.startswith("fill, ") and '"store" changed' in line for line in said), said)

    def test_an_edit_of_a_chapter_names_what_changed(self):
        self.prove()
        self.project.edit("a chapter's promise")
        _, report, said = self.prove()
        self.assertIn("weigh", {name for _, name, _ in report.proved})
        self.assertTrue(any(line.startswith("weigh, ") and '"ceiling" changed' in line for line in said), said)

    def test_a_rule_a_limit_and_the_compiler_are_named(self):
        self.prove()
        self.project.edit("a rule")
        self.assertIn("the kind box changed", "\n".join(self.prove()[2]))
        self.project.write()
        self.prove()
        with mock.patch.object(prover, "MAX_UNKNOWNS", prover.MAX_UNKNOWNS + 1):
            _, report, said = self.prove()
        self.assertEqual(report.reused, [])
        self.assertIn("a limit of the prover changed", "\n".join(said))
        self.prove()
        with mock.patch.object(_proof_cache, "_compiler_digest", lambda: "another"):
            _, report, said = self.prove()
        self.assertEqual(report.reused, [])
        self.assertIn("the compiler changed", "\n".join(said))

    def test_an_edited_compiler_reuses_and_keeps_nothing(self):
        with mock.patch.object(_proof_cache, "_loaded_at", 0):
            _, report, _ = self.prove()
        self.assertIn("edited", report.off)
        self.assertEqual(self.prove()[1].reused, [])

    def test_a_retry_anywhere_ends_what_rested_on_one_answer_for_each_question(self):
        asking = ('To compare, giving (percent):\n  By the end, the answer is 0%.\n'
                  '  Judge "It is good." about "tea" and let first (percent) be the chance.\n{0}'
                  '  Judge "It is good." about "tea" and let third (percent) be the chance.\n'
                  '  The answer is third - first.\n')
        retry = "  Try up to 3 times:\n    Say 1.\n  If that fails:\n    Say 2.\n"
        for again, elsewhere in ((retry, ""), ("", "To insist:\n" + retry)):
            with self.subTest(elsewhere=elsewhere):
                self.project.write(asking.format(""))
                found, _, _ = self.prove()
                self.assertEqual([one[0] for one in found[0]], ["holds"])
                self.project.write(elsewhere + asking.format(again))
                found, _, _ = self.prove()
                self.assertEqual([one[0] for one in found[0]], ["unknown"])
                self.assertEqual(found, self.project.verdicts())

    def test_names_that_the_compiler_makes_up_may_shift(self):
        start = "A shelf has some prices (list of numbers).\n"
        summing = ("To {0} a shelf:\n"
                   "  Let the cost be the total of price * 2 for each price in the shelf's prices.\n"
                   "  Let the size be 1.\n  In every case, the size is at most {1}.\n\n")
        last = "There is a shelf called Oak.\nReckon Oak.\n"
        self.project.write(start + summing.format("reckon", 1) + last)
        self.prove()
        self.project.write(start + summing.format("sum", 2) + summing.format("reckon", 1) + last + "Sum Oak.\n")
        found, report, _ = self.prove()
        self.assertEqual(found, self.project.verdicts())
        self.assertIn("reckon", {name for _, name, _ in report.reused})

    def test_failures_and_doubts_are_never_kept(self):
        self.project.edit("a verb that breaks its own promise")
        self.prove()
        found, report, _ = self.prove()
        self.assertIn("rank", {name for _, name, _ in report.proved})
        self.assertIn("fails", [one[0] for one in found[0]])

    def test_the_proof_code_reads_nothing_that_the_key_leaves_out(self):
        seen = {}
        real = _proof_cache.Repeats.finish

        def finish(repeats):
            seen.setdefault(name, set()).update(repeats.view._beyond)
            return real(repeats)
        with mock.patch.object(_proof_cache.Repeats, "finish", finish), remembered_proofs(Memory()):
            for name in ("bank", "sorting", "dragons", "knights", "state_machine", "mini_compiler", "tournament",
                         "life", "web_todo", "four_systems"):
                path = ROOT / "examples" / f"{name}.english"
                verdicts(path.read_text(encoding="utf-8"), path.parent, str(path))
        self.assertEqual({name: found for name, found in seen.items() if found}, {},
                         "list what the proof code now reads in WORLD, ASKED or FOLLOWED of _proof_key.py")
        self.assertGreater(len(seen), 5)

    def test_a_part_of_a_sort_that_the_key_was_not_made_for_is_always_proved(self):
        real, worked = prover.Verifier._verify_program_inner, []

        def verify(verifier, steps):
            verifier._prove_part("a new sort", None, None, (), lambda: worked.append(1))
            return real(verifier, steps)
        with mock.patch.object(prover.Verifier, "_verify_program_inner", verify):
            self.prove()
            _, report, _ = self.prove()
        self.assertEqual(len(worked), 2)
        self.assertEqual([what for what, _, _ in report.proved], ["a new sort"])

    def test_which_of_two_meanings_of_a_name_is_in_view_is_part_of_the_key(self):
        keys = _proof_key.ProofKeys(prove_source("Say 1.")[2], ())
        found = set()
        for seen in ("one", "other"):
            view = View(lambda key, value: value == seen)
            view.all["box"] = ["one", "other"]
            reading = _proof_key.Reading(keys)
            reading.read(view)
            found.add(reading.digest.hexdigest())
        self.assertEqual(len(found), 2)

    def test_a_part_that_reads_more_than_the_key_holds_is_not_kept(self):
        real = prover.Verifier.verify_procedure

        def nosy(verifier, proc):
            getattr(verifier.compiler, "notes")
            return real(verifier, proc)
        with mock.patch.object(prover.Verifier, "verify_procedure", nosy):
            self.prove()
            _, report, _ = self.prove()
        self.assertEqual({what for what, _, _ in report.reused}, {"top level"})

    def test_a_fault_while_making_a_key_only_turns_reuse_off(self):
        cold = self.project.verdicts()
        for name in ("part", "_read_world"):
            with mock.patch.object(_proof_key.ProofKeys, name, side_effect=NameError("oops")):
                found, report, _ = self.prove()
            self.assertEqual(found, cold)
            self.assertEqual(report.reused, [])

    def test_a_session_reuses_proofs_in_memory(self):
        memory = Memory()
        for name in (None, *EDITS):
            with self.subTest(name):
                self.project.edit(name) if name else self.project.write()
                with remembered_proofs(memory):
                    found = self.project.verdicts()
                self.assertEqual(found, self.project.verdicts())


class MeasuredTests(ProofCase):
    SOURCE = """A metre is a unit of length.
A foot (plural feet) is 0.3 metres.
A temper is one of calm, cross or wild.

To check a span (length):
  This verb works only when the span is at most 10 feet.
  In every case, the span is at most 3 metres.

To meet a mood (temper):
  Let the worry be 3.
  If the mood is calm:
    Set the worry to 0.
  If the mood is cross:
    Set the worry to 1.
  In every case, the worry is at most 3.

Ask "Rate?" and let the live rate (number) be the reply.
An assumption called rate floor is that the live rate is at least 1.
Provided rate floor:
  In every case, the live rate is at least 1.
Check 2 feet.
Meet calm.
"""
    CHANGES = (
        ("is 0.3 metres.", "is 0.4 metres.", "fails"),
        ("the live rate is at least 1.\nProvided", "the live rate is at least 0.\nProvided", "fails"),
        ("calm, cross or wild", "calm, cross, bored or wild", None),
        ("the worry is at most 3", "the worry is at most 1", "fails"),
        ("Provided rate floor:\n  In every case, the live rate is at least 1.",
         "In every case, the live rate is at least 1.", "fails"),
    )

    def test_units_choices_and_assumptions_are_part_of_what_a_proof_depends_on(self):
        self.project.write(self.SOURCE)
        self.prove()
        plain = self.project.verdicts()
        self.assertEqual({one[0] for one in plain[0]}, {"holds"})
        for old, new, wanted in self.CHANGES:
            with self.subTest(new):
                self.assertIn(old, self.SOURCE)
                self.project.write(self.SOURCE.replace(old, new, 1))
                cold = self.project.verdicts()
                self.assertEqual(self.prove()[0], cold)
                if wanted:
                    self.assertIn(wanted, [one[0] for one in cold[0]])
                self.project.write(self.SOURCE)
                self.assertEqual(self.prove()[0], plain)

    def test_a_promise_that_rests_on_an_assumption_is_proved_every_time(self):
        self.project.write(self.SOURCE)
        self.prove()
        _, report, _ = self.prove()
        self.assertEqual([what for what, _, _ in report.proved], ["top level"])


class MutationTests(ProofCase):
    def mutants(self):
        for which, source in (("main", MAIN), ("limits", LIMITS)):
            for found in re.finditer(r"(?<![\w$])\d+", source):
                yield which, source[:found.start()] + str(int(found[0]) + 1) + source[found.end():]
            for old, new in (("at least", "at most"), ("at most", "at least"), ("less than", "more than"),
                             ("more than", "less than")):
                for found in re.finditer(old, source):
                    yield which, source[:found.start()] + new + source[found.end():]
            lines = source.splitlines(keepends=True)
            for place, line in enumerate(lines):
                if line.startswith("  "):
                    yield which, "".join(lines[:place] + lines[place + 1:])

    def test_every_mutant_has_the_verdicts_of_a_new_proof(self):
        self.prove()
        reused = 0
        for which, source in self.mutants():
            self.project.write(**{which: source})
            cold = self.project.verdicts()
            warm, report, _ = self.prove()
            self.assertEqual(warm, cold, source)
            reused += len(report.reused) if report else 0
        self.assertGreater(reused, 50)


class TrustTests(ProofCase):
    def rows(self, change):
        db = sqlite3.connect(self.store / "proofs.sqlite")
        with db:
            change(db)
        db.close()

    def assert_sound(self, name="a verb that breaks its own promise"):
        self.project.edit(name)
        cold = self.project.verdicts()
        self.assertEqual(self.prove()[0], cold)
        self.assertIn("fails", [one[0] for one in cold[0]])

    def test_changed_entries_count_as_missing(self):
        self.prove()
        self.rows(lambda db: db.execute("UPDATE proofs SET body = CAST(body AS BLOB) || x'20'"))
        cold = self.project.verdicts()
        found, report, _ = self.prove()
        self.assertEqual(found, cold)
        self.assertEqual(report.reused, [])

    def test_a_true_entry_under_another_key_is_refused(self):
        self.prove()
        self.project.edit("a verb that breaks its own promise")
        self.prove()

        def swap(db):
            good = db.execute("SELECT name, body, mark FROM proofs").fetchall()
            for name, _, _ in good:
                _, body, mark = max(good, key=lambda row: len(row[1]) < 200 and row[0] != name)
                db.execute("UPDATE proofs SET body = ?, mark = ? WHERE name = ?", (body, mark, name))
        self.rows(swap)
        self.assert_sound()

    def test_an_entry_made_up_for_a_failing_part_is_refused(self):
        wanted = []
        real = Store.find
        with mock.patch.object(Store, "find", lambda store, key: wanted.append(key) or real(store, key)):
            self.project.edit("a verb that breaks its own promise")
            self.prove()
        with mock.patch.dict(os.environ, {_proof_cache.SECRET: "somebody else's secret, long enough"}):
            forger = Store(self.store)
            forger.keep([(key, {"results": [], "rules": []}) for key in wanted])
            forger.close()

        def rename(db):
            own = Store(self.store)
            for key in wanted:
                db.execute("INSERT OR REPLACE INTO proofs VALUES (?, ?, ?, 0)",
                           (own.sign("name", key), b'{"results":[],"rules":[]}', b"0" * 32))
            own.close()
        self.rows(rename)
        self.assert_sound()

    def test_a_damaged_or_cut_file_is_replaced(self):
        self.prove()
        path = self.store / "proofs.sqlite"
        whole = path.read_bytes()
        for broken in (b"", b"not a database at all" * 50, whole[:len(whole) // 2], whole[:100] + bytes(4000)):
            with self.subTest(len(broken)):
                path.write_bytes(broken)
                self.assertEqual(self.prove()[0], self.project.verdicts())
                self.prove()
                self.assertEqual(self.prove()[1].proved, [])

    @unittest.skipIf(os.name == "nt" or not hasattr(os, "getuid") or os.getuid() == 0, "needs file permissions")
    def test_a_folder_that_cant_be_written_only_turns_reuse_off(self):
        cold = self.project.verdicts()
        self.store.mkdir()
        os.chmod(self.store, 0o500)
        self.addCleanup(os.chmod, self.store, 0o700)
        found, report, _ = self.prove()
        self.assertEqual(found, cold)
        self.assertIn("can't be kept here", report.off)
        os.chmod(self.store, 0o777)
        self.assertIn("someone else can change", self.prove()[1].off)

    def test_the_secret_is_never_kept_beside_the_proofs(self):
        self.prove()
        self.assertEqual([path.name for path in self.store.iterdir()], ["proofs.sqlite"])

    def test_the_file_holds_no_words_of_the_program(self):
        self.prove()
        data = b"".join(path.read_bytes() for path in self.store.iterdir())
        for word in (b"zebra", b"Crate", b"packed", b"grade", b"box", b"limits"):
            self.assertNotIn(word, data)

    def test_a_python_without_sqlite_proves_as_usual(self):
        code = ("import sys; sys.modules['sqlite3'] = None; from englishscript.__main__ import main; "
                "sys.exit(main([sys.argv[1], '--prove', '--proof-cache', sys.argv[2], '--explain-cache']))")
        done = subprocess.run([sys.executable, "-c", code, str(self.project.folder / "main.english"), str(self.store)],
                              cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("6 held, 0 did not hold", done.stdout)
        self.assertIn("this Python has no SQLite", done.stdout)

    def test_many_runs_may_write_at_once(self):
        code = ("import sys; from englishscript.__main__ import main; "
                "sys.exit(main([sys.argv[1], '--prove', '--proof-cache', sys.argv[2]]))")
        command = [sys.executable, "-c", code, str(self.project.folder / "main.english"), str(self.store)]
        with ThreadPoolExecutor(4) as pool:
            done = list(pool.map(lambda _: subprocess.run(command, cwd=ROOT, capture_output=True, text=True), range(4)))
        self.assertEqual({(one.returncode, one.stdout) for one in done}, {(0, done[0].stdout)})
        self.assertEqual(self.prove()[1].off, None)
        self.prove()
        self.assertEqual(self.prove()[1].proved, [])

    def test_the_file_stays_bounded_and_recovers_from_eviction(self):
        with mock.patch.object(_proof_cache, "MAX_ENTRIES", 10):
            for name in EDITS:
                self.project.edit(name)
                self.prove()
            store = Store(self.store)
            self.assertLessEqual(store.db.execute("SELECT COUNT(*) FROM proofs").fetchone()[0], 10)
            store.close()
            self.project.write()
            cold = self.project.verdicts()
            self.assertEqual(self.prove()[0], cold)
        self.prove()
        self.assertEqual(self.prove()[1].proved, [])


class SessionTests(ProofCase):
    def setUp(self):
        super().setUp()
        self.session = Session(self.project.folder, str(self.project.folder / "main.english"))

    def check(self, name=None):
        self.project.edit(name) if name else self.project.write()
        return self.session.check(self.project.main)

    def said(self, checked):
        if checked.error is not None:
            return "refused", checked.error.message, getattr(checked.error.line, "number", None), checked.error.hint
        with mock.patch("tests.test_blender_fast_proofs.prove_source", lambda *_, **__: checked.proved):
            return verdicts("", None, None)

    def test_every_step_of_a_series_of_edits_agrees_with_a_clean_proof(self):
        for name in (None, *EDITS, None):
            with self.subTest(name):
                checked = self.check(name)
                self.assertEqual(self.said(checked), self.project.verdicts())

    def test_an_edit_of_a_helper_that_nothing_uses_solves_nothing_for_the_rest(self):
        self.check()
        solved, active = [], []
        verify, solver = prover.Verifier.verify_procedure, SimplexSolver.__init__

        def verified(verifier, proc):
            active.append(proc.verb)
            try:
                return verify(verifier, proc)
            finally:
                active.pop()

        def made(self, *args, **options):
            solved.append(active[-1] if active else None)
            return solver(self, *args, **options)
        with mock.patch.object(prover.Verifier, "verify_procedure", verified), \
                mock.patch.object(SimplexSolver, "__init__", made):
            checked = self.check("a verb that breaks its own promise")
            self.assertLessEqual(set(solved), {"rank", None})
            self.assertNotIn("store", {name for _, name, _ in checked.reuse.proved})
            solved.clear()
            again = self.check("what a called verb needs")
        self.assertLessEqual({"store", "fill"}, {name for _, name, _ in again.reuse.proved})

    def test_a_success_that_no_longer_holds_is_gone_at_once(self):
        def status(checked):
            return [one.status for one in checked.proved[0] if one.line.text.strip().startswith("In every case, the grade")]
        self.assertEqual(status(self.check()), ["holds"])
        self.assertEqual(status(self.check("a verb that breaks its own promise")), ["fails"])
        self.assertEqual(status(self.check()), ["holds"])

    def test_an_older_check_never_replaces_a_newer_one(self):
        old = self.session.ask()
        newer = self.check()
        self.assertIsNone(self.session.check(MAIN.replace("grade be 5", "grade be 6"), version=old))
        self.assertIs(self.session.latest, newer)

        real = prove_source

        def overtaken(*args):
            found = real(*args)
            self.session.ask()
            return found
        with mock.patch("englishscript.compiler.prove_source", overtaken):
            self.assertIsNone(self.check())
        self.assertIsNone(self.session.latest)

    def test_counts_tell_what_was_checked_only_to_be_safe(self):
        self.check()
        self.assertEqual(self.check("a comment").counts["checked"], 0)
        counts = self.check("one more rule").counts
        self.assertGreater(counts["checked to be safe"], 0)
        self.assertLessEqual(counts["checked to be safe"], counts["checked"])
        self.assertGreater(self.check("a verb that keeps its own promise").counts["checked"], 0)

    def test_watching_shows_each_change(self):
        edits = iter(("a verb that breaks its own promise", "a comment"))

        def wait(_stamps, folder):
            name = next(edits, None)
            if name is None:
                return []
            self.project.edit(name)
            return [str(folder / "main.english")]
        said = []
        with mock.patch("builtins.print", lambda *words, **_: said.append(" ".join(map(str, words)))):
            status = watch(self.project.folder / "main.english", explain=True, wait=wait, out=said.append)
        self.assertEqual(status, 0)
        text = "\n".join(said)
        self.assertEqual(text.count("Changed: main.english."), 2)
        self.assertEqual(text.count("DOES NOT HOLD"), 1)
        self.assertIn("rank, line 16: proved again, because it changed.", text)


class CommandTests(ProofCase):
    def run_command(self, *options):
        done = subprocess.run([sys.executable, "-m", "englishscript", str(self.project.folder / "main.english"), "--prove",
                               *options], cwd=ROOT, capture_output=True, text=True)
        return done.returncode, done.stdout, done.stderr

    def test_a_second_process_reuses_and_explains(self):
        plain = self.run_command("--no-proof-cache")
        first = self.run_command("--proof-cache", str(self.store), "--explain-cache")
        second = self.run_command("--proof-cache", str(self.store), "--explain-cache")
        self.assertIn("no earlier proof of this program is kept here", first[1])
        self.assertIn("rank, line 16: reused.", second[1])
        self.assertNotIn("proved again", second[1])
        for code, said, _ in (first, second):
            self.assertEqual((code, said.split("\nEvidence:")[0]), (plain[0], plain[1].rstrip("\n") + "\n"))

    def test_nothing_is_reused_when_it_is_turned_off(self):
        self.run_command("--proof-cache", str(self.store))
        _, said, _ = self.run_command("--no-proof-cache", "--explain-cache")
        self.assertIn("Every proof was made from the start.", said)

    def test_choices_that_disagree_are_refused(self):
        code, _, said = self.run_command("--no-proof-cache", "--proof-cache", str(self.store))
        self.assertEqual(code, 2)
        self.assertIn("--proof-cache doesn't go with --no-proof-cache", said)


class ReasoningTests(unittest.TestCase):
    def test_a_text_that_no_condition_names_is_considered(self):
        for names in (("first",), ("first", "second"), ("first", "second", "third"), ("apple", "banana", "cherry", "date")):
            with self.subTest(names):
                tests = "".join(f'  If the word is "{name}":\n    Set the grade to 1.\n' for name in names)
                source = ("To rank a word (text):\n  Let the grade be 5.\n" + tests
                          + "  In every case, the grade is at most 1.\n\nRank \"zebra\".\n")
                results, _, _ = prove_source(source)
                self.assertEqual([one.status for one in results], ["fails"])

    def test_independent_parts_agree_with_the_search_for_a_whole_example(self):
        real = prover.PathState.can_hold
        seen = []

        def both(state):
            found = real(state)
            seen.append(found)
            self.assertEqual(found, state.copy()._search_model()[0])
            return found
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(prover.PathState, "can_hold", both):
            project = Project(folder)
            for name in EDITS:
                project.edit(name)
                project.verdicts()
        self.assertEqual(set(seen), {True, False})


if __name__ == "__main__":
    unittest.main()
