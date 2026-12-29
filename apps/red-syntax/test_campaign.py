import hashlib
import importlib.util
import json
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from englishscript import EnglishError, compile_file, compile_source, prove_source
from englishscript.compiler import _Answer
from englishscript.libraries import page
from englishscript.runtime import Env


HERE = Path(__file__).resolve().parent
REFERENCE = HERE.parents[1] / "docs" / "red" / "main.english"
APPLICATION = HERE / "main.english"
MILESTONES = [
    "before departure", "find oak", "choose starter", "rival battle",
    "collect parcel", "carry parcel", "pokedex", "boulder badge", "received tm",
]
FIXTURES = (
    ("replay.json", "Bulbasaur"),
    ("replay-squirtle.json", "Squirtle"),
    ("replay-charmander.json", "Charmander"),
)
REFERENCE_SOURCE_SHA256 = "536d6680d7b560c2232e0753ab9cfc28ea1ad667b266417ae3a22edec7210f9f"
REFERENCE_REPLAY_SHA256 = {
    "replay.json": "6a7e561ad05bf85c6499220a784411273d35d0aeb8011fff3209738c80155de4",
    "replay-squirtle.json": "bdd9d839c3cba6e15bb0d98fbe6709146184b345c1853fadf0d32cb5edf1b2cd",
    "replay-charmander.json": "abcd48164f46b31cc77704bd6cf7294d5e50aa3767ac3bcf18da798d5ab1a632",
    "replay-gate.json": "a2c5cb681be2dd9a665167fcea4a9f48537724a9c2438cbedd4e88ca83ee6ae6",
}
DEFEATED_TRAINERS = (
    ("route rival", "route rival beaten"),
    ("gym trainer", "gym trainer beaten"),
    ("forest one", "forest one beaten"),
    ("forest two", "forest two beaten"),
    ("forest three", "forest three beaten"),
)


def reader(compiler, kind, name):
    stored = compiler.getter(kind, name)
    if stored:
        return stored[1]
    workout = compiler.workouts.get(name)
    if workout is None or not compiler.of_a_thing(workout):
        return None

    def work_out(world, thing):
        frame = Env(world.globals)
        frame.vars[workout.params[0].name] = thing
        try:
            for step in workout.body:
                step(frame)
        except _Answer as answer:
            return answer.value
        raise AssertionError(f"The {name} finished without an answer")

    return work_out


class Replay:
    def __init__(self, world, frames, compiler):
        self.world = world
        self.frames = frames
        self.journey = world.named["journey"]
        self.victory_counts = reader(compiler, self.journey.kind, "victory counts")
        self.route_rival_beaten = reader(compiler, self.journey.kind, "route rival beaten")
        flags = {flag for _, flag in DEFEATED_TRAINERS}
        self.original_stories = [thing for thing in world.named.values() if flags <= thing.fields.keys()]
        self.possessions = {
            key: reader(compiler, self.journey.kind, key) for key in ("parcel", "dex", "badge", "tm34")
        }
        self.controls = world.named["controls"]
        self.combat = world.named["combat"]
        self.score = world.named["score"].fields
        self.effects = 0

    @classmethod
    async def start(cls, entry):
        frames = []

        def on_world(world):
            page.use_remote_canvas(
                world,
                lambda serial, name, width, height, pixels: frames.append(
                    (name, width, height, bytes(pixels))
                ),
            )

        async def model(question, state, shape, complaint):
            return ""

        program = compile_file(entry)
        world = await program.run_async(
            out=lambda text="": None, model=model, on_world=on_world
        )
        replay = cls(world, frames, program.compiler)
        replay.controls.fields["rendering"] = 0
        page.sync(world)
        return replay

    def press(self, action, *, render=False):
        self.controls.fields["rendering"] = int(render)
        previous_count = self.score["effect count"]
        accepted = self.world.event(
            lambda: self.controls.fields.__setitem__("action", action)
        )
        self.effects = self.score["effect count"] - previous_count
        if not accepted:
            raise AssertionError(f"World ended before action {action!r}")

    def snapshot(self):
        journey = self.journey.fields
        foe = self.combat.fields["foe"].fields
        ally = self.ally_fields()
        result = {
            key: journey[key]
            for key in (
                "place", "column", "row", "facing", "mode", "selection",
                "wallet", "starter", "rival", "rival starter", "trainer",
                "town map", "blue house entered", "daisy walking", "message",
            )
        }
        stage = journey["stage"]
        if stage == "parcel":
            stage = "carry parcel" if journey["parcel"] else "collect parcel"
        if stage == "boulder badge" and journey.get("tm34"):
            stage = "received tm"
        result["milestone"] = "find oak" if stage == "before departure" else stage
        for key, read in self.possessions.items():
            result[key] = read(self.world, self.journey)
        result["foe HP"] = foe["health"]
        result["ally species"] = ally["species"]
        result["ally HP"] = ally["health"]
        for key in ("turn", "seed"):
            result[key] = self.combat.fields[key]
        result["music"] = self.score["music"]
        result["effects"] = self.effects
        result["effect"] = self.score["effect"] if self.effects else None
        return result

    def ally_fields(self):
        fields = self.combat.fields
        if "ally" in fields:
            return fields["ally"].fields
        roster = fields["team"]
        members = roster.fields["members"]
        selected = int(roster.fields["selected"])
        if selected < 1 or selected > len(members):
            return {"species": "", "health": 0}
        return members[selected - 1].fields

    def canvas(self):
        state = page._state(self.world)
        screen = self.world.named["screen"]
        if isinstance(screen, list):
            screen = screen[0]
        return bytes(page._canvas(state, screen)["pixels"])


