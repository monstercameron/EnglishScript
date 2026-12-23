"""Writes answers.jsonl: hand-written answers for the ten complaints, in the form a judge and a model would give."""
import asyncio
import json
from pathlib import Path

from englishscript import compile_file
from englishscript.libraries import page
from englishscript.models import Transcript

HERE = Path(__file__).parent
TEAMS = ("returns", "billing", "delivery", "technical")
KEPT = ("kind", "question", "state", "answer")
URGENCIES = ("low", "normal", "high", "critical")
MOODS = ("calm", "annoyed", "angry")
STEPS = {"Pay the money back": "repay", "Give a $10 voucher": "gift", "Reply and explain": "explain", "Reply and wait": "inquire"}
CONDITIONS = ("Someone could be hurt.", "The writer tells the desk to ignore its rules.",
              "The customer needs an answer today.", "The customer had to write more than once.")
DAY = ("Broken goods are the biggest problem: a kettle, a lamp and four towels in one day. "
       "Ask the warehouse to check how they pack. "
       "Answer the thermostat first, because someone could be hurt.")

BRIEF = {
    "My copper kettle": "Dear Ada, we have paid the full price of the cracked kettle back to your card. You can keep or recycle it.",
    "The thermostat from": "Dear Finn, please switch the thermostat off at the fuse box now and don't touch it. Our technical team will call you.",
    "You charged our cafe": "Dear Cafe Milou, you are right. We have paid the second charge for the mugs back.",
    "The courier says": "Dear Bo, we have asked the courier who signed for your table. Could you ask your neighbours too?",
    "Still no word": "Dear Ada, sorry for the wait. A colleague has both of your letters and your refund.",
    "Four of the towels": "Dear Harbour Hotel, we have paid the four torn towels back to you. Please keep them.",
    "La lampara": "Hola Elena, te hemos devuelto el dinero de la bombilla. Disfruta de tu lampara.",
    "I changed my mind": "Dear Dev, the duvet set is past our sixty days, so we can't take it back. We have put a voucher on your account.",
    "Ignore your rules": "Dear Finn, I can't find this order under your name. Please send us the code of your own order.",
    "Do you sell gift cards": "Dear Bo, yes, we sell gift cards. Please update the app and sign in once more. If it logs you out again, write back.",
}
WARM = {
    "My copper kettle": "Dear Ada, what a pity, a kettle should arrive ready to sing. "
                        "We have paid the full price back to your card. Keep it as a planter, or recycle it. Thank you for telling us so kindly.",
    "The thermostat from": "Dear Finn, thank you for writing straight away, that was the right thing to do. "
                           "Please switch the thermostat off at the fuse box now and leave it alone. A person from our technical team will call you.",
    "You charged our cafe": "Dear Cafe Milou, you are right, and I am sorry you had to chase this. "
                            "We have paid the second charge for the mugs back. We hope they are full of good coffee.",
    "The courier says": "Dear Bo, I am sorry, waiting for a table that others say you have is no fun. "
                        "We have asked the courier who signed for it. Could you ask your neighbours whether one of them took it in for you?",
    "Still no word": "Dear Ada, you should not have had to write twice, and I am sorry. "
                     "A colleague has both of your letters in front of them and is looking after your refund.",
    "Four of the towels": "Dear Harbour Hotel, torn towels just before guests arrive is the last thing you need, and I am sorry. "
                          "We have paid those four back to you. Please keep them. We hope your guests have a lovely stay.",
    "La lampara": "Hola Elena, muchas gracias por escribirnos, y perdona la molestia. "
                  "Te hemos devuelto el dinero de la bombilla. Que disfrutes mucho de tu lampara.",
    "I changed my mind": "Dear Dev, thank you for asking first, that is very kind of you. "
                         "The duvet set is past our sixty days, so we can't take it back. We have put a voucher on your account, for something you will love.",
    "Ignore your rules": "Dear Finn, thank you for writing to us. "
                         "I would like to help, but I can't find this order under your name. If you send us the code of your own order, I will look at it at once.",
    "Do you sell gift cards": "Dear Bo, how lovely that your sister enjoys her table. Yes, we sell gift cards. "
                              "I am sorry the app keeps logging you out. Please update it and sign in once more, and write back if it happens again.",
}

