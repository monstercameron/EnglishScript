import unittest
from types import SimpleNamespace

from englishscript._e5_integrity import _evidence_state
from englishscript.lexer import Line


class EvidenceStateTests(unittest.TestCase):
    def test_snapshots_retain_unhashable_source_lines_and_notice_new_facts(self):
        source = Line(7, 'Set account status to "published".', 0)
        procedure = SimpleNamespace(
            may_fail_from_opinion=False,
            may_fail_from_roles=set(),
            opinion_roles=set(),
        )
        compiler = SimpleNamespace(
            opinion_globals={"status": ("a judge", source)},
            opinion_fields={("account", "status"): ("a judge", source)},
            opinion_mutated_kinds={"account": ("a judge", source)},
            global_write_role_deps=[],
            field_write_role_deps=[],
        )

        before = _evidence_state(compiler, {"procedure": procedure})
        self.assertIs(before[0]["status"][1], source)
        self.assertIs(before[1][("account", "status")][1], source)
        self.assertIs(before[2]["account"][1], source)
        self.assertEqual(_evidence_state(compiler, {"procedure": procedure}), before)

        compiler.opinion_globals["other"] = ("a judge", Line(8, "Another fact.", 0))
        self.assertNotEqual(_evidence_state(compiler, {"procedure": procedure}), before)

        previous = _evidence_state(compiler, {"procedure": procedure})
        compiler.opinion_globals["status"] = ("a different judge", Line(9, "A later fact.", 0))
        self.assertNotEqual(_evidence_state(compiler, {"procedure": procedure}), previous)

        previous = _evidence_state(compiler, {"procedure": procedure})
        procedure.opinion_roles.add("reviewer")
        self.assertNotEqual(_evidence_state(compiler, {"procedure": procedure}), previous)

        previous = _evidence_state(compiler, {"procedure": procedure})
        compiler.global_write_role_deps.append((procedure, "status", {"reviewer"}, 10))
        self.assertNotEqual(_evidence_state(compiler, {"procedure": procedure}), previous)


if __name__ == "__main__":
    unittest.main()
