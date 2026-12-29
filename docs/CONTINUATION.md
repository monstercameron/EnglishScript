# EnglishScript development status

As of December 28, 2026.

## Where things stand

- The `blender-fixes` branch was merged into `main` on December 28. It adds the fixes and features listed under "Unreleased" in [`CHANGELOG.md`](../CHANGELOG.md).
- The last recorded release is 1.13.0. `python -m englishscript --version` prints 1.41.0, the newest syntax header that the compiler accepts. It is not a release number.
- [`SYNTAX.md`](SYNTAX.md) is the reference for the language. The design documents in this folder are records of their day.
- The December 12 review began with 118 open issues. 117 are closed. [The review](../TODO.md#feature-review-for-december-12-2026) says for each one what works, what its limits are, and which test shows it.
- One issue of that review is open: [#138](https://github.com/monstercameron/EnglishScript/issues/138), the [reader study](READER_STUDY.md). It needs answers from people.
- The faults and gaps known at the merge are listed in [TODO.md](../TODO.md#open).

## Combining features

From December 27, programs were written to mix features in unusual ways, and what broke was fixed in rounds. The tests are in `tests/test_blender_*.py`. Most faults were one of these:

- A rule, a privacy limit or a permission that one path kept and another lost: a passed verb, a reaction, a waiting `Try`, a race, undo, a built page or a program split across places.
- The interpreter, a native build and a built page giving different results for the same program.

Two causes were fixed at the root. Whether a value is imagined or someone's opinion travels with the value (`englishscript/_marks.py`), so a feature that forgets about it refuses the program. A verb charges its allowance whenever it runs, including through `Perform` and `Whenever`.

## How to go on

1. Run the whole suite, which takes much longer than it did on December 23. There are over 900 test modules. On a Mac, some native tests fail because they pass Windows linker flags or need optional packages.
2. Rebuild the site with `python tools/build_site.py`, then run `tests/test_site.py`.
3. Take the next item from [TODO.md](../TODO.md#open). Reproduce it, write the failing test, then fix it.
4. To look for new faults, write programs that combine features, and compare the interpreter, `native` and a built page. `tests/mixing.py` puts one feature inside another and can print the program of a pair and what it does; the pairs still failing are in the `OPEN` list of `tests/test_mixing.py`.

## Checks

| What | Command | Last recorded result |
|---|---|---|
| The whole suite | `python -m unittest discover -s tests` | On December 28 every test module was run on the last code before the merge, about half of them on a copy from a few minutes earlier. Eight fail on this Mac, and they fail on the old `main` too: seven need other C tools or a processor instruction, one an optional package |
| Campaign and layout | `python -m unittest discover -s apps/red-syntax` | On December 28 on a Mac, 10 of 11 passed. The relocation test fails there because the temporary folder is a link; it passed with `TMPDIR` set to the real folder |
| Examples written in the campaign's chapters | `python -m englishscript test apps/red-syntax` | 1,220 held on December 28, 2026 |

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