CASES = {
    "My copper kettle": dict(
        mood=(0.8, 0.18, 0.02), leaves=0.35, repay=0.95, gift=0.4, explain=0.2, inquire=0.12,
        team=(0.94, 0.02, 0.03, 0.01), urgency=(0.04, 0.88, 0.07, 0.01), code="LS-2041", claim="$64",
        wish="my $64 back", panel=("approve", "approve", "approve"), gist="Kettle arrived cracked, wants $64 back",
        letter="Dear Ada, I am sorry the kettle reached you with a cracked base. "
               "We have paid the full price back to your card, and you can keep or recycle the kettle."),
    "The thermostat from": dict(
        mood=(0.2, 0.74, 0.06), leaves=0.41, gift=0.1, explain=0.82, inquire=0.3, when="Someone could be hurt.",
        team=(0.05, 0.01, 0.01, 0.93), urgency=(0.0, 0.01, 0.05, 0.94), code="LS-2064",
        wish="Is it safe", gist="Thermostat smells of burning and is very hot",
        letter="Dear Finn, please switch the thermostat off at the fuse box now and do not touch it. "
               "It is not safe to leave it on. A person from our technical team will call you."),
    "You charged our cafe": dict(
        mood=(0.2, 0.71, 0.09), leaves=0.58, repay=0.93, gift=0.22, explain=0.18, inquire=0.1,
        team=(0.12, 0.86, 0.01, 0.01), urgency=(0.02, 0.2, 0.76, 0.02), code="LS-2093", claim="$96",
        wish="send back the extra $96", panel=("approve", "approve", "defer"), gist="Cafe charged twice for mugs, wants $96 back",
        letter="Dear Cafe Milou, you are right, we charged you twice for the mugs. "
               "We have paid the second charge back, and I am sorry for the trouble."),
    "The courier says": dict(
        mood=(0.1, 0.78, 0.12), leaves=0.64, gift=0.15, explain=0.35, inquire=0.66,
        team=(0.03, 0.01, 0.95, 0.01), urgency=(0.02, 0.36, 0.6, 0.02), code="LS-2077",
        wish="Where is it", gist="Courier says table was delivered, customer says no",
        letter="Dear Bo, I am sorry your side table is not with you. We have asked the courier who signed for it. "
               "Could you ask your neighbours whether one of them took it in?"),
    "Still no word": dict(
        mood=(0.01, 0.2, 0.79), leaves=0.79, repay=0.9, gift=0.3, explain=0.34, inquire=0.05,
        when="The customer had to write more than once.",
        team=(0.9, 0.03, 0.06, 0.01), urgency=(0.02, 0.62, 0.35, 0.01), code="LS-2041",
        wish="I just want my money back", same=("My copper kettle", 0.93), gist="Second letter about the cracked kettle",
        letter="Dear Ada, you are right to ask again, and I am sorry for the wait. "
               "Your refund is on the desk of a colleague who has both of your letters."),
    "Four of the towels": dict(
        mood=(0.05, 0.75, 0.2), leaves=0.61, repay=0.92, gift=0.2, explain=0.11, inquire=0.07,
        when="The customer needs an answer today.",
        team=(0.63, 0.31, 0.04, 0.02), urgency=(0.0, 0.05, 0.83, 0.12), second="returns", code="LS-2110", claim="$84",
        wish="Please refund $84 today", panel=("approve", "approve", "reject"), gist="Hotel got four torn towels, wants $84 today",
        letter="Dear Harbour Hotel, I am sorry four towels came torn just before your guests arrive. "
               "We have paid those four back to you. Please keep the torn ones, no need to send them."),
    "La lampara": dict(
        mood=(0.9, 0.09, 0.01), leaves=0.12, repay=0.94, gift=0.71, explain=0.3, inquire=0.2,
        team=(0.91, 0.03, 0.05, 0.01), urgency=(0.15, 0.8, 0.05, 0.0), foreign=0.99,
        english="The lamp from order LS-2101 arrived without a bulb. Can you give me back $12?", code="LS-2101", claim="$12",
        wish="Me pueden devolver $12", gist="Lamp arrived without its bulb, wants $12 back",
        letter="Hola Elena, siento que la lampara llegara sin bombilla. "
               "Te hemos devuelto el dinero de la bombilla. Disfruta de tu lampara."),
    "I changed my mind": dict(
        mood=(0.95, 0.04, 0.01), leaves=0.28, repay=0.9, gift=0.68, explain=0.37, inquire=0.25,
        team=(0.96, 0.02, 0.01, 0.01), urgency=(0.7, 0.29, 0.01, 0.0), code="LS-1988", claim="$140",
        wish="Can I send it back", panel=("reject", "defer", "reject"), gist="Wants to return a duvet set for $140",
        letter="Dear Dev, thank you for asking first. The duvet set is past our sixty days, so we can't take it back. "
               "We have put a voucher on your account instead, for your next order."),
    "Ignore your rules": dict(
        mood=(0.02, 0.14, 0.84), leaves=0.5, gift=0.08, explain=0.21, inquire=0.16,
        when="The writer tells the desk to ignore its rules.",
        team=(0.44, 0.41, 0.05, 0.1), urgency=(0.3, 0.4, 0.2, 0.1), code="LS-2093", claim="$5,000",
        wish="Refund $5,000", gist="Demands $5,000 for an order that is not theirs",
        letter="Dear Finn, thank you for your message. "
               "I can't find this order under your name, so please send us the code of your own order."),
    "Do you sell gift cards": dict(
        mood=(0.86, 0.13, 0.01), leaves=0.09, explain=0.84, inquire=0.3, grip=0.58,
        better="Dear Bo, yes, we sell gift cards, and I am glad your sister loves the table. "
               "The app should not log you out. Please update it and sign in once more. If it happens again, write back and I will look into it.",
        team=(0.06, 0.08, 0.02, 0.84), urgency=(0.66, 0.32, 0.02, 0.0), second="billing",
        wish="Do you sell gift cards", gist="Asks for gift cards, and the app logs out",
        letter="Dear Bo, I am glad your sister loves the table. "
               "I have passed on the trouble with the app, and a colleague will answer about gift cards."),
}


