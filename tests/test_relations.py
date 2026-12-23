import unittest

from englishscript import EnglishError, compile_source

WORKERS = """EnglishScript 1.36.
A worker has a boss (worker, if any).
A worker can be away.
A junior (worker) reports to a senior (worker) when:
  the junior's boss is the senior.
  or there is a manager (worker) where the junior's boss is the manager and the manager reports to the senior.
"""
TEAM = """There is a worker called Ann.
There is a worker called Bo whose boss is Ann.
There is a worker called Cy whose boss is Bo.
"""
HEADER = """EnglishScript 1.36.
A worker has a boss (worker, if any).
"""


class RelationTests(unittest.TestCase):
    def said(self, source):
        output = []
        compile_source(source).run(output.append)
        return output

    def refused(self, source, message):
        with self.assertRaisesRegex(EnglishError, message):
            self.said(source)

    def test_short_names_and_a_text_on_the_right(self):
        source = """EnglishScript 1.36.
A clinician has a role (text) and a supervisor (clinician, if any).
A clinician also has some certifications (set of text).
A clinician (a) reports to a clinician (b) when:
  a's supervisor is b.
  or there is a clinician (m) where a's supervisor is m and m reports to b.
A clinician (c) can cover a specialty (text) when:
  the specialty is in c's certifications.
  or there is a clinician (s) where c reports to s and the specialty is in s's certifications.
There is a clinician called Lin whose role is "lead".
There is a clinician called Rin whose role is "senior" and whose supervisor is Lin.
There is a clinician called Maya whose role is "nurse" and whose supervisor is Rin.
There is a clinician called Sam whose role is "nurse".
Add "ICU" to Lin's certifications.
If Maya reports to Lin:
  Say "Lin is in Maya's reporting chain."
Let ICU staff be all clinicians where each c can cover "ICU".
For each person in ICU staff:
  Say person's name.
If Sam cannot cover "ICU":
  Say "Sam cannot."
"""
        self.assertEqual(self.said(source), ["Lin is in Maya's reporting chain.", "Lin", "Rin", "Maya", "Sam cannot."])

    def test_a_chain_is_followed_and_kept_up_to_date(self):
        source = WORKERS + TEAM + """Say whether Cy reports to Ann.
Say whether Ann reports to Cy.
Try:
  Set Cy's boss to nothing.
  Say whether Cy reports to Ann.
  Fail because "no".
If that fails:
  Say whether Cy reports to Ann.
Set Bo's boss to nothing.
Say whether Cy reports to Ann.
"""
        self.assertEqual(self.said(source), ["yes", "no", "no", "yes", "no"])

    def test_a_circle_of_facts_ends(self):
        source = WORKERS + TEAM + """Set Ann's boss to Cy.
Say whether Ann reports to Ann.
There is a worker called Di.
Say whether Ann reports to Di.
"""
        self.assertEqual(self.said(source), ["yes", "no"])

    def test_adjectives_and_opposites(self):
        source = WORKERS + """A worker (x) can brief a worker (y) when x reports to y and y is not away.
A worker (x) works apart from a worker (y) when x does not report to y and y does not report to x.
""" + TEAM + """There is a worker called Di.
Say whether Cy can brief Ann.
Now Ann is away.
Say whether Cy can brief Ann.
Say whether Di works apart from Ann.
Say whether Cy works apart from Ann.
"""
        self.assertEqual(self.said(source), ["yes", "no", "yes", "no"])

    def test_one_sentence_with_two_kinds(self):
        source = """EnglishScript 1.36.
A nurse has a ward (text).
A shift has a ward (text).
A nurse covers a shift when the nurse's ward is the shift's ward, or the shift's ward is "any".
There is a nurse called May whose ward is "A".
There is a shift called Early whose ward is "B".
There is a shift called Late whose ward is "any".
Say whether May covers Early.
Say whether May covers Late.
"""
        self.assertEqual(self.said(source), ["no", "yes"])

    def test_relations_may_lean_on_each_other(self):
        source = HEADER + """A worker (x) precedes a worker (y) when:
  y's boss is x.
  or there is a worker (z) where y's boss is z and x leads z.
A worker (x) leads a worker (y) when x precedes y.
""" + TEAM + "Say whether Ann leads Cy.\n"
        self.assertEqual(self.said(source), ["yes"])

    def test_a_relation_that_needs_its_own_opposite_is_refused(self):
        self.refused(HEADER + "A worker (x) outranks a worker (y) when x does not outrank y.\n", "its own opposite")
        self.refused(HEADER + """A worker (x) blocks a worker (y) when x does not free y.
A worker (x) frees a worker (y) when x does not block y.
""", "each other's opposite")
        self.refused(HEADER + "A worker (x) leads a worker (y) when the number of items in "
                     "(all workers where each person leads y) is 0.\n", "its own opposite")

    def test_a_circle_hidden_in_an_adjective_is_caught(self):
        source = HEADER + """There is a worker called Ann.
A worker (x) leads a worker (y) when y's boss is x.
A worker is chief when it guides Ann.
A worker (x) guides a worker (y) when x is chief.
Say whether Ann guides Ann.
"""
        self.refused(source, "needs its own answer first")

    def test_values_cannot_grow_without_end(self):
        self.refused(HEADER + 'A worker (x) likes a word (text) when x likes "{the word}x".\n', "worked out on the spot")

    def test_a_long_chain_is_followed(self):
        source = WORKERS + """There is a worker called Top.
Let the last be Top.
Repeat 3,000 times:
  Let the next be a new worker whose boss is the last.
  Set the last to the next.
Say whether the last reports to Top.
"""
        self.assertEqual(self.said(source), ["yes"])

    def test_a_private_fact_keeps_its_relation_private(self):
        source = """EnglishScript 1.36.
A worker has a private boss (worker, if any).
A worker (x) reports to a worker (y) when x's boss is y.
There is a worker called Ann.
There is a worker called Bo whose boss is Ann.
Fail because "{whether Bo reports to Ann}".
"""
        self.refused(source, "private")

    def test_mistakes_are_explained(self):
        self.refused(WORKERS + TEAM + 'Say whether Cy reports to "Ann".\n', "needs a worker here")
        self.refused(WORKERS + "A worker (x) reports to a worker (y) when x is y.\n", "already described on line 4")
        self.refused(WORKERS.replace("  or there", "  There"), 'This needs "or" here')
        self.refused(HEADER + "A worker reports to a worker when the worker is the worker.\n", "Both sides are called")


if __name__ == "__main__":
    unittest.main()
