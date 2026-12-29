"""Who answers when a program asks a model.

The compiler knows nothing about any model. A program may say

    Ask the model "Write one line of thanks." and let the note (text) be the reply.
    Judge "Which team should handle this?" about the letter and let the team (team) be the verdict.

and whoever runs the program decides who is listening. This module is the
listeners that come with EnglishScript. Nothing here is imported unless a
listener is asked for (``python -m englishscript program.english --model SPEC``,
or ``connect(SPEC)`` from Python), so the compiler still needs nothing but
Python itself.

A listener is a pair of plain functions, either of which may be ``None``:

``model(question, state, shape, complaint) -> str | None``
    For "Ask the model". ``question`` is the text asked; ``state`` is what it is
    about, as text, or ``None``. ``shape`` says what kind of reply is wanted::

        {"type": "text" | "number" | "money" | "percent" | "yes or no" | "choice" | "list",
         "choices": [...] or None, "items": <item type of a list> or None, "optional": bool}

    A reply typed by a pattern is still ``"text"``, and its shape has one more entry,
    ``"pattern"``: the pattern's pieces as the program writes them, such as
    ``"#" and 6 digits``. The program checks the reply against it.

    ``complaint`` is ``None`` the first time, and on a second asking says what
    was wrong with the last reply. The reply is returned as text, written the
    way the language writes values (``1,250``, ``$5``, ``12.5%``, ``yes``, one
    item to a line for a list), and the program's own reader reads it. ``None``
    means there is no reply: the model refused, or was cut short.

``judge(question, state, choices, meanings) -> float | dict``
    For "Judge". With ``choices`` ``None`` it returns how likely the statement
    is, from 0 to 1. Otherwise it returns ``{choice: probability}`` for every
    choice. ``meanings`` is ``{choice: text}`` for the choices given a meaning.

``judges(requests) -> list``
    Several judgements at once. A program's consecutive judgements about the
    same thing are put together, as Jev is meant to be asked. Each request is
    ``{"question", "state", "choices", "meanings", "scale"}``; ``scale`` is
    true when the choices are an ordered scale and the program wants a grade.
    The answers come back in the same order, each what ``judge`` would give.
    A listener without it is asked one question at a time.

Any of them may raise ``EnglishError(..., stage="run", recoverable=True)`` for
a problem a program can recover from, such as a network that is down.

The specs ``connect`` understands
---------------------------------

``person``
    The person at the keyboard answers as the model would. Needs nothing, and
    is the way to try a program before any model is involved.

``anthropic`` or ``anthropic:<model id>``
    A Claude model answers "Ask the model", through the official ``anthropic``
    package (``pip install anthropic``), which finds its own credentials. It
    also answers "Judge", but only as an estimate: a model that writes text is
    asked to write down probabilities, and those are not calibrated. For
    judgements that matter, use a model built to judge.

``jev`` or ``jev:<model id>``
    TypeSafe AI's Jev answers "Judge" (it writes no text, so it cannot answer
    "Ask the model"). The key is read from ``TYPESAFE_API_KEY``.

``openai`` or ``openai:<model id>``
    GPT-6 Luna writes typed replies through the Responses API with OPENAI_API_KEY.
    This listener accepts text and explicitly supplied PNG or JPEG images.

``A+B``
    Two listeners together: the first that can answer each kind of question
    does. ``jev+anthropic`` judges with Jev and writes with Claude.

``replay:<file>``
    Answers from a file written earlier by ``record``. Nothing is asked of any
    model, so the run is the same every time: this is how to test a program
    that asks a model.

``record:<file>:<spec>``
    Asks ``<spec>``, and writes every question and answer to the file.

Jev and GPT-6 Luna have been exercised together against the live services
with text and image subjects. Automated tests also use stand-ins for the
Responses API and the Anthropic SDK.
"""
from __future__ import annotations

import asyncio
import base64
import json
import inspect
import os
import re
import tempfile
import uuid
import urllib.error
import urllib.request
from dataclasses import dataclass

from . import _tries
from .lexer import RULES, EnglishError
from .runtime import Arrival, ImageState
from ._allowance import ExecutionProfile, MeteredReply
from ._amount_forms import as_formerly_asked


def _transcript_int(value, *, minimum=0):
    return isinstance(value, int) and not isinstance(value, bool) and value >= minimum


