"""An app shows what a program without a page of its own says."""

import base64
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from englishscript import app_builder, compile_source

REPO = Path(__file__).resolve().parents[1]
BROWSER = '''
import json, sys, types
class Row:
    pass
rows = []
box = types.SimpleNamespace(appendChild=rows.append)
page = types.SimpleNamespace(createElement=lambda kind: Row(), getElementById={"es-said": box}.__getitem__)
sys.modules["js"] = types.SimpleNamespace(document=page)
given = json.loads(sys.stdin.read())
import asyncio
names = given["names"]
found = eval(compile(given["steps"], "page", "exec", flags=0x2000), names)
if found is not None:
    asyncio.run(found)
print(json.dumps([[row.textContent for row in rows], names["_es_problem"]]))
'''


def app(source):
    return app_builder.build_app_html(source, name="story.english", runtime_zip=b"")


def shown(source):
    """What the page's own steps put on the page, and the problem it tells."""
    built = app(source)
    sent = json.loads(base64.b64decode(re.search(r'id="es-payload"[^>]*>([^<]+)<', built)[1]))
    steps = re.search(r"runPythonAsync\(`(.*?)`\)", built, re.S)[1]
    with TemporaryDirectory() as folder:
        Path(folder, sent["name"]).write_text(sent["main"], encoding="utf-8")
        steps = steps.replace('"/site"', repr(str(REPO))).replace('"/work"', repr(folder)).replace(
            '"/work/"', repr(folder + "/"))
        names = {"_es_main_name": sent["name"], "_es_timed": sent["timed"], "_es_says": sent["says"],
                 "_es_allow_hosts": None, "_es_answers": "", "_es_ai_proxy": ""}
        ran = subprocess.run([sys.executable, "-c", BROWSER], input=json.dumps({"steps": steps, "names": names}),
                             capture_output=True, text=True, encoding="utf-8", env=os.environ | {"PYTHONPATH": str(REPO)})
    assert ran.returncode == 0, ran.stderr
    return json.loads(ran.stdout)


def said(source):
    out = []
    compile_source(source).run(out=out.append)
    return out


class Words(unittest.TestCase):
    def test_the_heist_is_told_on_the_page(self):
        source = (REPO / "examples" / "goblin_heist.english").read_text(encoding="utf-8")
        self.assertEqual(shown(source), [said(source), ""])
        self.assertIn('<div id="es-said" role="log"></div>', app(source))

    def test_so_is_a_program_that_waits(self):
        source = 'Say "sneak".\nWait 0.01 seconds.\nSay "<b>grab</b>".\n'
        self.assertEqual(shown(source), [["sneak", "<b>grab</b>"], ""])

    def test_a_problem_is_told_after_the_words_before_it(self):
        words, problem = shown('Say "sneak".\nFail because "the dragon woke".\nSay "gone".\n')
        self.assertEqual(words, ["sneak"])
        self.assertIn("the dragon woke", problem)
        self.assertNotIn("Traceback", problem)

    def test_a_page_of_its_own_has_no_place_for_them(self):
        self.assertNotIn('id="es-said"', app('Use the page library.\nThere is a heading called Top whose wording is "Hi".\n'))


if __name__ == "__main__":
    unittest.main()
