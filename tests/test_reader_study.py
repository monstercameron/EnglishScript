import json
import re
import unittest
from unittest.mock import patch

from tools import reader_study as study


def answers(cell, reader="person", code="r1"):
    given = {}
    for task, form in study.assignment(cell):
        given[task] = {"choices": study.ANSWERS[task], "line": study.CITED[task, form][0], "confidence": 5, "seconds": 60,
                       "trace": sorted(study.TRACED.get(task, [()])[0]), "unclear": ""}
        if task == "cutoff":
            given[task]["edit"] = "\n".join(line for _, line in study.shown(task, form)[0][1]).replace("$200", "$250")
    return {"study": study.STUDY, "reader": reader, "code": code, "cell": cell, "background": {"role": "engineer"}, "answers": given}


class ReaderStudyTests(unittest.TestCase):
    def test_cells_give_every_version_of_a_task_equally_often(self):
        pairs = [pair for cell in range(8) for pair in study.assignment(cell)]
        for task, spec in study.TASKS.items():
            forms = {form: pairs.count((task, form)) for name, form in pairs if name == task}
            self.assertEqual({"plain": 4, spec["experiment"]: 4} if spec["experiment"] else {"plain": 8}, forms)
        for cell in range(4):
            self.assertEqual(study.assignment(cell), study.assignment(cell + 4)[::-1])

    def test_the_published_page_is_current_and_holds_no_answers(self):
        written = (study.ROOT / "docs" / "study" / "index.html").read_text(encoding="utf-8")
        data = json.loads(re.search(r"const STUDY = (.*);\n", written)[1])
        template = (study.ROOT / "tools" / "reader_study.html").read_text(encoding="utf-8")
        self.assertEqual(template.split("/*STUDY*/null"), written.split(json.dumps(data, ensure_ascii=False).replace("</", "<\\/")))
        self.assertEqual({"study", "revision", "roles", "amounts", "cells", "tasks", "sources", "views"}, set(data))
        for name, task in data["tasks"].items():
            self.assertLessEqual(set(task), {"setting", "questions", "cite", "edit", "trace"})
            self.assertEqual({key: [words, list(options)] for key, (words, options) in study.TASKS[name]["questions"].items()}, task["questions"])
        self.assertEqual([list(part[1][0]) for part in study.shown("cutoff", "named")], [part[1][0] for part in data["sources"]["cutoff/named"]])

    def test_the_answer_key_is_what_the_programs_do(self):
        self.assertEqual("passed", study.check_fixtures()["cases"])

    def test_an_edit_that_changes_another_case_is_noticed(self):
        lines = "\n".join(line for _, line in study.shown("route", "plain")[0][1])
        everywhere = lines.replace("at least 50% and the urgency is less than 30%", "at least 40% and the urgency is less than 30%")
        self.assertEqual({"ran": True, "intended": True, "unaffected": False}, study.edit_result("route", "plain", everywhere))
        self.assertEqual({"ran": True, "intended": False, "unaffected": True}, study.edit_result("route", "plain", lines))
        self.assertFalse(study.edit_result("route", "plain", "Say.")["ran"])

    def test_an_edit_may_not_reach_files(self):
        self.assertFalse(study.edit_result("cutoff", "plain", 'Write "x" to the file "y".')["ran"])

    def test_people_and_models_are_never_mixed(self):
        result = study.report([answers(0), answers(1, code="r2"), answers(0, "model:some-model", "m1")])
        self.assertEqual((2, 1), (result["person"]["readers"], result["model:some-model"]["readers"]))
        self.assertEqual({"engineer": 2}, result["person"]["roles"])
        self.assertNotIn("roles", result["model:some-model"])
        cutoff = result["person"]["tasks"]["cutoff"]["plain"]
        self.assertEqual({"prediction": "1 of 1", "source": "1 of 1", "edit": "1 of 1", "edit left the rest alone": "1 of 1"}, cutoff["right"])

    def test_a_skipped_task_and_a_confident_mistake_are_counted(self):
        record = answers(0)
        del record["answers"]["counted"]
        record["answers"]["opinion"]["choices"] = {"no_model": 0}
        tasks = study.report([record])["person"]["tasks"]
        self.assertEqual((1, 0), (tasks["counted"]["plain"]["assigned"], tasks["counted"]["plain"]["answered"]))
        self.assertEqual((1, "0 of 1"), (tasks["opinion"]["plain"]["confident mistakes"], tasks["opinion"]["plain"]["right"]["prediction"]))

    def test_every_line_that_must_change_has_to_be_named(self):
        for lines, right in (([38, 604], "1 of 1"), ([604, 464, 38], "1 of 1"), ([604], "0 of 1"), ([38, 604, 606], "0 of 1")):
            record = answers(0)
            record["answers"]["knockout"]["trace"] = lines
            with self.subTest(lines=lines):
                self.assertEqual(right, study.report([record])["person"]["tasks"]["knockout"]["view"]["right"]["trace"])

    def test_a_reply_is_read_only_when_it_is_an_answer(self):
        self.assertEqual({"choices": {"a": 1}, "line": 4}, study.read_reply('Here: {"choices": {"a": 1, "line": 4}}'))
        self.assertEqual({}, study.read_reply("I can't say."))
        self.assertEqual({}, study.read_reply('{"choices": {"a": 1}, "edit": {"5": "say "x"."}}'))

    def test_records_with_other_data_or_no_reader_are_refused(self):
        for change in ({"name": "x"}, {"reader": "someone"}, {"cell": 8}, {"study": 2}, {"background": {"email": "x"}}, {"code": "a b"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                study.score({**answers(0), **change})

    def test_changed_or_missing_history_stops_the_study(self):
        with patch.dict(study.PINNED, {study.DESK: "0" * 64}), self.assertRaisesRegex(RuntimeError, "missing or has changed"):
            study.pinned(study.DESK)
        with patch.object(study, "REVISION", "f" * 40), self.assertRaisesRegex(RuntimeError, "missing or has changed"):
            study.pinned(study.DESK)

    def test_a_models_changed_lines_go_into_the_shown_text(self):
        text = study.with_changes("cutoff", "plain", {"48": "If the ticket's quote is more than $250:"})
        self.assertIn("  If the ticket's quote is more than $250:\n    Set the ticket's reason", text)
        self.assertEqual(text, study.with_changes("cutoff", "plain", {"48": "48   If the ticket's quote is more than $250:"}))


if __name__ == "__main__":
    unittest.main()
