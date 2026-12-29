import io
import json
import sys

from . import lexer

_direct = None


def wanted(argv):
    before = argv[:argv.index("--")] if "--" in argv else argv
    return "--json" in before


def live():
    return _direct or sys.stderr


class _Watched:
    def __init__(self, stream):
        self.stream = stream
        self.wrote = False

    def write(self, text):
        self.wrote = self.wrote or bool(text.strip())
        return self.stream.write(text)

    def __getattr__(self, name):
        return getattr(self.stream, name)


def general(message, category="refusal", line=None, sentence=None, file=None, kind="error"):
    return {"line": line, "col": None, "width": None, "kind": kind, "message": message, "hint": None,
            "sentence": sentence, "file": file, "category": category, "rule": None, "see": None, "fix": None}


def _problems(said, seen, code):
    found = []
    for value, filename in seen:
        text = value.render(filename).strip("\n")
        if text in said:
            said = said.replace(text, "\0", 1)
            found.append(value.as_dict())
    usage = code == 2 and ": error: " in said
    if usage:
        said = said.rpartition(": error: ")[2]
    category = "usage" if usage else "refusal"
    return found + [general(part.strip(), category) for part in said.split("\0") if part.strip()]


def answering(run):
    global _direct
    if lexer.rendered is not None:
        return run()
    out, err = sys.stdout, sys.stderr
    watched, kept = _Watched(out), io.StringIO()
    lexer.rendered = seen = []
    _direct = err
    leaving = None
    sys.stdout, sys.stderr = watched, kept
    try:
        try:
            code = run()
        except SystemExit as stop:
            leaving, code = stop, stop.code
    except BaseException:
        err.write(kept.getvalue())
        raise
    finally:
        sys.stdout, sys.stderr = out, err
        lexer.rendered = None
        _direct = None
    said = kept.getvalue()
    if code and code != 130 and said.strip():
        print(json.dumps(_problems(said, seen, code), ensure_ascii=False, indent=2), file=err if watched.wrote else out)
    else:
        err.write(said)
    if leaving is not None:
        raise leaving
    return code