def _transcript_hash(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _same_transcript_value(recorded, requested):
    if isinstance(recorded, (list, tuple)) and isinstance(requested, (list, tuple)):
        return len(recorded) == len(requested) and all(
            _same_transcript_value(left, right) for left, right in zip(recorded, requested)
        )
    if type(recorded) is not type(requested):
        return False
    if isinstance(recorded, dict):
        return recorded.keys() == requested.keys() and all(
            _same_transcript_value(recorded[key], requested[key]) for key in recorded
        )
    return recorded == requested


@dataclass(frozen=True)
class _ProviderResult:
    answer: object
    response: object


def _profile_for(profiles, kind):
    if isinstance(profiles, ExecutionProfile):
        return profiles
    if isinstance(profiles, dict):
        profile = profiles.get(kind)
        if profile is not None and not isinstance(profile, ExecutionProfile):
            raise ValueError(f"f4_profiles[{kind!r}] must be an ExecutionProfile")
        return profile
    if profiles is not None:
        raise ValueError("f4_profile must be an ExecutionProfile or a mapping of call kinds to profiles")
    return None


def _usage(response):
    usage = response.get("usage") if isinstance(response, dict) else getattr(response, "usage", None)
    if usage is None:
        return None
    def read(name):
        value = usage.get(name) if isinstance(usage, dict) else getattr(usage, name, None)
        return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None
    input_tokens = read("input_tokens")
    output_tokens = read("output_tokens")
    return (input_tokens, output_tokens) if input_tokens is not None and output_tokens is not None else None


def _metered(answer, response, profile):
    usage = _usage(response)
    if profile is None or usage is None:
        return answer
    return MeteredReply(answer, usage[0], usage[1])


def _provider_context():
    from ._profiles import current_provider_context
    return current_provider_context()

#: The Claude model asked when none is named.
CLAUDE = "claude-opus-5-5"
#: The Jev model asked when none is named.
JEV = "jev-latest"
JEV_ENDPOINT = "https://api.typesafe.ai/v1/systemone"


class Listeners(tuple):
    """``(model, judge)``, as ``connect`` gives them, with ``judges`` beside.

    A tuple of two, so ``model, judge = connect(spec)`` still works.
    """

    def __new__(cls, model, judge, judges=None):
        pair = super().__new__(cls, (model, judge))
        pair.judges = judges
        return pair


def one_by_one(judge):
    """A ``judges`` for a listener that can only be asked one question at a time."""
    if judge is None:
        return None

    def judges(requests):
        return [judge(r["question"], r["state"], r["choices"], r["meanings"]) for r in requests]
    judges.sequential = True
    return judges


def problem(message):
    """A problem a program can recover from with "Try:"."""
    return EnglishError(message, stage="run", recoverable=True)


def wanted(shape):
    """What kind of reply is wanted, in words a person or a model can follow."""
    kind = shape.get("type")
    if shape.get("pattern"):
        form = "text that looks like this, and nothing else: " + shape["pattern"]
    elif kind == "choice":
        form = "exactly one of these words: " + ", ".join(shape.get("choices") or [])
    elif kind == "list":
        form = f"a list, one item to a line, each item {_one(shape.get('items') or 'text')}"
    elif kind == "json":
        form = "valid JSON matching this schema and nothing else: " + json.dumps(shape.get("schema") or {}, ensure_ascii=False)
    else:
        form = _one(kind)
    if shape.get("optional"):
        form += '; or the single word "nothing" if there is nothing to say'
    return form


def _one(kind):
    return {
        "text": "plain text",
        "number": "a number written in digits, such as 1,250 or 0.5",
        "money": "an amount of money written with a dollar sign, such as $1,250.50",
        "percent": "a percentage written with a percent sign, such as 12.5%",
        "yes or no": "the word yes or the word no",
        "interval of number": "a range of numbers from lowest to highest, such as 5 to 8",
        "interval of percent": "a range of percentages from lowest to highest, such as 5% to 8%",
        "interval of money": "a range of money from lowest to highest, such as $5 to $8",
    }.get(kind, "plain text")


# ------------------------------------------------------------------ a person


class Person:
    """The person at the keyboard answers as the model would.

    ``ask`` takes a question and returns the reply, or ``None`` when there is
    no more input; ``say`` shows a line. By default they are the keyboard and
    the screen. A page can pass its own, and so can a test.
    """

    def __init__(self, ask=None, say=print):
        self.ask = ask if ask is not None else _keyboard
        self.say = say

    def model(self, question, state, shape, complaint):
        if complaint:
            self.say(f"(That could not be read: {complaint})")
        if state:
            self.say("The model is asked about this:")
            for line in str(state).splitlines():
                self.say("    " + line)
        prompt = f"[You are the model] {question} (Answer with {wanted(shape)}.)"
        if shape.get("type") != "list":
            return self.ask(prompt)
        first = self.ask(prompt + " Enter one item per reply; finish with an empty reply.")
        if first is None or (shape.get("optional") and first.strip().lower() == "nothing"):
            return first
        items = []
        value = first
        while value is not None and value.strip():
            items.append(value)
            value = self.ask("Next item (leave empty to finish):")
        return "\n".join(items)

    def judge(self, question, state, choices, meanings):
        if state:
            self.say("The judge is asked about this:")
            for line in str(state).splitlines():
                self.say("    " + line)
        if choices is None:
            reply = self.ask(f"[You are the judge] {question} (How likely is that? Answer with a percentage.)")
            return _share(reply)
        for choice in choices:
            if meanings and choice in meanings:
                self.say(f"    {choice}: {meanings[choice]}")
        reply = self.ask(f"[You are the judge] {question} (One of {', '.join(choices)}; then how sure, "
                          f"as a percentage. For example: {choices[0]} 80%. "
                          "To give the full distribution, write choice=percent for each choice, separated by commas.)")
        if reply is None:
            raise problem("The judge gave no answer.")
        names = {choice.casefold(): choice for choice in choices}
        if "=" in reply:
            distribution = {}
            for entry in reply.split(","):
                label, _, value = entry.partition("=")
                choice = names.get(" ".join(label.split()).casefold())
                if choice is None or choice in distribution:
                    raise problem("Give each declared choice exactly once.")
                distribution[choice] = _share(value)
            if len(distribution) != len(choices):
                raise problem("Give each declared choice exactly once.")
            return distribution
        answer = " ".join(reply.replace(",", " ").split()).casefold()
        picked = names.get(answer)
        sure = 1.0
        if picked is None:
            label, _, confidence = answer.rpartition(" ")
            picked = names.get(label)
            if picked is not None:
                sure = _share(confidence)
        if picked is None:
            raise problem(f'The judge answered "{reply.strip()}", which is not one of {", ".join(choices)}.')
        rest = (1.0 - sure) / (len(choices) - 1) if len(choices) > 1 else 0.0
        return {choice: (sure if choice == picked else rest) for choice in choices}


def _keyboard(prompt):
    try:
        return input(prompt + " ")
    except EOFError:
        return None


def _share(reply):
    """A percentage a person typed, as a number from 0 to 1."""
    if reply is None:
        raise problem("The judge gave no answer.")
    text = str(reply).strip().rstrip("%").strip()
    try:
        value = float(text) / 100.0
    except ValueError:
        raise problem(f'The judge answered "{str(reply).strip()}", which is not a percentage.') from None
    if not 0.0 <= value <= 1.0:
        raise problem(f'The judge answered "{str(reply).strip()}", which is not between 0% and 100%.')
    return value


# ---------------------------------------------------------------- canned replies


class Canned:
    """Replies written down in advance, given out in order. For tests and examples."""

    def __init__(self, replies=(), verdicts=()):
        self.replies = list(replies)
        self.verdicts = list(verdicts)
        self.asked = []  # every question put, as (kind, question, state)

    def model(self, question, state, shape, complaint):
        self.asked.append(("ask", question, state))
        if not self.replies:
            raise problem("No reply was written down for this question.")
        return self.replies.pop(0)

    def judge(self, question, state, choices, meanings):
        self.asked.append(("judge", question, state))
        if not self.verdicts:
            raise problem("No verdict was written down for this question.")
        return self.verdicts.pop(0)


# --------------------------------------------------------- a transcript on disk


def _seconds(time):
    """A time as JSON writes it. A simulated clock tells exact fractions."""
    return time if isinstance(time, (int, float)) else int(time) if time == int(time) else float(time)


class Transcript:
    """Questions and answers kept in a file, one JSON object to a line.

    Recording wraps another listener and writes down what it said. Replaying
    asks nobody: each question is answered by the next answer recorded for the
    same question about the same state.

    In a program that waits (section 12 of SYNTAX.md), the run tells the
    transcript the time on its clock (`clock`): a recording then numbers each
    question and keeps the time its answer came, and a replay gives each answer
    at that time (runtime.Arrival). Entries without numbers are answered in
    order, with no time passing.
    """

    def __init__(self, path, inner=None, f4_profile=None):
        self.path = path
        self.inner = inner  # (model, judge) when recording, None when replaying
        self.f4_profile = f4_profile
        self.kept = []
        self.given_out = []
        self.asked = 0  # questions asked so far, which numbers them
        self._pending = {}
        self._next_number_to_write = 1
        self._recording_problem = False
        self.code_swaps = []
        self.code_swap_cursor = 0
        self._prepared_code_swaps = None
        if inner is None:
            try:
                with open(path, encoding="utf-8") as handle:
                    lines = handle.read().splitlines()
            except (OSError, UnicodeError) as error:
                reason = error.strerror if isinstance(error, OSError) and error.strerror else "it isn't UTF-8 text"
                raise problem(f"I couldn't read the recorded answers in {path}: {reason}.") from None
            self.kept = [self._entry(path, number, line) for number, line in enumerate(lines, 1) if line.strip()]
            self.code_swaps = [entry for entry in self.kept if entry["kind"] == "code_swap"]
            epochs = [entry["epoch"] for entry in self.code_swaps]
            if any(later <= earlier for earlier, later in zip(epochs, epochs[1:])):
                raise problem(f"Code swap epochs in the recorded answers in {path} are not strictly increasing.")

    @staticmethod
    def _entry(path, number, line):
        def refuse(why):
            return problem(f"Line {number} of the recorded answers in {path} is not in the form this module "
                           f"writes: {why}.")
        try:
            entry = json.loads(line.lstrip("\ufeff"))
        except (ValueError, RecursionError):
            raise refuse("it isn't one JSON object") from None
        if not isinstance(entry, dict):
            raise refuse("it isn't one JSON object")
        if entry.get("kind") == "code_swap":
            required = {"kind", "slot_id", "epoch", "contract_sha256", "source_sha256",
                        "old_revision", "new_revision"}
            allowed = required | {"at"}
            if set(entry) - allowed or not required <= set(entry):
                raise refuse('a "code_swap" needs exactly slot_id, epoch, contract_sha256, source_sha256, '
                             'old_revision and new_revision, with optional at')
            if (not isinstance(entry["slot_id"], str) or not entry["slot_id"]
                    or not _transcript_int(entry["epoch"], minimum=1)
                    or not _transcript_int(entry["new_revision"], minimum=1)
                    or (entry["old_revision"] is not None
                        and not _transcript_int(entry["old_revision"], minimum=1))):
                raise refuse('its code swap needs a nonempty slot_id and positive integer epoch and revisions')
            if any(not _transcript_hash(entry[key]) for key in ("contract_sha256", "source_sha256")):
                raise refuse('its code swap needs 64 lowercase hexadecimal SHA-256 hashes')
            if "at" in entry and (not isinstance(entry["at"], (int, float)) or isinstance(entry["at"], bool)
                                  or not 0 <= entry["at"] < float("inf")):
                raise refuse('its code swap "at" is not a finite nonnegative time in seconds')
            return entry
        if entry.get("kind") not in ("ask", "judge") or not isinstance(entry.get("question"), str):
            raise refuse('it needs a "kind" of "ask" or "judge", and a "question"')
        if "error" in entry:
            error = entry["error"]
            if not isinstance(error, dict) or not isinstance(error.get("message"), str):
                raise refuse('its "error" needs a "message"')
        elif "answer" not in entry:
            raise refuse('it has neither an "answer" nor an "error"')
        if "request" in entry and not isinstance(entry["request"], dict):
            raise refuse('its "request" isn\'t a JSON object')
        if "usage" in entry and _usage(entry) is None:
            raise refuse('its "usage" must give nonnegative integer input_tokens and output_tokens')
        if "at" in entry and (not isinstance(entry["at"], (int, float)) or isinstance(entry["at"], bool)
                              or not 0 <= entry["at"] < float("inf")):
            raise refuse('its "at" isn\'t a time in seconds')
        if "tool_trace" in entry and not isinstance(entry["tool_trace"], list):
            raise refuse('its "tool_trace" isn\'t a list')
        if "tool_trace" in entry:
            request = entry.get("request")
            shape = request.get("shape") if isinstance(request, dict) else None
            if (isinstance(shape, dict) and "tool_history" in shape
                    and not _same_transcript_value(entry["tool_trace"], shape["tool_history"])):
                raise refuse('its "tool_trace" disagrees with the request\'s tool history')
        return entry

    def _write(self, entry):
        with open(self.path, "a", encoding="utf-8", newline="") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")

    @staticmethod
    def _swap_event(event):
        if not isinstance(event, dict):
            raise problem("A code swap transcript event must be an object.")
        at = {"at": _seconds(event["at"])} if "at" in event else {}
        line = json.dumps(dict(event, **at, kind="code_swap"), ensure_ascii=False)
        return Transcript._entry("the code swap transcript", 1, line)

    def prepare_code_swaps(self, events):
        """Validate a complete ordered swap batch without changing the transcript.

        Recording stages the replacement file before the caller commits any
        related state. Replay checks the next events without consuming them.
        The returned token must be passed to ``commit_prepared_code_swaps``.
        """
        if self._prepared_code_swaps is not None:
            raise problem("A code swap transcript batch is already prepared.")
        prepared = tuple(self._swap_event(event) for event in events)
        if not prepared:
            return {"owner": self, "mode": "empty", "events": (), "done": False}
        if self.inner is None:
            start = self.code_swap_cursor
            found = self.code_swaps[start:start + len(prepared)]
            if len(found) != len(prepared):
                raise problem("The transcript is missing a recorded code swap.")
            for expected, recorded in zip(prepared, found):
                if expected != recorded:
                    raise problem("The recorded code swap does not match this program's revision history.")
            token = {"owner": self, "mode": "replay", "events": prepared,
                     "start": start, "done": False}
        else:
            path = os.fspath(self.path)
            directory = os.path.dirname(os.path.abspath(path))
            try:
                with open(path, "rb") as existing:
                    prior = existing.read()
            except FileNotFoundError:
                prior = b""
            except OSError as error:
                raise problem(f"I couldn't prepare code swap records in {path}: {error}.") from None
            try:
                prior_lines = prior.decode("utf-8").splitlines() if prior else []
            except UnicodeDecodeError:
                raise problem(f"I couldn't prepare code swap records in {path}: the existing transcript is not UTF-8 text.") from None
            prior_entries = [self._entry(path, number, line) for number, line in enumerate(prior_lines, 1)
                             if line.strip()]
            prior_epochs = [item["epoch"] for item in prior_entries if item["kind"] == "code_swap"]
            batch_epochs = [item["epoch"] for item in prepared]
            all_epochs = prior_epochs + batch_epochs
            if any(later <= earlier for earlier, later in zip(all_epochs, all_epochs[1:])):
                raise problem("Code swap epochs in a transcript recording must be strictly increasing.")
            if prior and not prior.endswith(b"\n"):
                prior += b"\n"
            suffix = "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in prepared).encode("utf-8")
            temp_path = None
            try:
                with tempfile.NamedTemporaryFile("wb", dir=directory, prefix=".transcript-", suffix=".tmp",
                                                 delete=False) as staged:
                    temp_path = staged.name
                    staged.write(prior)
                    staged.write(suffix)
                    staged.flush()
                    os.fsync(staged.fileno())
            except OSError as error:
                if temp_path is not None:
                    try:
                        os.unlink(temp_path)
                    except OSError:
                        pass
                raise problem(f"I couldn't stage code swap records in {path}: {error}.") from None
            token = {"owner": self, "mode": "record", "events": prepared,
                     "temp_path": temp_path, "prior": prior, "done": False}
        self._prepared_code_swaps = token
        return token

    def commit_prepared_code_swaps(self, token):
        if (not isinstance(token, dict) or token.get("owner") is not self
                or token is not self._prepared_code_swaps or token.get("done")):
            if isinstance(token, dict) and token.get("owner") is self and token.get("mode") == "empty":
                token["done"] = True
                return
            raise problem("This code swap transcript batch was not prepared by this transcript.")
        if token["mode"] == "record":
            try:
                try:
                    with open(self.path, "rb") as current:
                        current_bytes = current.read()
                except FileNotFoundError:
                    current_bytes = b""
                if current_bytes != token["prior"]:
                    raise OSError("the transcript changed after this batch was prepared")
                os.replace(token["temp_path"], os.fspath(self.path))
            except OSError as error:
                try:
                    os.unlink(token["temp_path"])
                except OSError:
                    pass
                self._prepared_code_swaps = None
                raise problem(f"I couldn't commit code swap records in {self.path}: {error}.") from None
            self.kept.extend(token["events"])
        else:
            if token["start"] != self.code_swap_cursor:
                raise problem("The transcript changed after its code swap batch was prepared.")
            self.code_swap_cursor += len(token["events"])
        token["done"] = True
        self._prepared_code_swaps = None

    def record_code_swaps(self, events):
        """Record a batch of code swaps in one file replacement."""
        token = self.prepare_code_swaps(events)
        self.commit_prepared_code_swaps(token)

    def replay_code_swaps(self, events):
        """Strictly match and consume the next ordered batch of code swaps."""
        if self.inner is not None:
            raise problem("Code swap replay needs a transcript opened for replay.")
        token = self.prepare_code_swaps(events)
        self.commit_prepared_code_swaps(token)

    def assert_code_swaps_consumed(self):
        """Fail if a replay ended before every recorded code swap was reached."""
        if self.code_swap_cursor != len(self.code_swaps):
            raise problem("The transcript contains an extra code swap the program did not reach.")

    def finish(self):
        """Check transcript completion at the end of a program run."""
        if self._prepared_code_swaps is not None:
            raise problem("The program ended with an uncommitted code swap transcript batch.")
        if self.inner is None:
            self.assert_code_swaps_consumed()
        elif self._recording_problem or self._pending:
            raise problem("This transcript recording was interrupted; its remaining answers were not saved.")

    def record_code_swap(self, slot_id, revision_id, epoch, **details):
        """Compatibility entry point; strict recordings require revision hashes."""
        event = dict(details, slot_id=slot_id, epoch=epoch, new_revision=revision_id)
        if "old_revision" not in event or "contract_sha256" not in event or "source_sha256" not in event:
            raise problem("Recording a code swap requires its old revision and sealed contract and source hashes.")
        self.record_code_swaps((event,))

    def _asked_once(self, key):
        """The answer already given to a question that a new attempt asks again, if the recording has it only once:
        when it was made, an attempt used the answer of the one before."""
        if not _tries.ASKED_AGAIN.get() or any(self._answers(entry, key) for entry in self.kept):
            return None
        return next((entry for entry in reversed(self.given_out) if self._answers(entry, key)), None)

    @staticmethod
    def _answers(entry, key):
        # Legacy transcripts contain only kind, question, state and answer.
        formerly = {**key, "request": as_formerly_asked(key["request"])}
        return any(all(_same_transcript_value(entry.get(k), v)
                       for k, v in wanted.items() if k != "request" or k in entry)
                   for wanted in (key, formerly))

    def _next(self, key, number):
        for index, entry in enumerate(self.kept):
            if "number" in entry and number is not None and entry["number"] != number:
                continue
            if self._answers(entry, key):
                self.given_out.append(self.kept.pop(index))
                if "error" in entry:
                    error = entry["error"]
                    teach = error.get("teach") if error.get("teach") in RULES else None
                    raise EnglishError(error["message"], stage="run", recoverable=error.get("recoverable") is True,
                                       hint=error.get("hint") if isinstance(error.get("hint"), str) else None,
                                       teach=teach,
                                       problem=error.get("problem") if isinstance(error.get("problem"), str) else None)
                return entry["answer"], entry.get("at"), entry.get("usage")
        raise problem(f'Nothing was recorded for the question "{key["question"]}".')

    def _exchange(self, kind, question, state, request, listen, clock):
        key = {"kind": kind, "question": question,
               "state": state.fingerprint() if isinstance(state, ImageState) else state, "request": request}
        if self.inner is None:
            number = None
            once = self._asked_once(key)
            if once is not None and "error" not in once:
                return once["answer"] if once.get("usage") is None else MeteredReply(once["answer"], 0, 0)
            if clock is not None:
                self.asked += 1
                number = self.asked
            answer, at, usage = self._next(key, number)
            if usage is not None:
                answer = MeteredReply(answer, usage["input_tokens"], usage["output_tokens"])
            return answer if at is None or clock is None else Arrival(answer, at)
        if self._recording_problem:
            raise problem("This transcript recording was interrupted; its remaining answers were not saved.")

        def allocate():
            if clock is None:
                return None, {}
            self.asked += 1
            return self.asked, {"number": self.asked}

        def interrupt_recording():
            self._recording_problem = True
            self._pending.clear()

        def write(number, entry):
            if self._recording_problem:
                raise problem("This transcript recording was interrupted; its remaining answers were not saved.")
            if number is None:
                self._write(entry)
                return
            self._pending[number] = entry
            while self._next_number_to_write in self._pending:
                self._write(self._pending.pop(self._next_number_to_write))
                self._next_number_to_write += 1

        def record_error(error, number, timing):
            if clock is not None:
                timing["at"] = _seconds(clock())
            write(number, dict(key, **timing, error={"message": error.message, "hint": error.hint,
                                                    "teach": error.key, "recoverable": error.recoverable,
                                                    "problem": error.problem}))

        def record_answer(answer, number, timing):
            if clock is not None:
                timing["at"] = _seconds(clock())
            extra = {}
            if isinstance(answer, MeteredReply):
                extra["usage"] = {"input_tokens": answer.input_tokens, "output_tokens": answer.output_tokens}
                answer = answer.answer
            if kind == "ask" and isinstance(request, dict) and isinstance(request.get("shape"), dict) and "tool_history" in request["shape"]:
                extra["tool_trace"] = list(request["shape"]["tool_history"])
            write(number, dict(key, **timing, **extra, answer=answer))
            usage = extra.get("usage")
            return MeteredReply(answer, usage["input_tokens"], usage["output_tokens"]) if usage else answer

        try:
            if listen is None:
                raise EnglishError("No model is listening.", stage="run", recoverable=True, teach="no_model")
            answer = listen()
        except EnglishError as error:
            number, timing = allocate()
            record_error(error, number, timing)
            raise
        except BaseException:
            interrupt_recording()
            raise
        if inspect.isawaitable(answer):
            async def finish():
                number, timing = allocate()
                try:
                    completed = await answer
                except EnglishError as error:
                    record_error(error, number, timing)
                    raise
                except asyncio.CancelledError:
                    interrupt_recording()
                    raise
                except BaseException:
                    interrupt_recording()
                    raise
                return record_answer(completed, number, timing)
            return finish()
        number, timing = allocate()
        return record_answer(answer, number, timing)

    def model(self, question, state, shape, complaint, clock=None):
        writer = self.inner[0] if self.inner else None
        return self._exchange("ask", question, state, {"shape": shape, "complaint": complaint},
                              (lambda: writer(question, state, shape, complaint)) if writer else None, clock)

    def judge(self, question, state, choices, meanings, clock=None):
        return self._judgement(question, state, choices, meanings, False, clock)

    def _judgement(self, question, state, choices, meanings, scale, clock=None):
        request = {"choices": choices, "meanings": meanings, "scale": scale}
        judge = self.inner[1] if self.inner else None
        judges = getattr(self.inner, "judges", None)
        listen = None
        if judges and (scale or not judge):
            listen = lambda: judges([dict(request, question=question, state=state)])[0]
        elif judge:
            listen = lambda: judge(question, state, choices, meanings)
        return self._exchange("judge", question, state, request, listen, clock)

    def judges(self, requests, clock=None):
        answers = [self._judgement(**request, clock=clock) for request in requests]
        times = [answer.at for answer in answers if isinstance(answer, Arrival)]
        answers = [answer.reply if isinstance(answer, Arrival) else answer for answer in answers]
        return Arrival(answers, max(times)) if times else answers

    # Commit each outcome before asking the next question, including across a failed Try.
    judges.sequential = True
    model.timed = judge.timed = judges.timed = True


# --------------------------------------------------------------------- Claude


class Claude:
    """A Claude model, through the official ``anthropic`` package.

    Written from Anthropic's published documentation; not run against the live
    service by the authors of this module. ``client`` may be passed in (a test
    passes a stand-in); otherwise ``anthropic.Anthropic()`` is made, which
    finds its own credentials.
    """

    SYSTEM = ("A program has put one question to you. Reply with the answer and nothing else: "
              "no preamble, no explanation, no quotation marks round it.")

    def __init__(self, model=CLAUDE, client=None, f4_profile=None):
        self.name = model
        self.client = client
        self.f4_profile = f4_profile

    def _client(self):
        if self.client is None:
            try:
                import anthropic  # noqa: PLC0415 - only when this listener is used
            except ImportError:
                raise problem('The "anthropic" listener needs the anthropic package: pip install anthropic') from None
            self.client = anthropic.Anthropic()
        return self.client

    def _send(self, text, schema, images=(), f4_kind="model"):
        """Ask for a JSON object of the given schema. Gives the object, or None for no reply."""
        client = self._client()
        content = text
        if images:
            content = [{"type": "text", "text": text}]
            for label, image in images:
                content.extend([{"type": "text", "text": label}, {"type": "image", "source": {
                    "type": "base64", "media_type": "image/" + image.format,
                    "data": base64.b64encode(image.data).decode("ascii")}}])
        profile = _profile_for(self.f4_profile, f4_kind)
        context = _provider_context()
        effort = context.effort if context is not None else "low"
        timeout = {"timeout": max(0.01, context.remaining_seconds)} if context is not None and context.remaining_seconds is not None else {}
        try:
            response = client.beta.messages.create(
                model=self.name,
                max_tokens=profile.max_output_tokens if profile is not None else 16000,
                system=self.SYSTEM,
                messages=[{"role": "user", "content": content}],
                # A short, typed answer does not need deep thought.
                output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
                # If the model declines on policy grounds, let the service try its fallback.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                **timeout,
            )
        except Exception as error:  # noqa: BLE001 - the package's own errors, said plainly
            status = getattr(error, "status_code", None)
            said = getattr(error, "message", None) or str(error) or type(error).__name__
            if status == 401:
                raise problem("The model would not answer: the key was not accepted.") from None
            if status == 429:
                raise problem("The model would not answer: too many questions have been asked. Try again later.") from None
            raise problem(f"The model could not be reached: {said}") from None
        if getattr(response, "stop_reason", None) in ("refusal", "max_tokens"):
            return _ProviderResult(None, response)
        text = next((block.text for block in response.content if getattr(block, "type", None) == "text"), None)
        if text is None:
            return _ProviderResult(None, response)
        try:
            found = json.loads(text)
        except ValueError:
            found = None
        return _ProviderResult(found, response)

    def model(self, question, state, shape, complaint):
        if shape.get("tools"):
            from ._provider_tools import claude_tool_reply, claude_tool_request
            profile = _profile_for(self.f4_profile, "model")
            context = _provider_context()
            effort = context.effort if context is not None else "low"
            timeout = max(0.01, context.remaining_seconds) if context is not None and context.remaining_seconds is not None else None
            body = claude_tool_request(
                self.name, question, state, shape, complaint,
                profile.max_output_tokens if profile is not None else 16000,
            )
            body.update(system=self.SYSTEM, output_config={"effort": effort},
                        betas=["server-side-fallback-2026-07-01"], fallbacks="default")
            if timeout is not None:
                body["timeout"] = timeout
            try:
                response = self._client().beta.messages.create(**body)
            except Exception as error:  # noqa: BLE001 - provider errors become recoverable run errors
                status = getattr(error, "status_code", None)
                said = getattr(error, "message", None) or str(error) or type(error).__name__
                if status == 401:
                    raise problem("The model would not answer: the key was not accepted.") from None
                if status == 429:
                    raise problem("The model would not answer: too many questions have been asked. Try again later.") from None
                raise problem(f"The model could not be reached: {said}") from None
            return _metered(claude_tool_reply(response, shape), response, profile)
        kind = shape.get("type")
        if kind == "list":
            reply = {"type": "array", "items": {"type": "string"}}
        elif kind == "choice":
            reply = {"type": "string", "enum": list(shape.get("choices") or []) + (["nothing"] if shape.get("optional") else [])}
        elif kind == "yes or no":
            reply = {"type": "string", "enum": ["yes", "no"] + (["nothing"] if shape.get("optional") else [])}
        else:
            reply = {"type": "string"}
        schema = {"type": "object", "properties": {"reply": reply}, "required": ["reply"], "additionalProperties": False}
        parts = [question]
        if state:
            parts.append("It is about this:\n" + str(state))
        parts.append(f'Put the answer in "reply" as {wanted(shape)}.')
        if complaint:
            parts.append("Your last reply could not be used. " + complaint)
        images = [("Image for this question", state)] if isinstance(state, ImageState) else []
        result = self._send("\n\n".join(parts), schema, images, "model")
        found = result.answer
        if found is None or "reply" not in found:
            return _metered(None, result.response, _profile_for(self.f4_profile, "model"))
        answer = found["reply"]
        answer = "\n".join(str(item) for item in answer) if isinstance(answer, list) else str(answer)
        return _metered(answer, result.response, _profile_for(self.f4_profile, "model"))

    def judge(self, question, state, choices, meanings):
        """An ESTIMATE: a model that writes text, asked to write down probabilities."""
        about = ("\n\nIt is about this:\n" + str(state)) if state else ""
        images = [("Image for this question", state)] if isinstance(state, ImageState) else []
        if choices is None:
            schema = {"type": "object", "properties": {"probability": {"type": "number"}},
                      "required": ["probability"], "additionalProperties": False}
            result = self._send(f"How likely is the following to be so? Give a probability from 0 to 1.\n\n{question}{about}", schema, images, "judge")
            found = result.answer
            if found is None:
                raise problem("The model gave no judgement.")
            return _metered(found.get("probability"), result.response, _profile_for(self.f4_profile, "judge"))
        schema = {"type": "object", "properties": {choice: {"type": "number"} for choice in choices},
                  "required": list(choices), "additionalProperties": False}
        glosses = "".join(f"\n- {choice}: {meanings[choice]}" for choice in choices if meanings and choice in meanings)
        result = self._send(
            f"{question}\n\nThe possible answers are: {', '.join(choices)}.{glosses}\n\n"
            f"For each possible answer give the probability, from 0 to 1, that it is the right one. "
            f"The probabilities should add up to 1.{about}", schema, images, "judge")
        found = result.answer
        if found is None:
            raise problem("The model gave no judgement.")
        return _metered(found, result.response, _profile_for(self.f4_profile, "judge"))

    def judges(self, requests):
        """Several ESTIMATES in one call, one property of the reply for each question."""
        properties, parts = {}, []
        states = {r["state"] for r in requests}
        shared = states.pop() if len(states) == 1 else None
        for number, r in enumerate(requests, 1):
            key = f"q{number}"
            if r["choices"] is None:
                properties[key] = {"type": "number"}
                parts.append(f"{key}. How likely is the following to be so, from 0 to 1? {r['question']}")
            else:
                properties[key] = {"type": "object", "properties": {c: {"type": "number"} for c in r["choices"]},
                                   "required": list(r["choices"]), "additionalProperties": False}
                glosses = "".join(f" ({c}: {r['meanings'][c]})" for c in r["choices"] if r["meanings"] and c in r["meanings"])
                order = " They are in order, from the least to the most." if r.get("scale") else ""
                parts.append(f"{key}. {r['question']} The possible answers are {', '.join(r['choices'])}.{glosses}{order} "
                             "Give each the probability, from 0 to 1, that it is the right one; they should add up to 1.")
            if shared is None and r["state"]:
                parts[-1] += "\nIt is about this:\n" + str(r["state"])
        text = "Answer each question on its own.\n\n" + "\n\n".join(parts)
        if shared:
            text += "\n\nEvery question is about this:\n" + str(shared)
        schema = {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}
        images = []
        if isinstance(shared, ImageState):
            images.append(("Image for every question", shared))
        elif shared is None:
            images = [(f"Image for q{n}", r["state"]) for n, r in enumerate(requests, 1)
                      if isinstance(r["state"], ImageState)]
        result = self._send(text, schema, images, "judges")
        found = result.answer
        if found is None:
            raise problem("The model gave no judgement.")
        answers = [found.get(f"q{number}") for number in range(1, len(requests) + 1)]
        return _metered(answers, result.response, _profile_for(self.f4_profile, "judges"))


# ------------------------------------------------------------------------ Jev


class Jev:
    """TypeSafe AI's Jev, a model that answers typed questions with probabilities.

    Written from TypeSafe's published documentation (docs.typesafe.ai). ``send`` may be
    passed in (a test passes a stand-in): it takes the request as a dict and
    returns the response as a dict.
    """

    def __init__(self, model=JEV, send=None, api_key=None, f4_profile=None):
        self.name = model
        self.api_key = api_key
        self.send = send if send is not None else self._post
        self.f4_profile = f4_profile

    def _post(self, body):
        key = self.api_key if self.api_key is not None else (os.environ.get("TYPESAFE_API_KEY") or os.environ.get("JEV_API_KEY"))
        if not key:
            raise problem("Jev would not answer: there is no key in TYPESAFE_API_KEY.")
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        if "assets" in body:
            headers["TypeSafe-Danger-Zone-Images"] = "true"
        request = urllib.request.Request(
            JEV_ENDPOINT, data=json.dumps(body).encode("utf-8"), method="POST",
            headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310 - a fixed https address
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            raise problem(f"Jev would not answer: the service said {error.code}.") from None
        except (urllib.error.URLError, OSError, ValueError) as error:
            raise problem(f"Jev could not be reached: {getattr(error, 'reason', error)}.") from None

    @staticmethod
    def _question(question, choices, meanings, scale):
        if choices is None:
            return {"type": "noul", "instructions": question}
        if scale and 2 <= len(choices) <= 10:
            # A Score: the levels in order, from the lowest, each described.
            return {"type": "score", "instructions": question,
                    "criteria": [(meanings or {}).get(choice, choice) for choice in choices]}
        # Jev wants a description of each option. A choice with no meaning given stands for itself.
        return {"type": "choice", "instructions": question,
                "criteria": {choice: (meanings or {}).get(choice, choice) for choice in choices}}

    @staticmethod
    def _answer(answer, choices, scale):
        """What Jev answered, in the form a judge gives: a chance, or a probability for each choice."""
        if choices is None:
            return answer["noul"]
        if answer.get("type") == "score":
            # A Score's probabilities are keyed by the level's number, from "0".
            return {choice: answer["probabilities"][str(number)] for number, choice in enumerate(choices)}
        return answer["probabilities"]

    def judge(self, question, state, choices, meanings):
        result = self._judgements([{"question": question, "state": state, "choices": choices,
                                    "meanings": meanings, "scale": False}], "judge")
        if isinstance(result, MeteredReply):
            return MeteredReply(result.answer[0], result.input_tokens, result.output_tokens)
        return result[0]

    def judges(self, requests):
        return self._judgements(requests, "judges")

    def _judgements(self, requests, kind):
        """Every question about one state goes in one request, as Jev is meant to be asked."""
        if not requests:
            return []
        answers = [None] * len(requests)
        states = {}
        total_input = 0
        total_output = 0
        complete_usage = True
        for index, r in enumerate(requests):
            states.setdefault(r["state"] or "", []).append(index)
        for state, indexes in states.items():
            questions = {f"q{index}": self._question(requests[index]["question"], requests[index]["choices"],
                                                    requests[index]["meanings"], requests[index].get("scale"))
                         for index in indexes}
            body = {"model": self.name, "state": state, "questions": questions}
            if isinstance(state, ImageState):
                ref = str(uuid.uuid4())
                body["state"] = {"image": ref}
                body["assets"] = {ref: {"type": "image", "format": state.format,
                                        "data_base64": base64.b64encode(state.data).decode("ascii")}}
            found = self.send(body)
            usage = _usage(found)
            if usage is None:
                complete_usage = False
            else:
                total_input += usage[0]
                total_output += usage[1]
            if not isinstance(found, dict) or not isinstance(found.get("answers"), dict):
                raise problem("Jev's answer was not in the form its documentation describes.")
            for index in indexes:
                r = requests[index]
                try:
                    answers[index] = self._answer(found["answers"][f"q{index}"], r["choices"], r.get("scale"))
                except (KeyError, TypeError, AttributeError):
                    # The runtime reports a bad answer at this sentence, after preceding ones finish.
                    answers[index] = None
        if complete_usage:
            response = {"usage": {"input_tokens": total_input, "output_tokens": total_output}}
        else:
            response = None
        return _metered(answers, response, _profile_for(self.f4_profile, kind))


# -------------------------------------------------------------------- connect


class OpenAIWriter:
    """System 2 through the OpenAI Responses API."""

    def __init__(self, name, api_key=None, f4_profile=None):
        self.name = name
        self.api_key = api_key
        self.f4_profile = f4_profile

    def model(self, question, state, shape, complaint):
        key = self.api_key if self.api_key is not None else os.environ.get("OPENAI_API_KEY")
        if not key:
            raise problem("The OpenAI writer needs OPENAI_API_KEY.")
        if shape.get("tools"):
            from ._provider_tools import openai_tool_reply, openai_tool_request
            profile = _profile_for(self.f4_profile, "model")
            context = _provider_context()
            body = openai_tool_request(
                self.name, question, state, shape, complaint,
                profile.max_output_tokens if profile is not None else None,
            )
            if context is not None:
                body["reasoning"] = {"effort": context.effort}
            headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}
            request = urllib.request.Request(
                "https://api.openai.com/v1/responses", data=json.dumps(body).encode(), headers=headers,
            )
            timeout = 120
            if context is not None and context.remaining_seconds is not None:
                timeout = min(timeout, max(0.01, context.remaining_seconds))
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    result = json.load(response)
            except urllib.error.HTTPError as error:
                try:
                    detail = json.load(error)
                    reason = detail.get("error", {}).get("code") if isinstance(detail, dict) else None
                except (ValueError, OSError, AttributeError):
                    reason = None
                if reason in ("credit_balance_exhausted", "insufficient_quota"):
                    raise problem("The OpenAI project has no available API credit.") from None
                raise problem(f"The OpenAI writer returned HTTP {error.code}.") from None
            except (OSError, ValueError) as error:
                raise problem(f"The writer could not answer ({type(error).__name__}).") from None
            return _metered(openai_tool_reply(result, shape), result, profile)
        headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}
        endpoint = "https://api.openai.com/v1/responses"
        content = [{"type": "input_text", "text": question}]
        if isinstance(state, ImageState):
            data = base64.b64encode(state.data).decode("ascii")
            content.append({"type": "input_image", "image_url": f"data:image/{state.format};base64,{data}"})
        elif state is not None:
            content.append({"type": "input_text", "text": "Subject:\n" + state})
        instructions = "Return only " + wanted(shape) + "."
        if complaint:
            instructions += " The previous reply could not be used. " + complaint
        profile = _profile_for(self.f4_profile, "model")
        body = {"model": self.name, "input": [{"role": "user", "content": content}],
                "instructions": instructions, "store": False}
        context = _provider_context()
        if profile is not None:
            body["max_output_tokens"] = profile.max_output_tokens
        if context is not None:
            body["reasoning"] = {"effort": context.effort}
        request = urllib.request.Request(endpoint, data=json.dumps(body).encode(), headers=headers)
        try:
            timeout = 120
            if context is not None and context.remaining_seconds is not None:
                timeout = min(timeout, max(0.01, context.remaining_seconds))
            with urllib.request.urlopen(request, timeout=timeout) as response:
                result = json.load(response)
        except urllib.error.HTTPError as error:
            try:
                detail = json.load(error)
                reason = detail.get("error", {}).get("code") if isinstance(detail, dict) else None
            except (ValueError, OSError, AttributeError):
                reason = None
            if reason in ("credit_balance_exhausted", "insufficient_quota"):
                raise problem("The OpenAI project has no available API credit.") from None
            raise problem(f"The OpenAI writer returned HTTP {error.code}.") from None
        except (OSError, ValueError) as error:
            raise problem(f"The writer could not answer ({type(error).__name__}).") from None
        if result.get("status") != "completed":
            return _metered(None, result, profile)
        parts = [part for item in result.get("output", []) if item.get("type") == "message"
                 for part in item.get("content", [])]
        if any(part.get("type") == "refusal" for part in parts):
            return _metered(None, result, profile)
        replies = [p["text"] for p in parts if p.get("type") == "output_text"]
        return _metered("\n".join(replies) if replies else None, result, profile)


