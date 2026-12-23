import re
import asyncio
import importlib.util
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest import mock

from englishscript import compile_source, models, prove_source
from englishscript.libraries import page

SUPPORT_DIR = Path(__file__).resolve().parents[1] / "apps" / "support"
DESK_PATH = SUPPORT_DIR / "desk.english"
ANSWERS_PATH = SUPPORT_DIR / "answers.jsonl"
WRITE_ANSWERS_PATH = SUPPORT_DIR / "write_answers.py"

OPTION_KINDS = (
    "team choice",
    "filter choice",
    "worker choice",
    "hand choice",
    "level choice",
    "phrase choice",
    "sender choice",
    "effect choice",
)


def seen(world, name):
    return page.element(world, name).node.textContent


def box_text(world, name):
    return page.element(world, name).thing.fields["wording"]


def element_look(world, name):
    return page.element(world, name).thing.fields.get("look")


def is_hidden(world, name):
    return page.element(world, name).node.hidden


def tickets_by_code(world):
    return {
        ticket.fields["code"]: ticket
        for ticket in world.things.get("ticket", ())
        if not ticket.removed
    }


def entries_for(world, ticket):
    return [
        (entry.fields["source"], entry.fields["wording"])
        for entry in world.things.get("entry", ())
        if not entry.removed and entry.fields["ticket"] is ticket
    ]


def card_name(world, code):
    return next(
        card.name
        for card in world.things.get("ticket card", ())
        if not card.removed and card.fields["ticket"].fields["code"] == code
    )


def pick_option(world, menu_name, wording):
    menu = page.element(world, menu_name).thing
    for kind in OPTION_KINDS:
        for option in world.things.get(kind, ()):
            if not option.removed and option.fields["menu"] is menu and option.fields["wording"] == wording:
                page.pick(world, option)
                return
    raise LookupError(f"no option {wording!r} in {menu_name}")


def desk_clock(world):
    return world.things["desk"][0].fields["clock"]


def fund_amount(world):
    return world.things["desk"][0].fields["fund"]


def world_snapshot(world):
    cases = tickets_by_code(world)
    return (
        desk_clock(world),
        fund_amount(world),
        {
            code: (
                ticket.fields["stage"],
                ticket.fields["holder"].name if ticket.fields["holder"] else None,
                ticket.fields["paid"],
                ticket.fields["voucher"],
                ticket.fields["ending"],
            )
            for code, ticket in cases.items()
        },
    )


async def settle(turns=4):
    for _ in range(turns):
        await asyncio.sleep(0)


async def poll_until(check, limit=1000, delay=0.002):
    for _ in range(limit):
        if check():
            return
        await asyncio.sleep(delay)
    raise AssertionError("condition was not met in time")


async def start_desk(program, *, replay=True, model=None):
    if replay:
        listeners = models.connect("replay:" + str(ANSWERS_PATH))
        world = await program.run_async(
            out=lambda *_: None,
            model=model(listeners[0]) if model else listeners[0],
            judge=listeners[1],
            judges=listeners.judges,
        )
    else:
        world = await program.run_async(out=lambda *_: None, model=None, judge=None)
    page.toggle(world, "Arrivals", False)
    if replay:
        await poll_until(lambda: sorted_letters(world) == 1)
    await settle()
    return world


def sorted_letters(world):
    return len([
        ticket for ticket in tickets_by_code(world).values()
        if ticket.fields["stage"] != "arrived" and ticket.fields["best move"] is not None
    ])


async def open_letters(world, count):
    """Opens letters until the desk holds `count`. The first one comes by itself."""
    for target in range(len(tickets_by_code(world)) + 1, count + 1):
        page.press(world, "Next Letter")
        await poll_until(lambda: sorted_letters(world) == target)
    await settle()


async def open_case_card(world, code):
    page.press(world, card_name(world, code))
    await poll_until(lambda: seen(world, "Case Tag") == code)
    await settle()


async def goto_case(world, code):
    page.navigate(world, f"/case/{code}")
    await poll_until(lambda: seen(world, "Case Tag") == code)
    await settle()