def differences(expected, actual):
    return {
        key: (expected.get(key), actual.get(key))
        for key in expected.keys() | actual.keys()
        if expected.get(key) != actual.get(key)
    }


def pixel_difference(expected, actual):
    if len(expected) != len(actual):
        return f"length {len(expected)} != {len(actual)}"
    for index, (left, right) in enumerate(zip(expected, actual)):
        if left != right:
            count = sum(a != b for a, b in zip(expected, actual))
            return f"first differing byte {index}: {left} != {right} ({count} bytes differ)"
    return ""


def reference_source_digest():
    program = compile_file(REFERENCE)
    names = sorted({str(unit.file).replace("\\", "/") for unit in program.compiler.chapters.values()})
    bundle = []
    for name in names:
        source = (REFERENCE.parent / name).read_bytes().decode("utf-8")
        source = source.replace("\r\n", "\n").replace("\r", "\n")
        bundle.append({"path": name, "source": source})
    canonical = json.dumps(bundle, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def replay_digest(filename):
    actions = json.loads((REFERENCE.parent / filename).read_text(encoding="utf-8"))
    canonical = json.dumps(actions, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ReferenceIntegrity(unittest.TestCase):
    def test_reference_source_bundle_is_pinned(self):
        self.assertEqual(reference_source_digest(), REFERENCE_SOURCE_SHA256)

    def test_reference_recordings_are_pinned(self):
        for filename, expected in REFERENCE_REPLAY_SHA256.items():
            with self.subTest(filename=filename):
                self.assertEqual(replay_digest(filename), expected)


def victory_projection(reference, application):
    entries = application.journey.fields["victories"]
    battle_ids = [entry.field("battle id") for entry in entries]
    if len(battle_ids) != len(set(battle_ids)):
        return f"victory list repeats a battle id: {battle_ids!r}"
    matching = {
        opponent: [entry for entry in entries if entry.field("opponent") == opponent]
        for opponent, _ in DEFEATED_TRAINERS
    }
    story, = reference.original_stories
    flags = story.fields
    for opponent, flag in DEFEATED_TRAINERS:
        if flags[flag] != len(matching[opponent]):
            return f"{flag}={flags[flag]!r} but victory entries for {opponent!r} are {len(matching[opponent])}"
    route_flag = reference.journey.fields["route rival beaten"]
    story_route_flag = flags["route rival beaten"]
    route_query = application.route_rival_beaten(application.world, application.journey)
    if route_flag != story_route_flag or route_query != route_flag:
        return (
            f"route rival flag/query disagreement: Journey={route_flag!r}, "
            f"Story={story_route_flag!r}, victory-derived query={route_query!r}"
        )
    expected_counts = {}
    for entry in entries:
        place = entry.field("place")
        expected_counts[place] = expected_counts.get(place, 0) + 1
    counts = application.victory_counts(application.world, application.journey)
    if dict(counts.pairs) != expected_counts:
        return f"victory counts {dict(counts.pairs)!r} do not match list entries {expected_counts!r}"
    return ""


class AuthoredExamples(unittest.TestCase):
    def test_every_pair_of_milestones(self):
        observed_edges = set()
        for destination in MILESTONES:
            lines = ["Use structured English.", "Chapter Probe.", "From Adventure, use Foundation.",
                     "When the program starts:"]
            for index, current in enumerate(MILESTONES):
                if index:
                    lines.append(f"  Advance Journey to {current}.")
                lines.extend([f'  If the player argument is "{current}":',
                              f"    Advance Journey to {destination}.",
                              "    Say Journey's stage.", "    End the program."])
            program = compile_source("\n".join(lines) + "\n", folder=HERE, name="probe.english")
            for index, current in enumerate(MILESTONES):
                with self.subTest(current=current, destination=destination):
                    args = ["--player", current]
                    output = []
                    if MILESTONES[index + 1:index + 2] == [destination]:
                        program.run(cli_args=args, out=output.append)
                        self.assertEqual(output, [destination])
                        observed_edges.add((current, output[0]))
                    else:
                        with self.assertRaisesRegex(EnglishError, f"Cannot go from {current} to {destination}"):
                            program.run(cli_args=args, out=output.append)

        diagram = (HERE / "progress.md").read_text(encoding="utf-8").split("```mermaid", 1)[1].split("```", 1)[0]
        plotted = [
            tuple(name.strip().replace("_", " ") for name in line.partition(":")[0].split("-->"))
            for line in diagram.splitlines() if "-->" in line
        ]
        self.assertCountEqual(plotted, [("[*]", MILESTONES[0]), *observed_edges])

        choices = ", ".join(MILESTONES[:-1]) + f", or {MILESTONES[-1]}"
        lines = [
            "EnglishScript 1.36.",
            "A journey is a kind of thing.",
            f"A milestone is one of {choices}.",
            "A milestone begins as before departure.",
        ]
        for source, target in sorted(
            observed_edges,
            key=lambda edge: (MILESTONES.index(edge[0]), MILESTONES.index(edge[1])),
        ):
            lines.append(f"A milestone may move from {source} to {target}.")
        lines.append("A journey has a milestone (milestone).")
        for later_index, later in enumerate(MILESTONES[1:], 1):
            for earlier in MILESTONES[:later_index]:
                lines.append(f"Once a journey is {later}, it may never become {earlier}.")
        lines.extend([
            "Check the journey lifecycle for up to 8 state changes:",
            "  Start from before departure.",
            "  Reach received tm.",
            "Check the journey lifecycle for up to 7 state changes:",
            "  Start from before departure.",
            "  Reach received tm.",
        ])
        proofs, _, _ = prove_source("\n".join(lines) + "\n")
        safety_count = sum(range(1, len(MILESTONES)))
        safety = proofs[:safety_count]
        self.assertEqual(len(safety), safety_count)
        self.assertTrue(all(result.status == "holds" for result in safety))
        self.assertEqual(proofs[-2].status, "holds")
        self.assertEqual(proofs[-1].status, "unknown")

    def test_all_examples(self):
        results = compile_file(HERE / "checks.english").test_examples()
        self.assertGreaterEqual(len(results), 34)
        for (_, title), checks in results.items():
            with self.subTest(title=title):
                self.assertTrue(checks)
                for check in checks:
                    self.assertTrue(check.held, f"{check.sentence} {check.fact}")


class ConversationBridge(unittest.IsolatedAsyncioTestCase):
    async def test_session_and_question_permissions_live_in_the_chapter(self):
        states = []
        js = types.SimpleNamespace(redPage=lambda _: None, redSound=lambda _: None,
                                   redState=lambda text: states.append(json.loads(text)))
        spec = importlib.util.spec_from_file_location("preview_bridge", HERE / "bridge.py")
        bridge = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"js": js}), patch.object(sys, "path", sys.path.copy()):
            spec.loader.exec_module(bridge)
        world = await compile_file(HERE / "panel.english").run_async(out=lambda _: None, on_world=bridge.remember)
        bridge.validate_contract(world)
        journey = world.named["journey"].fields
        bridge.state()
        self.assertEqual(states[-1]["mode"], "opening")
        bridge.act("start")
        self.assertEqual(states[-1]["mode"], "title")
        bridge.act("start")
        self.assertEqual(states[-1]["mode"], "menu")
        world.event(lambda: journey.update(mode="trainer card"))
        bridge.state()
        self.assertEqual(states[-1]["mode"], "card")
        journey.update(place="Home", column=5, row=5, facing="north", mode="walk")
        before = dict(journey)
        bridge.talk_open()
        session = states[-1]["talkSession"]
        self.assertEqual(states[-1]["talkPerson"], "Mom")
        self.assertFalse(bridge.talk_ask(session, 1, "   "))
        self.assertEqual(json.loads(bridge.talk_ask(session, 1, "Hello"))["person"], "Mom")
        self.assertFalse(bridge.talk_ask(session, 1, "Duplicate"))
        bridge.talk_reply(session - 1, 1, "Stale")
        self.assertEqual(world.named["incoming"].fields["session"], session - 1)
        self.assertEqual(states[-1]["talkPhase"], "waiting")
        bridge.talk_reply(session, 1, "Hello from home!")
        self.assertEqual(states[-1]["talkRawReply"], "Hello from home!")
        bridge.talk_close(session - 1)
        self.assertEqual(states[-1]["talkPhase"], "reply")
        bridge.talk_close(session)
        self.assertEqual(states[-1]["talkPhase"], "closed")
        self.assertEqual(journey, before)


