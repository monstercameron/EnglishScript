"""A problem met at a served place is the same problem to the part that asked, as it is in the whole program."""

from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
from contextlib import contextmanager, redirect_stdout
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import threading
import unittest

from englishscript import EnglishError, compile_source
from englishscript._location_build import _refusal, _refused, build_places, run_place, serve_place
from englishscript.lexer import PROBLEM_NAMES
from englishscript.web_targets import build_web_app
from tests.test_blender_kept_on_pages import ENGINE
from tests.test_blender_place_chapters import put

SHOP = '''A dead battery is a kind of problem.
A clerk has a desk (number)PIN.
A clerk's desk is never less than 0.
A clerk lives on the server.
There is a clerk called Bob whose desk is 2VALUE.
There is a clerk called Sue whose desk is 5VALUE.

To go:
  Let seen be 0.
  On the phone:
    Try:
      On the server:
        Add 1 to Sue's desk.
        STEP
        Set seen to 1.
    If that fails because of KIND:
      Say "named: {the problem}".
    If that fails because of a network outage:
      Say "outage: {the problem}".
  Say seen.

Go.
'''
MET = {
    'Fail because "the till is shut".': "a failure",
    'Fail because "desk 7 has {Bob\'s desk}".': "a failure",
    "Fail because of a dead battery.": "a dead battery",
    'Fail because of a dead battery, saying "it is flat".': "a failure",
    "Set Bob's desk to -1.": "a broken rule",
    "Set Bob's desk to 10 divided by (Bob's desk minus 2).": "a division by zero",
}

DESK = SHOP.replace("a desk (number)PIN", "a desk (number), a shelf (list of numbers), a note (text) and a table (map from text to number)"
                    ).replace("VALUE", ' and whose note is "abc"').replace("\nTo go:", '''
A desk key has a keeper (clerk).
There is a desk key called Brass whose keeper is Sue.
To charge one dollar:
  This verb spends $1.
  Add 1 to Bob's desk.

To go:''')
MET_AT_WORK = {
    "Set item (Bob's desk + 3) of Bob's shelf to 4.": "a missing item",
    "Set Bob's desk to the square root of (1 - Bob's desk).": "a bad number",
    "Add 1 to the entry for Bob's note in Bob's table.": "a missing entry",
    "Repeat (Bob's desk - 5) times:\n  Add 1 to Bob's desk.": "a bad count",
    "Remove Sue.": "a refused removal",
    "Set Brass's keeper to Bob.\nFor each clerk:\n  If the clerk's desk is 6:\n    Remove the clerk.\n"
    "  Set the clerk's desk to 4.": "a removed thing",
    'Ask the model "Hi?" and let word (text) be the reply.': "no model",
    'Set Bob\'s note to the text of the file "nowhere.txt".': "a missing file",
    "Try within 1 second:\n  Wait for 3 seconds.\nEither way:\n  Add 1 to Bob's desk.": "a timeout",
    "Try while Bob's desk is 9:\n  Wait for 1 second.\nEither way:\n  Add 1 to Bob's desk.": "an interruption",
    "Find a v1 (whole number between 1 and 10), a v2 (whole number between 1 and 10) and "
    "a v3 (whole number between 1 and 10) within 1 step where:\n"
    "  v1 + v2 + v3 is 20.\n  v1, v2 and v3 are all different.\n  v1 * 2 + v2 * 3 + v3 * 5 is 71.\nIf none exists:\n  Add 1 to Bob's desk.": "a search limit",
    "Consider these possibilities:\n  Possibility \"A\":\n    Set Bob's desk to 3.\n"
    "Carry out the possibility with the largest Bob's desk, provided Bob's desk is at least 100.": "a missing solution",
    "Let count be 0.\nWithin an allowance of $1.50:\n  While count is less than Bob's desk:\n"
    "    Charge one dollar.\n    Add 1 to count.": "an exhausted allowance",
}


def shop(step, kind, private=False):
    return (SHOP.replace("STEP", step).replace("KIND", kind).replace("PIN", " and a private pin (number)" if private else "")
            .replace("VALUE", " and whose pin is 4821" if private else ""))


def outcome(run):
    said = io.StringIO()
    try:
        with redirect_stdout(said):
            run()
    except EnglishError as error:
        print(f"stopped: {error.message}", file=said)
    return said.getvalue().splitlines()


def whole(source):
    return outcome(lambda: compile_source(source).run())


@contextmanager
def served(source, **options):
    with TemporaryDirectory() as folder:
        put(build_places(source).files, folder)
        server, state = serve_place(folder, "server", **options)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield folder, f"http://127.0.0.1:{server.server_port}", state
        finally:
            server.shutdown()
            server.server_close()


def asked(folder, address, **options):
    return outcome(lambda: run_place(folder, "phone", peers={"server": address}, **options))


