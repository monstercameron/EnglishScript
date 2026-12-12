import json
import os
import sys
import unicodedata
from fractions import Fraction

sys.path.insert(0, "/site")

import js
from englishscript import EnglishError, compile_file
from englishscript.libraries import page

world = None
reader = None
quiet = False
outbox = []
reader_outbox = []
REQUESTS = ("opening", "asking", "replying", "paging", "closing")

CONTRACT = {
    "journey": {"mode": str, "place": str, "starter": str,
                "trainer": str, "message": str},
    "bridge view": {"page mode": str, "objective": str, "badge": "number", "tm34": "number"},
    "controls": {"action": str, "rendering": "number"},
    "stock": {"save request": "number"},
    "speaker": {name: str for name in ("actor", "question", "response", "identity", "profile", "voice")},
    "talk": {"command": "envelope", "phase": str, "actor": str, "session": "number",
             "last question": "number", **{name: str for name in ("question", "wording", "transcript", "page", "remainder")}},
    "incoming": {"request": "request", "session": "number", "question id": "number",
                 **{name: str for name in ("question", "transcript", "wording")}},
    "visit": {"stage": str, "version": str},
    "score": {**{name: str for name in ("music", "melody", "harmony", "bass", "percussion",
                                        "intro melody", "intro harmony", "intro bass", "intro percussion", "effect", "cry")},
              **{name: "number" for name in ("tempo", "effect priority")}},
}


class ContractError(ValueError):
    pass


def described(expected):
    return "text" if expected is str else f"a {expected}" if expected == "request" else expected


def fits(value, expected):
    if expected is str:
        return isinstance(value, str)
    if expected == "request":
        return value is None or value in REQUESTS
    if expected == "envelope":
        return value is None or getattr(value, "kind", None) == "envelope"
    return isinstance(value, (int, float, Fraction)) and not isinstance(value, bool)


def validate_contract(current):
    for name, fields in CONTRACT.items():
        entity = current.named.get(name)
        if entity is None:
            raise ContractError(f"Red bridge requires an object named '{name}'.")
        for field, expected in fields.items():
            if field not in entity.fields:
                raise ContractError(f"Red bridge requires '{name}.{field}' ({described(expected)}).")
            value = entity.fields[field]
            if not fits(value, expected):
                raise ContractError(f"Red bridge requires '{name}.{field}' to be {described(expected)}; got {type(value).__name__}.")


def plain(value):
    return float(value) if isinstance(value, Fraction) else value


def plain_fields(entity):
    return {str(key): plain(value) for key, value in entity.fields.items()
            if value is None or isinstance(value, (str, int, float, bool, Fraction))}


def state():
    values = plain_fields(world.named["journey"])
    values["stage"] = values.get("stage") or ""
    projection = world.named["bridge view"].fields
    values["mode"] = projection["page mode"]
    values["objective"] = projection["objective"]
    values["badge"] = plain(projection["badge"])
    values["tm34"] = plain(projection["tm34"])
    values["music"] = world.named["score"].fields["music"]
    values["save request"] = plain(world.named["stock"].fields["save request"])
    speaker = world.named["speaker"].fields
    values["speaker"] = str(speaker["actor"])
    values["response"] = str(speaker["response"])
    talk = world.named["talk"].fields
    values.update({"talkPhase": "reply" if talk["phase"] == "answering" else talk["phase"], "talkSession": plain(talk["session"]),
                   "talkRequest": plain(talk["last question"]), "talkPerson": talk["actor"],
                   "talkHasMore": bool(talk["remainder"]),
                   "talkPage": visible_page(talk["page"]),
                   "talkRawReply": talk["transcript"]})
    js.redState(json.dumps(values))


def remember(current):
    global world
    world = current
    page.use_remote_page(world, outbox.append)


def deliver():
    if outbox:
        js.redPage("[" + ",".join(text[1:-1] for text in outbox) + "]")
        outbox.clear()


def show():
    page.sync(world)
    deliver()


def deliver_reader():
    if reader_outbox:
        js.redReader("[" + ",".join(text[1:-1] for text in reader_outbox) + "]")
        reader_outbox.clear()


async def open_reader(folder="/work", memory="{}"):
    def attach(current):
        global reader
        reader = current
        page.use_remote_page(reader, reader_outbox.append, json.loads(memory))

    os.chdir(folder)
    program = compile_file(os.path.join(folder, "reader.english"))
    await program.run_async(out=print, on_world=attach)
    page.sync(reader)
    deliver_reader()


