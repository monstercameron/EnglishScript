"""What to write instead of other words for doing things together, waiting and trying."""

from .lexer import swap

OPENERS = {
    '"At the same time:"': (
        "do these together", "do these at the same time", "do together", "do all of these together", "together",
        "all together", "in parallel", "simultaneously", "concurrently", "all at once"),
    '"Meanwhile:"': ("in the background", "in background", "while that happens", "in the meantime"),
}
RACES = ("whichever finishes first", "whichever comes first", "whichever is first", "whichever ends first",
         "whoever finishes first", "race", "first of these")
AFTER_A_TRY = ("in any case", "in every case", "in all cases", "whatever happens", "no matter what", "always", "finally",
               "afterwards", "at the end", "regardless")
DONE = ("finished", "done", "over", "complete", "completed", "ready", "finish")


def _head(line):
    words = [token.low for token in line.tokens if token.kind not in ("END", "PUNCT")]
    return " ".join(words)


def opener(s):
    """(message, hint, rule, fix) for a block that opens with other words than its own, or None."""
    if s.line.terminator != ":":
        old = "whichever", "finishes", "first"
        return race_form(s, s.line.text[s.toks[0].col:s.toks[2].end]) if s.at_words(*old) else None
    said = _head(s.line)
    written = s.line.text.strip().rstrip(":")
    if said in RACES:
        return race_form(s, written)
    for right, others in OPENERS.items():
        if said in others:
            return f'No block opens with "{written}".', f"Write {right}.", "sentence_form", None
    if said in AFTER_A_TRY:
        return (f'No block opens with "{written}".', 'After a "Try:", what is done whether it failed or not goes under '
                                                     '"Either way:".', "try", None)
    return None


def race_form(s, written):
    """The same for a block whose first sentence to succeed wins."""
    block = s.line.terminator == ":"
    return (f'No block opens with "{written}". The first sentence to succeed wins, and one that fails is out.',
            'Write "Whichever succeeds first:". To take the first result even if it is a failure, catch the failure in '
            "each sentence:\n    Whichever succeeds first:\n      Try:\n        ...\n      If that fails, ...\n"
            "      Try:\n        ...\n      If that fails, ...",
            "sentence_form", swap(s.line, s.toks[0].col, s.toks[-1].col, "Whichever succeeds first") if block else None)


def after_a_try(line):
    """The hint for a block after a "Try:" that means "Either way:", or None."""
    if line.terminator == ":" and _head(line) in AFTER_A_TRY:
        return f'Write "Either way:" instead of "{line.text.strip()}".'
    return None


def wait_form(s):
    """Refuse other ways to say how long, or for what, to wait."""
    if s.at_words("up", "to") or s.at_words("at", "most"):
        s.fail('"Wait" has no limit of its own.', s.peek(),
               hint='Put the wait in a block with a time limit:\n    Try within 5 seconds:\n      Wait until ...\n'
                    "    If that fails because of a timeout:\n      ...", teach="try")
    if s.at_word("for") and s.peek(1).kind == "WORD" and any(token.is_word("to") for token in s.toks[s.i + 1:]):
        s.fail('"Wait for ... to ..." isn\'t a sentence. A wait for something says what is true when it is over.', s.peek(),
               hint='For example: "Wait until Smaug is awake."', teach="time")


def wait_for_work(s):
    """Refuse "Wait until all are finished.", which names no condition."""
    words = [token for token in s.toks[s.i:] if token.kind == "WORD"]
    if len(words) > 1 and words[0].is_word("all", "everything", "everyone", "both", "they") and words[-1].is_word(*DONE):
        s.fail(f'"{s.line.text[words[0].col:words[-1].end]}" isn\'t a condition.', words[0],
               hint='The sentence after "At the same time:" starts only when everything in that block has finished, so it '
                    'needs no wait. For work started with "Meanwhile:", let its last sentence set a variable, and wait '
                    "until that is yes.", teach="strands")


def try_form(s):
    """Refuse other ways to say how often, or for how long, to try."""
    if s.at_word("for"):
        rest = s.line.text[s.peek().end:].strip().rstrip(":")
        rest = rest.removeprefix("up to ").removeprefix("at most ")
        s.fail('A time limit follows "Try within".', s.peek(), hint=f'Write "Try within {rest}:".', teach="try")
    if s.peek().kind == "NUMBER" and s.peek(1).is_word("times", "time"):
        s.fail('How often to try follows "Try up to".', s.peek(), hint=f'Write "Try up to {s.peek().text} times:".', teach="try")


def reason_in_quotes(s, start):
    """How to write the words from `start` to the end of the sentence as a reason."""
    said = s.line.text[start:].strip().rstrip(".")
    return None if '"' in said or len(said.split()) < 3 else f'Put the reason in quotes: "{said}".'