class Problems(unittest.TestCase):
    def test_what_is_met_at_the_served_place_is_the_same_problem(self):
        for private in (False, True):
            for step, kind in MET.items():
                source = shop(step, kind, private)
                with self.subTest(step, private=private), served(source) as (folder, address, state):
                    said = asked(folder, address)
                    self.assertTrue(said[0].startswith("named: "), said)
                    self.assertEqual(said, whole(source))
                    self.assertEqual([clerk.fields["desk"] for clerk in state.world.things["clerk"]], [2, 5])

    def test_what_only_the_run_can_meet_is_the_same_problem_too(self):
        for step, kind in MET_AT_WORK.items():
            source = DESK.replace("STEP", step.replace("\n", "\n        ")).replace("KIND", kind)
            with self.subTest(step), served(source) as (folder, address, state):
                said = asked(folder, address)
                self.assertTrue(said[0].startswith("named: "), said)
                self.assertEqual(said, whole(source))
                self.assertEqual([clerk.fields["desk"] for clerk in state.world.things["clerk"]], [2, 5])

    def test_a_try_does_not_count_its_own_change_as_an_interruption(self):
        step = "\n        ".join(("Try while Bob's desk is 2:", "  Add 1 to Bob's desk.", "  Wait for 1 second.",
                                  "  Add 1 to Bob's desk.", "Either way:", "  Add 1 to Bob's desk."))
        source = DESK.replace("STEP", step).replace("KIND", "an interruption")
        self.assertEqual(whole(source), ["1"])
        with served(source) as (folder, address, state):
            self.assertEqual(asked(folder, address), ["1"])
            self.assertEqual(state.world.things["clerk"][0].fields["desk"], 5)

    def test_what_a_served_place_says_is_shown_there(self):
        source = DESK.replace("KIND", "a failure")
        for step, words in (("Say \"desk {Bob's desk}\".", "Say \"desk"), ("Tell.", 'say "two"')):
            program = source.replace("STEP", step).replace("To go:", "To tell:\n  If Bob's desk is 2, say \"two\".\n\nTo go:")
            with self.subTest(step), served(program) as (folder, address, _):
                said = asked(folder, address)
                self.assertEqual(len(said), 2)
                self.assertEqual(said, whole(program))
            line = next(number for number, line in enumerate(program.splitlines(), 1) if words in line)
            self.assertIn(f"what the server says or asks is shown where the server runs: line {line}",
                          build_places(program).notes)

    def test_a_way_back_needs_a_try_of_its_own(self):
        source = DESK.replace("KIND", "a failure").replace("STEP", 'On the phone:\n          Say "back".')
        self.assertEqual(whole(source), ["back", "1"])
        with self.assertRaises(EnglishError) as caught:
            build_places(source)
        self.assertEqual(caught.exception.line.text.strip(), "On the phone:")
        self.assertIn("The server can fail to reach the phone", caught.exception.message)
        self.assertIn('inside a "Try:" of its own', caught.exception.hint)

    def test_a_question_to_decide_is_refused_in_its_own_words(self):
        source = DESK.replace("KIND", "a failure").replace("STEP", "If the weekend rule is yes:\n          Add 1 to Bob's desk.")
        for question in ('It is undecided whether:\n  Weekends count.\nUntil decided:\n  Say "ask".\n',
                         "It is decided that weekends count.\n"):
            asking = question + source.replace("the weekend rule is yes", "weekends count")
            with self.subTest(question), self.assertRaises(EnglishError) as caught:
                build_places(asking)
            self.assertIn("a question to decide", caught.exception.message)
        settled = "Let the weekend rule always be yes.\n" + source
        self.assertEqual(caught.exception.hint.count("Let the weekend rule always be yes."), 1)
        with served(settled) as (folder, address, _):
            self.assertEqual(asked(folder, address), whole(settled))

    def test_a_problem_that_no_clause_names_stops_the_program(self):
        source = shop('Fail because "the till is shut".', "a broken rule")
        with served(source) as (folder, address, _):
            self.assertEqual(asked(folder, address), whole(source))
        self.assertEqual(whole(source), ["stopped: the till is shut"])

    def test_every_kind_of_problem_travels(self):
        phone, server = (compile_source("A dead battery is a kind of problem.\n").compiler for _ in range(2))
        for name in PROBLEM_NAMES:
            for recoverable in (True, False):
                met = EnglishError("told", stage="run", recoverable=recoverable, problem=name)
                sent = json.loads(json.dumps({"ok": False, "error": "told", "refused": _refused(server, met)}))
                here = _refusal(phone, sent, "server")
                self.assertEqual((here.kind, here.message, here.recoverable), (name, "told", recoverable))

    def test_a_server_that_is_away_or_loses_its_reply_is_an_outage(self):
        source = shop("Add 1 to Bob's desk.", "a failure or a broken rule")
        with served(source) as (folder, _, _):
            self.assertRegex(asked(folder, "http://127.0.0.1:9")[0], "^outage: ")
        with TemporaryDirectory() as folder:
            put(build_places(source).files, folder)
            crossing = next(iter(json.loads(Path(folder, "manifest.json").read_text())["crossings"]))
        with served(source, drop_reply_once=(crossing,)) as (folder, address, state):
            self.assertRegex(asked(folder, address)[0], "^outage: ")
            self.assertEqual(state.world.things["clerk"][0].fields["desk"], 3)

    def test_an_answer_that_no_place_gave_is_an_outage(self):
        source = shop("Add 1 to Bob's desk.", "a failure or a broken rule")
        for status, words in ((502, b"Bad gateway"), (404, b"[]"), (200, b"Welcome to the hotel"), (400, b"{}")):
            class Stranger(BaseHTTPRequestHandler):
                def do_POST(self, status=status, words=words):
                    self.rfile.read(int(self.headers["Content-Length"]))
                    self.send_response(status)
                    self.send_header("Content-Length", str(len(words)))
                    self.end_headers()
                    self.wfile.write(words)

                def log_message(self, *_):
                    pass

            stranger = HTTPServer(("127.0.0.1", 0), Stranger)
            threading.Thread(target=stranger.serve_forever, daemon=True).start()
            try:
                with self.subTest(status), served(source) as (folder, _, _):
                    self.assertRegex(asked(folder, f"http://127.0.0.1:{stranger.server_port}")[0], "^outage: ")
            finally:
                stranger.shutdown()
                stranger.server_close()


