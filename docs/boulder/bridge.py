import json
import sys

sys.path.insert(0, "/site")

import js
from englishscript import EnglishError, compile_file
from englishscript.libraries import page

world = None
memory = {}


def remember(current):
    global world
    world = current
    page.use_remote_page(world, lambda text: js.boulderPage(text), memory)


async def model(question, context, shape, complaint):
    page.sync(world)
    return await js.boulderRequest(str(question))


async def start(kept):
    memory.update(json.loads(kept))
    try:
        program = compile_file("/work/main.english")
        await program.run_async(out=lambda text="": None, model=model, on_world=remember)
    except EnglishError as error:
        js.boulderError(error.render())


def act(event):
    if world is None:
        return
    try:
        page.remote_event(world, event)
    except EnglishError as error:
        js.boulderError(error.render())
