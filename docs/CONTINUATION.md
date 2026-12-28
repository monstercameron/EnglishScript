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

Round 3 found 20 more, numbered 31 to 50. Each is now refused or runs correctly, with a test. Half came from two causes, which were fixed at the root:

- **Marks.** Whether a value is imagined was copied by hand from step to step. It now travels with the value (`englishscript/_marks.py`), so a feature that forgets about it refuses the program. Opinions and private values are to move to the same system.
- **Charges.** Spending was checked only for direct calls. A verb now charges its allowance whenever it runs, including through `Perform` and `Whenever`.

Round 4 found 19 more, numbered 51 to 69. Work on them, and on round 5, is in progress on this branch.

The whole suite was run on December 28, on a tree slightly older than commit `d67bff8`. Of 626 modules, 17 failed. Eight fail on `main` too on the Mac that ran them, because of Windows-only linker flags and missing optional packages. (The message of `d67bff8` says seven.) Eight more were fixed since, were unfinished work, or came from the test setup. The last needs the site to be rebuilt with `tools/build_site.py`. Thirteen slow modules were skipped: eleven for the campaign, which passed on `d67bff8` afterwards, and `test_site` and `test_support_desk`, which are still to be run.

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
