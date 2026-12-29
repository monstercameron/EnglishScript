"""Measure how long programs take to run, apart from compiling them, and compare two copies of EnglishScript.

    python tools/run_speed.py                       time this copy
    python tools/run_speed.py --against ../main     time both side by side, and compare what the programs print
    python tools/run_speed.py --only tries --profile

Times are CPU time, and the least of the runs is shown.
"""
import argparse
import asyncio
import cProfile
import hashlib
import json
import pstats
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SMALL = {
    "a plain loop": '''\
Let the count be 0.
Let the evens be 0.
Repeat 100,000 times:
  Add 1 to the count.
  If the count is divisible by 2:
    Add 1 to the evens.
Say the evens.
''',
    "properties": '''\
A purse has a total (money) and a tally (number).
There is a purse called Bag whose total is $0 and whose tally is 0.
Repeat 100,000 times:
  Add $0.25 to Bag's total.
  Set Bag's tally to Bag's tally + 1.
Say "{Bag's total}, {Bag's tally}".
''',
    "verbs and answers": '''\
Let the total be 0.
To work out the fare (number) for a distance (number):
  If the distance is more than 50:
    The answer is 100 + the distance * 2.
  The answer is the distance * 3.
To charge a distance (number):
  Add the fare for the distance to the total.
Let the trip be 0.
Repeat 50,000 times:
  Set the trip to the remainder of (the trip + 7) divided by 100.
  Charge the trip.
Say the total.
''',
    "rules": '''\
An account has a balance (money), a limit (money) and a visits (number).
An account's balance is never less than $0.
An account's balance is never more than its limit.
An account's visits is never less than 0.
Let the made be 0.
Repeat 200 times:
  Add 1 to the made.
  There is a new account whose balance is $100 and whose limit is $1,000 and whose visits is 0.
Repeat 100 times:
  For each account:
    Add $3 to the account's balance.
    Subtract $1 from the account's balance.
    Add 1 to the account's visits.
Say the total balance of all accounts.
''',
    "reactions": '''\
A knight has a purse (money) and a falls (number).
A knight is broke when its purse is $0.
A knight is rich when its purse is at least $50.
Let the made be 0.
Let the cheers be 0.
Repeat 100 times:
  Add 1 to the made.
  There is a new knight whose purse is $10 and whose falls is 0.
Whenever a knight becomes broke:
  Add 1 to the knight's falls.
  Add $10 to the knight's purse.
Whenever a knight becomes rich:
  Add 1 to the cheers.
Repeat 300 times:
  For each knight:
    Subtract $5 from the knight's purse.
Say the total falls of all knights.
Say the cheers.
''',
    "a watched total": '''\
A stall has a takings (money).
A till has a mark (number).
There is a till called Front whose mark is 0.
A till is full when the total takings of all stalls is at least $500.
Repeat 50 times:
  There is a new stall whose takings is $0.
Let the rings be 0.
Whenever a till becomes full:
  Add 1 to the rings.
Repeat 60 times:
  For each stall:
    Add $1 to the stall's takings.
Say the rings.
''',
    "queries": '''\
A task has a rank (number) and an owner (text).
A task can be done.
A task is steep when its rank is more than 700.
Let the spot be 0.
Repeat 2,000 times:
  Add 1 to the spot.
  There is a new task whose rank is the spot and whose owner is "{the remainder of the spot divided by 7}".
Let the total be 0.
Repeat 10 times:
  Add the number of steep tasks to the total.
  Add the total rank of all tasks to the total.
  For each steep task in reverse order of rank:
    Add 1 to the total.
  For each task whose owner is "3":
    Add the task's rank to the total.
Say the total.
''',
    "making and removing": '''\
A pebble has a size (number).
Let the spot be 0.
Repeat 40 times:
  Repeat 100 times:
    Add 1 to the spot.
    There is a new pebble whose size is the spot.
  For each pebble:
    If the pebble's size is divisible by 2:
      Remove the pebble.
Say the number of pebbles.
''',
    "lists and maps": '''\
Let the amounts be an empty list of numbers.
Let counts be an empty map from number to number.
Let the spot be 0.
Repeat 10,000 times:
  Add 1 to the spot.
  Add the spot to the amounts.
  Set the entry for (the remainder of the spot divided by 10) in counts to the spot.
Let the total be 0.
Repeat 5 times:
  For each entry in the amounts:
    Add the entry to the total.
Say the total.
Say the number of entries in counts.
''',
    "text": '''\
Let the line be "".
Let the hits be 0.
Repeat 50,000 times:
  Set the line to "{the hits}-{the hits * 2}".
  If the line contains "9":
    Add 1 to the hits.
  Otherwise:
    Add 1 to the hits.
Say the line.
''',
    "tries": '''\
An account has a balance (money).
An account's balance is never less than $0.
Repeat 40 times:
  There is a new account whose balance is $100.
Let the refused be 0.
Repeat 250 times:
  For each account:
    Try:
      Subtract $30 from the account's balance.
    If that fails:
      Add 1 to the refused.
      Set the account's balance to $100.
Say the refused.
''',
    "strands": '''\
Let the total be 0.
Let the first be 0.
Let the second be 0.
At the same time:
  Repeat 10,000 times:
    Wait for 1 millisecond.
    Add 1 to the first.
  Repeat 10,000 times:
    Wait for 2 milliseconds.
    Add 1 to the second.
Set the total to the first + the second.
Say the total.
''',
    "a held try that waits": '''\
An account has a balance (money).
There is an account called Ada whose balance is $100.
There is an account called Bo whose balance is $100.
Repeat 20 times:
  There is a new account whose balance is $1.
To move:
  Repeat 1,000 times:
    Try:
      Subtract $1 from Ada's balance.
      Wait for 1 second.
      Add $1 to Bo's balance.
      Fail because "no".
    If that fails:
      Add $1 to Bo's balance.
At the same time:
  Move.
  Repeat 1,000 times:
    Wait for 1 second.
    Add $1 to Ada's balance.
Say "{Ada's balance}, {Bo's balance}".
''',
    "kept values and settling": '''\
A basket has a count (number) and a cost (money).
There is a basket called Mine whose count is 0 and whose cost is $0.
Let the turns be 0.
Keep Mine's cost as Mine's count * $2.
Whenever everything has settled:
  Add 1 to the turns.
''' + "Add 1 to Mine's count.\n" * 4000 + 'Say "{Mine\'s cost}, {the turns}".\n',
}

