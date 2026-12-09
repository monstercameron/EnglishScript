import asyncio
import base64
import json
import unittest
from pathlib import Path

from englishscript import compile_file, lint
from englishscript.libraries import page


ENTRY = Path(__file__).resolve().parents[1] / "docs" / "boulder" / "main.english"


class BoulderReplay(unittest.IsolatedAsyncioTestCase):
    async def replay(self):
        requests = []
        world_ready = []
        sent = []
        waiting = asyncio.Event()
        reply = asyncio.get_running_loop().create_future()

        async def model(question, state, shape, complaint):
            page.sync(world_ready[0])
            requests.append((question, state, shape["type"], complaint))
            waiting.set()
            return await reply

        def on_world(world):
            page.use_remote_page(world, sent.append)
            world_ready.append(world)

        task = asyncio.create_task(compile_file(ENTRY).run_async(
            out=lambda text="": None, model=model, on_world=on_world
        ))
        self.addAsyncCleanup(self.cancel_task, task)
        await asyncio.wait_for(waiting.wait(), 30)
        world = world_ready[0]
        screen = world.named["screen"]
        player = world.named["player"]
        practice = world.named["practice"]

        def pixel(x, y):
            return page.value_pixel(world, screen, x, y)

        def frame():
            frames = [patch for text in sent for patch in json.loads(text) if patch[0] == "frame"]
            return frames[-1][2], frames[-1][3], base64.b64decode(frames[-1][4])

        def wording(name):
            return world.named[name].fields["wording"]

        def press(name):
            node = page.element(world, name).node
            page.remote_event(world, json.dumps({"event": "pressed", "id": node.id}))

        initial_frame = frame()
        initial = (pixel(72, 80), pixel(64, 80))
        waiting_notes = (wording("connection"), wording("activity"))
        positions = []
        for name in ("Left", "Right", "Up", "Down"):
            press(name)
            positions.append((player.fields["column"], player.fields["row"]))
            if name == "Left":
                changed = (pixel(72, 80), pixel(64, 80))
                changed_frame = frame()
        self.assertEqual(initial_frame[:2], (160, 144))
        self.assertNotEqual(initial_frame[2], changed_frame[2])
        self.assertFalse(task.done())
        self.assertEqual(practice.fields["field note"], "Waiting for calibration")
        caption = screen.fields["caption"]
        reply.set_result("Calibration complete. Keep exploring.")
        finished = await asyncio.wait_for(task, 30)
        self.assertIs(finished, world)
        notes = waiting_notes, (wording("connection"), wording("activity"))
        return (initial_frame, changed_frame, initial, changed, positions, player.fields["step count"],
                practice.fields["field note"], requests, caption, notes)

    @staticmethod
    async def cancel_task(task):
        if not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    async def test_input_during_delayed_model_reply_replays_identically(self):
        first = await self.replay()
        second = await self.replay()
        self.assertEqual(first, second)
        _, _, initial, changed, positions, steps, result, requests, caption, notes = first
        self.assertEqual(initial, (3, 0))
        self.assertEqual(changed, (0, 3))
        self.assertEqual(positions, [(64, 80), (72, 80), (72, 72), (72, 80)])
        self.assertEqual(steps, 4)
        self.assertEqual(result, "Calibration complete. Keep exploring.")
        self.assertEqual(requests, [("Give a short Field Lab calibration message.", None, "text", None)])
        self.assertEqual(caption, "Boulder Badge field display. Position column 72, row 80. Steps 4.")
        self.assertEqual(notes, (
            ("Waiting for reply", "Practice request: Give a short Field Lab calibration message."),
            ("Ready", "Recorded offline practice response: Calibration complete. Keep exploring."),
        ))

    def test_the_chapters_are_free_of_lint(self):
        for path in sorted(ENTRY.parent.glob("*.english")):
            with self.subTest(chapter=path.name):
                self.assertEqual(lint(path.read_text(encoding="utf-8"), ENTRY.parent, str(path)), [])
