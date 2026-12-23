# Boulder Badge: plans and first experiments

This folder holds the design documents for the Pokémon Red benchmark and one small test program. The game itself is elsewhere:

- **The campaign, playable from Pallet Town to the Boulder Badge.** [Play it](https://monstercameron.github.io/EnglishScript/red/), read [its chapters](../../docs/red/main.english), or run it locally with `python tools/serve_red.py --port 8769`.
- **The same campaign as a project with chapters, data files and checks.** See [apps/red-syntax](../red-syntax/README.md).
- **The Field Lab**, an earlier test room for movement and screen updates. [Play it](https://monstercameron.github.io/EnglishScript/boulder/).

| File | What it is |
|---|---|
| [Benchmark plan](EnglishScript%20-%20The%20Boulder%20Badge%20benchmark%20plan.md) | What the game has to match, and how that is measured. |
| [Browser microarchitecture](EnglishScript%20-%20Browser%20microarchitecture.md) | Why the game runs in one worker with the canvas and sound outside it. |
| [Concurrency design](EnglishScript%20-%20Concurrency%20design%20for%20review.md) | The proposal for waiting and doing things at once. |
| [Standard library and diagnostics](EnglishScript%20-%20Standard%20library%20and%20diagnostics.md) | The proposal for new library words and problem kinds. |
| [Syntax exercise checklist](EnglishScript%20-%20Syntax%20exercise%20checklist.md) | Which sentence forms the game should use. |
| `Boulder Badge Field Lab.english` | 92 examples about battles, teams and recovery. Run them with `python -m englishscript "apps/boulder/Boulder Badge Field Lab.english" --test`. |

The documents were written on November 20, 2026, before the campaign existed. "Today" and "the current build" in them mean the compiler of that day. Waiting and doing things at once have been built since: see [section 12 of the reference](../../docs/SYNTAX.md#12-time-and-doing-things-at-once).
