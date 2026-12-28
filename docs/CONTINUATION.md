# EnglishScript development status

As of December 28, 2026.

## Where things stand

- The `blender-fixes` branch holds fixes that are not in `main` yet. See [Combining features](#combining-features).
- The last recorded release is 1.13.0. What came after it is listed under "Unreleased" in [`CHANGELOG.md`](../CHANGELOG.md). `python -m englishscript --version` prints 1.41.0, the newest syntax header that the compiler accepts. It is not a release number.
- The December 12 review began with 118 open issues. 117 are closed. [The review](../TODO.md#feature-review-for-december-12-2026) says for each one what works, what its limits are, and which test shows it.
- One issue is open: [#138](https://github.com/monstercameron/EnglishScript/issues/138), the [reader study](READER_STUDY.md). It needs answers from people.

## Combining features

Since December 27, programs have been written to mix features in unusual ways, and what broke has been fixed in rounds.

Rounds 1 and 2 fixed 30 faults. Their 158 tests, in `tests/test_blender_*.py`, passed on December 28.

The whole suite was run on the branch for the first time on December 28. It showed two problems to fix before merging:

- The support desk, `apps/support/desk.english`, no longer compiles. The prover now says it can't prove that a purchase's refunded amount never decreases across undoing a step.
- The playground's copy of the compiler is out of date, so `tools/build_site.py` has to be run again. It stops on the support desk, so that comes first.

Round 3 found the 20 faults below. The fixers stopped before finishing, and none of these has a test yet. Some files may hold part of a fix, so reproduce each one first.

| Number | Fault |
|---|---|
| 31 | `from json as` gives nothing for a map whose keys are a restricted type, a currency or a text pattern |
| 32 | An imagined value becomes real through a verb used as a value |
| 33 | An imagined value becomes real through `Give the next value` |
| 34 | An imagined value becomes real through `Keep` |
| 35 | A verb run by `Perform` can get past a spending allowance |
| 36 | A verb run by `Whenever` can get past a spending allowance |
| 37 | An imagined value becomes real through `According to` |
| 38 | An effective-dated `Set` of a private historical property is refused |
| 39 | An imagined value becomes real through a historical property |
| 40 | A single-use record used by `In <chapter>, ...` is not counted as used |
| 41 | A structured chapter with a historical property can't be imported |
| 42 | Reactions and `Keep` in a chapter used under another name are missed |
| 43 | A choice from a chapter used under another name can't be made |
| 44 | `--questions` crashes on some programs |
| 45 | `--describe`, `--certificate`, `--why`, `--what-if-removed` and `--diff` fail on `{n ∈ tags \| ...}` |
| 46 | An imagined value becomes real through `Look 30 days ahead for cash` |
| 47 | An imagined value becomes real through `Look ahead` |
| 48 | An imagined value becomes real through `Explain why` |
| 49 | The prover rejects true claims about piecewise equations, with impossible counterexamples |
| 50 | Record types and restricted types can't be renamed |

## Checks

| What | Command | Result |
|---|---|---|
| The whole suite | `python -m unittest discover -s tests` | Every test passed on December 23, 2026 (about 4 minutes) |
| Campaign and layout | `python -m unittest discover -s apps/red-syntax` | 11 tests passed on December 23, 2026 (about 100 seconds) |
| Examples written in the campaign's chapters | `python -m englishscript test apps/red-syntax` | 404 held |

The campaign checks replay all three starters through 4,354 recorded inputs and compare the milestones and trainer flags with the original recordings.

The full suite runs the examples and the hotel's tests, but not the campaign's replays. Run both.

## What the tests do not show

- **People.** Nobody outside the project has been tested reading or changing a program. That is #138.
- **Live model services.** The adapters for Claude and OpenAI are tested with stand-ins and recorded replies. Behavior against the live services has not been checked systematically.
- **Other computers.** Built programs are run on ARM Linux. The builds for Intel Linux and for Windows are made and inspected, but not run.
- **Local output.** `Say` may print a private value to the person running the program. A host that shows this output to others needs its own access check.
- **Independent votes.** A review panel counts votes from named providers. A name doesn't show that two providers judge independently.
- **Fairness.** The community in `examples/civilization.english` and `tests/test_civilization.py` keeps its written rules. That says nothing about whether the rules are fair.

## The native paths

`python -m englishscript native` builds whole programs through C. [NATIVE.md](NATIVE.md) lists what it takes and refuses. The campaign can't be built, because it uses the page library.

These Python entry points are for experiments. The package extras install only their Python dependencies.

| Operation | What it does |
|---|---|
| `englishscript.native.jit.run_jit(module)` with the `llvm` extra | Takes a module from `englishscript.native.ir.lower_program`, checks its LLVM and runs it in a child process. The lines it says come back as a tuple. |
| `englishscript.native.compute.matmul(left, right, capabilities)` with the `gpu` extra | Multiplies matrices on the graphics card when the given rates favor it, and otherwise on the processor. Graphics card results have 32-bit accuracy. |
| `englishscript.libraries.tensors.relu(vector, backend="xdsl")` with the `mlir` and `llvm` extras | Checks the shape and the generated module, then compiles it with LLVM and runs it in the process. Without `llvm` it runs in the xDSL interpreter. |
| `englishscript.native.lean.build_native_lean(program, output)` with Lean and Lake on the path | Builds a [kernel-checked integer example](PROOFS.md#what-does-lean-check). |

## Earlier release reviews

The entries for 1.7.0, 1.8.0, 1.9.0 and 1.13.0 in the changelog mention cases that were left open at the time. They have since been handled. [The follow-up review](RESEARCH.md#49-follow-up-on-the-release-reviews) names the test for each.
