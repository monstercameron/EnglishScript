import json
import os
from pathlib import Path
import re
import tempfile
import unittest

from englishscript.server import Server
from tests.test_blender_private_walk import FILE, PINS, PROGRAM, walked, within

AT = {"position": {"line": 7, "character": 8}}
ASKED = {
    "textDocument/codeAction": {"range": {"start": {"line": 0, "character": 0}, "end": {"line": 16, "character": 0}},
                                "context": {"diagnostics": []}},
    "textDocument/hover": AT, "textDocument/definition": AT, "textDocument/completion": AT,
    "textDocument/signatureHelp": AT, "textDocument/prepareRename": AT, "textDocument/documentSymbol": {},
    "textDocument/rename": {"position": {"line": 0, "character": 3}, "newName": "visitor"},
    "textDocument/formatting": {"options": {}}, "textDocument/semanticTokens/full": {},
    "englishscript/doctor": {}, "englishscript/targets": {}, "englishscript/groupedProblems": {},
    "englishscript/explainProof": {"line": 3}, "englishscript/suggestLoopPromises": {},
    "englishscript/readAt": AT, "englishscript/context": {"name": "check"},
    "englishscript/scopeAt": AT,
    "englishscript/tryVerb": {"verb": "check", "inputs": [{}]},
    "englishscript/draftExample": {"verb": "check", "input": {}},
}
NOT_ASKED = ("initialize", "shutdown", "englishscript/repairName", "englishscript/extractVerb",
             "englishscript/newProject", "englishscript/help", "englishscript/continueAt")


def messages(path):
    document = {"uri": path.as_uri()}
    opened = {**document, "languageId": "englishscript", "version": 1, "text": path.read_text(encoding="utf-8")}
    yield "initialize", {"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}}
    yield "opened", {"jsonrpc": "2.0", "method": "textDocument/didOpen", "params": {"textDocument": opened}}
    for number, (method, params) in enumerate(ASKED.items(), 1):
        yield method, {"jsonrpc": "2.0", "id": number, "method": method,
                       "params": {"textDocument": document, **params}}


def session(folder):
    path = Path(os.path.realpath(folder), FILE)
    sent = [message for _, message in messages(path)]
    sent += [{"jsonrpc": "2.0", "id": len(sent), "method": "shutdown"}, {"jsonrpc": "2.0", "method": "exit"}]
    bodies = (json.dumps(message).encode() for message in sent)
    return b"".join(b"Content-Length: %d\r\n\r\n%s" % (len(body), body) for body in bodies)


def answered(pin):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(os.path.realpath(folder), FILE)
        path.write_text(PROGRAM.format(pin=pin), encoding="utf-8")
        server, said = Server(), {}
        for name, message in messages(path):
            with within(f"the editor request {name}"):
                said[name] = server.handle(message)
        return {name: re.sub(r"\b[0-9a-f]{12,64}\b", "DIGEST", json.dumps(answer).replace(folder, "DIR")
                             .replace(f"whose pin is {pin} ", "whose pin is PIN ")) for name, answer in said.items()}


class TheEditorServer(unittest.TestCase):
    def test_nothing_the_editor_server_answers_tells_a_private_value(self):
        self.assertEqual(sorted(set(Server().requests) - set(ASKED) - set(NOT_ASKED)), [],
                         "Ask each new request here about a private program, or say why it can't tell anything.")
        one, two = (answered(pin) for pin in PINS)
        self.assertIn("visitor", one["textDocument/rename"])
        for name in one:
            with self.subTest(name):
                self.assertEqual(one[name], two[name])

    def test_nothing_the_language_server_command_writes_tells_a_private_value(self):
        one, two = (walked([["language-server"]], pin, session)[0] for pin in PINS)
        self.assertTrue(one.startswith("0\n"), one)
        self.assertEqual(one.count("Content-Length"), len(ASKED) + 3)
        self.assertEqual(one, two)


if __name__ == "__main__":
    unittest.main()