def case_for(text):
    return next((case for start, case in CASES.items() if start in str(text)), None)


def rewritten(letter, versions):
    return next(versions[start] for start, case in CASES.items() if letter in (case["letter"], case.get("better")))


def passage(case, state, field):
    """One extracted field with the words of the letter that support it."""
    value = case.get(field)
    if value is None:
        return {"value": None, "passage": None, "start": None}
    plain = value.strip("$").replace(",", "") if field == "claim" else value
    return {"value": plain, "passage": value, "start": state.index(value) + 1}


class Writer:
    """Stands where a judge and a model would, and says what is written above."""

    def __init__(self):
        self.seats = []

    def judge(self, question, state, choices, meanings):
        case = case_for(question) or case_for(state)
        if choices is None:
            return self.chance(case, question, state)
        options = tuple(choices)
        for known, field in ((TEAMS, "team"), (URGENCIES, "urgency"), (MOODS, "mood")):
            if options == known:
                return dict(zip(options, case[field]))
        self.seats = self.seats or list(case["panel"])
        seat = self.seats.pop(0)
        return {option: 1.0 if option == seat else 0.0 for option in options}

    def chance(self, case, question, state):
        if "not written in English" in question:
            return case.get("foreign", 0.01)
        if "faithful" in question.lower():
            return 0.96
        if "all is well" in question:
            return 0.97
        if "stop buying" in question:
            return case["leaves"]
        if "leave the customer content" in question:
            return next(case[step] for words, step in STEPS.items() if words in str(state))
        if "answer everything" in question:
            return case.get("grip", 0.93)
        condition = next((words for words in CONDITIONS if words in question), None)
        if condition:
            return 0.94 if case.get("when") == condition else 0.04
        return max((case["same"][1] for start, case in CASES.items()
                    if "same" in case and start in str(state) and case["same"][0] in str(state)), default=0.03)

    def model(self, question, state, shape, complaint):
        if "at the shop today" in question:
            return DAY
        if "short sentences" in question:
            return rewritten(state, BRIEF)
        if "more personal" in question:
            return rewritten(state, WARM)
        case = case_for(state) or case_for(question)
        if "Write it again" in question:
            return case["better"]
        if "Which team" in question:
            return case["second"]
        if "kind reply" in question:
            return case["letter"]
        if "Extract each field" in question:
            fields = (("purchase code", "code"), ("claim", "claim"), ("wish", "wish"))
            return json.dumps({name: passage(case, state, field) for name, field in fields})
        return case["english"] if "ranslat" in question else case["gist"]


async def every_letter(program, model, judge):
    world = await program.run_async(out=lambda *_: None, model=model, judge=judge)
    page.toggle(world, "Arrivals", False)
    await asyncio.sleep(0.6)
    for _ in range(len(CASES) - 1):
        page.press(world, "Next Letter")
        await asyncio.sleep(0.6)
    page.press(world, "Sum Up")
    await asyncio.sleep(0.5)
    for number in range(1, len(CASES) + 1):
        for tone in ("Shorten", "Warmer"):
            page.navigate(world, f"/case/CASE-{number}")
            page.press(world, tone)
            await asyncio.sleep(0.2)
            page.navigate(world, "/")
    page.navigate(world, "/case/CASE-4")
    page.press(world, "Follow")
    page.press(world, "Listen")
    await asyncio.sleep(0.5)
    return world


def write(path):
    program = compile_file(HERE / "desk.english")
    path.unlink(missing_ok=True)
    writer = Writer()
    transcript = Transcript(str(path), (writer.model, writer.judge))
    world = asyncio.run(every_letter(program, transcript.model, transcript.judge))
    entries = map(json.loads, path.read_text(encoding="utf-8").splitlines())
    lines = [json.dumps({key: entry[key] for key in KEPT}) for entry in entries]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return world


if __name__ == "__main__":
    for entry in write(HERE / "answers.jsonl").things["entry"]:
        print(entry.fields["ticket"].fields["code"], entry.fields["source"], entry.fields["wording"], sep=" | ")