FILES = {
    "sha256.english": ("examples/sha256.english", ["The quick brown fox", ""]),
    "life.english, 60 ticks": ("examples/life.english", []),
    "sorting.english, 60 items": ("examples/sorting.english", []),
    "the support desk": ("apps/support/desk.english", []),
    "the red campaign's checks": ("apps/red-syntax/checks.english", []),
}


def source_of(name):
    if name in SMALL:
        return SMALL[name], None, []
    path, replies = FILES[name]
    path = ROOT / path
    text = path.read_text(encoding="utf-8")
    if name.startswith("life"):
        text = text.split("For example,")[0].replace("Repeat 4 times:\n  Tick.", "Repeat 60 times:\n  Tick.")
    if name.startswith("sorting"):
        items = [n * 37 % 101 for n in range(1, 61)]
        text = text.split('For example, the row joined')[0].replace(
            "42, 7, 93, 18, 61, 3, 77 and 25", ", ".join(map(str, items[:-1])) + f" and {items[-1]}")
    return text, path.parent, replies


async def desk(program, folder, said):
    """Open six letters at the support desk with its recorded answers, and say how each case stands."""
    from englishscript import models
    from englishscript.libraries import page
    listeners = models.connect("replay:" + str(folder / "answers.jsonl"))
    world = await program.run_async(out=lambda *_: None, model=listeners[0], judge=listeners[1], judges=listeners.judges)
    page.toggle(world, "Arrivals", False)
    for count in range(1, 7):
        if count > 1:
            page.press(world, "Next Letter")
        until = time.monotonic() + 30
        while time.monotonic() < until and sum(
                not one.removed and one.fields["stage"] != "arrived" and one.fields["best move"] is not None
                for one in world.things.get("ticket", ())) != count:
            await asyncio.sleep(0.02)
        if time.monotonic() >= until:
            raise SystemExit(f"letter {count} was never sorted")
    said += [f"{one.fields['code']} {one.fields['stage']} {one.fields['team']} {one.fields['urgency']}"
             for one in world.things["ticket"]]
    world.strands.close()


