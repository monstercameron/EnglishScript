"""Records what the compiler's parser asks about one word of a program.

Write PROBE where a word is wanted, then `listen`: every word and mark the parser tries to find there,
in any form it was considering, is kept in `Heard` in the order it asked."""
from . import lexer
from .compiler import Compiler, no_digit_limit
from .lexer import EnglishError

PROBE = "qzxprobe"


class Heard:
    def __init__(self):
        self.words = {}
        self.marks = {}
        self.clock = 0

    def add(self, table, value):
        self.clock += 1
        table[value] = self.clock


class _Asked(str):
    heard = None

    def __eq__(self, other):
        if isinstance(other, str) and other.isalpha() and other != PROBE:
            self.heard.add(self.heard.words, other.lower())
        return str.__eq__(self, other)

    def __ne__(self, other):
        return not self.__eq__(other)

    __hash__ = str.__hash__

    def lower(self):
        return self


class _ProbeToken(lexer.Token):
    heard = None

    @property
    def low(self):
        asked = _Asked(PROBE)
        asked.heard = self.heard
        return asked

    def is_word(self, *words):
        for word in words:
            self.heard.add(self.heard.words, word)
        return False

    def is_punct(self, *marks):
        for mark in marks:
            self.heard.add(self.heard.marks, mark)
        return False


def plant(rows, heard):
    """Make every PROBE word among the lexed lines `rows` (and their blocks) record into `heard`."""
    for row in rows:
        for index, token in enumerate(row.tokens):
            if token.kind == "WORD" and token.text == PROBE:
                planted = _ProbeToken("WORD", PROBE, token.col)
                planted.heard = heard
                row.tokens[index] = planted
        plant(row.children, heard)


def listen(source, folder=None, name=None, read=None):
    """Compile `source`, which holds PROBE. Returns (what was asked, the error or None, the compiler)."""
    heard = Heard()
    compiler = None
    try:
        with no_digit_limit():
            compiler = Compiler(folder, name, read)
            rows = compiler.read_main(source)
            plant(rows, heard)
            compiler.program(rows)
    except EnglishError as error:
        return heard, error, compiler
    except RecursionError:
        return heard, EnglishError("This program nests more deeply than I can follow."), compiler
    except Exception as error:
        return heard, EnglishError(str(error) or type(error).__name__), compiler
    return heard, None, compiler