PAGE = '''Use the page library.
A dead battery is a kind of problem.
A clerk has a desk (number).
A clerk lives on the server.
There is a clerk called Bob whose desk is 2.
There is a heading called Banner whose wording is "".
There is a button called Change whose label is "Go".

To ring up:
  Let seen be 0.
  On the customer device:
    Try:
      On the server:
        Add 1 to Bob's desk.
        Set seen to 1.
    If that fails because of KIND:
      Set Banner's wording to "named".
    If that fails because of a network outage:
      Set Banner's wording to "outage".

Whenever Change is pressed:
  Ring up.
'''
PRESS = '''
const show = typeof print === "function" ? print : console.log;
globalThis.fetch = async () => ({ ok: false, status: 400, json: async () => (ANSWER) });
if (!globalThis.crypto) globalThis.crypto = { getRandomValues: (numbers) => numbers };
(async () => {
  const world = boot(), button = world.resolveTarget("change");
  await world.event(async () => {
    try {
      await world.act(button, "pressed", () => world.setMark(button, "pressed", true));
    } catch (problem) {
      show("stopped: " + problem.message);
    }
  });
  show(world.getField(world.resolveTarget("banner"), "wording"));
})().catch((problem) => show("failed: " + problem));
'''


@unittest.skipUnless(ENGINE, "no JavaScript engine")
class ProblemsOnAPage(unittest.TestCase):
    def pressed(self, script, answer="null"):
        with TemporaryDirectory() as folder:
            path = Path(folder, "page.js")
            path.write_text(re.sub(r"(?m)^export ", "", script) + PRESS.replace("ANSWER", answer))
            ran = subprocess.run([ENGINE, str(path)], capture_output=True, text=True, timeout=30, check=False)
        return (ran.stdout + ran.stderr).split("\n")[:-1]

    def answered(self, kind, refused):
        built = build_places(PAGE.replace("KIND", kind), peer_urls={"server": "http://served"})
        answer = {"ok": False, "error": "told"} | ({"refused": refused} if refused else {})
        return self.pressed(built.files["customer_device/web/app.js"].decode(), json.dumps(answer))

    def test_a_page_hears_which_problem_the_place_met(self):
        failure = {"kind": "failure", "own": None, "recoverable": True}
        battery = failure | {"own": ["dead battery", None]}
        for kind, refused, said in (
                ("a failure", failure, ["named"]), ("a failure", battery, ["named"]), ("a dead battery", battery, ["named"]),
                ("a broken rule", failure | {"kind": "broken rule"}, ["named"]),
                ("a broken rule", failure, ["stopped: told", ""]), ("a dead battery", failure, ["stopped: told", ""]),
                ("a failure", failure | {"recoverable": False}, ["stopped: told", ""]), ("a failure", None, ["outage"])):
            with self.subTest(kind, refused=refused):
                self.assertEqual(self.answered(kind, refused), said)

    def test_a_page_catches_its_own_problems_by_kind(self):
        page = PAGE[:PAGE.index("A clerk has")] + PAGE[PAGE.index("There is a heading"):PAGE.index("To ring")] + (
            'Whenever Change is pressed:\n  Try:\n    STEP\n  If that fails because of KIND:\n'
            '    Set Banner\'s wording to "named".\n  If that fails:\n    Set Banner\'s wording to "other".\n')
        for step, kind, said in (('Fail because "x".', "a failure", "named"), ("Fail because of a dead battery.", "a failure", "named"),
                                 ("Fail because of a dead battery.", "a dead battery", "named"),
                                 ('Fail because "x".', "a dead battery", "other")):
            with self.subTest(step, kind=kind):
                script = build_web_app(page.replace("STEP", step).replace("KIND", kind)).files["app.js"].decode()
                self.assertEqual(self.pressed(script), [said])


if __name__ == "__main__":
    unittest.main()