def one(root, name, runs, profile):
    sys.path.insert(0, str(root))
    from englishscript import compile_source
    from englishscript import _project_lock, project
    for module in (_project_lock, project):
        if hasattr(module, "check_lock"):
            module.check_lock = lambda *_: None
    text, folder, replies = source_of(name)
    start = time.process_time()
    if name in SMALL or text != (ROOT / FILES[name][0]).read_text(encoding="utf-8"):
        program = compile_source(text)
    else:
        path = ROOT / FILES[name][0]
        program = compile_source(text, folder=str(path.parent), name=str(path), prove=False)
    compiled = time.process_time() - start
    took, said = [], []
    for _ in range(runs):
        said, left = [], list(replies)
        profiler = cProfile.Profile() if profile else None
        start = time.process_time()
        if profiler:
            profiler.enable()
        if name == "the support desk":
            asyncio.run(desk(program, folder, said))
        elif name == "the red campaign's checks":
            said += [f"{title}: {[bool(one.held) for one in outcomes]}" for (_, title), outcomes in program.test_examples().items()]
        else:
            program.run(out=lambda line="": said.append(str(line)), ask=lambda question: left.pop(0) if left else None,
                        simulated=True, seed=1)
        if profiler:
            profiler.disable()
        took.append(time.process_time() - start)
        if profiler:
            pstats.Stats(profiler).strip_dirs().sort_stats("tottime").print_stats(profile)
    print(json.dumps({"compile": compiled, "runs": took, "said": hashlib.sha256("\n".join(said).encode()).hexdigest(),
                      "last": said[-1][:60] if said else ""}))


def measure(root, name, runs):
    found = subprocess.run([sys.executable, __file__, "--one", name, "--root", str(root), "--runs", str(runs)],
                           capture_output=True, text=True, cwd=root, timeout=300)
    if found.returncode:
        return {"failed": found.stderr.strip().splitlines()[-1][:110]}
    return json.loads(found.stdout.splitlines()[-1])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--against", type=Path, help="another copy of the repository to compare with")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--only", help="only the programs whose name contains this")
    parser.add_argument("--profile", type=int, nargs="?", const=25, help="show the costliest functions instead")
    parser.add_argument("--one", help=argparse.SUPPRESS)
    parser.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    given = parser.parse_args()
    if given.one:
        one(given.root.resolve(), given.one, given.runs, None)
        return 0
    names = [name for name in [*SMALL, *FILES] if not given.only or given.only in name]
    if given.profile:
        for name in names:
            print(f"== {name}")
            one(ROOT, name, 1, given.profile)
        return 0
    different = 0
    if given.against:
        print(f"{'program':28}{'compile':>16}{'run there':>12}{'run here':>12}{'here/there':>12}")
    else:
        print(f"{'program':28}{'compile':>10}{'run':>10}")
    for name in names:
        with ThreadPoolExecutor(2) as pool:
            work = [pool.submit(measure, root.resolve(), name, given.runs) for root in (given.against or ROOT, ROOT)[not given.against:]]
            there, here = work[0].result(), work[-1].result()
        if "failed" in here or "failed" in there:
            print(f"{name:28}failed: {here.get('failed', '')} | there: {there.get('failed', '')}")
            different += 1
            continue
        if not given.against:
            print(f"{name:28}{here['compile']:>9.2f}s{min(here['runs']):>9.3f}s   {here['last']}", flush=True)
            continue
        old, new = min(there["runs"]), min(here["runs"])
        same = here["said"] == there["said"]
        different += not same
        print(f"{name:28}{there['compile']:>7.2f}s/{here['compile']:>6.2f}s{old:>11.3f}s{new:>11.3f}s{new / old:>12.2f}"
              + ("" if same else "   prints something else"), flush=True)
    return 1 if different else 0


if __name__ == "__main__":
    sys.exit(main())