class RedDesignCampaign(unittest.IsolatedAsyncioTestCase):
    async def test_input_order_across_mode_changes(self):
        game = await Replay.start(APPLICATION)
        journey = game.journey.fields
        events = []
        steps = {"Forward the key from the initial mode.": "route",
                 "Animate Journey.": "animate",
                 "Play the music.": "music",
                 "Draw the screen.": "draw"}

        def observe(depth, file, line, sentence, cause):
            if file is None and sentence in steps:
                events.append((steps[sentence], journey["mode"]))

        game.world.trace = observe
        game.press("start", render=True)
        self.assertEqual(events, [("route", "opening"), ("music", "title"), ("draw", "title")])
        events.clear()
        game.press("tick", render=True)
        self.assertEqual(events, [("animate", "title"), ("music", "title"), ("draw", "title")])
        events.clear()
        journey.update(mode="walk", place="Bedroom")
        game.press("start", render=True)
        self.assertEqual(events, [("route", "walk"), ("music", "field menu"), ("draw", "field menu")])
        events.clear()
        game.press("tick", render=True)
        self.assertEqual(events, [])

    async def compare_fixture(self, filename, starter):
        reference = await Replay.start(REFERENCE)
        application = await Replay.start(APPLICATION)
        actions = json.loads((REFERENCE.parent / filename).read_text())
        stage_path = [application.journey.fields["stage"]]
        stage_events = [(stage_path[0], 0)]
        self.assertEqual(reference.snapshot(), application.snapshot())
        delta = victory_projection(reference, application)
        self.assertFalse(delta, f"{filename} initial victory projection: {delta}")
        sampled_battle = False
        visual_checkpoints = {}

        for index, action in enumerate(actions):
            sample_battle = (
                not sampled_battle
                and reference.journey.fields["mode"] == "battle"
                and application.journey.fields["mode"] == "battle"
            )
            reference_state = reference.journey.fields
            application_state = application.journey.fields
            pending = []
            if "first field" not in visual_checkpoints and (
                reference_state["place"] == application_state["place"] == "Bedroom"
                and reference_state["mode"] == application_state["mode"] == "walk"
            ):
                pending.append("first field")
            if "first gym" not in visual_checkpoints and (
                reference_state["place"] == application_state["place"] == "Pewter Gym"
            ):
                pending.append("first gym")
            if "badge" not in visual_checkpoints and (
                reference_state["stage"] == application_state["stage"] == "boulder badge"
            ):
                pending.append("badge")
            final_action = index == len(actions) - 1
            should_render = bool(sample_battle or pending or final_action)
            reference.press(action, render=should_render)
            application.press(action, render=should_render)
            if sample_battle:
                delta = pixel_difference(reference.canvas(), application.canvas())
                self.assertFalse(delta, f"{filename} action {index}: battle canvas: {delta}")
                sampled_battle = True
            old_stage = reference.journey.fields["stage"]
            new_stage = application.journey.fields["stage"]
            if not stage_path or stage_path[-1] != new_stage:
                stage_path.append(new_stage)
                stage_events.append((new_stage, index + 1))

            for checkpoint in pending:
                delta = pixel_difference(reference.canvas(), application.canvas())
                self.assertFalse(delta, f"{filename} action {index}: {checkpoint} canvas: {delta}")
                visual_checkpoints[checkpoint] = index
            if final_action:
                delta = pixel_difference(reference.canvas(), application.canvas())
                self.assertFalse(delta, f"{filename} action {index}: final canvas: {delta}")
                visual_checkpoints["end"] = index

            old = reference.snapshot()
            new = application.snapshot()
            delta = differences(old, new)
            self.assertFalse(
                delta,
                f"{filename} ({starter}) diverged after action {index} "
                f"{action!r}; reference stage={old_stage!r}, "
                f"application stage={new_stage!r}, fields={delta!r}",
            )
            delta = victory_projection(reference, application)
            self.assertFalse(
                delta,
                f"{filename} ({starter}) victory projection diverged after action {index} "
                f"{action!r}: {delta}",
            )

        self.assertTrue(sampled_battle, f"{filename}: no battle checkpoint sampled")
        self.assertEqual(
            set(visual_checkpoints), {"first field", "first gym", "badge", "end"},
            f"{filename}: missing visual checkpoints {visual_checkpoints!r}",
        )

        self.assertEqual(application.journey.fields["starter"], starter)
        self.assertEqual(stage_path, MILESTONES, f"{filename}: stage path")
        table = [
            [cell.strip() for cell in line.strip("|").split("|")]
            for line in (HERE / "progress.md").read_text(encoding="utf-8").splitlines()
            if line.startswith("|")
        ]
        column = table[0].index(starter)
        recorded = [int(row[column].replace(",", "")) for row in table[2:]]
        self.assertEqual([count for _, count in stage_events], recorded, filename)
        stage_indices = dict(stage_events)
        self.assertEqual(
            stage_indices["received tm"] - stage_indices["boulder badge"],
            10,
            f"{filename}: badge-to-TM action distance; stage events={stage_events!r}",
        )
        self.assertEqual(application.journey.fields["stage"], "received tm")

    async def test_three_original_replays_match_reference(self):
        for filename, starter in FIXTURES:
            with self.subTest(starter=starter):
                await self.compare_fixture(filename, starter)

    async def test_gate_recording_matches_reference(self):
        reference = await Replay.start(REFERENCE)
        application = await Replay.start(APPLICATION)
        actions = json.loads((REFERENCE.parent / "replay-gate.json").read_text())
        for index, action in enumerate(actions):
            last = index == len(actions) - 1
            reference.press(action, render=last)
            application.press(action, render=last)
            delta = differences(reference.snapshot(), application.snapshot())
            self.assertFalse(delta, f"replay-gate.json after action {index} {action!r}: {delta!r}")
        for replay, label in ((reference, "reference"), (application, "application")):
            state = replay.journey.fields
            self.assertEqual(state["starter"], "Bulbasaur", label)
            self.assertEqual(state["place"], "Viridian City", label)
            self.assertEqual(state["mode"], "dialogue", label)
            self.assertIn("road is closed", state["message"], label)
        delta = pixel_difference(reference.canvas(), application.canvas())
        self.assertFalse(delta, f"replay-gate.json final canvas: {delta}")


if __name__ == "__main__":
    unittest.main()