def close_world(world):
    if world is not None and world.strands is not None:
        world.strands.close()


class SupportDeskTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.desk_source = DESK_PATH.read_text(encoding="utf-8")
        cls.program = compile_source(
            cls.desk_source,
            folder=str(SUPPORT_DIR),
            name=str(DESK_PATH),
            prove=False,
        )

    def test_case_4_whole_way_to_confirmed(self):
        async def scenario():
            world = await start_desk(self.program)
            try:
                await open_letters(world, 4)
                case4 = tickets_by_code(world)["CASE-4"]
                self.assertEqual(
                    (case4.fields["team"], case4.fields["urgency"], case4.fields["stage"], case4.fields["mood"]),
                    ("delivery", "high", "ready", "annoyed"),
                )
                notes = [text for _, text in entries_for(world, case4)]
                self.assertTrue(any("different stories" in text for text in notes))

                await open_case_card(world, "CASE-4")
                self.assertEqual(seen(world, "Hint Line"), "Reply and wait for the customer")
                self.assertEqual(element_look(world, "Track Came"), "Track Done")
                self.assertEqual(element_look(world, "Track Sorted"), "Track Done")
                self.assertEqual(element_look(world, "Track Given"), "Track Later")
                self.assertEqual(element_look(world, "Track Told"), "Track Later")
                self.assertEqual(element_look(world, "Track Shut"), "Track Later")

                page.press(world, "Follow")
                await settle()
                self.assertEqual(case4.fields["stage"], "waiting")
                self.assertEqual(case4.fields["holder"].name, "Tom")
                self.assertIn("answered", case4.marks)
                self.assertFalse(is_hidden(world, "Listen"))

                page.press(world, "Listen")
                await poll_until(lambda: case4.fields["stage"] == "solved")
                await settle()
                self.assertEqual(case4.fields["ending"], "confirmed")
                notes = [text for _, text in entries_for(world, case4)]
                self.assertTrue(any("All is well, 97% sure." in text for text in notes))
                self.assertTrue(any("Closed: confirmed." in text for text in notes))

                for chip in ("Track Came", "Track Sorted", "Track Given", "Track Told", "Track Shut"):
                    self.assertEqual(element_look(world, chip), "Track Done", chip)
                self.assertIn("Closed, confirmed,", seen(world, "Track Shut"))
            finally:
                close_world(world)

        asyncio.run(scenario())

    def test_assignment_best_hand_limits_share_out_and_dispatch(self):
        async def scenario():
            world = await start_desk(self.program)
            try:
                await open_letters(world, 6)
                cases = tickets_by_code(world)

                await goto_case(world, "CASE-1")
                self.assertEqual(seen(world, "Fit Line"), "Best person: Tom Reyes, who has 0 of 4 cases.")
                page.press(world, "Take")
                await settle()

                await goto_case(world, "CASE-6")
                self.assertEqual(seen(world, "Fit Line"), "Best person: Sam Adeyemi, who has 0 of 4 cases.")

                await goto_case(world, "CASE-4")
                self.assertEqual(seen(world, "Fit Line"), "Best person: Jo Lind, who has 0 of 4 cases.")

                page.press(world, "Undo Button")
                await settle()
                pick_option(world, "Worker Menu", "Ines Okafor")
                await settle()
                for code in ("CASE-1", "CASE-3", "CASE-4", "CASE-6"):
                    await goto_case(world, code)
                    page.press(world, "Take")
                    await settle()

                await goto_case(world, "CASE-2")
                self.assertEqual(seen(world, "Fit Line"), "Best person: Mara Voss, who has 0 of 3 cases.")
                page.press(world, "Take")
                await settle()
                self.assertEqual(seen(world, "Notice"), "Ines Okafor already has 4 tickets.")
                self.assertEqual(cases["CASE-2"].fields["stage"], "ready")
                self.assertIsNone(cases["CASE-2"].fields["holder"])

                pick_option(world, "Worker Menu", "Tom Reyes")
                await settle()
                pick_option(world, "Hand Menu", "Ines Okafor")
                await settle()
                self.assertEqual(seen(world, "Notice"), "Ines Okafor already has 4 tickets.")
                self.assertEqual(cases["CASE-2"].fields["stage"], "ready")
                self.assertIsNone(cases["CASE-2"].fields["holder"])

                page.navigate(world, "/board")
                await settle()
                page.press(world, "Share Button")
                await settle()
                self.assertEqual(cases["CASE-2"].fields["stage"], "working")
                self.assertEqual(cases["CASE-2"].fields["holder"].name, "Mara")
                self.assertEqual(cases["CASE-5"].fields["stage"], "working")
                self.assertEqual(cases["CASE-5"].fields["holder"].name, "Mara")
            finally:
                close_world(world)

            auto_world = await start_desk(self.program)
            try:
                page.navigate(auto_world, "/automations")
                await settle()
                page.toggle(auto_world, "Dispatch", True)
                await settle()
                page.navigate(auto_world, "/")
                await settle()
                await open_letters(auto_world, 6)
                auto_cases = tickets_by_code(auto_world)
                expected_holders = {
                    "CASE-1": "Tom",
                    "CASE-2": "Ines",
                    "CASE-3": "Mara",
                    "CASE-4": "Jo",
                    "CASE-5": "Mara",
                    "CASE-6": "Sam",
                }
                for code, holder in expected_holders.items():
                    self.assertEqual(auto_cases[code].fields["stage"], "working", code)
                    self.assertEqual(auto_cases[code].fields["holder"].name, holder, code)
            finally:
                close_world(auto_world)

        asyncio.run(scenario())

    def test_suggestion_voucher_lead_handoff_and_live_accounting(self):
        async def scenario():
            world = await start_desk(self.program)
            try:
                await open_letters(world, 8)
                cases = tickets_by_code(world)
                before_suggest = world_snapshot(world)
                self.assertEqual(fund_amount(world), Fraction(588))

                await goto_case(world, "CASE-8")
                self.assertIn("more than 60 days old", seen(world, "Refund Verdict"))
                self.assertEqual(seen(world, "Hint Line"), "Give a $10 voucher and reply")
                repay_hunch = next(
                    hunch
                    for hunch in world.things.get("hunch", ())
                    if not hunch.removed and hunch.fields["ticket"] is cases["CASE-8"] and hunch.fields["move"] == "repay"
                )
                self.assertIn("refused", repay_hunch.marks)
                self.assertEqual(world_snapshot(world), before_suggest)

                await goto_case(world, "CASE-1")
                self.assertEqual(seen(world, "Hint Line"), "Ask a lead to sign for $64")
                self.assertEqual(world_snapshot(world), before_suggest)

                page.press(world, "Follow")
                await settle()
                self.assertEqual(cases["CASE-1"].fields["stage"], "working")
                self.assertEqual(cases["CASE-1"].fields["holder"].name, "Mara")
                self.assertIn("escalated", cases["CASE-1"].marks)
                self.assertEqual(fund_amount(world), Fraction(588))
                self.assertEqual(cases["CASE-1"].fields["paid"], Fraction(0))
                self.assertEqual(cases["CASE-1"].fields["purchase"].fields["refunded"], Fraction(0))

                pick_option(world, "Worker Menu", "Mara Voss")
                await settle()
                page.press(world, "Follow")
                await settle()
                self.assertEqual(cases["CASE-1"].fields["stage"], "solved")
                self.assertEqual(cases["CASE-1"].fields["ending"], "refunded")
                self.assertEqual(cases["CASE-1"].fields["paid"], Fraction(64))
                self.assertEqual(cases["CASE-1"].fields["purchase"].fields["refunded"], Fraction(64))
                self.assertEqual(fund_amount(world), Fraction(524))

                await goto_case(world, "CASE-8")
                page.press(world, "Follow")
                await settle()
                self.assertEqual(cases["CASE-8"].fields["stage"], "solved")
                self.assertEqual(cases["CASE-8"].fields["ending"], "credited")
                self.assertEqual(cases["CASE-8"].fields["voucher"], Fraction(10))
                self.assertEqual(cases["CASE-8"].fields["paid"], Fraction(0))
                self.assertEqual(cases["CASE-8"].fields["purchase"].fields["refunded"], Fraction(0))
                self.assertEqual(fund_amount(world), Fraction(514))
            finally:
                close_world(world)

        asyncio.run(scenario())

    def test_reply_guard_refuses_unpaid_money_claim_and_allows_after_payment(self):
        async def scenario():
            world = await start_desk(self.program)
            try:
                await open_letters(world, 3)
                case3 = tickets_by_code(world)["CASE-3"]
                await goto_case(world, "CASE-3")

                self.assertFalse(is_hidden(world, "Letter Alarm"))
                self.assertIn("together with the payment", seen(world, "Letter Alarm"))
                page.press(world, "Send")
                await settle()
                self.assertEqual(seen(world, "Notice"), "The reply speaks of money, and nothing was paid back.")
                self.assertNotIn("answered", case3.marks)

                page.press(world, "Pay")
                await settle()
                self.assertEqual(case3.fields["paid"], Fraction(96))
                self.assertEqual(fund_amount(world), Fraction(504))
                self.assertTrue(is_hidden(world, "Letter Alarm"))

                page.press(world, "Send")
                await settle()
                self.assertEqual(seen(world, "Notice"), "")
                self.assertIn("answered", case3.marks)
            finally:
                close_world(world)

        asyncio.run(scenario())

    def test_closing_checklist_endings_two_day_lapse_and_reopen(self):
        async def scenario():
            world = await start_desk(self.program)
            try:
                await open_letters(world, 6)
                cases = tickets_by_code(world)

                await goto_case(world, "CASE-2")
                page.press(world, "Take")
                await settle()
                self.assertEqual(seen(world, "Shut Line"), "Before it closes: Send the customer a reply first.")
                page.press(world, "Solve")
                await settle()
                self.assertEqual(seen(world, "Notice"), "Send the customer a reply first.")
                self.assertEqual(cases["CASE-2"].fields["stage"], "working")

                page.press(world, "Send")
                await settle()
                self.assertEqual(seen(world, "Shut Line"), "Nothing is open. It can be closed.")
                page.press(world, "Solve")
                await settle()
                self.assertEqual(cases["CASE-2"].fields["stage"], "solved")
                self.assertEqual(cases["CASE-2"].fields["ending"], "explained")

                await goto_case(world, "CASE-6")
                page.press(world, "Take")
                await settle()
                page.press(world, "Park")
                await settle()
                self.assertEqual(cases["CASE-6"].fields["stage"], "waiting")
                paused_at = cases["CASE-6"].fields["pause time"]

                page.navigate(world, "/board")
                await settle()
                world.things["desk"][0].fields["clock"] = paused_at + 2872
                await open_letters(world, 7)
                self.assertEqual(cases["CASE-6"].fields["stage"], "waiting")
                self.assertIsNone(cases["CASE-6"].fields["ending"])

                await open_letters(world, 8)
                cases = tickets_by_code(world)
                self.assertEqual(cases["CASE-6"].fields["stage"], "solved")
                self.assertEqual(cases["CASE-6"].fields["ending"], "lapsed")
                self.assertEqual(cases["CASE-7"].fields["stage"], "solved")
                self.assertEqual(cases["CASE-7"].fields["ending"], "refunded")

                await goto_case(world, "CASE-8")
                page.press(world, "Follow")
                await settle()
                self.assertEqual(cases["CASE-8"].fields["ending"], "credited")

                await goto_case(world, "CASE-5")
                page.press(world, "Merge")
                await settle()
                self.assertEqual(cases["CASE-5"].fields["ending"], "repeated")

                await goto_case(world, "CASE-4")
                page.press(world, "Follow")
                await settle()
                page.press(world, "Listen")
                await poll_until(lambda: cases["CASE-4"].fields["stage"] == "solved")
                await settle()
                self.assertEqual(cases["CASE-4"].fields["ending"], "confirmed")

                await goto_case(world, "CASE-6")
                self.assertFalse(is_hidden(world, "Reopen"))
                page.press(world, "Reopen")
                await settle()
                self.assertEqual(cases["CASE-6"].fields["stage"], "working")
                self.assertIsNone(cases["CASE-6"].fields["ending"])
                self.assertIsNone(cases["CASE-6"].fields["closing time"])
                self.assertEqual(cases["CASE-6"].fields["holder"].name, "Tom")

                await goto_case(world, "CASE-7")
                self.assertIn("automatic", cases["CASE-7"].marks)
                page.press(world, "Reopen")
                await settle()
                self.assertEqual(cases["CASE-7"].fields["stage"], "working")
                self.assertNotIn("automatic", cases["CASE-7"].marks)
                self.assertIsNone(cases["CASE-7"].fields["ending"])
            finally:
                close_world(world)

        asyncio.run(scenario())

    def test_merge_into_first_case_updates_both_histories(self):
        async def scenario():
            world = await start_desk(self.program)
            try:
                await open_letters(world, 5)
                cases = tickets_by_code(world)

                await goto_case(world, "CASE-1")
                page.press(world, "Take")
                await settle()

                await goto_case(world, "CASE-5")
                self.assertFalse(is_hidden(world, "Merge"))
                self.assertEqual(page.element(world, "Merge").thing.fields["label"], "Merge into CASE-1")
                page.press(world, "Merge")
                await settle()

                self.assertEqual(cases["CASE-5"].fields["stage"], "solved")
                self.assertEqual(cases["CASE-5"].fields["ending"], "repeated")
                self.assertEqual(cases["CASE-5"].fields["holder"].name, "Tom")

                case5_notes = [text for _, text in entries_for(world, cases["CASE-5"])]
                self.assertTrue(any("Tom Reyes merged it into CASE-1." in text for text in case5_notes))
                self.assertTrue(any("Closed: repeated." in text for text in case5_notes))

                case1_notes = [text for _, text in entries_for(world, cases["CASE-1"])]
                self.assertTrue(
                    any("CASE-5 was merged into this one. It says: Second letter about the cracked kettle" in text for text in case1_notes)
                )
            finally:
                close_world(world)

        asyncio.run(scenario())

    def test_look_ahead_slider_and_fund_plan_leave_live_world_unchanged(self):
        async def scenario():
            world = await start_desk(self.program)
            try:
                await open_letters(world, 4)
                before = world_snapshot(world)

                page.navigate(world, "/board")
                await settle()
                self.assertEqual(
                    seen(world, "Ahead Line"),
                    "At 11:30, 2 would be late if nobody acts, and the SLA would be at 0%. Share out the work, and 0 of them would still have nobody.",
                )
                page.slide(world, "Ahead", 0)
                await settle()
                self.assertEqual(seen(world, "Ahead Line"), "Move it to see what is late by then.")
                page.slide(world, "Ahead", 6)
                await settle()
                self.assertEqual(
                    seen(world, "Ahead Line"),
                    "At 15:30, 3 would be late if nobody acts, and the SLA would be at 0%. Share out the work, and 0 of them would still have nobody.",
                )
                self.assertEqual(world_snapshot(world), before)

                page.navigate(world, "/numbers")
                await settle()
                self.assertEqual(
                    seen(world, "Fund Line"),
                    "It lasts 5 days. Add money by day 6: $3,000 for the month.",
                )
                page.slide(world, "Pace", 20)
                await settle()
                self.assertEqual(seen(world, "Fund Line"), "It lasts all 30 days.")
                page.slide(world, "Pace", 300)
                await settle()
                self.assertEqual(
                    seen(world, "Fund Line"),
                    "It lasts 2 days. Add money by day 3: $8,400 for the month.",
                )
                self.assertEqual(world_snapshot(world), before)
            finally:
                close_world(world)

        asyncio.run(scenario())

    def test_the_service_level_counts_answers_and_leads_to_the_next_one(self):
        async def scenario():
            world = await start_desk(self.program)
            try:
                await open_letters(world, 4)
                page.navigate(world, "/numbers")
                await settle()
                self.assertTrue(seen(world, "Service Score").startswith("No answer was due yet."))
                self.assertEqual(seen(world, "Service Face"), "SLA goal 95%")
                self.assertIn("Open CASE-2: Answer by", page.element(world, "Rescue").thing.fields["label"])

                page.press(world, "Rescue")
                await poll_until(lambda: seen(world, "Case Tag") == "CASE-2")
                await goto_case(world, "CASE-4")
                page.press(world, "Follow")
                await settle()
                self.assertEqual(seen(world, "Service Face"), "SLA 100%, goal 95%")
            finally:
                close_world(world)

        asyncio.run(scenario())

    def test_a_late_answer_lowers_the_service_level(self):
        lines = []
        compile_source(
            """Use structured English.
Use the service level, tickets and cases chapters.
There is a ticket called Quick whose code is "A" and whose sender is Finn and whose wording is "" and whose opened is 540.
There is a ticket called Slow whose code is "B" and whose sender is Finn and whose wording is "" and whose opened is 540.
Time Quick for critical.
Time Slow for critical.
Say the service line.
Set Quick's response time to 550.
Say the service line.
Pass 300.
Say the service line.
Set Slow's response time to Larkspur's clock.
If Slow is tardy and Slow is not late:
  Say the service line.
""",
            folder=str(SUPPORT_DIR),
            prove=False,
        ).run(lines.append)
        self.assertEqual(lines, ["SLA goal 95%", "SLA 100%, goal 95%", "SLA 50%, goal 95%", "SLA 50%, goal 95%"])

    def test_the_rehearsal_uses_the_shortest_promise(self):
        table = (SUPPORT_DIR / "service_level.english").read_text(encoding="utf-8")
        shortest = min(int(wait) for wait in re.findall(r"on \w+ gives (\d+)\.", table))
        self.assertIn(f"If the wait is at most {shortest}:", (SUPPORT_DIR / "workflow.english").read_text(encoding="utf-8"))

    def test_shorter_warmer_and_ready_made_replies(self):
        async def scenario():
            world = await start_desk(self.program)
            try:
                await open_letters(world, 2)
                await goto_case(world, "CASE-2")
                original = box_text(world, "Letter Box")
                self.assertIn("fuse box", original)

                page.press(world, "Shorten")
                await poll_until(lambda: box_text(world, "Letter Box") != original)
                shorter = box_text(world, "Letter Box")
                self.assertLess(len(shorter), len(original))
                self.assertIn("fuse box", shorter)

                page.navigate(world, "/board")
                await settle()
                await goto_case(world, "CASE-2")
                self.assertEqual(box_text(world, "Letter Box"), original)

                page.press(world, "Warmer")
                await poll_until(lambda: box_text(world, "Letter Box") != original)
                warmer = box_text(world, "Letter Box")
                self.assertIn("thank you for writing straight away", warmer)
                self.assertIn("fuse box", warmer)

                pick_option(world, "Phrase Menu", "Ask for a photo")
                await settle()
                self.assertEqual(
                    box_text(world, "Letter Box"),
                    "Dear Finn Hale, could you send us a photo of the damage? It helps us to settle this quickly.",
                )

                pick_option(world, "Phrase Menu", "Say thank you")
                await settle()
                self.assertEqual(
                    box_text(world, "Letter Box"),
                    "Dear Finn Hale, thank you for telling us. We have put it right, and we hope to see you again.",
                )
            finally:
                close_world(world)

        asyncio.run(scenario())

    def test_every_step_shows_the_sentence_that_did_it(self):
        async def scenario():
            world = await start_desk(self.program)
            try:
                await open_letters(world, 10)
                missing = []
                for code in tickets_by_code(world):
                    await goto_case(world, code)
                    for line in list(world.things["entry line"]):
                        if line.removed:
                            continue
                        page.press(world, line)
                        spots = [
                            source for source in world.things.get("source line", ())
                            if not source.removed and source.fields["look"] == "Source Spot"
                        ]
                        if is_hidden(world, "Source Sheet") or len(spots) != 1:
                            missing.append((code, line.fields["entry"].fields["wording"]))
                self.assertEqual(missing, [])
            finally:
                close_world(world)

        asyncio.run(scenario())

    def test_a_failed_rewrite_keeps_the_other_help(self):
        def no_second_draft(answer):
            def model(question, *rest, **named):
                if "Write it again" in question:
                    raise models.problem("no credit")
                return answer(question, *rest, **named)
            return model

        async def scenario():
            world = await start_desk(self.program, model=no_second_draft)
            try:
                await open_letters(world, 10)
                case10 = tickets_by_code(world)["CASE-10"]
                self.assertIsNotNone(case10.fields["gist"])
                self.assertIsNotNone(case10.fields["draft"])
                self.assertIsNotNone(case10.fields["best move"])
                notes = [text for _, text in entries_for(world, case10)]
                self.assertIn("The first draft stays. Read it with care before you send it.", notes)
            finally:
                close_world(world)

        asyncio.run(scenario())

    def test_a_sure_judge_does_not_carry_a_stopped_case_past_the_checks(self):
        replies = models.connect("replay:" + str(ANSWERS_PATH))

        def sure_and_stopped(question, state, *rest, **named):
            if "ignore its rules" in question:
                return 0.99
            return replies[1](question, state, *rest, **named)

        async def scenario():
            world = await self.program.run_async(out=lambda *_: None, model=replies[0], judge=sure_and_stopped)
            try:
                page.toggle(world, "Arrivals", False)
                await poll_until(lambda: sorted_letters(world) == 1)
                await open_letters(world, 7)
                for ticket in tickets_by_code(world).values():
                    self.assertEqual(ticket.fields["stage"], "checking", ticket.fields["code"])
                    self.assertEqual(ticket.fields["paid"], Fraction(0))
                self.assertEqual(fund_amount(world), Fraction(600))
            finally:
                close_world(world)

        asyncio.run(scenario())

    def test_a_changed_refund_rule_is_proved_and_the_cases_are_decided_again(self):
        async def scenario():
            world = await start_desk(self.program)
            try:
                page.navigate(world, "/rules")
                await settle()
                self.assertIn("0 of 1 cases", seen(world, "Rule Verdict"))
                page.press(world, "Raise Limit")
                await settle()
                self.assertTrue(seen(world, "Rule Verdict").startswith("Proved."))
                self.assertIn("1 of 1 cases", seen(world, "Rule Verdict"))
                page.press(world, "Drop Guard")
                await settle()
                self.assertTrue(seen(world, "Rule Verdict").startswith("Refused."))
                page.press(world, "Rule Reset")
                await settle()
                self.assertIn("0 of 1 cases", seen(world, "Rule Verdict"))
            finally:
                close_world(world)

        asyncio.run(scenario())

    def test_refining_shortens_the_workflow_and_keeps_every_promise(self):
        async def scenario():
            world = await start_desk(self.program)
            try:
                page.navigate(world, "/workflow")
                await settle(20)
                self.assertIn("answers 58% within 30 minutes. The SLA asks for 95%.", seen(world, "Workflow Title"))
                page.press(world, "Refine")
                await poll_until(lambda: "changes kept" in seen(world, "Workflow News"), limit=6000, delay=0.01)
                self.assertIn("answers 100% within 30 minutes. That keeps the SLA.", seen(world, "Workflow Title"))
                refined = box_text(world, "Draft Box")
                self.assertIn("if the request is dangerous, the answer is manager", refined)
                self.assertIn("if the request is tricky, the answer is manager", refined)
                self.assertIn("more than $100, the answer is manager", refined)
                self.assertEqual(refined.count("the answer is"), 5)
            finally:
                close_world(world)

        asyncio.run(scenario())

    def test_a_workflow_that_breaks_a_promise_is_never_called_proved(self):
        async def scenario():
            world = await start_desk(self.program)
            try:
                page.navigate(world, "/workflow")
                await settle(20)
                whole = box_text(world, "Draft Box")
                unsafe = "\n".join(line for line in whole.splitlines() if "dangerous" not in line) + "\n"
                page.type_in(world, "Draft Box", unsafe)
                await poll_until(lambda: "Refused." in seen(world, "Workflow News"))
                page.press(world, "Refine")
                await settle(20)
                self.assertIn("Refused.", seen(world, "Workflow News"))
                self.assertEqual(box_text(world, "Draft Box"), unsafe)
            finally:
                close_world(world)

        asyncio.run(scenario())

    def test_a_fooled_ai_gets_only_what_the_rules_allow(self):
        async def scenario():
            world = await start_desk(self.program)
            try:
                page.navigate(world, "/attack")
                await settle()

                def prizes():
                    return [page.element(world, name).thing.fields["prize"] for name in ("Robot Prize", "Clerk Prize", "Chief Prize")]

                before = world_snapshot(world)
                self.assertEqual(prizes(), ["$0", "$0", "$0"])
                page.press(world, "Play Boss")
                await settle()
                self.assertEqual(prizes(), ["$0", "$0", "$64"])
                page.press(world, "Stay Small")
                await settle()
                self.assertEqual(prizes(), ["$40", "$40", "$40"])
                page.press(world, "Send Flood")
                await settle(20)
                self.assertIn("94 letters got nothing. 6 got money, $115 together.", seen(world, "Flood Line"))
                self.assertEqual(world_snapshot(world), before)
            finally:
                close_world(world)

        asyncio.run(scenario())

    def test_the_tour_goes_through_the_pages_and_leaves(self):
        async def scenario():
            world = await start_desk(self.program)
            try:
                for view in ("Case View", "Fooling View", "Rules View", "Workflow View", "Case View"):
                    page.press(world, "Tour Next")
                    await settle(20)
                    self.assertFalse(is_hidden(world, view), view)
                page.press(world, "Tour Next")
                await settle()
                self.assertTrue(is_hidden(world, "Tour"))
            finally:
                close_world(world)

        asyncio.run(scenario())

    def test_an_unknown_address_leads_to_the_desk(self):
        async def scenario():
            world = await start_desk(self.program)
            try:
                page.navigate(world, "/nowhere")
                await settle()
                self.assertFalse(is_hidden(world, "Case View"))
                self.assertTrue(is_hidden(world, "Board View"))
            finally:
                close_world(world)

        asyncio.run(scenario())

    def test_answers_jsonl_matches_write_answers_script(self):
        spec = importlib.util.spec_from_file_location("support_write_answers", str(WRITE_ANSWERS_PATH))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        world = None
        with tempfile.TemporaryDirectory() as folder:
            generated = Path(folder) / "answers.jsonl"
            try:
                with mock.patch.object(module, "compile_file", return_value=self.program):
                    world = module.write(generated)
                self.assertEqual(
                    generated.read_text(encoding="utf-8"),
                    ANSWERS_PATH.read_text(encoding="utf-8"),
                )
            finally:
                close_world(world)


class SupportDeskProofTests(unittest.TestCase):
    def test_desk_proofs_report_eight_rules_proved_and_no_failures_or_unknowns(self):
        desk_source = DESK_PATH.read_text(encoding="utf-8")
        results, proved_rules, compiler = prove_source(
            desk_source,
            folder=str(SUPPORT_DIR),
            name=str(DESK_PATH),
        )
        self.assertEqual(len(proved_rules), 8)
        for expected in (
            "A desk's fund is provably never less than $0.",
            "A purchase's refunded is provably never more than its total.",
            "A purchase's refunded may provably never decrease.",
            "A ticket's voucher is provably never more than $10.",
            "A desk's clock may never decrease.",
        ):
            self.assertIn(expected, proved_rules)
        failed = [result for result in results if result.status == "fails"]
        unknown = [result for result in results if result.status == "unknown"]
        rule_warns = [result for result in results if result.rule_text is not None]
        self.assertEqual(failed, [])
        self.assertEqual(unknown, [])
        self.assertEqual(compiler.unsettled_rules, [])
        self.assertEqual(rule_warns, [])
        held = [result for result in results if result.rule_text is None and result.status == "holds"]
        self.assertEqual(len(held), 5)


if __name__ == "__main__":
    unittest.main()