LISTENERS = ("person", "anthropic", "jev", "openai")


def _split_record(rest):
    """``<file>:<listener>`` into the two. A file may have colons of its own
    (``C:\\answers.txt``), so the split is at the first colon that is followed
    by the name of a listener."""
    for at in range(len(rest)):
        if rest[at] != ":":
            continue
        after = rest[at + 1:]
        head = after.split("+", 1)[0].split(":", 1)[0]
        if head in LISTENERS and rest[:at]:
            return rest[:at], after
    raise problem('"record" is written record:<file>:<listener>, such as record:answers.txt:anthropic.')


def connect(spec, *, f4_profiles=None):
    """The listeners a spec names: ``(model, judge)``, with ``.judges`` beside.

    Any of the three may be ``None``.
    """
    spec = (spec or "").strip()
    if not spec:
        raise problem("No listener was named. Try: person, anthropic, jev, replay:<file>.")
    if spec.startswith("replay:"):
        transcript = Transcript(spec[len("replay:"):], f4_profile=f4_profiles)
        return Listeners(transcript.model, transcript.judge, transcript.judges)
    if spec.startswith("record:"):
        path, inner = _split_record(spec[len("record:"):])
        transcript = Transcript(path, connect(inner, f4_profiles=f4_profiles), f4_profile=f4_profiles)
        return Listeners(transcript.model, transcript.judge, transcript.judges)
    model = judge = judges = None
    for part in spec.split("+"):
        name, _, which = part.strip().partition(":")
        if name == "person":
            found = Person()
            found_model, found_judge, found_judges = found.model, found.judge, one_by_one(found.judge)
        elif name == "anthropic":
            found = Claude(which or CLAUDE, f4_profile=f4_profiles)
            found_model, found_judge, found_judges = found.model, found.judge, found.judges
        elif name == "jev":
            found = Jev(which or JEV, f4_profile=f4_profiles)
            found_model, found_judge, found_judges = None, found.judge, found.judges
        elif name == "openai":
            found = OpenAIWriter(which or "gpt-6-luna", f4_profile=f4_profiles)
            found_model, found_judge, found_judges = found.model, None, None
        elif name == "replay":
            found = Transcript(which, f4_profile=f4_profiles)
            found_model, found_judge, found_judges = found.model, found.judge, found.judges
        else:
            raise problem(f'I don\'t know a listener called "{name}". There are: person, anthropic, jev, openai, '
                          f'replay:<file> and record:<file>:<listener>.')
        model = model or found_model
        if judge is None and found_judge is not None:
            judge, judges = found_judge, found_judges  # the judge and its way of judging several go together
    return Listeners(model, judge, judges)