def answer_reader(event):
    if reader is None or reader.ended:
        return
    page.remote_event(reader, event)
    deliver_reader()


async def model(question, context, shape, complaint):
    return ""


def enter(stage, version="same", saving=False):
    visit = world.named["visit"]

    def update():
        visit.fields["stage"] = stage
        visit.fields["version"] = version
        if saving:
            visit.marks.add("saving")
        else:
            visit.marks.discard("saving")
    world.event(update)


async def start(stage="connecting", version="same"):
    try:
        program = compile_file("/work/panel.english")
        await program.run_async(out=print, model=model, on_world=remember)
        validate_contract(world)
        enter(stage, version)
        publish()
        js.redReady()
    except EnglishError as error:
        js.redError(error.render())
    except ContractError as error:
        js.redError(str(error))


def act(action):
    if world is None or world.ended:
        return
    controls = world.named["controls"].fields
    world.event(lambda: controls.__setitem__("action", action))
    if not quiet:
        publish()


def replay(actions):
    global quiet
    history = json.loads(actions)
    controls = world.named["controls"].fields
    quiet = True
    controls["rendering"] = 0
    try:
        for action in history[:-1]:
            act(action)
    finally:
        controls["rendering"] = 1
        quiet = False
    if history:
        act(history[-1])
    else:
        publish()


def visible_page(text):
    lines = []
    for _ in range(2):
        if len(text) <= 19:
            line = text
        elif text[19] == " ":
            line = text[:19]
        else:
            split = text[:19].rfind(" ")
            line = text[:split] if split >= 0 else text[:19]
        lines.append(line)
        text = text[len(line):].lstrip(" ")
    return " ".join(line for line in lines if line)


def command(name, **fields):
    if world is None or world.ended:
        return False
    talk = world.named["talk"].fields
    prior_question = talk["last question"]
    incoming = world.named["incoming"].fields
    session = fields.pop("session", talk["session"])
    question_id = fields.pop("question_id", talk["last question"])
    def update():
        incoming.update({"request": name, "session": session, "question id": question_id,
                         "question": fields.get("question", ""),
                         "transcript": fields.get("transcript", ""),
                         "wording": fields.get("wording", "")})
        talk["command"] = world.named["incoming"]
    world.event(update)
    publish()
    return prior_question != talk["last question"]


TRACKS = ("melody", "harmony", "bass", "percussion", "intro melody", "intro harmony", "intro bass", "intro percussion")
SOUNDS = {
    "starting": lambda score: {"sound": "music", "music": score["music"], "tempo": plain(score["tempo"]),
                               **{part: score[part] for part in TRACKS}},
    "ringing": lambda score: {"sound": "effect", "notes": score["effect"], "priority": plain(score["effect priority"])},
    "crying": lambda score: {"sound": "cry", "notes": score["cry"]},
}


def sound():
    score = world.named["score"]
    heard = [describe(score.fields) for cue, describe in SOUNDS.items() if cue in score.marks]
    score.marks.difference_update(SOUNDS)
    if heard:
        js.redSound(json.dumps(heard))


def publish():
    show()
    state()
    sound()


def play(saving, watching):
    if world is None or world.ended:
        return
    enter("watching" if watching else "playing", world.named["visit"].fields["version"], saving)
    show()


def answer(event):
    if world is None or world.ended:
        return ""
    before = world.named["visit"].fields["stage"]
    page.remote_event(world, event)
    deliver()
    after = world.named["visit"].fields["stage"]
    return after if before == "choosing" and after != before else ""


def talk_open():
    command("opening")


def talk_ask(session, request, question):
    if not command("asking", session=session, question_id=request, question=question):
        return ""
    speaker = world.named["speaker"].fields
    result = {name: speaker[name] for name in ("identity", "profile", "voice", "question", "response")}
    result["person"] = speaker["actor"]
    return json.dumps(result)


def display_text(text):
    replacements = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": "'", "\u201d": "'",
                                  "\u2013": "-", "\u2014": "-", "\u2026": "...", "\u00a0": " "})
    text = unicodedata.normalize("NFKD", text.translate(replacements))
    allowed = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789 .,;:!?-' /()\u2642\u2640"
    return " ".join("".join(c if c in allowed else "" if unicodedata.combining(c) else " " if c.isspace() else "?" for c in text).split())


def talk_reply(session, request, response):
    command("replying", session=session, question_id=request,
            wording=display_text(response), transcript=response)


def talk_page(session):
    command("paging", session=session)


def talk_close(session):
    command("closing", session=session)
